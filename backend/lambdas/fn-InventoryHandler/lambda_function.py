import base64
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
import boto3

REGION = os.environ.get('AWS_REGION', os.environ.get('REGION', 'ap-south-2'))
INVENTORY_TABLE_NAME = os.environ.get('INVENTORY_TABLE_NAME', 'InventoryData')
JOBCARD_TABLE_NAME = os.environ.get('JOBCARD_TABLE_NAME', 'JobCardData')

dynamodb = boto3.resource('dynamodb', region_name=REGION)
ddb_client = boto3.client('dynamodb', region_name=REGION)
inventory_table = dynamodb.Table(INVENTORY_TABLE_NAME)
jobcard_table = dynamodb.Table(JOBCARD_TABLE_NAME)

QTY_QUANT = Decimal('0.000001')
PRICE_QUANT = Decimal('0.01')
IDEMPOTENCY_TTL_SECONDS = 86400  # 24 hours

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'OPTIONS,GET,POST,PATCH',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization,Idempotency-Key,X-Amz-Date,X-Api-Key,X-Amz-Security-Token'
}


def lambda_handler(event, context):
    http_method = (event.get('httpMethod') or '').upper()
    if http_method == 'OPTIONS':
        return respond(200, {})

    try:
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id')
        user_sub = claims.get('sub') or ''

        if not workshop_id:
            return error_response(401, 'UNAUTHENTICATED', 'Authentication required: missing workshop identity.')

        resource = event.get('resource') or ''
        path_params = event.get('pathParameters') or {}
        item_id = path_params.get('itemId')

        if resource == '/inventory':
            if http_method == 'GET':
                return handle_list_inventory(workshop_id, event)
            if http_method == 'POST':
                return handle_create_inventory(workshop_id, user_sub, event)
            return error_response(405, 'VALIDATION_ERROR', f'Method {http_method} not allowed on /inventory.')

        if resource == '/inventory/{itemId}':
            if not item_id or not item_id.strip():
                return error_response(400, 'VALIDATION_ERROR', 'itemId is required.')
            if http_method == 'GET':
                return handle_get_inventory(workshop_id, item_id.strip())
            if http_method == 'PATCH':
                return handle_update_inventory(workshop_id, user_sub, item_id.strip(), event)
            return error_response(405, 'VALIDATION_ERROR', f'Method {http_method} not allowed on /inventory/{{itemId}}.')

        if resource == '/inventory/{itemId}/consumptions':
            if not item_id or not item_id.strip():
                return error_response(400, 'VALIDATION_ERROR', 'itemId is required.')
            if http_method == 'GET':
                return handle_list_consumptions(workshop_id, item_id.strip(), event)
            if http_method == 'POST':
                return handle_allocate_inventory(workshop_id, user_sub, item_id.strip(), event)
            return error_response(405, 'VALIDATION_ERROR', f'Method {http_method} not allowed on /inventory/{{itemId}}/consumptions.')

        return error_response(404, 'NOT_FOUND', 'Route not found.')

    except ClientError as e:
        print(f'DynamoDB ClientError: {e}')
        return error_response(500, 'INTERNAL_ERROR', 'Database operation failed.')
    except Exception as e:
        print(f'Unexpected error: {e}')
        return error_response(500, 'INTERNAL_ERROR', 'Unexpected server error.')


