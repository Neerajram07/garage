import base64
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
import boto3
from cors_utils import handle_preflight, respond as cors_respond

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-2'))
EXPENSES_TABLE_NAME = os.environ.get('EXPENSES_TABLE_NAME', 'ExpensesData')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
expenses_table = dynamodb.Table(EXPENSES_TABLE_NAME)

ALLOWED_EXPENSE_TYPES = {
    'Salary', 'Rent', 'Fuel', 'Electricity',
    'Consumables', 'Washing', 'Tax', 'Miscellaneous'
}
ALLOWED_RECEIPT_TYPES = {
    'application/pdf', 'image/jpeg', 'image/png', 'image/webp'
}
MAX_RECEIPT_SIZE = 5242880  # 5 MiB


def lambda_handler(event, context):
    preflight = handle_preflight(event)
    if preflight:
        return preflight

    try:
        claims = (event.get('requestContext') or {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        user_sub = claims.get('sub') or ''

        if not workshop_id:
            return cors_respond(401, {'message': 'Authentication required: missing workshop_id.'}, event)

        http_method = (event.get('httpMethod') or '').upper()
        resource = event.get('resource') or ''
        path_params = event.get('pathParameters') or {}
        expense_id = (path_params.get('id') or '').strip()

        if resource == '/expenses':
            if http_method == 'GET':
                return handle_list_expenses(workshop_id, event)
            if http_method == 'POST':
                return handle_create_expense(workshop_id, user_sub, event)
            return cors_respond(405, {'message': f'Method {http_method} not allowed on /expenses.'}, event)

        if resource == '/expenses/{id}':
            if not expense_id:
                return cors_respond(400, {'message': 'Expense id is required.'}, event)
            if http_method == 'PUT':
                return handle_update_expense(workshop_id, user_sub, expense_id, event)
            if http_method == 'DELETE':
                return handle_delete_expense(workshop_id, expense_id, event)
            return cors_respond(405, {'message': f'Method {http_method} not allowed on /expenses/{{id}}.'}, event)

        return cors_respond(404, {'message': 'Route not found.'}, event)

    except ClientError as e:
        print(f'DynamoDB ClientError: {e}')
        return cors_respond(500, {'message': 'Database operation failed.'}, event)
    except Exception as e:
        print(f'Unexpected error: {e}')
        return cors_respond(500, {'message': 'Internal server error.'}, event)


# ---------------------------------------------------------------------------
# 1. GET /expenses — List Expenses (supports optional filters & sorting)
# ---------------------------------------------------------------------------
def handle_list_expenses(workshop_id, event):
    params = event.get('queryStringParameters') or {}
    search = (params.get('search') or '').strip().lower()
    status_filter = (params.get('status') or '').strip()
    date_from = (params.get('dateFrom') or '').strip()[:10]
    date_to = (params.get('dateTo') or '').strip()[:10]
    sort_by = (params.get('sortBy') or 'billDate').strip()
    sort_dir = (params.get('sortDirection') or 'desc').strip().lower()

    items = []
    last_key = None
    while True:
        kwargs = {
            'KeyConditionExpression': Key('PK').eq(f'WORKSHOP#{workshop_id}') & Key('SK').begins_with('EXPENSE#')
        }
        if last_key:
            kwargs['ExclusiveStartKey'] = last_key
        resp = expenses_table.query(**kwargs)
        items.extend(resp.get('Items', []))
        last_key = resp.get('LastEvaluatedKey')
        if not last_key:
            break

    formatted = [format_expense(it) for it in items]

    if status_filter and status_filter != 'All':
        formatted = [e for e in formatted if e['status'] == status_filter]

    if date_from:
        formatted = [e for e in formatted if e['billDate'] >= date_from]
    if date_to:
        formatted = [e for e in formatted if e['billDate'] <= date_to]

    if search:
        formatted = [
            e for e in formatted
            if search in e['vendor'].lower()
            or search in e['expenseType'].lower()
            or search in e['billNumber'].lower()
            or search in e['voucherNumber'].lower()
            or search in e['jobcard'].lower()
            or search in e['remarks'].lower()
            or search in e['id'].lower()
        ]

    reverse = (sort_dir != 'asc')
    valid_sort_keys = {'billDate', 'invoiceAmount', 'amountPaid', 'payableAmount', 'vendor', 'expenseType', 'status', 'createdAt', 'updatedAt'}
    key_name = sort_by if sort_by in valid_sort_keys else 'billDate'
    formatted.sort(key=lambda x: (x.get(key_name) or '', x.get('createdAt') or ''), reverse=reverse)

    total = len(formatted)

    # Return complete list unless page & pageSize are both explicitly provided
    raw_page = params.get('page')
    raw_page_size = params.get('pageSize')
    page_num = 0
    page_size = total
    if raw_page is not None and raw_page_size is not None:
        try:
            page_num = max(0, int(raw_page))
            page_size = max(1, int(raw_page_size))
            start = page_num * page_size
            formatted = formatted[start:start + page_size]
        except ValueError:
            return cors_respond(400, {'message': 'page and pageSize must be integers.'}, event)

    return cors_respond(200, {
        'data': formatted,
        'message': 'Expenses fetched successfully',
        'meta': {
            'page': page_num,
            'pageSize': page_size,
            'total': total,
        }
    }, event)


# ---------------------------------------------------------------------------
# 2. POST /expenses — Create Expense
# ---------------------------------------------------------------------------
def handle_create_expense(workshop_id, user_sub, event):
    body, err = parse_json_body(event)
    if err:
        return err

    validated, err = validate_expense_payload(body, event)
    if err:
        return err

    now = datetime.now(timezone.utc).isoformat()
    client_id = (body.get('id') or '').strip() if isinstance(body.get('id'), str) else ''
    expense_id = client_id if client_id else f'EXP-{uuid.uuid4().hex[:8].upper()}'

    item = {
        'PK': f'WORKSHOP#{workshop_id}',
        'SK': f'EXPENSE#{expense_id}',
        'entity_type': 'EXPENSE',
        'id': expense_id,
        'workshop_id': workshop_id,
        'created_by': user_sub,
        'createdAt': now,
        'updatedAt': now,
        **validated
    }

    try:
        expenses_table.put_item(
            Item=item,
            ConditionExpression='attribute_not_exists(PK)'
        )
    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            # Generate a unique server ID if client ID collided
            expense_id = f'EXP-{uuid.uuid4().hex[:8].upper()}'
            item['SK'] = f'EXPENSE#{expense_id}'
            item['id'] = expense_id
            expenses_table.put_item(Item=item)
        else:
            raise

    return cors_respond(200, {
        'data': format_expense(item),
        'message': 'Expense created successfully',
    }, event)


# ---------------------------------------------------------------------------
# 3. PUT /expenses/{id} — Update Expense
# ---------------------------------------------------------------------------
def handle_update_expense(workshop_id, user_sub, expense_id, event):
    body, err = parse_json_body(event)
    if err:
        return err

    existing = expenses_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EXPENSE#{expense_id}'}
    ).get('Item')
    if not existing:
        return cors_respond(404, {'message': 'Expense not found.'}, event)

    validated, err = validate_expense_payload(body, event)
    if err:
        return err

    now = datetime.now(timezone.utc).isoformat()
    updated_item = {
        'PK': f'WORKSHOP#{workshop_id}',
        'SK': f'EXPENSE#{expense_id}',
        'entity_type': 'EXPENSE',
        'id': expense_id,
        'workshop_id': workshop_id,
        'created_by': existing.get('created_by', user_sub),
        'updated_by': user_sub,
        'createdAt': existing.get('createdAt', now),
        'updatedAt': now,
        **validated
    }

    expenses_table.put_item(Item=updated_item)

    return cors_respond(200, {
        'data': format_expense(updated_item),
        'message': 'Expense updated successfully',
    }, event)


# ---------------------------------------------------------------------------
# 4. DELETE /expenses/{id} — Delete Expense
# ---------------------------------------------------------------------------
def handle_delete_expense(workshop_id, expense_id, event):
    try:
        expenses_table.delete_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EXPENSE#{expense_id}'},
            ConditionExpression='attribute_exists(PK)'
        )
    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return cors_respond(404, {'message': 'Expense not found.'}, event)
        raise

    return cors_respond(200, {
        'message': 'Expense deleted successfully',
    }, event)


