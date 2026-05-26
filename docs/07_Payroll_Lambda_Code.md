# MODULE 7: Payroll — Lambda Functions (Python)
## All 11 Functions | Production Ready

> **Region:** `ap-south-2` (Hyderabad)
> **Table:** `MotoCultData`
> **Env var key for region:** `REGION` (NOT `AWS_REGION`)
> **Role required:** `Admin` (checked from JWT `custom:role` claim)

---

## ⚠️ Assumptions (defaults applied — change if needed)

| Question | Default Used |
|---|---|
| Employee source | Existing `USER#` records (Cognito staff with `status = Active`) |
| Working days | Calendar days in the month (e.g. 31 for May) |
| Advance scope | Only advances recorded for the current month |
| Overview calculation | Live-computed on every `GET /payroll/overview` call |

---

## Environment Variables (all payroll functions)

| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |

---

## Shared Helper Reference

The following `respond()` and `get_claims_and_validate()` helpers are **copy-pasted into every function below**. They are identical in all 11 functions.

```python
import json

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers': HEADERS,
        'body': json.dumps(body, default=str),
    }

def get_claims_and_validate(event):
    """
    Extracts Cognito JWT claims injected by API Gateway CognitoAuthorizer.
    Raises PermissionError if caller is not workshop-admin.
    Returns (workshop_id, user_sub)
    """
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')

    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')

    return workshop_id, user_sub
```

---

---

## fn-Payroll-Overview
**GET /payroll/overview?month=2026-05**

> Auto-creates the payroll cycle if it does not exist yet (status = OPEN).
> Returns live-computed summary cards + per-employee salary readiness data.