# ---------------------------------------------------------------------------
# 1. GET /inventory — List & Search with Stable Ordering + Cursor Pagination
# ---------------------------------------------------------------------------
def handle_list_inventory(workshop_id, event):
    query_params = event.get('queryStringParameters') or {}

    raw_limit = query_params.get('limit')
    if raw_limit is not None:
        try:
            limit = int(raw_limit)
            if limit < 1 or limit > 100:
                return error_response(400, 'VALIDATION_ERROR', 'limit must be between 1 and 100.')
        except ValueError:
            return error_response(400, 'VALIDATION_ERROR', 'limit must be an integer.')
    else:
        limit = 25

    search = (query_params.get('search') or '').strip().lower()
    raw_cursor = query_params.get('cursor')
    cursor_data = None

    if raw_cursor:
        cursor_data = decode_cursor(raw_cursor)
        if not cursor_data or cursor_data.get('search', '') != search:
            return error_response(400, 'VALIDATION_ERROR', 'Invalid or mismatched pagination cursor.')

    # Fetch all inventory items for the workshop and sort stably by (createdAt desc, id desc)
    items = []
    last_evaluated_key = None
    while True:
        kwargs = {
            'KeyConditionExpression': Key('PK').eq(f'WORKSHOP#{workshop_id}') & Key('SK').begins_with('INVENTORY#')
        }
        if last_evaluated_key:
            kwargs['ExclusiveStartKey'] = last_evaluated_key
        resp = inventory_table.query(**kwargs)
        items.extend(resp.get('Items', []))
        last_evaluated_key = resp.get('LastEvaluatedKey')
        if not last_evaluated_key:
            break

    if search:
        items = [
            it for it in items
            if search in it.get('name_lower', '') or search in it.get('sku_lower', '')
        ]

    # Stable ordering: createdAt descending, then id descending
    items.sort(key=lambda x: (x.get('createdAt', ''), x.get('id', '')), reverse=True)

    if cursor_data:
        last_created = cursor_data.get('createdAt', '')
        last_id = cursor_data.get('id', '')
        items = [
            it for it in items
            if (it.get('createdAt', ''), it.get('id', '')) < (last_created, last_id)
        ]

    page_items = items[:limit]
    has_more = len(items) > limit
    next_cursor = None
    if has_more and page_items:
        tail = page_items[-1]
        next_cursor = encode_cursor({
            'createdAt': tail.get('createdAt', ''),
            'id': tail.get('id', ''),
            'search': search
        })

    return respond(200, {
        'items': [format_inventory(it) for it in page_items],
        'nextCursor': next_cursor
    })