# ---------------------------------------------------------------------------
# Helpers: Parsing, Validation & Formatting
# ---------------------------------------------------------------------------
def parse_json_body(event):
    raw = event.get('body')
    if not raw:
        return None, cors_respond(400, {'message': 'Request body is required.'}, event)
    if event.get('isBase64Encoded'):
        try:
            raw = base64.b64decode(raw).decode('utf-8')
        except Exception:
            return None, cors_respond(400, {'message': 'Invalid base64 request body.'}, event)
    try:
        data = json.loads(raw, parse_float=Decimal)
        if not isinstance(data, dict):
            return None, cors_respond(400, {'message': 'Request body must be a JSON object.'}, event)
        return data, None
    except Exception:
        return None, cors_respond(400, {'message': 'Invalid JSON body.'}, event)


def validate_expense_payload(body, event):
    expense_type = (body.get('expenseType') or '').strip()
    if expense_type not in ALLOWED_EXPENSE_TYPES:
        return None, cors_respond(400, {'message': f'expenseType must be one of: {sorted(ALLOWED_EXPENSE_TYPES)}'}, event)

    bill_date = (body.get('billDate') or '').strip()
    try:
        datetime.strptime(bill_date, '%Y-%m-%d')
    except ValueError:
        return None, cors_respond(400, {'message': 'billDate is required in YYYY-MM-DD format.'}, event)

    invoice_amount, err = parse_non_negative_decimal(body.get('invoiceAmount'), 'invoiceAmount', event)
    if err:
        return None, err

    amount_paid, err = parse_non_negative_decimal(body.get('amountPaid', 0), 'amountPaid', event)
    if err:
        return None, err

    if amount_paid > invoice_amount:
        return None, cors_respond(400, {'message': 'amountPaid must not exceed invoiceAmount.'}, event)

    payable_amount = max(invoice_amount - amount_paid, Decimal('0'))

    if amount_paid <= 0:
        status = 'Unpaid'
    elif amount_paid >= invoice_amount:
        status = 'Paid'
    else:
        status = 'Partial'

    validated = {
        'expenseType': expense_type,
        'vendor': str(body.get('vendor') or '').strip(),
        'jobcard': str(body.get('jobcard') or '').strip(),
        'voucherNumber': str(body.get('voucherNumber') or '').strip(),
        'billNumber': str(body.get('billNumber') or '').strip(),
        'billDate': bill_date,
        'remarks': str(body.get('remarks') or '').strip(),
        'invoiceAmount': invoice_amount,
        'amountPaid': amount_paid,
        'payableAmount': payable_amount,
        'status': status,
    }

    receipt = body.get('receipt')
    if receipt is not None:
        if not isinstance(receipt, dict):
            return None, cors_respond(400, {'message': 'receipt must be an object.'}, event)
        r_name = str(receipt.get('name') or '').strip()
        r_type = str(receipt.get('type') or '').strip()
        r_size = receipt.get('size')
        if not r_name:
            return None, cors_respond(400, {'message': 'receipt.name is required.'}, event)
        if r_type not in ALLOWED_RECEIPT_TYPES:
            return None, cors_respond(400, {'message': f'receipt.type must be one of: {sorted(ALLOWED_RECEIPT_TYPES)}'}, event)
        if not isinstance(r_size, int) or isinstance(r_size, bool) or r_size < 0 or r_size > MAX_RECEIPT_SIZE:
            return None, cors_respond(400, {'message': 'receipt.size must be an integer between 0 and 5242880.'}, event)
        receipt_obj = {'name': r_name, 'type': r_type, 'size': r_size}
        if receipt.get('previewUrl'):
            receipt_obj['previewUrl'] = str(receipt['previewUrl']).strip()
        validated['receipt'] = receipt_obj

    return validated, None