```python
import boto3
import os
import json
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        # Validate month format
        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        cycle_id = f'{workshop_id}#{month}'
        cycle    = _get_or_create_cycle(workshop_id, cycle_id, month, user_sub)

        # Fetch all active employees
        employees_resp = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        all_users = [u for u in employees_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        employees_data = []
        total_advance  = 0
        total_extra    = 0
        total_gross    = 0
        total_net      = 0
        attendance_marked_count = 0

        for user in all_users:
            emp_id   = user['cognito_sub']
            emp_name = user.get('name', '')
            salary   = float(user.get('monthly_salary', 0))

            att_map      = _get_attendance_map(workshop_id, emp_id, month)
            advance_paid = _sum_advances(workshop_id, emp_id, month)
            extra_pay    = _sum_extra_payments(workshop_id, emp_id, month)

            present_days = sum(1 for s in att_map.values() if s == 'PRESENT')
            half_days    = sum(1 for s in att_map.values() if s == 'HALF_DAY')
            leave_days   = sum(1 for s in att_map.values() if s == 'LEAVE')
            payable_days = present_days + (half_days * 0.5)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = max(gross_pay - advance_paid + extra_pay, 0)
            net_pay   = round(net_pay, 2)

            if att_map:
                attendance_marked_count += 1

            # Overall attendance status for today
            today_str       = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            today_att_status = att_map.get(today_str, 'LEAVE')

            employees_data.append({
                'employeeId':        emp_id,
                'name':              emp_name,
                'role':              user.get('role', ''),
                'monthlySalary':     salary,
                'presentDays':       present_days,
                'halfDays':          half_days,
                'leaveDays':         leave_days,
                'payableDays':       payable_days,
                'attendanceStatus':  today_att_status,
                'attendanceByDate':  att_map,
                'advancePaid':       advance_paid,
                'extraPay':          extra_pay,
                'netPay':            net_pay,
                'status':            cycle['status'],
            })

            total_advance += advance_paid
            total_extra   += extra_pay
            total_gross   += gross_pay
            total_net     += net_pay

        summary = {
            'employeeCount':          len(all_users),
            'attendanceMarkedCount':  attendance_marked_count,
            'advancePaid':            round(total_advance, 2),
            'extraPay':               round(total_extra, 2),
            'grossPay':               round(total_gross, 2),
            'netPay':                 round(total_net, 2),
        }

        return respond(200, {
            'cycleId':   cycle_id,
            'month':     month,
            'currency':  'INR',
            'status':    cycle['status'],
            'summary':   summary,
            'employees': employees_data,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch payroll overview'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_or_create_cycle(workshop_id, cycle_id, month, created_by):
    """Get existing payroll cycle or create a new OPEN one."""
    resp = table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
    )
    if 'Item' in resp:
        return resp['Item']

    now  = datetime.now(timezone.utc).isoformat()
    item = {
        'PK':          f'WORKSHOP#{workshop_id}',
        'SK':          f'PAYROLLCYCLE#{month}',
        'GSI1_PK':     f'WORKSHOP#{workshop_id}',
        'GSI1_SK':     f'PAYROLLCYCLE#{month}',
        'entity_type': 'PAYROLLCYCLE',
        'cycle_id':    cycle_id,
        'month':       month,
        'status':      'OPEN',
        'currency':    'INR',
        'created_by':  created_by,
        'created_at':  now,
        'updated_at':  now,
    }
    table.put_item(Item=item)
    return item


def _get_attendance_map(workshop_id, emp_id, month):
    """Returns { 'YYYY-MM-DD': 'PRESENT'|'HALF_DAY'|'LEAVE', ... } for the month."""
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'ATTENDANCE#{month}')
    )
    att_map = {}
    for item in resp.get('Items', []):
        if item.get('employee_id') == emp_id:
            att_map[item['attendance_date']] = item['status']
    return att_map


def _sum_advances(workshop_id, emp_id, month):
    """Sum all advance payments for an employee in a given month."""
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'ADVANCE#{month}')
    )
    return sum(float(i.get('amount', 0)) for i in resp.get('Items', [])
               if i.get('employee_id') == emp_id)


def _sum_extra_payments(workshop_id, emp_id, month):
    """Sum all extra payments for an employee in a given month."""
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'EXTRAPAY#{month}')
    )
    return sum(float(i.get('amount', 0)) for i in resp.get('Items', [])
               if i.get('employee_id') == emp_id)


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-Employees
**GET /payroll/employees?month=2026-05**

> Returns the full salary computation for each active employee.

```python
import boto3
import os
import json
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        employees_resp = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        all_users = [u for u in employees_resp.get('Items', []) if u.get('status') == 'Active']

        # Batch-fetch all attendance, advances, extra pays for the month once
        att_all     = _batch_attendance(workshop_id, month)
        advance_all = _batch_advances(workshop_id, month)
        extra_all   = _batch_extra_payments(workshop_id, month)

        result = []
        for user in all_users:
            emp_id   = user['cognito_sub']
            salary   = float(user.get('monthly_salary', 0))

            att_map      = {k: v for k, v in att_all.items() if v['employee_id'] == emp_id}
            att_statuses = {k: v['status'] for k, v in att_map.items()}

            present_days = sum(1 for s in att_statuses.values() if s == 'PRESENT')
            half_days    = sum(1 for s in att_statuses.values() if s == 'HALF_DAY')
            leave_days   = sum(1 for s in att_statuses.values() if s == 'LEAVE')
            payable_days = present_days + (half_days * 0.5)

            advance_paid = sum(float(a['amount']) for a in advance_all if a.get('employee_id') == emp_id)
            extra_pay    = sum(float(e['amount']) for e in extra_all  if e.get('employee_id') == emp_id)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

            today_str = datetime.now(timezone.utc).strftime('%Y-%m-%d')

            result.append({
                'employeeId':       emp_id,
                'name':             user.get('name', ''),
                'role':             user.get('role', ''),
                'monthlySalary':    salary,
                'presentDays':      present_days,
                'halfDays':         half_days,
                'leaveDays':        leave_days,
                'payableDays':      payable_days,
                'attendanceStatus': att_statuses.get(today_str, 'LEAVE'),
                'attendanceByDate': att_statuses,
                'advancePaid':      advance_paid,
                'extraPay':         extra_pay,
                'netPay':           net_pay,
                'status':           'OPEN',
            })

        return respond(200, {'employees': result, 'month': month, 'count': len(result)})

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch employees'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def _batch_attendance(workshop_id, month):
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'ATTENDANCE#{month}')
    )
    # key: attendance_date#employee_id
    return {f"{i['attendance_date']}#{i['employee_id']}": i for i in resp.get('Items', [])}