# ---------------------------------------------------------------------------
# 2. POST /inventory — Idempotent Create + Atomic Case-Insensitive SKU Guard
# ---------------------------------------------------------------------------
def handle_create_inventory(workshop_id, user_sub, event):
    idem_key, err = get_idempotency_key(event)
    if err:
        return err

    body, err = parse_json_body(event)
    if err:
        return err

    allowed_fields = {'name', 'sku', 'category', 'unit', 'stock', 'price', 'supplier', 'location', 'notes'}
    extra_fields = set(body.keys()) - allowed_fields
    if extra_fields:
        return error_response(400, 'VALIDATION_ERROR', f'Unexpected fields: {sorted(extra_fields)}')

    req_hash = compute_request_hash(body)
    idem_sk = f'IDEMPOTENCY#CREATE#INVENTORY#{idem_key}'

    # Check idempotency before mutation
    cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
    if cached_resp is not None:
        return cached_resp

    # Validate required & optional fields
    name, err = validate_required_str(body, 'name', 200)
    if err:
        return err
    sku, err = validate_required_str(body, 'sku', 100)
    if err:
        return err
    unit, err = validate_required_str(body, 'unit', 30)
    if err:
        return err
    stock, err = validate_decimal(body.get('stock'), 'stock', QTY_QUANT, allow_zero=True)
    if err:
        return err
    price, err = validate_decimal(body.get('price'), 'price', PRICE_QUANT, allow_zero=True)
    if err:
        return err

    category, err = validate_optional_str(body, 'category', 100)
    if err:
        return err
    supplier, err = validate_optional_str(body, 'supplier', 200)
    if err:
        return err
    location, err = validate_optional_str(body, 'location', 200)
    if err:
        return err
    notes, err = validate_optional_str(body, 'notes', 4000)
    if err:
        return err

    item_id = f'INV-{uuid.uuid4().hex[:12].upper()}'
    now = datetime.now(timezone.utc).isoformat()
    sku_lower = sku.lower()

    item_record = {
        'PK': f'WORKSHOP#{workshop_id}',
        'SK': f'INVENTORY#{item_id}',
        'entity_type': 'INVENTORY',
        'id': item_id,
        'workshop_id': workshop_id,
        'name': name,
        'name_lower': name.lower(),
        'sku': sku,
        'sku_lower': sku_lower,
        'category': category,
        'unit': unit,
        'stock': stock,
        'price': price,
        'supplier': supplier,
        'location': location,
        'notes': notes,
        'version': 1,
        'has_consumptions': False,
        'created_by': user_sub,
        'createdAt': now,
        'updatedAt': now,
    }

    sku_guard = {
        'PK': f'WORKSHOP#{workshop_id}',
        'SK': f'INVENTORY_SKU#{sku_lower}',
        'entity_type': 'INVENTORY_SKU',
        'item_id': item_id,
        'sku': sku,
    }

    response_payload = format_inventory(item_record)
    idem_record = build_idempotency_record(workshop_id, idem_sk, req_hash, 201, response_payload)

    try:
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    'Put': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Item': to_ddb_item(item_record),
                        'ConditionExpression': 'attribute_not_exists(PK)'
                    }
                },
                {
                    'Put': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Item': to_ddb_item(sku_guard),
                        'ConditionExpression': 'attribute_not_exists(PK)'
                    }
                },
                {
                    'Put': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Item': to_ddb_item(idem_record),
                        'ConditionExpression': 'attribute_not_exists(PK)'
                    }
                }
            ]
        )
    except ClientError as e:
        if e.response['Error']['Code'] == 'TransactionCanceledException':
            reasons = e.response.get('CancellationReasons', [])
            if len(reasons) > 2 and reasons[2].get('Code') == 'ConditionalCheckFailed':
                cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
                if cached_resp is not None:
                    return cached_resp
                return error_response(409, 'IDEMPOTENCY_CONFLICT', 'Idempotency key conflict.')
            if len(reasons) > 1 and reasons[1].get('Code') == 'ConditionalCheckFailed':
                return error_response(409, 'SKU_EXISTS', f"An item with SKU '{sku}' already exists in this workshop.")
        raise

    return respond(201, response_payload)


# ---------------------------------------------------------------------------
# 3. GET /inventory/{itemId} — Get Item Metadata & Stock
# ---------------------------------------------------------------------------
def handle_get_inventory(workshop_id, item_id):
    resp = inventory_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}
    )
    item = resp.get('Item')
    if not item:
        return error_response(404, 'NOT_FOUND', 'Inventory item not found in this workshop.')

    return respond(200, format_inventory(item))