def parse_non_negative_decimal(raw_val, field, event):
    if raw_val is None or isinstance(raw_val, bool) or not isinstance(raw_val, (int, float, Decimal)):
        return None, cors_respond(400, {'message': f'{field} must be a valid number.'}, event)
    try:
        dec = Decimal(str(raw_val))
    except InvalidOperation:
        return None, cors_respond(400, {'message': f'{field} must be a valid number.'}, event)
    if dec.is_nan() or dec.is_infinite() or dec < 0:
        return None, cors_respond(400, {'message': f'{field} must be >= 0.'}, event)
    return dec, None


def format_expense(item):
    out = {
        'id': item['id'],
        'vendor': item.get('vendor', ''),
        'jobcard': item.get('jobcard', ''),
        'voucherNumber': item.get('voucherNumber', ''),
        'billNumber': item.get('billNumber', ''),
        'remarks': item.get('remarks', ''),
        'expenseType': item.get('expenseType', ''),
        'billDate': item.get('billDate', ''),
        'invoiceAmount': float(item.get('invoiceAmount', 0)),
        'amountPaid': float(item.get('amountPaid', 0)),
        'payableAmount': float(item.get('payableAmount', 0)),
        'status': item.get('status', 'Unpaid'),
        'createdAt': item.get('createdAt', ''),
        'updatedAt': item.get('updatedAt', ''),
    }
    if item.get('receipt'):
        r = item['receipt']
        receipt_out = {
            'name': r.get('name', ''),
            'type': r.get('type', ''),
            'size': int(r.get('size', 0)),
        }
        if r.get('previewUrl'):
            receipt_out['previewUrl'] = r['previewUrl']
        out['receipt'] = receipt_out
    return out