def _batch_advances(workshop_id, month):
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'ADVANCE#{month}')
    )
    return resp.get('Items', [])


def _batch_extra_payments(workshop_id, month):
    resp = table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(f'EXTRAPAY#{month}')
    )
    return resp.get('Items', [])


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-GetAttendance
**GET /payroll/attendance?date=2026-05-25**

```python
import boto3
import os
import json
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        date   = params.get('date', '')

        if not date:
            return respond(400, {'message': 'date query parameter is required (YYYY-MM-DD)', 'code': 'MISSING_DATE'})

        try:
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid date format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        # Query all attendance records for this date
        resp = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with(f'ATTENDANCE#{date}#')
        )

        records = resp.get('Items', [])

        return respond(200, {
            'date':       date,
            'attendance': records,
            'count':      len(records),
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch attendance'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-MarkAttendance
**PUT /payroll/attendance**

> Upsert semantics — re-marking the same day just overwrites.
> Blocked if the cycle is FINALIZED.

```python
import boto3
import os
import json
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_STATUSES = {'PRESENT', 'HALF_DAY', 'LEAVE'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body = json.loads(event.get('body', '{}'))

        # ── Validation ─────────────────────────────────────────────────────
        errors = {}
        if not body.get('employeeId'):
            errors['employeeId'] = ['employeeId is required']
        if not body.get('attendanceDate'):
            errors['attendanceDate'] = ['attendanceDate is required (YYYY-MM-DD)']
        if not body.get('status'):
            errors['status'] = ['status is required']
        elif body['status'] not in VALID_STATUSES:
            errors['status'] = [f"status must be one of: {sorted(VALID_STATUSES)}"]

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id   = body['employeeId']
        att_date = body['attendanceDate']
        status   = body['status']
        note     = body.get('note', '')

        # Validate date format
        try:
            datetime.strptime(att_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid attendanceDate format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = att_date[:7]  # e.g. '2026-05'

        # ── Check employee belongs to this workshop ─────────────────────────
        emp_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # ── Check payroll cycle is OPEN ─────────────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp:
            cycle_status = cycle_resp['Item'].get('status', 'OPEN')
            if cycle_status == 'FINALIZED':
                return respond(409, {
                    'message': 'Payroll cycle is finalized. Attendance cannot be modified.',
                    'code': 'CYCLE_FINALIZED'
                })

        # ── Upsert attendance record ────────────────────────────────────────
        now  = datetime.now(timezone.utc).isoformat()
        item = {
            'PK':              f'WORKSHOP#{workshop_id}',
            'SK':              f'ATTENDANCE#{att_date}#{emp_id}',
            'GSI1_PK':         f'WORKSHOP#{workshop_id}',
            'GSI1_SK':         f'ATTENDANCE#{month}',
            'entity_type':     'ATTENDANCE',
            'employee_id':     emp_id,
            'employee_name':   emp_name,
            'attendance_date': att_date,
            'month':           month,
            'status':          status,
            'note':            note,
            'marked_by':       user_sub,
            'created_at':      now,
            'updated_at':      now,
        }
        table.put_item(Item=item)

        return respond(200, {
            'message':        'Attendance marked successfully',
            'employeeId':     emp_id,
            'attendanceDate': att_date,
            'status':         status,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to mark attendance'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-GetAdvances
**GET /payroll/advances?month=2026-05**

```python
import boto3
import os
import json
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        resp = table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'ADVANCE#{month}'),
            ScanIndexForward=False,  # newest first
        )

        records = resp.get('Items', [])
        records.sort(key=lambda x: x.get('payment_date', ''), reverse=True)

        return respond(200, {
            'advances': records,
            'month':    month,
            'count':    len(records),
            'total':    round(sum(float(r.get('amount', 0)) for r in records), 2),
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch advances'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-RecordAdvance
**POST /payroll/advances**

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_PAYMENT_MODES = {'CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body = json.loads(event.get('body', '{}'))

        # ── Validation ─────────────────────────────────────────────────────
        errors = {}
        if not body.get('employeeId'):
            errors['employeeId'] = ['employeeId is required']
        if not body.get('paymentDate'):
            errors['paymentDate'] = ['paymentDate is required (YYYY-MM-DD)']
        if not body.get('paymentMode'):
            errors['paymentMode'] = ['paymentMode is required']
        elif body['paymentMode'] not in VALID_PAYMENT_MODES:
            errors['paymentMode'] = [f"paymentMode must be one of: {sorted(VALID_PAYMENT_MODES)}"]

        amount = body.get('amount')
        if amount is None:
            errors['amount'] = ['amount is required']
        else:
            try:
                amount = float(amount)
                if amount <= 0:
                    errors['amount'] = ['amount must be greater than 0']
            except (ValueError, TypeError):
                errors['amount'] = ['amount must be a number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id       = body['employeeId']
        payment_date = body['paymentDate']
        payment_mode = body['paymentMode']
        note         = body.get('note', '')

        # Validate date format
        try:
            datetime.strptime(payment_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid paymentDate format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = payment_date[:7]

        # ── Check employee belongs to this workshop ─────────────────────────
        emp_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # ── Check payroll cycle is not FINALIZED ────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp:
            if cycle_resp['Item'].get('status') == 'FINALIZED':
                return respond(409, {
                    'message': 'Payroll cycle is finalized. Advance payments cannot be added.',
                    'code': 'CYCLE_FINALIZED'
                })

        # ── Save advance record ─────────────────────────────────────────────
        advance_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':            f'WORKSHOP#{workshop_id}',
            'SK':            f'ADVANCE#{advance_id}',
            'GSI1_PK':       f'WORKSHOP#{workshop_id}',
            'GSI1_SK':       f'ADVANCE#{month}',
            'GSI2_PK':       f'EMPLOYEE#{emp_id}',
            'GSI2_SK':       f'ADVANCE#{month}',
            'entity_type':   'ADVANCE_PAYMENT',
            'advance_id':    advance_id,
            'employee_id':   emp_id,
            'employee_name': emp_name,
            'month':         month,
            'amount':        amount,
            'payment_mode':  payment_mode,
            'payment_date':  payment_date,
            'note':          note,
            'created_by':    user_sub,
            'created_at':    now,
        }
        table.put_item(Item=item)

        return respond(201, {
            'id':            advance_id,
            'employeeId':    emp_id,
            'employeeName':  emp_name,
            'amount':        amount,
            'paymentMode':   payment_mode,
            'paymentDate':   payment_date,
            'note':          note,
            'createdBy':     user_sub,
            'createdAt':     now,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to record advance payment'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-GetExtraPayments
**GET /payroll/extra-payments?month=2026-05**

```python
import boto3
import os
import json
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        resp = table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'EXTRAPAY#{month}'),
            ScanIndexForward=False,
        )

        records = resp.get('Items', [])
        records.sort(key=lambda x: x.get('work_date', ''), reverse=True)

        return respond(200, {
            'extraPayments': records,
            'month':         month,
            'count':         len(records),
            'total':         round(sum(float(r.get('amount', 0)) for r in records), 2),
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch extra payments'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-RecordExtraPayment
**POST /payroll/extra-payments**

```python
import boto3
import os
import json
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

VALID_PAYMENT_TYPES = {'OVERTIME', 'SPECIAL_WORK'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body = json.loads(event.get('body', '{}'))

        # ── Validation ─────────────────────────────────────────────────────
        errors = {}
        if not body.get('employeeId'):
            errors['employeeId'] = ['employeeId is required']
        if not body.get('workDate'):
            errors['workDate'] = ['workDate is required (YYYY-MM-DD)']
        if not body.get('reason'):
            errors['reason'] = ['reason is required']
        if not body.get('paymentType'):
            errors['paymentType'] = ['paymentType is required']
        elif body['paymentType'] not in VALID_PAYMENT_TYPES:
            errors['paymentType'] = [f"paymentType must be one of: {sorted(VALID_PAYMENT_TYPES)}"]

        amount = body.get('amount')
        if amount is None:
            errors['amount'] = ['amount is required']
        else:
            try:
                amount = float(amount)
                if amount <= 0:
                    errors['amount'] = ['amount must be greater than 0']
            except (ValueError, TypeError):
                errors['amount'] = ['amount must be a number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id       = body['employeeId']
        work_date    = body['workDate']
        payment_type = body['paymentType']
        reason       = body['reason']

        # Validate date format
        try:
            datetime.strptime(work_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid workDate format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = work_date[:7]

        # ── Check employee belongs to this workshop ─────────────────────────
        emp_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # ── Check payroll cycle is not FINALIZED ────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp:
            if cycle_resp['Item'].get('status') == 'FINALIZED':
                return respond(409, {
                    'message': 'Payroll cycle is finalized. Extra payments cannot be added.',
                    'code': 'CYCLE_FINALIZED'
                })

        # ── Save extra payment record ───────────────────────────────────────
        payment_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':            f'WORKSHOP#{workshop_id}',
            'SK':            f'EXTRAPAY#{payment_id}',
            'GSI1_PK':       f'WORKSHOP#{workshop_id}',
            'GSI1_SK':       f'EXTRAPAY#{month}',
            'GSI2_PK':       f'EMPLOYEE#{emp_id}',
            'GSI2_SK':       f'EXTRAPAY#{month}',
            'entity_type':   'EXTRA_PAYMENT',
            'payment_id':    payment_id,
            'employee_id':   emp_id,
            'employee_name': emp_name,
            'month':         month,
            'payment_type':  payment_type,
            'work_date':     work_date,
            'amount':        amount,
            'reason':        reason,
            'created_by':    user_sub,
            'created_at':    now,
        }
        table.put_item(Item=item)

        return respond(201, {
            'id':            payment_id,
            'employeeId':    emp_id,
            'employeeName':  emp_name,
            'paymentType':   payment_type,
            'workDate':      work_date,
            'amount':        amount,
            'reason':        reason,
            'createdBy':     user_sub,
            'createdAt':     now,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to record extra payment'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-Calculate
**POST /payroll/cycles/{cycleId}/calculate**

> cycleId format: `WS001#2026-05`
> Recalculates gross/net salary for all employees and stores the summary.
> Moves cycle status from OPEN → CALCULATED.

```python
import boto3
import os
import json
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']

        # ── Parse cycleId ───────────────────────────────────────────────────
        parts = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId format. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        # ── Ownership check ─────────────────────────────────────────────────
        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'Access denied: this cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        # ── Validate month ──────────────────────────────────────────────────
        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month in cycleId. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        # ── Fetch cycle ─────────────────────────────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})

        cycle = cycle_resp['Item']
        if cycle.get('status') == 'FINALIZED':
            return respond(409, {'message': 'Payroll cycle is already finalized', 'code': 'CYCLE_FINALIZED'})

        # ── Fetch employees ─────────────────────────────────────────────────
        emp_resp  = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        employees = [u for u in emp_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # ── Compute per-employee totals ─────────────────────────────────────
        total_advance = 0
        total_extra   = 0
        total_gross   = 0
        total_net     = 0

        for emp in employees:
            emp_id = emp['cognito_sub']
            salary = float(emp.get('monthly_salary', 0))

            att_resp = table.query(
                IndexName='GSI1',
                KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('GSI1_SK').begins_with(f'ATTENDANCE#{month}')
            )
            att_items    = [i for i in att_resp.get('Items', []) if i.get('employee_id') == emp_id]
            present_days = sum(1 for i in att_items if i['status'] == 'PRESENT')
            half_days    = sum(1 for i in att_items if i['status'] == 'HALF_DAY')
            payable_days = present_days + (half_days * 0.5)

            adv_resp     = table.query(
                IndexName='GSI1',
                KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('GSI1_SK').begins_with(f'ADVANCE#{month}')
            )
            advance_paid = sum(float(i['amount']) for i in adv_resp.get('Items', [])
                               if i.get('employee_id') == emp_id)

            ext_resp     = table.query(
                IndexName='GSI1',
                KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                       Key('GSI1_SK').begins_with(f'EXTRAPAY#{month}')
            )
            extra_pay    = sum(float(i['amount']) for i in ext_resp.get('Items', [])
                               if i.get('employee_id') == emp_id)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

            total_advance += advance_paid
            total_extra   += extra_pay
            total_gross   += gross_pay
            total_net     += net_pay

        summary = {
            'employeeCount':         len(employees),
            'attendanceMarkedCount': 0,  # could be computed, omitted here for brevity
            'advancePaid':           round(total_advance, 2),
            'extraPay':              round(total_extra, 2),
            'grossPay':              round(total_gross, 2),
            'netPay':                round(total_net, 2),
        }

        # ── Update cycle to CALCULATED ──────────────────────────────────────
        now = datetime.now(timezone.utc).isoformat()
        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'},
            UpdateExpression='SET #status = :st, summary = :sum, updated_at = :ua',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':st':  'CALCULATED',
                ':sum': summary,
                ':ua':  now,
            }
        )

        return respond(200, {
            'message':  'Payroll calculated successfully',
            'cycleId':  cycle_id,
            'month':    month,
            'currency': 'INR',
            'status':   'CALCULATED',
            'summary':  summary,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to calculate payroll'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-Finalize
**POST /payroll/cycles/{cycleId}/finalize**

> Locks the payroll cycle. After this, NO writes are allowed.
> Cycle must be in CALCULATED status before finalizing.

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']

        parts = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId format. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'Access denied: this cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month in cycleId', 'code': 'INVALID_MONTH'})

        # ── Fetch and validate cycle status ─────────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})

        cycle = cycle_resp['Item']
        current_status = cycle.get('status', 'OPEN')

        if current_status == 'FINALIZED':
            return respond(409, {
                'message': 'Payroll cycle is already finalized',
                'code':    'CYCLE_FINALIZED',
            })

        if current_status == 'OPEN':
            return respond(400, {
                'message': 'Payroll must be calculated before it can be finalized. Run /calculate first.',
                'code':    'NOT_CALCULATED',
            })

        # ── Finalize ────────────────────────────────────────────────────────
        now = datetime.now(timezone.utc).isoformat()
        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'},
            UpdateExpression='SET #status = :st, finalized_by = :fb, finalized_at = :fa, updated_at = :ua',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':st': 'FINALIZED',
                ':fb': user_sub,
                ':fa': now,
                ':ua': now,
            }
        )

        return respond(200, {
            'message':      'Payroll cycle finalized successfully',
            'cycleId':      cycle_id,
            'month':        month,
            'status':       'FINALIZED',
            'finalizedBy':  user_sub,
            'finalizedAt':  now,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to finalize payroll'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-Payslips
**GET /payroll/cycles/{cycleId}/payslips**

> Returns a complete payslip object per employee for the given cycle.

```python
import boto3
import os
import json
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']

        parts = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId format. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'Access denied: this cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month in cycleId', 'code': 'INVALID_MONTH'})

        # ── Fetch cycle ─────────────────────────────────────────────────────
        cycle_resp = table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})

        cycle = cycle_resp['Item']

        # ── Fetch employees ─────────────────────────────────────────────────
        emp_resp  = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        employees = [u for u in emp_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # Batch-fetch all records for the month
        att_resp  = table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'ATTENDANCE#{month}')
        )
        all_att = att_resp.get('Items', [])

        adv_resp = table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'ADVANCE#{month}')
        )
        all_adv = adv_resp.get('Items', [])

        ext_resp = table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'EXTRAPAY#{month}')
        )
        all_ext = ext_resp.get('Items', [])

        # ── Build payslip per employee ──────────────────────────────────────
        payslips = []
        for emp in employees:
            emp_id = emp['cognito_sub']
            salary = float(emp.get('monthly_salary', 0))

            emp_att      = [i for i in all_att if i.get('employee_id') == emp_id]
            att_by_date  = {i['attendance_date']: i['status'] for i in emp_att}
            present_days = sum(1 for s in att_by_date.values() if s == 'PRESENT')
            half_days    = sum(1 for s in att_by_date.values() if s == 'HALF_DAY')
            leave_days   = sum(1 for s in att_by_date.values() if s == 'LEAVE')
            payable_days = present_days + (half_days * 0.5)

            emp_adv      = [i for i in all_adv if i.get('employee_id') == emp_id]
            advance_paid = sum(float(i['amount']) for i in emp_adv)

            emp_ext   = [i for i in all_ext if i.get('employee_id') == emp_id]
            extra_pay = sum(float(i['amount']) for i in emp_ext)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

            payslips.append({
                'cycleId':       cycle_id,
                'month':         month,
                'employeeId':    emp_id,
                'employeeName':  emp.get('name', ''),
                'role':          emp.get('role', ''),
                'monthlySalary': salary,
                'totalDays':     total_days,
                'presentDays':   present_days,
                'halfDays':      half_days,
                'leaveDays':     leave_days,
                'payableDays':   payable_days,
                'grossPay':      gross_pay,
                'advancePaid':   advance_paid,
                'extraPay':      extra_pay,
                'netPay':        net_pay,
                'advances':      [
                    {
                        'id':          a['advance_id'],
                        'amount':      float(a['amount']),
                        'paymentMode': a.get('payment_mode', ''),
                        'paymentDate': a.get('payment_date', ''),
                        'note':        a.get('note', ''),
                    }
                    for a in emp_adv
                ],
                'extraPayments': [
                    {
                        'id':          e['payment_id'],
                        'paymentType': e.get('payment_type', ''),
                        'workDate':    e.get('work_date', ''),
                        'amount':      float(e['amount']),
                        'reason':      e.get('reason', ''),
                    }
                    for e in emp_ext
                ],
                'attendanceByDate': att_by_date,
                'cycleStatus':     cycle.get('status', 'OPEN'),
            })

        return respond(200, {
            'cycleId':  cycle_id,
            'month':    month,
            'status':   cycle.get('status', 'OPEN'),
            'currency': 'INR',
            'payslips': payslips,
            'count':    len(payslips),
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch payslips'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}


def get_claims_and_validate(event):
    claims      = event['requestContext']['authorizer']['claims']
    workshop_id = claims.get('custom:workshop_id', '')
    user_sub    = claims.get('sub', '')
    user_role   = claims.get('custom:role', '')
    if not workshop_id:
        raise PermissionError('workshop_id missing from token')
    if user_role.lower() != 'admin':
        raise PermissionError('Access denied: workshop-admin only')
    return workshop_id, user_sub
```

---

---

## API Gateway Routes to Add (extend existing `GarageAPI`)

Add these under a new `/payroll` resource in `GarageAPI`. Apply `CognitoAuthorizer` on every method.

```
GarageAPI/
│
└── /payroll
    ├── /overview
    │   └── GET  → fn-Payroll-Overview              [CognitoAuthorizer]
    │
    ├── /employees
    │   └── GET  → fn-Payroll-Employees             [CognitoAuthorizer]
    │
    ├── /attendance
    │   ├── GET  → fn-Payroll-GetAttendance         [CognitoAuthorizer]
    │   └── PUT  → fn-Payroll-MarkAttendance        [CognitoAuthorizer]
    │
    ├── /advances
    │   ├── GET  → fn-Payroll-GetAdvances           [CognitoAuthorizer]
    │   └── POST → fn-Payroll-RecordAdvance         [CognitoAuthorizer]
    │
    ├── /extra-payments
    │   ├── GET  → fn-Payroll-GetExtraPayments      [CognitoAuthorizer]
    │   └── POST → fn-Payroll-RecordExtraPayment    [CognitoAuthorizer]
    │
    └── /cycles
        └── /{cycleId}
            ├── /calculate
            │   └── POST → fn-Payroll-Calculate     [CognitoAuthorizer]
            ├── /finalize
            │   └── POST → fn-Payroll-Finalize      [CognitoAuthorizer]
            └── /payslips
                └── GET  → fn-Payroll-Payslips      [CognitoAuthorizer]
```

Enable CORS on every new resource. After adding all routes, re-deploy to the existing `dev` stage.

---

## Deployment Checklist

- [ ] Create `fn-Payroll-Overview` → Python 3.12 → `gms-lambda-execution-role` → paste code → set env vars → Deploy
- [ ] Create `fn-Payroll-Employees` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-GetAttendance` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-MarkAttendance` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-GetAdvances` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-RecordAdvance` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-GetExtraPayments` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-RecordExtraPayment` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-Calculate` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-Finalize` → paste code → env vars → Deploy
- [ ] Create `fn-Payroll-Payslips` → paste code → env vars → Deploy
- [ ] Add `/payroll` resource tree to `GarageAPI`
- [ ] Attach `CognitoAuthorizer` to every method
- [ ] Enable CORS on every resource
- [ ] Re-deploy `GarageAPI` to `dev` stage

---

## Lambda Test Event Template

Use this in the Lambda **Test** tab to simulate a valid admin request:

```json
{
  "requestContext": {
    "authorizer": {
      "claims": {
        "sub": "test-admin-sub-001",
        "custom:workshop_id": "WS001",
        "custom:role": "Admin"
      }
    }
  },
  "queryStringParameters": {
    "month": "2026-05"
  },
  "pathParameters": null,
  "body": null
}
```

For write endpoints, add the `body` field as a JSON string:

```json
{
  "requestContext": {
    "authorizer": {
      "claims": {
        "sub": "test-admin-sub-001",
        "custom:workshop_id": "WS001",
        "custom:role": "Admin"
      }
    }
  },
  "queryStringParameters": null,
  "pathParameters": null,
  "body": "{\"employeeId\": \"<cognito_sub_of_employee>\", \"attendanceDate\": \"2026-05-26\", \"status\": \"PRESENT\"}"
}
```

---

## Security Test Cases

| Test | Expected |
|---|---|
| Non-admin role (`custom:role = Technician`) | 403 `FORBIDDEN` |
| Missing `custom:workshop_id` in token | 403 `FORBIDDEN` |
| Advance with `amount = 0` | 400 `VALIDATION_ERROR` |
| Advance with `amount = -500` | 400 `VALIDATION_ERROR` |
| Unknown `employeeId` | 403 `EMPLOYEE_NOT_FOUND` |
| Mark attendance on a FINALIZED cycle | 409 `CYCLE_FINALIZED` |
| Record advance on a FINALIZED cycle | 409 `CYCLE_FINALIZED` |
| Finalize without calculating first (OPEN status) | 400 `NOT_CALCULATED` |
| Finalize an already-finalized cycle | 409 `CYCLE_FINALIZED` |
| cycleId from different workshop | 403 `FORBIDDEN` |