# ---------------------------------------------------------------------------
# 4. PATCH /inventory/{itemId} — Version-Checked Update + Unit Lock + Audit
# ---------------------------------------------------------------------------
def handle_update_inventory(workshop_id, user_sub, item_id, event):
    idem_key, err = get_idempotency_key(event)
    if err:
        return err

    body, err = parse_json_body(event)
    if err:
        return err

    allowed_fields = {'expectedVersion', 'name', 'sku', 'category', 'unit', 'stock', 'price', 'supplier', 'location', 'notes'}
    extra_fields = set(body.keys()) - allowed_fields
    if extra_fields:
        return error_response(400, 'VALIDATION_ERROR', f'Unexpected fields: {sorted(extra_fields)}')

    if 'expectedVersion' not in body or not isinstance(body['expectedVersion'], int) or isinstance(body['expectedVersion'], bool) or body['expectedVersion'] < 1:
        return error_response(400, 'VALIDATION_ERROR', 'expectedVersion must be a positive integer.')

    if len(body.keys()) < 2:
        return error_response(400, 'VALIDATION_ERROR', 'At least one field to update must be provided alongside expectedVersion.')

    req_hash = compute_request_hash(body)
    idem_sk = f'IDEMPOTENCY#UPDATE#{item_id}#{idem_key}'

    # Idempotency check BEFORE current version check (per OpenAPI spec)
    cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
    if cached_resp is not None:
        return cached_resp

    expected_version = body['expectedVersion']

    # Fetch current item
    current = inventory_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}
    ).get('Item')

    if not current:
        return error_response(404, 'NOT_FOUND', 'Inventory item not found in this workshop.')

    if int(current.get('version', 0)) != expected_version:
        return error_response(409, 'VERSION_CONFLICT', 'Item was modified by another request. Refresh and review before retrying.')

    # Validate updated fields
    updates = {}
    if 'name' in body:
        name, err = validate_required_str(body, 'name', 200)
        if err:
            return err
        updates['name'] = name
        updates['name_lower'] = name.lower()

    sku_changed = False
    old_sku_lower = current.get('sku_lower', '')
    new_sku_lower = old_sku_lower
    if 'sku' in body:
        sku, err = validate_required_str(body, 'sku', 100)
        if err:
            return err
        updates['sku'] = sku
        new_sku_lower = sku.lower()
        updates['sku_lower'] = new_sku_lower
        sku_changed = (new_sku_lower != old_sku_lower)

    if 'unit' in body:
        unit, err = validate_required_str(body, 'unit', 30)
        if err:
            return err
        if unit != current.get('unit') and current.get('has_consumptions', False):
            return error_response(409, 'UNIT_LOCKED', 'Unit cannot be changed after consumption records exist.')
        updates['unit'] = unit

    stock_changed = False
    old_stock = Decimal(str(current.get('stock', 0))).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
    new_stock = old_stock
    if 'stock' in body:
        new_stock, err = validate_decimal(body.get('stock'), 'stock', QTY_QUANT, allow_zero=True)
        if err:
            return err
        updates['stock'] = new_stock
        stock_changed = (new_stock != old_stock)

    if 'price' in body:
        price, err = validate_decimal(body.get('price'), 'price', PRICE_QUANT, allow_zero=True)
        if err:
            return err
        updates['price'] = price

    for opt_field, max_len in [('category', 100), ('supplier', 200), ('location', 200), ('notes', 4000)]:
        if opt_field in body:
            val, err = validate_optional_str(body, opt_field, max_len)
            if err:
                return err
            updates[opt_field] = val

    now = datetime.now(timezone.utc).isoformat()
    new_version = expected_version + 1
    updates['version'] = new_version
    updates['updatedAt'] = now

    # Build updated snapshot for response
    updated_item = dict(current)
    updated_item.update(updates)
    response_payload = format_inventory(updated_item)
    idem_record = build_idempotency_record(workshop_id, idem_sk, req_hash, 200, response_payload)

    # Build DynamoDB transaction
    set_clauses = []
    expr_names = {}
    expr_values = {':expected_ver': expected_version}

    for idx, (k, v) in enumerate(updates.items()):
        n_key = f'#f{idx}'
        v_key = f':v{idx}'
        expr_names[n_key] = k
        expr_values[v_key] = v
        set_clauses.append(f'{n_key} = {v_key}')

    transact_items = [
        {
            'Update': {
                'TableName': INVENTORY_TABLE_NAME,
                'Key': to_ddb_item({'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}),
                'UpdateExpression': 'SET ' + ', '.join(set_clauses),
                'ConditionExpression': 'attribute_exists(PK) AND #ver = :expected_ver',
                'ExpressionAttributeNames': {**expr_names, '#ver': 'version'},
                'ExpressionAttributeValues': to_ddb_item(expr_values)
            }
        },
        {
            'Put': {
                'TableName': INVENTORY_TABLE_NAME,
                'Item': to_ddb_item(idem_record),
                'ConditionExpression': 'attribute_not_exists(PK)'
            }
        }
    ]

    sku_guard_idx = None
    if sku_changed:
        transact_items.append({
            'Delete': {
                'TableName': INVENTORY_TABLE_NAME,
                'Key': to_ddb_item({'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY_SKU#{old_sku_lower}'})
            }
        })
        sku_guard_idx = len(transact_items)
        transact_items.append({
            'Put': {
                'TableName': INVENTORY_TABLE_NAME,
                'Item': to_ddb_item({
                    'PK': f'WORKSHOP#{workshop_id}',
                    'SK': f'INVENTORY_SKU#{new_sku_lower}',
                    'entity_type': 'INVENTORY_SKU',
                    'item_id': item_id,
                    'sku': updates['sku']
                }),
                'ConditionExpression': 'attribute_not_exists(PK)'
            }
        })

    if stock_changed:
        audit_id = uuid.uuid4().hex[:8].upper()
        transact_items.append({
            'Put': {
                'TableName': INVENTORY_TABLE_NAME,
                'Item': to_ddb_item({
                    'PK': f'INVENTORY#{item_id}',
                    'SK': f'AUDIT#{now}#{audit_id}',
                    'entity_type': 'INVENTORY_AUDIT',
                    'workshop_id': workshop_id,
                    'item_id': item_id,
                    'actor': user_sub,
                    'oldStock': old_stock,
                    'newStock': new_stock,
                    'timestamp': now
                })
            }
        })

    try:
        ddb_client.transact_write_items(TransactItems=transact_items)
    except ClientError as e:
        if e.response['Error']['Code'] == 'TransactionCanceledException':
            reasons = e.response.get('CancellationReasons', [])
            if len(reasons) > 1 and reasons[1].get('Code') == 'ConditionalCheckFailed':
                cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
                if cached_resp is not None:
                    return cached_resp
                return error_response(409, 'IDEMPOTENCY_CONFLICT', 'Idempotency key conflict.')
            if sku_guard_idx is not None and len(reasons) > sku_guard_idx and reasons[sku_guard_idx].get('Code') == 'ConditionalCheckFailed':
                return error_response(409, 'SKU_EXISTS', f"An item with SKU '{updates['sku']}' already exists in this workshop.")
            if reasons and reasons[0].get('Code') == 'ConditionalCheckFailed':
                return error_response(409, 'VERSION_CONFLICT', 'Item was modified by another request. Refresh and review before retrying.')
        raise

    return respond(200, response_payload)


# ---------------------------------------------------------------------------
# 5. GET /inventory/{itemId}/consumptions — Paginated Consumption History
# ---------------------------------------------------------------------------
def handle_list_consumptions(workshop_id, item_id, event):
    item = inventory_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}
    ).get('Item')
    if not item:
        return error_response(404, 'NOT_FOUND', 'Inventory item not found in this workshop.')

    query_params = event.get('queryStringParameters') or {}
    raw_limit = query_params.get('limit')
    if raw_limit is not None:
        try:
            limit = int(raw_limit)
            if limit < 1 or limit > 100:
                return error_response(400, 'VALIDATION_ERROR', 'limit must be between 1 and 100.')
        except ValueError:
            return error_response(400, 'VALIDATION_ERROR', 'limit must be an integer.')
    else:
        limit = 25

    exclusive_start_key = None
    raw_cursor = query_params.get('cursor')
    if raw_cursor:
        exclusive_start_key = decode_cursor(raw_cursor)
        if not exclusive_start_key or exclusive_start_key.get('PK') != f'INVENTORY#{item_id}':
            return error_response(400, 'VALIDATION_ERROR', 'Invalid pagination cursor.')

    kwargs = {
        'KeyConditionExpression': Key('PK').eq(f'INVENTORY#{item_id}') & Key('SK').begins_with('CONSUMPTION#'),
        'ScanIndexForward': False,  # Descending by date, then ID
        'Limit': limit
    }
    if exclusive_start_key:
        kwargs['ExclusiveStartKey'] = exclusive_start_key

    resp = inventory_table.query(**kwargs)
    rows = resp.get('Items', [])
    last_key = resp.get('LastEvaluatedKey')
    next_cursor = encode_cursor(last_key) if last_key else None

    return respond(200, {
        'items': [format_consumption(r) for r in rows],
        'nextCursor': next_cursor
    })


# ---------------------------------------------------------------------------
# 6. POST /inventory/{itemId}/consumptions — Atomic Allocation to Job Card
# ---------------------------------------------------------------------------
def handle_allocate_inventory(workshop_id, user_sub, item_id, event):
    idem_key, err = get_idempotency_key(event)
    if err:
        return err

    body, err = parse_json_body(event)
    if err:
        return err

    allowed_fields = {'jobId', 'quantity', 'expectedVersion'}
    extra_fields = set(body.keys()) - allowed_fields
    if extra_fields:
        return error_response(400, 'VALIDATION_ERROR', f'Unexpected fields: {sorted(extra_fields)}')

    job_id, err = validate_required_str(body, 'jobId', 128)
    if err:
        return err
    quantity, err = validate_decimal(body.get('quantity'), 'quantity', QTY_QUANT, allow_zero=False)
    if err:
        return err

    if 'expectedVersion' not in body or not isinstance(body['expectedVersion'], int) or isinstance(body['expectedVersion'], bool) or body['expectedVersion'] < 1:
        return error_response(400, 'VALIDATION_ERROR', 'expectedVersion must be a positive integer.')

    req_hash = compute_request_hash(body)
    idem_sk = f'IDEMPOTENCY#ALLOCATE#{item_id}#{idem_key}'

    # Idempotency check BEFORE current version check
    cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
    if cached_resp is not None:
        return cached_resp

    expected_version = body['expectedVersion']

    # 1. Validate inventory item
    current_item = inventory_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}
    ).get('Item')
    if not current_item:
        return error_response(404, 'NOT_FOUND', 'Inventory item not found in this workshop.')

    # 2. Validate job card in JobCardData and read snapshot fields
    job_card = jobcard_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'JOBCARD#{job_id}'}
    ).get('Item')
    if not job_card:
        return error_response(404, 'NOT_FOUND', 'Job card not found in this workshop.')

    jc_number = (job_card.get('job_card_no') or '').strip()
    jc_model = (job_card.get('car_model') or '').strip()
    jc_registration = (job_card.get('vehicle_number') or '').strip()

    if not jc_number or not jc_model or not jc_registration:
        return error_response(
            400,
            'VALIDATION_ERROR',
            'Job card is missing required vehicle model, registration number, or job-card number.'
        )

    # Pre-check version & stock for fast, clear error messages (still enforced atomically below)
    if int(current_item.get('version', 0)) != expected_version:
        return error_response(409, 'VERSION_CONFLICT', 'Item was modified by another request. Refresh and review before retrying.')

    current_stock = Decimal(str(current_item.get('stock', 0))).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
    if current_stock < quantity:
        return error_response(409, 'INSUFFICIENT_STOCK', f'Insufficient stock. Available: {current_stock}, requested: {quantity}.')

    now = datetime.now(timezone.utc).isoformat()
    consumption_id = f'CONS-{uuid.uuid4().hex[:12].upper()}'
    new_stock = (current_stock - quantity).quantize(QTY_QUANT, rounding=ROUND_HALF_UP)
    new_version = expected_version + 1

    consumption_record = {
        'PK': f'INVENTORY#{item_id}',
        'SK': f'CONSUMPTION#{now}#{consumption_id}',
        'entity_type': 'CONSUMPTION',
        'id': consumption_id,
        'workshop_id': workshop_id,
        'item_id': item_id,
        'jobId': job_id,
        'number': jc_number,
        'model': jc_model,
        'registration': jc_registration,
        'quantity': quantity,
        'unit': current_item.get('unit', ''),
        'allocated_by': user_sub,
        'date': now,
    }

    updated_item_snapshot = dict(current_item)
    updated_item_snapshot['stock'] = new_stock
    updated_item_snapshot['version'] = new_version
    updated_item_snapshot['has_consumptions'] = True
    updated_item_snapshot['updatedAt'] = now

    response_payload = {
        'item': format_inventory(updated_item_snapshot),
        'consumption': format_consumption(consumption_record)
    }
    idem_record = build_idempotency_record(workshop_id, idem_sk, req_hash, 201, response_payload)

    try:
        ddb_client.transact_write_items(
            TransactItems=[
                {
                    'Update': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Key': to_ddb_item({'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}),
                        'UpdateExpression': 'SET #stock = #stock - :qty, #ver = #ver + :one, has_consumptions = :true, updatedAt = :now',
                        'ConditionExpression': 'attribute_exists(PK) AND #ver = :expected_ver AND #stock >= :qty',
                        'ExpressionAttributeNames': {'#stock': 'stock', '#ver': 'version'},
                        'ExpressionAttributeValues': to_ddb_item({
                            ':qty': quantity,
                            ':one': 1,
                            ':true': True,
                            ':now': now,
                            ':expected_ver': expected_version
                        })
                    }
                },
                {
                    'Put': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Item': to_ddb_item(consumption_record),
                        'ConditionExpression': 'attribute_not_exists(PK)'
                    }
                },
                {
                    'Put': {
                        'TableName': INVENTORY_TABLE_NAME,
                        'Item': to_ddb_item(idem_record),
                        'ConditionExpression': 'attribute_not_exists(PK)'
                    }
                }
            ]
        )
    except ClientError as e:
        if e.response['Error']['Code'] == 'TransactionCanceledException':
            reasons = e.response.get('CancellationReasons', [])
            if len(reasons) > 2 and reasons[2].get('Code') == 'ConditionalCheckFailed':
                cached_resp = check_idempotency(workshop_id, idem_sk, req_hash)
                if cached_resp is not None:
                    return cached_resp
                return error_response(409, 'IDEMPOTENCY_CONFLICT', 'Idempotency key conflict.')
            if reasons and reasons[0].get('Code') == 'ConditionalCheckFailed':
                latest = inventory_table.get_item(
                    Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'INVENTORY#{item_id}'}
                ).get('Item')
                if not latest:
                    return error_response(404, 'NOT_FOUND', 'Inventory item not found in this workshop.')
                if int(latest.get('version', 0)) != expected_version:
                    return error_response(409, 'VERSION_CONFLICT', 'Item was modified by another request. Refresh and review before retrying.')
                return error_response(409, 'INSUFFICIENT_STOCK', 'Insufficient stock available.')
        raise

    return respond(201, response_payload)


# ---------------------------------------------------------------------------
# Helpers: Validation, Idempotency, Serialization, Pagination
# ---------------------------------------------------------------------------
def get_idempotency_key(event):
    headers = event.get('headers') or {}
    key = ''
    for k, v in headers.items():
        if k.lower() == 'idempotency-key':
            key = (v or '').strip()
            break
    if not key or len(key) > 128:
        return None, error_response(400, 'VALIDATION_ERROR', 'Idempotency-Key header is required (1-128 chars).')
    return key, None


def parse_json_body(event):
    raw = event.get('body')
    if not raw:
        return None, error_response(400, 'VALIDATION_ERROR', 'Request body is required.')
    try:
        data = json.loads(raw, parse_float=Decimal)
        if not isinstance(data, dict):
            return None, error_response(400, 'VALIDATION_ERROR', 'Request body must be a JSON object.')
        return data, None
    except Exception:
        return None, error_response(400, 'VALIDATION_ERROR', 'Invalid JSON body.')


def validate_required_str(body, field, max_len):
    val = body.get(field)
    if not isinstance(val, str):
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be a string.')
    trimmed = val.strip()
    if not trimmed:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} cannot be blank.')
    if len(trimmed) > max_len:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} exceeds maximum length of {max_len}.')
    return trimmed, None


def validate_optional_str(body, field, max_len):
    if field not in body or body[field] is None:
        return '', None
    val = body[field]
    if not isinstance(val, str):
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be a string.')
    trimmed = val.strip()
    if len(trimmed) > max_len:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} exceeds maximum length of {max_len}.')
    return trimmed, None


def validate_decimal(raw_val, field, quant, allow_zero=True):
    if raw_val is None or isinstance(raw_val, bool) or not isinstance(raw_val, (int, float, Decimal)):
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be a valid number.')
    try:
        dec = Decimal(str(raw_val))
    except InvalidOperation:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be a valid number.')

    if dec.is_nan() or dec.is_infinite():
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be a finite number.')

    if allow_zero and dec < 0:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} cannot be negative.')
    if not allow_zero and dec <= 0:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} must be greater than 0.')

    quantized = dec.quantize(quant, rounding=ROUND_HALF_UP)
    if quantized != dec:
        return None, error_response(400, 'VALIDATION_ERROR', f'{field} exceeds allowed decimal precision.')
    return quantized, None


def compute_request_hash(body_dict):
    canonical = json.dumps(body_dict, sort_keys=True, default=str, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def check_idempotency(workshop_id, idem_sk, req_hash):
    resp = inventory_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': idem_sk}
    )
    record = resp.get('Item')
    if not record:
        return None
    if record.get('requestHash') != req_hash:
        return error_response(409, 'IDEMPOTENCY_CONFLICT', 'Idempotency-Key was already used with a different request payload.')
    return respond(int(record['statusCode']), json.loads(record['responseBody']))


def build_idempotency_record(workshop_id, idem_sk, req_hash, status_code, payload):
    ttl_epoch = int(datetime.now(timezone.utc).timestamp()) + IDEMPOTENCY_TTL_SECONDS
    return {
        'PK': f'WORKSHOP#{workshop_id}',
        'SK': idem_sk,
        'entity_type': 'IDEMPOTENCY',
        'requestHash': req_hash,
        'statusCode': status_code,
        'responseBody': json.dumps(payload, default=json_default),
        'ttl': ttl_epoch
    }


def format_inventory(item):
    return {
        'id': item['id'],
        'name': item['name'],
        'sku': item['sku'],
        'category': item.get('category', ''),
        'unit': item['unit'],
        'stock': float(Decimal(str(item.get('stock', 0))).quantize(QTY_QUANT)),
        'price': float(Decimal(str(item.get('price', 0))).quantize(PRICE_QUANT)),
        'supplier': item.get('supplier', ''),
        'location': item.get('location', ''),
        'notes': item.get('notes', ''),
        'version': int(item.get('version', 1)),
        'createdAt': item['createdAt'],
        'updatedAt': item['updatedAt'],
    }


def format_consumption(rec):
    return {
        'id': rec['id'],
        'jobId': rec['jobId'],
        'number': rec['number'],
        'model': rec['model'],
        'registration': rec['registration'],
        'quantity': float(Decimal(str(rec['quantity'])).quantize(QTY_QUANT)),
        'unit': rec['unit'],
        'date': rec['date'],
    }


def to_ddb_item(obj):
    from boto3.dynamodb.types import TypeSerializer
    serializer = TypeSerializer()
    return {k: serializer.serialize(v) for k, v in obj.items() if v is not None}


def encode_cursor(data):
    raw = json.dumps(data, sort_keys=True).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii')


def decode_cursor(cursor_str):
    try:
        raw = base64.urlsafe_b64decode(cursor_str.encode('ascii'))
        data = json.loads(raw.decode('utf-8'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    return str(obj)


def error_response(status_code, code, message):
    return respond(status_code, {'code': code, 'message': message})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=json_default),
    }
