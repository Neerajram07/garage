# MODULE 7: Payroll — Lambda Functions (Python)
## All 11 Functions | Production Ready | Separate PayrollData Table

> **Region:** `ap-south-2` (Hyderabad)
> **Main Table:** `MotoCultData` ← for employee (USER#) lookups only
> **Payroll Table:** `PayrollData` ← all payroll data lives here
> **Env var for region:** `REGION`
> **Role required:** `Admin`

---

# PART 1: How Payroll Works — Plain English

## Who Is the Admin?

The **Admin** is the **workshop owner or manager** — the person who:
- Created the garage account on your platform
- Has the `custom:role = Admin` attribute in their Cognito account
- Is the **only person** who can access payroll

**Employees (Technicians, Service Advisors, Receptionists)** cannot see or touch payroll. It is fully hidden from them.

---

## Two Types of Employees in This System

### Type 1 — Payroll-Only Employee (No App Access)
- Created via `POST /payroll/employees`
- Stored in **`PayrollData`** as `EMPLOYEE#EMP-<id>`
- **No Cognito account** — cannot log in to the app
- Used for: daily wage helpers, cleaners, support staff, probationary workers
- Has a `cognito_sub: null` field — stays null until promoted
- Full payroll tracking: attendance, advances, extra payments, salary

### Type 2 — App User (Has Login Access)
- Created via `POST /admin/users` (`fn-AdminCreateUser`)
- Stored in **`MotoCultData`** as `USER#<cognitoSub>` + Cognito account
- **Can log in** to the app with email + password
- Used for: Service Advisors, Technicians, Receptionists, Admins
- Has a `payroll_employee_id` field that links back to their `EMPLOYEE#` record

### Promotion Flow (Payroll → App User)
```
Ravi starts as a helper (payroll-only)
  → POST /payroll/employees  →  EMPLOYEE#EMP-001 created
  → Attendance + salary tracked for months

6 months later, Ravi is promoted to Technician
  → POST /admin/users  with { payrollEmployeeId: "EMP-001" }
  → Cognito account created (email + temp password sent)
  → USER#<sub> created in MotoCultData
  → EMPLOYEE#EMP-001 → cognito_sub field updated (linked)
  → All 6 months of payroll history PRESERVED ✅
  → Ravi can now log in to the app ✅
```

---

## The Payroll Cycle — Month by Month

Every month is one **Payroll Cycle**. Think of it like a file folder for that month:

```
May 2026 Cycle
├── Attendance records (who came, who didn't)
├── Advance payments (mid-month salary advances)
├── Extra payments (overtime, special work)
└── Final calculated salary for each employee
```

A cycle has 4 stages:

```
OPEN → CALCULATED → FINALIZED → PAID
```

| Stage | What it means |
|---|---|
| **OPEN** | The month has started. Admin can mark attendance, record advances, record extra payments. |
| **CALCULATED** | Admin clicked "Calculate". The system computed gross pay, deductions, and net pay for everyone. |
| **FINALIZED** | Admin locked the payroll. No more edits allowed. Payslips are ready. |
| **PAID** | (Optional future stage) Salaries have been disbursed. |

---

## Step-by-Step: What the Admin Does Every Month

### Week 1–4 (Throughout the Month)
```
Every day → Admin opens the app → Goes to Payroll → Marks attendance
                                                    ↓
                                         PRESENT / HALF_DAY / LEAVE
```
```
If employee asks for advance → Admin records the advance payment
                               (amount, payment mode, date)
```
```
If employee worked overtime → Admin records extra payment
                              (amount, reason, date)
```

### End of Month (Day 30/31)
```
Step 1 → Admin clicks "Calculate Payroll"
          System computes for each employee:
          ┌─────────────────────────────────────────────┐
          │  Working Days = total calendar days in month │
          │  Payable Days = Present + (Half Days × 0.5)  │
          │  Gross Pay    = (Salary ÷ Working Days)       │
          │                 × Payable Days                │
          │  Extra Pay    = sum of all extra payments     │
          │  Advance Paid = sum of all advance payments   │
          │  Net Pay      = Gross Pay - Advance + Extra   │
          │  (minimum ₹0, never goes negative)            │
          └─────────────────────────────────────────────┘

Step 2 → Admin reviews the payslip for each employee

Step 3 → Admin clicks "Finalize" → Cycle is LOCKED
          No more attendance, advances, or extra payments can be added

Step 4 → Admin pays each employee their Net Pay amount
```

---

## Concrete Example

**Ravi Kumar — Technician**
- Monthly Salary: ₹15,000
- May 2026 has 31 days

| Item | Value |
|---|---|
| Present Days | 24 |
| Half Days | 2 |
| Leave Days | 5 |
| Payable Days | 24 + (2 × 0.5) = **25** |
| Gross Pay | (15,000 ÷ 31) × 25 = **₹12,096** |
| Advance Paid | ₹2,000 (taken on May 10) |
| Extra Pay | ₹500 (worked on Sunday May 18) |
| **Net Pay** | 12,096 − 2,000 + 500 = **₹10,596** |

---

## What Each API Does (Plain English)

### Employees
| API | Method | What happens |
|---|---|---|
| `GET /payroll/employees` | GET | List all employees; filter by `status=active\|suspended` |
| `POST /payroll/employees` | POST | Create a new payroll employee (name, role, monthlySalary) |
| `PUT /payroll/employees/{employeeId}` | PUT | Update employee — writes audit record before saving |
| `GET /payroll/employees/{employeeId}/history` | GET | Full change history for an employee (audit trail) |
| `PATCH /payroll/employees/{employeeId}/suspension` | PATCH | Toggle suspend/reinstate employee |
| `DELETE /payroll/employees/{employeeId}` | DELETE | Hard delete employee record |

### Attendance
| API | Method | What happens |
|---|---|---|
| `GET /payroll/attendance?date=` | GET | Get all employee attendance for a specific date |
| `POST /payroll/attendance` | POST | **Bulk** mark attendance for multiple employees on a date |

### Advances & Extra Payments
| API | Method | What happens |
|---|---|---|
| `GET /payroll/advances` | GET | List advances; filter by `employeeId`, `startDate`, `endDate` |
| `POST /payroll/advances` | POST | Record a new advance payment |
| `GET /payroll/extra-payments` | GET | List extra payments; filter by `employeeId` |
| `POST /payroll/extra-payments` | POST | Record overtime / special work payment |

### Payroll Summary & Cycle
| API | Method | What happens |
|---|---|---|
| `GET /payroll/summary?month=` | GET | Monthly payroll aggregates + per-employee net payable |
| `GET /payroll/overview?month=` | GET | Dashboard summary cards + live employee rows |
| `POST /payroll/cycles/{id}/calculate` | POST | Compute net pay for everyone → cycle moves to CALCULATED |
| `POST /payroll/cycles/{id}/finalize` | POST | Lock cycle → no more edits allowed |
| `GET /payroll/cycles/{id}/payslips` | GET | Full payslip per employee for printing |

---

# PART 2: DynamoDB Setup

## Two Tables

| Table | Purpose | Env Var |
|---|---|---|
| `MotoCultData` | Employees (USER# records) — already exists | `DYNAMODB_TABLE_NAME` |
| `PayrollData` | All payroll data — create this now | `PAYROLL_TABLE_NAME` |

---

## Create the `PayrollData` Table

1. AWS Console → **DynamoDB** → **Create table**
2. Fill in:

   | Field | Value |
   |---|---|
   | Table name | `PayrollData` |
   | Partition key | `PK` → Type: **String** |
   | Sort key | `SK` → Type: **String** |

3. **Table settings** → Customize settings → **On-demand** billing
4. Click **Create table** → Wait for **Active**

### Add GSI 1 to PayrollData

1. Click `PayrollData` → **Indexes** tab → **Create index**

   | Field | Value |
   |---|---|
   | Partition key | `GSI1_PK` → String |
   | Sort key | `GSI1_SK` → String |
   | Index name | `GSI1` |
   | Projection | `All` |

2. Click **Create index** → Wait for **Active**

### Add GSI 2 to PayrollData

1. Click **Create index** again

   | Field | Value |
   |---|---|
   | Partition key | `GSI2_PK` → String |
   | Sort key | `GSI2_SK` → String |
   | Index name | `GSI2` |
   | Projection | `All` |

2. Click **Create index** → Wait for **Active**

✅ `PayrollData` table is ready.

---

## How Data Is Stored in PayrollData

```
PK                  SK                                    Entity
────────────────────────────────────────────────────────────────────────
WORKSHOP#WS001      PAYROLLCYCLE#2026-05                  Payroll Cycle
WORKSHOP#WS001      ATTENDANCE#2026-05-25#<empId>         Attendance record
WORKSHOP#WS001      ADVANCE#<uuid>                        Advance payment
WORKSHOP#WS001      EXTRAPAY#<uuid>                       Extra payment
```

Multi-tenant: WS001, WS002, WS003 all share the same table but are **completely isolated** by their `WORKSHOP#<id>` prefix.

---

# PART 3: Environment Variables (All Payroll Functions)

| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |
| `PAYROLL_TABLE_NAME` | `PayrollData` |

---

# PART 4: Lambda Functions

---

## fn-Payroll-Overview
**GET /payroll/overview?month=2026-05**

> Auto-creates the payroll cycle if none exists for this month.
> Returns summary cards + per-employee salary data.

```python
import boto3
import os
import json
from decimal import Decimal
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb     = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table   = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])   # MotoCultData — for employees
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])   # PayrollData  — for payroll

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

        cycle_id = f'{workshop_id}#{month}'
        cycle    = _get_or_create_cycle(workshop_id, cycle_id, month, user_sub)

        # Fetch active employees from MotoCultData
        emp_resp  = main_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        all_users = [u for u in emp_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # Batch-fetch all payroll data for the month from PayrollData
        all_att = _query_gsi1(workshop_id, f'ATTENDANCE#{month}')
        all_adv = _query_gsi1(workshop_id, f'ADVANCE#{month}')
        all_ext = _query_gsi1(workshop_id, f'EXTRAPAY#{month}')

        employees_data         = []
        total_advance          = 0
        total_extra            = 0
        total_gross            = 0
        total_net              = 0
        attendance_marked_count = 0
        today_str              = datetime.now(timezone.utc).strftime('%Y-%m-%d')

        for user in all_users:
            emp_id   = user['cognito_sub']
            salary   = float(user.get('monthly_salary', 0))

            att_map      = {i['attendance_date']: i['status']
                            for i in all_att if i.get('employee_id') == emp_id}
            advance_paid = sum(float(i['amount']) for i in all_adv
                               if i.get('employee_id') == emp_id)
            extra_pay    = sum(float(i['amount']) for i in all_ext
                               if i.get('employee_id') == emp_id)

            present_days = sum(1 for s in att_map.values() if s == 'PRESENT')
            half_days    = sum(1 for s in att_map.values() if s == 'HALF_DAY')
            leave_days   = sum(1 for s in att_map.values() if s == 'LEAVE')
            payable_days = present_days + (half_days * 0.5)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

            if att_map:
                attendance_marked_count += 1

            employees_data.append({
                'employeeId':        emp_id,
                'name':              user.get('name', ''),
                'role':              user.get('role', ''),
                'monthlySalary':     salary,
                'presentDays':       present_days,
                'halfDays':          half_days,
                'leaveDays':         leave_days,
                'payableDays':       payable_days,
                'attendanceStatus':  att_map.get(today_str, 'LEAVE'),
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
    resp = payroll_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
    )
    if 'Item' in resp:
        return resp['Item']
    now  = datetime.now(timezone.utc).isoformat()
    item = {
        'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}',
        'GSI1_PK': f'WORKSHOP#{workshop_id}', 'GSI1_SK': f'PAYROLLCYCLE#{month}',
        'entity_type': 'PAYROLLCYCLE', 'cycle_id': cycle_id,
        'month': month, 'status': 'OPEN', 'currency': 'INR',
        'created_by': created_by, 'created_at': now, 'updated_at': now,
    }
    payroll_table.put_item(Item=item)
    return item


def _query_gsi1(workshop_id, sk_prefix):
    resp = payroll_table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(sk_prefix)
    )
    return resp.get('Items', [])


def _check_cycle_not_finalized(workshop_id, month):
    resp = payroll_table.get_item(
        Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
    )
    if 'Item' in resp and resp['Item'].get('status') == 'FINALIZED':
        raise ValueError('CYCLE_FINALIZED')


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
**GET /payroll/employees**

> Single function handles all 4 scenarios via query params:
> - No params → all employees (basic info)
> - `?status=active` → filter active/suspended
> - `?month=2026-05` → all employees + salary breakdown for that month
> - `?status=active&month=2026-05` → both filters combined
>
> Employees fetched from `PayrollData` (EMPLOYEE# entities).
> `cognitoSub` and `isAppUser` flag tells frontend if employee has app login access.

```python
import boto3
import os
import json
from decimal import Decimal
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, _ = get_claims_and_validate(event)

        params        = event.get('queryStringParameters') or {}
        status_filter = params.get('status', '').lower()  # 'active' | 'suspended' | ''
        month         = params.get('month', '')            # 'YYYY-MM' | ''

        # ── Validate month if provided ─────────────────────────────────────────
        if month:
            try:
                datetime.strptime(month, '%Y-%m')
            except ValueError:
                return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        # ── Fetch all employees from PayrollData ───────────────────────────────
        emp_resp  = payroll_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('EMPLOYEE#')
        )
        employees = emp_resp.get('Items', [])

        # ── Apply status filter ───────────────────────────────────────────────
        if status_filter == 'active':
            employees = [e for e in employees if not e.get('suspended', False)]
        elif status_filter == 'suspended':
            employees = [e for e in employees if e.get('suspended', False)]

        # ── If month provided, pre-fetch all payroll data for the month ───────
        if month:
            year, mon  = map(int, month.split('-'))
            total_days = calendar.monthrange(year, mon)[1]
            today_str  = datetime.now(timezone.utc).strftime('%Y-%m-%d')

            all_att = _query_gsi1(workshop_id, f'ATTENDANCE#{month}')
            all_adv = _query_gsi1(workshop_id, f'ADVANCE#{month}')
            all_ext = _query_gsi1(workshop_id, f'EXTRAPAY#{month}')

        result = []
        for emp in employees:
            emp_id = emp['employee_id']
            salary = float(emp.get('monthly_salary', 0))

            base = {
                'employeeId':    emp_id,
                'name':          emp.get('name', ''),
                'role':          emp.get('role', ''),
                'monthlySalary': salary,
                'suspended':     emp.get('suspended', False),
                'status':        'Suspended' if emp.get('suspended') else 'Active',
                'cognitoSub':    emp.get('cognito_sub'),        # null if payroll-only
                'isAppUser':     bool(emp.get('cognito_sub')),  # true if promoted
                'createdAt':     emp.get('created_at', ''),
                'updatedAt':     emp.get('updated_at', ''),
            }

            # ── Attach salary breakdown only if month was requested ──────────
            if month:
                att_map      = {i['attendance_date']: i['status']
                                for i in all_att if i.get('employee_id') == emp_id}
                present_days = sum(1 for s in att_map.values() if s == 'Present')
                half_days    = sum(1 for s in att_map.values() if s == 'Half Day')
                leave_days   = sum(1 for s in att_map.values() if s == 'Leave')
                payable_days = present_days + (half_days * 0.5)

                advance_paid = sum(float(i['amount']) for i in all_adv
                                   if i.get('employee_id') == emp_id)
                extra_pay    = sum(float(i['amount']) for i in all_ext
                                   if i.get('employee_id') == emp_id)

                gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
                net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

                base.update({
                    'month':            month,
                    'totalWorkingDays': total_days,
                    'presentDays':      present_days,
                    'halfDays':         half_days,
                    'leaveDays':        leave_days,
                    'payableDays':      payable_days,
                    'todayAttendance':  att_map.get(today_str, 'Not Marked'),
                    'attendanceByDate': att_map,
                    'advancePaid':      round(advance_paid, 2),
                    'extraPay':         round(extra_pay, 2),
                    'grossPay':         gross_pay,
                    'netPay':           net_pay,
                })

            result.append(base)

        response = {'employees': result, 'count': len(result)}
        if month:
            response['month'] = month
        if status_filter:
            response['statusFilter'] = status_filter

        return respond(200, response)

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch employees'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def _query_gsi1(workshop_id, sk_prefix):
    resp = payroll_table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(sk_prefix)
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

## fn-Payroll-GetAttendance
**GET /payroll/attendance?date=2026-05-25**

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        date   = params.get('date', '')

        if not date:
            return respond(400, {'message': 'date is required (YYYY-MM-DD)', 'code': 'MISSING_DATE'})

        try:
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid date format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        # Query PayrollData: all attendance records for this workshop + date
        resp = payroll_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with(f'ATTENDANCE#{date}#')
        )

        return respond(200, {
            'date':       date,
            'attendance': resp.get('Items', []),
            'count':      len(resp.get('Items', [])),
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

> Upsert — re-marking the same day just overwrites.
> Blocked with 409 if the cycle is FINALIZED.

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])   # for employee lookup
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])    # for saving attendance

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}
VALID_STATUSES = {'PRESENT', 'HALF_DAY', 'LEAVE'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body   = json.loads(event.get('body', '{}'))
        errors = {}

        if not body.get('employeeId'):
            errors['employeeId'] = ['employeeId is required']
        if not body.get('attendanceDate'):
            errors['attendanceDate'] = ['attendanceDate is required (YYYY-MM-DD)']
        if not body.get('status'):
            errors['status'] = ['status is required']
        elif body['status'] not in VALID_STATUSES:
            errors['status'] = [f"Must be one of: {sorted(VALID_STATUSES)}"]

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id   = body['employeeId']
        att_date = body['attendanceDate']
        status   = body['status']
        note     = body.get('note', '')

        try:
            datetime.strptime(att_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid attendanceDate. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = att_date[:7]

        # Check employee belongs to this workshop (MotoCultData)
        emp_resp = main_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # Check cycle is not FINALIZED (PayrollData)
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp and cycle_resp['Item'].get('status') == 'FINALIZED':
            return respond(409, {
                'message': 'Payroll is finalized for this month. Attendance cannot be changed.',
                'code': 'CYCLE_FINALIZED'
            })

        # Save to PayrollData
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
        payroll_table.put_item(Item=item)

        return respond(200, {
            'message':        'Attendance marked successfully',
            'employeeId':     emp_id,
            'employeeName':   emp_name,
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
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        resp    = payroll_table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'ADVANCE#{month}'),
            ScanIndexForward=False,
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
from decimal import Decimal
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])   # employee check
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])    # save advance

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}
VALID_PAYMENT_MODES = {'CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body   = json.loads(event.get('body', '{}'))
        errors = {}

        if not body.get('employeeId'):
            errors['employeeId']   = ['employeeId is required']
        if not body.get('paymentDate'):
            errors['paymentDate']  = ['paymentDate is required (YYYY-MM-DD)']
        if not body.get('paymentMode'):
            errors['paymentMode']  = ['paymentMode is required']
        elif body['paymentMode'] not in VALID_PAYMENT_MODES:
            errors['paymentMode']  = [f"Must be one of: {sorted(VALID_PAYMENT_MODES)}"]

        amount = body.get('amount')
        if amount is None:
            errors['amount'] = ['amount is required']
        else:
            try:
                amount = float(amount)
                if amount <= 0:
                    errors['amount'] = ['amount must be greater than 0']
            except (ValueError, TypeError):
                errors['amount'] = ['amount must be a valid number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id       = body['employeeId']
        payment_date = body['paymentDate']
        payment_mode = body['paymentMode']
        note         = body.get('note', '')

        try:
            datetime.strptime(payment_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid paymentDate. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = payment_date[:7]

        # Employee must belong to this workshop (MotoCultData)
        emp_resp = main_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # Cycle must not be FINALIZED (PayrollData)
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp and cycle_resp['Item'].get('status') == 'FINALIZED':
            return respond(409, {
                'message': 'Payroll is finalized. Advances cannot be added.',
                'code': 'CYCLE_FINALIZED'
            })

        # Save to PayrollData
        advance_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        payroll_table.put_item(Item={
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
        })

        return respond(201, {
            'id':           advance_id,
            'employeeId':   emp_id,
            'employeeName': emp_name,
            'amount':       amount,
            'paymentMode':  payment_mode,
            'paymentDate':  payment_date,
            'note':         note,
            'createdBy':    user_sub,
            'createdAt':    now,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to record advance'})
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
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        resp    = payroll_table.query(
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
from decimal import Decimal
import uuid
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}
VALID_PAYMENT_TYPES = {'OVERTIME', 'SPECIAL_WORK'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body   = json.loads(event.get('body', '{}'))
        errors = {}

        if not body.get('employeeId'):
            errors['employeeId']   = ['employeeId is required']
        if not body.get('workDate'):
            errors['workDate']     = ['workDate is required (YYYY-MM-DD)']
        if not body.get('reason'):
            errors['reason']       = ['reason is required']
        if not body.get('paymentType'):
            errors['paymentType']  = ['paymentType is required']
        elif body['paymentType'] not in VALID_PAYMENT_TYPES:
            errors['paymentType']  = [f"Must be one of: {sorted(VALID_PAYMENT_TYPES)}"]

        amount = body.get('amount')
        if amount is None:
            errors['amount'] = ['amount is required']
        else:
            try:
                amount = float(amount)
                if amount <= 0:
                    errors['amount'] = ['amount must be greater than 0']
            except (ValueError, TypeError):
                errors['amount'] = ['amount must be a valid number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        emp_id       = body['employeeId']
        work_date    = body['workDate']
        payment_type = body['paymentType']
        reason       = body['reason']

        try:
            datetime.strptime(work_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid workDate. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        month = work_date[:7]

        # Employee must belong to this workshop (MotoCultData)
        emp_resp = main_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(403, {'message': 'Employee not found in this workshop', 'code': 'EMPLOYEE_NOT_FOUND'})
        emp_name = emp_resp['Item'].get('name', '')

        # Cycle must not be FINALIZED (PayrollData)
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp and cycle_resp['Item'].get('status') == 'FINALIZED':
            return respond(409, {
                'message': 'Payroll is finalized. Extra payments cannot be added.',
                'code': 'CYCLE_FINALIZED'
            })

        # Save to PayrollData
        payment_id = str(uuid.uuid4())
        now        = datetime.now(timezone.utc).isoformat()

        payroll_table.put_item(Item={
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
        })

        return respond(201, {
            'id':           payment_id,
            'employeeId':   emp_id,
            'employeeName': emp_name,
            'paymentType':  payment_type,
            'workDate':     work_date,
            'amount':       amount,
            'reason':       reason,
            'createdBy':    user_sub,
            'createdAt':    now,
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
> Moves cycle OPEN → CALCULATED and stores the computed summary.

```python
import boto3
import os
import json
from decimal import Decimal
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']
        parts    = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'This cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month in cycleId', 'code': 'INVALID_MONTH'})

        # Fetch cycle from PayrollData
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})
        if cycle_resp['Item'].get('status') == 'FINALIZED':
            return respond(409, {'message': 'Payroll cycle is already finalized', 'code': 'CYCLE_FINALIZED'})

        # Fetch employees from MotoCultData
        emp_resp  = main_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        employees = [u for u in emp_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # Fetch all payroll data for month from PayrollData
        all_att = _query_gsi1(workshop_id, f'ATTENDANCE#{month}')
        all_adv = _query_gsi1(workshop_id, f'ADVANCE#{month}')
        all_ext = _query_gsi1(workshop_id, f'EXTRAPAY#{month}')

        total_advance = 0
        total_extra   = 0
        total_gross   = 0
        total_net     = 0

        for emp in employees:
            emp_id = emp['cognito_sub']
            salary = float(emp.get('monthly_salary', 0))

            att_map      = {i['attendance_date']: i['status']
                            for i in all_att if i.get('employee_id') == emp_id}
            present_days = sum(1 for s in att_map.values() if s == 'PRESENT')
            half_days    = sum(1 for s in att_map.values() if s == 'HALF_DAY')
            payable_days = present_days + (half_days * 0.5)

            advance_paid = sum(float(i['amount']) for i in all_adv if i.get('employee_id') == emp_id)
            extra_pay    = sum(float(i['amount']) for i in all_ext if i.get('employee_id') == emp_id)

            gross_pay = round((salary / total_days) * payable_days, 2) if total_days > 0 else 0
            net_pay   = round(max(gross_pay - advance_paid + extra_pay, 0), 2)

            total_advance += advance_paid
            total_extra   += extra_pay
            total_gross   += gross_pay
            total_net     += net_pay

        summary = {
            'employeeCount': len(employees),
            'advancePaid':   round(total_advance, 2),
            'extraPay':      round(total_extra, 2),
            'grossPay':      round(total_gross, 2),
            'netPay':        round(total_net, 2),
        }

        # Update cycle to CALCULATED in PayrollData
        now = datetime.now(timezone.utc).isoformat()
        payroll_table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'},
            UpdateExpression='SET #status = :st, summary = :sum, updated_at = :ua',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={':st': 'CALCULATED', ':sum': summary, ':ua': now}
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


def _query_gsi1(workshop_id, sk_prefix):
    resp = payroll_table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(sk_prefix)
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

## fn-Payroll-Finalize
**POST /payroll/cycles/{cycleId}/finalize**

> Cycle must be CALCULATED before it can be finalized.
> After finalize, ALL write operations return 409.

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']
        parts    = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'This cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        # Fetch cycle from PayrollData
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})

        current_status = cycle_resp['Item'].get('status', 'OPEN')

        if current_status == 'FINALIZED':
            return respond(409, {'message': 'Payroll is already finalized', 'code': 'CYCLE_FINALIZED'})

        if current_status == 'OPEN':
            return respond(400, {
                'message': 'Payroll must be calculated before finalizing. Click Calculate first.',
                'code': 'NOT_CALCULATED'
            })

        now = datetime.now(timezone.utc).isoformat()
        payroll_table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'},
            UpdateExpression='SET #status = :st, finalized_by = :fb, finalized_at = :fa, updated_at = :ua',
            ExpressionAttributeNames={'#status': 'status'},
            ExpressionAttributeValues={
                ':st': 'FINALIZED', ':fb': user_sub, ':fa': now, ':ua': now
            }
        )

        return respond(200, {
            'message':     'Payroll finalized successfully. No further edits are allowed.',
            'cycleId':     cycle_id,
            'month':       month,
            'status':      'FINALIZED',
            'finalizedBy': user_sub,
            'finalizedAt': now,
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

```python
import boto3
import os
import json
from decimal import Decimal
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        cycle_id = event['pathParameters']['cycleId']
        parts    = cycle_id.split('#')
        if len(parts) != 2:
            return respond(400, {'message': 'Invalid cycleId. Expected WorkshopID#YYYY-MM', 'code': 'INVALID_CYCLE_ID'})

        cycle_workshop_id, month = parts

        if cycle_workshop_id != workshop_id:
            return respond(403, {'message': 'This cycle does not belong to your workshop', 'code': 'FORBIDDEN'})

        # Fetch cycle from PayrollData
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' not in cycle_resp:
            return respond(404, {'message': 'Payroll cycle not found', 'code': 'CYCLE_NOT_FOUND'})
        cycle = cycle_resp['Item']

        # Fetch employees from MotoCultData
        emp_resp  = main_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )
        employees = [u for u in emp_resp.get('Items', []) if u.get('status') == 'Active']

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # Batch-fetch all payroll data from PayrollData
        all_att = _query_gsi1(workshop_id, f'ATTENDANCE#{month}')
        all_adv = _query_gsi1(workshop_id, f'ADVANCE#{month}')
        all_ext = _query_gsi1(workshop_id, f'EXTRAPAY#{month}')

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
                'cycleId':         cycle_id,
                'month':           month,
                'employeeId':      emp_id,
                'employeeName':    emp.get('name', ''),
                'role':            emp.get('role', ''),
                'monthlySalary':   salary,
                'totalDays':       total_days,
                'presentDays':     present_days,
                'halfDays':        half_days,
                'leaveDays':       leave_days,
                'payableDays':     payable_days,
                'grossPay':        gross_pay,
                'advancePaid':     advance_paid,
                'extraPay':        extra_pay,
                'netPay':          net_pay,
                'advances':        [{'id': a['advance_id'], 'amount': float(a['amount']),
                                     'paymentMode': a.get('payment_mode',''),
                                     'paymentDate': a.get('payment_date',''),
                                     'note': a.get('note','')} for a in emp_adv],
                'extraPayments':   [{'id': e['payment_id'], 'paymentType': e.get('payment_type',''),
                                     'workDate': e.get('work_date',''), 'amount': float(e['amount']),
                                     'reason': e.get('reason','')} for e in emp_ext],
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


def _query_gsi1(workshop_id, sk_prefix):
    resp = payroll_table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(sk_prefix)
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

# PART 5: API Gateway Routes

Add under existing `GarageAPI`. Apply `CognitoAuthorizer` on every method. Enable CORS on every resource.

```
GarageAPI/
└── /payroll
    ├── /overview
    │   └── GET    → fn-Payroll-Overview              [CognitoAuthorizer]
    ├── /summary
    │   └── GET    → fn-Payroll-Summary               [CognitoAuthorizer]
    ├── /employees
    │   ├── GET    → fn-Payroll-ListEmployees          [CognitoAuthorizer]
    │   ├── POST   → fn-Payroll-CreateEmployee         [CognitoAuthorizer]
    │   └── /{employeeId}
    │       ├── PUT    → fn-Payroll-UpdateEmployee     [CognitoAuthorizer]
    │       ├── DELETE → fn-Payroll-DeleteEmployee     [CognitoAuthorizer]
    │       └── /suspension
    │           └── PATCH → fn-Payroll-ToggleSuspension [CognitoAuthorizer]
    ├── /attendance
    │   ├── GET    → fn-Payroll-GetAttendance          [CognitoAuthorizer]
    │   └── POST   → fn-Payroll-BulkMarkAttendance     [CognitoAuthorizer]
    ├── /advances
    │   ├── GET    → fn-Payroll-GetAdvances            [CognitoAuthorizer]
    │   └── POST   → fn-Payroll-RecordAdvance          [CognitoAuthorizer]
    ├── /extra-payments
    │   ├── GET    → fn-Payroll-GetExtraPayments       [CognitoAuthorizer]
    │   └── POST   → fn-Payroll-RecordExtraPayment     [CognitoAuthorizer]
    └── /cycles
        └── /{cycleId}
            ├── /calculate
            │   └── POST → fn-Payroll-Calculate        [CognitoAuthorizer]
            ├── /finalize
            │   └── POST → fn-Payroll-Finalize         [CognitoAuthorizer]
            └── /payslips
                └── GET  → fn-Payroll-Payslips         [CognitoAuthorizer]
```

After adding all routes, re-deploy to the existing `dev` stage.

---

# PART 6: Deployment Checklist

### DynamoDB
- [ ] Create `PayrollData` table (PK=`PK`, SK=`SK`, On-demand) — Status: **Active**
- [ ] Add GSI1 (`GSI1_PK` + `GSI1_SK`, Projection=All) — Status: **Active**
- [ ] Add GSI2 (`GSI2_PK` + `GSI2_SK`, Projection=All) — Status: **Active**

### Lambda Functions (Runtime: Python 3.12 | Role: gms-lambda-execution-role)

#### Employees
- [ ] `fn-Payroll-ListEmployees`       — code deployed, 3 env vars set
- [ ] `fn-Payroll-CreateEmployee`      — code deployed, 3 env vars set
- [ ] `fn-Payroll-UpdateEmployee`      — code deployed, 3 env vars set
- [ ] `fn-Payroll-ToggleSuspension`    — code deployed, 3 env vars set
- [ ] `fn-Payroll-DeleteEmployee`      — code deployed, 3 env vars set

#### Attendance
- [ ] `fn-Payroll-GetAttendance`       — code deployed, 3 env vars set
- [ ] `fn-Payroll-BulkMarkAttendance`  — code deployed, 3 env vars set

#### Advances & Extra Pay
- [ ] `fn-Payroll-GetAdvances`         — code deployed, 3 env vars set
- [ ] `fn-Payroll-RecordAdvance`       — code deployed, 3 env vars set
- [ ] `fn-Payroll-GetExtraPayments`    — code deployed, 3 env vars set
- [ ] `fn-Payroll-RecordExtraPayment`  — code deployed, 3 env vars set

#### Summary & Cycle
- [ ] `fn-Payroll-Overview`            — code deployed, 3 env vars set
- [ ] `fn-Payroll-Summary`             — code deployed, 3 env vars set
- [ ] `fn-Payroll-Calculate`           — code deployed, 3 env vars set
- [ ] `fn-Payroll-Finalize`            — code deployed, 3 env vars set
- [ ] `fn-Payroll-Payslips`            — code deployed, 3 env vars set

### API Gateway
- [ ] `/payroll` resource tree added to `GarageAPI`
- [ ] `/payroll/employees/{employeeId}` path param resource created
- [ ] `/payroll/employees/{employeeId}/suspension` resource created
- [ ] `/payroll/summary` resource created
- [ ] `CognitoAuthorizer` applied on every method
- [ ] CORS enabled on every resource
- [ ] Re-deployed to `dev` stage

---

# PART 7: Test Event Template (Lambda Console)

Paste this in the **Test** tab of any payroll Lambda:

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
  "queryStringParameters": { "month": "2026-05" },
  "pathParameters": null,
  "body": null
}
```

For write endpoints replace `body` with a JSON string:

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
  "body": "{\"employeeId\": \"<cognito_sub>\", \"attendanceDate\": \"2026-05-26\", \"status\": \"PRESENT\"}"
}
```

---

# PART 8: Security Test Cases

| Test | Expected |
|---|---|
| Technician / ServiceAdvisor calls any payroll API | `403 FORBIDDEN` |
| Missing `custom:workshop_id` in token | `403 FORBIDDEN` |
| Create employee with `monthlySalary = 0` | `400 VALIDATION_ERROR` |
| Create employee with missing `name` | `400 VALIDATION_ERROR` |
| Update a suspended employee | `422 EMPLOYEE_SUSPENDED` |
| Mark attendance for a suspended employee | `422 EMPLOYEE_SUSPENDED` |
| Record advance for a suspended employee | `422 EMPLOYEE_SUSPENDED` |
| Record extra payment for a suspended employee | `422 EMPLOYEE_SUSPENDED` |
| Record advance with `amount = 0` | `400 VALIDATION_ERROR` |
| Record advance with unknown `employeeId` | `404 EMPLOYEE_NOT_FOUND` |
| Record advance with invalid `paymentMode` | `400 VALIDATION_ERROR` |
| Record extra pay with invalid `paymentType` | `400 VALIDATION_ERROR` |
| Bulk attendance with empty array | `400 VALIDATION_ERROR` |
| Bulk attendance with invalid date format | `400 INVALID_DATE` |
| Mark attendance after finalize | `409 CYCLE_FINALIZED` |
| Record advance after finalize | `409 CYCLE_FINALIZED` |
| Finalize without calculating first | `400 NOT_CALCULATED` |
| Finalize an already-finalized cycle | `409 CYCLE_FINALIZED` |
| cycleId from a different workshop | `403 FORBIDDEN` |
| DELETE employee that has payroll history | `409 EMPLOYEE_HAS_RECORDS` |

---

# PART 9: New Lambda Functions (From API Spec v2)

> **Note:** `fn-Payroll-ListEmployees` has been merged into `fn-Payroll-Employees` (Part 4).
> Use `GET /payroll/employees?status=active` — handled by the same function.

---

## fn-Payroll-CreateEmployee
**POST /payroll/employees**

> Creates a payroll employee stored in `PayrollData`.
> **Admin-only endpoint.**
>
> **Two modes via `createCredentials` flag:**
>
> **Mode 1 — `createCredentials: false` (default)**
> Payroll-only employee. No Cognito account. Cannot log in.
> Use for: helpers, cleaners, probationary staff, daily wage workers.
>
> **Mode 2 — `createCredentials: true`**
> Creates BOTH a payroll record AND a Cognito app login in one API call.
> Requires: `email` (required), `password` (optional, defaults to `Welcome@1234!`)
> Role must have `can_login: true` in the Roles table (Staff role is blocked).
> Links EMPLOYEE# ↔ USER# automatically.

```python
import boto3
import os
import json
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
cognito       = boto3.client('cognito-idp', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])
main_table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']
HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body   = json.loads(event.get('body', '{}'))
        errors = {}

        # ── Basic field validation ────────────────────────────────────────────
        if not body.get('name', '').strip():
            errors['name'] = ['name is required']
        if not body.get('role', '').strip():
            errors['role'] = ['role is required']

        salary = body.get('monthlySalary')
        if salary is None:
            errors['monthlySalary'] = ['monthlySalary is required']
        else:
            try:
                salary = float(salary)
                if salary <= 0:
                    errors['monthlySalary'] = ['monthlySalary must be greater than 0']
            except (ValueError, TypeError):
                errors['monthlySalary'] = ['monthlySalary must be a valid number']

        create_credentials = bool(body.get('createCredentials', False))

        # ── If createCredentials=true, validate extra fields ──────────────────
        if create_credentials:
            if not body.get('email', '').strip():
                errors['email'] = ['email is required when createCredentials is true']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        # ── Validate role against DynamoDB roles table ────────────────────────
        role_name = body['role'].strip()
        role_resp = main_table.get_item(Key={'PK': 'ROLES', 'SK': f'ROLE#{role_name}'})
        if 'Item' not in role_resp:
            return respond(400, {
                'message': f'Invalid role: {role_name}. Call GET /admin/roles to see valid roles.',
                'code': 'INVALID_ROLE'
            })
        role_item = role_resp['Item']

        # Block Staff role from getting credentials (can_login=false in DB)
        if create_credentials and not role_item.get('can_login', True):
            return respond(422, {
                'message': f'Role "{role_name}" does not support app login. Use createCredentials: false for this role.',
                'code': 'ROLE_CANNOT_LOGIN'
            })

        now    = datetime.now(timezone.utc).isoformat()
        emp_id = 'EMP-' + str(uuid.uuid4())[:8].upper()

        # ── STEP 1: Create EMPLOYEE# record in PayrollData ───────────────────
        emp_item = {
            'PK':             f'WORKSHOP#{workshop_id}',
            'SK':             f'EMPLOYEE#{emp_id}',
            'GSI1_PK':        f'WORKSHOP#{workshop_id}',
            'GSI1_SK':        f'EMPLOYEE#{emp_id}',
            'entity_type':    'PAYROLL_EMPLOYEE',
            'employee_id':    emp_id,
            'workshop_id':    workshop_id,
            'name':           body['name'].strip(),
            'role':           role_name,
            'monthly_salary': Decimal(str(salary)),
            'suspended':      False,
            'cognito_sub':    None,   # updated below if createCredentials=true
            'created_by':     user_sub,
            'created_at':     now,
            'updated_at':     now,
        }
        payroll_table.put_item(Item=emp_item)

        # ── STEP 2 (conditional): Create Cognito + USER# in MotoCultData ──────
        cognito_sub    = None
        cognito_status = None

        if create_credentials:
            email    = body['email'].strip().lower()
            password = body.get('password', 'Welcome@1234!').strip() or 'Welcome@1234!'

            # Create Cognito user
            try:
                cog_resp = cognito.admin_create_user(
                    UserPoolId=USER_POOL_ID,
                    Username=email,
                    TemporaryPassword=password,
                    DesiredDeliveryMediums=['EMAIL'],
                    UserAttributes=[
                        {'Name': 'email',              'Value': email},
                        {'Name': 'name',               'Value': body['name'].strip()},
                        {'Name': 'email_verified',     'Value': 'true'},
                        {'Name': 'custom:workshop_id', 'Value': workshop_id},
                        {'Name': 'custom:role',        'Value': role_name},
                    ]
                )
                cog_user       = cog_resp['User']
                cognito_sub    = next((a['Value'] for a in cog_user['Attributes'] if a['Name'] == 'sub'), None)
                cognito_status = cog_user['UserStatus']

            except ClientError as e:
                # Rollback the EMPLOYEE# record we just created
                payroll_table.delete_item(Key={
                    'PK': f'WORKSHOP#{workshop_id}',
                    'SK': f'EMPLOYEE#{emp_id}'
                })
                if e.response['Error']['Code'] == 'UsernameExistsException':
                    return respond(409, {'message': f'Email {email} already exists in Cognito', 'code': 'USER_ALREADY_EXISTS'})
                print(f'Cognito error: {e}')
                return respond(500, {'message': 'Failed to create Cognito user. Payroll record rolled back.', 'code': 'COGNITO_ERROR'})

            # Create USER# in MotoCultData
            try:
                main_table.put_item(Item={
                    'PK':                  f'WORKSHOP#{workshop_id}',
                    'SK':                  f'USER#{cognito_sub}',
                    'GSI1_PK':             f'USER#{cognito_sub}',
                    'GSI1_SK':             '#PROFILE',
                    'entity_type':         'USER',
                    'cognito_sub':         cognito_sub,
                    'email':               email,
                    'name':                body['name'].strip(),
                    'role':                role_name,
                    'workshop_id':         workshop_id,
                    'monthly_salary':      Decimal(str(salary)),
                    'status':              'Active',
                    'payroll_employee_id': emp_id,    # back-link to PayrollData
                    'created_by':          user_sub,
                    'created_at':          now,
                    'updated_at':          now,
                })
            except ClientError as e:
                # Rollback both Cognito and PayrollData
                try:
                    cognito.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
                except Exception:
                    pass
                payroll_table.delete_item(Key={
                    'PK': f'WORKSHOP#{workshop_id}',
                    'SK': f'EMPLOYEE#{emp_id}'
                })
                print(f'DynamoDB error: {e}')
                return respond(500, {'message': 'Failed to create user profile. All changes rolled back.', 'code': 'DB_ERROR'})

            # Update EMPLOYEE# to store cognito_sub (link)
            payroll_table.update_item(
                Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'},
                UpdateExpression='SET cognito_sub = :cs, updated_at = :ua',
                ExpressionAttributeValues={':cs': cognito_sub, ':ua': now}
            )

        # ── Return response ───────────────────────────────────────────────────
        response_body = {
            'employeeId':         emp_id,
            'name':               emp_item['name'],
            'role':               role_name,
            'monthlySalary':      salary,
            'suspended':          False,
            'status':             'Active',
            'createCredentials':  create_credentials,
            'isAppUser':          create_credentials,
            'createdAt':          now,
            'updatedAt':          now,
        }
        if create_credentials:
            response_body['cognitoSub']    = cognito_sub
            response_body['cognitoStatus'] = cognito_status
            response_body['email']         = body['email'].strip().lower()
            response_body['note']          = f'Welcome email with temporary password sent to {body["email"].strip().lower()}'

        return respond(201, response_body)

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to create employee'})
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
        raise PermissionError('Access denied: Admin only')
    return workshop_id, user_sub
```

---

---

## fn-Payroll-UpdateEmployee
**PUT /payroll/employees/{employeeId}**

> Update name, role, or monthlySalary of an existing employee.
> Blocked if employee is suspended.
> **Writes an audit record (`EMPAUDIT#`) BEFORE saving** — full history is preserved.
> Salary rule: always uses current salary at time of payroll calculation (Option A).

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        emp_id = event['pathParameters']['employeeId']

        # Fetch existing employee — needed for audit snapshot
        resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
        )
        if 'Item' not in resp:
            return respond(404, {'message': 'Employee not found', 'code': 'EMPLOYEE_NOT_FOUND'})

        employee = resp['Item']
        if employee.get('suspended', False):
            return respond(422, {
                'message': 'Employee is currently suspended.',
                'code': 'EMPLOYEE_SUSPENDED'
            })

        body   = json.loads(event.get('body', '{}'))
        errors = {}

        update_expr = []
        expr_values = {}
        expr_names  = {}
        old_values  = {}   # snapshot of fields BEFORE change
        new_values  = {}   # snapshot of fields AFTER change

        if 'name' in body:
            if not body['name'].strip():
                errors['name'] = ['name cannot be empty']
            else:
                new_name = body['name'].strip()
                if new_name != employee.get('name', ''):
                    old_values['name'] = employee.get('name', '')
                    new_values['name'] = new_name
                update_expr.append('#nm = :nm')
                expr_names['#nm']  = 'name'
                expr_values[':nm'] = new_name

        if 'role' in body:
            if not body['role'].strip():
                errors['role'] = ['role cannot be empty']
            else:
                new_role = body['role'].strip()
                if new_role != employee.get('role', ''):
                    old_values['role'] = employee.get('role', '')
                    new_values['role'] = new_role
                update_expr.append('role = :role')
                expr_values[':role'] = new_role

        if 'monthlySalary' in body:
            try:
                salary = float(body['monthlySalary'])
                if salary <= 0:
                    errors['monthlySalary'] = ['monthlySalary must be greater than 0']
                else:
                    old_sal = float(employee.get('monthly_salary', 0))
                    if salary != old_sal:
                        old_values['monthlySalary'] = Decimal(str(old_sal))
                        new_values['monthlySalary'] = Decimal(str(salary))
                    update_expr.append('monthly_salary = :sal')
                    expr_values[':sal'] = Decimal(str(salary))
            except (ValueError, TypeError):
                errors['monthlySalary'] = ['monthlySalary must be a valid number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        if not update_expr:
            return respond(400, {'message': 'No fields to update', 'code': 'NO_FIELDS'})

        now = datetime.now(timezone.utc).isoformat()

        # ── Write audit record BEFORE updating the main record ──────────────
        # Only write if something actually changed
        if old_values:
            payroll_table.put_item(Item={
                'PK':          f'WORKSHOP#{workshop_id}',
                'SK':          f'EMPAUDIT#{emp_id}#{now}',
                'GSI1_PK':     f'WORKSHOP#{workshop_id}',
                'GSI1_SK':     f'EMPAUDIT#{emp_id}',
                'entity_type': 'EMPLOYEE_AUDIT',
                'employee_id': emp_id,
                'changed_by':  user_sub,
                'changed_at':  now,
                'old_values':  old_values,
                'new_values':  new_values,
            })
        # ─────────────────────────────────────────────────────────────────────

        update_expr.append('updated_at = :ua')
        expr_values[':ua'] = now

        update_kwargs = {
            'Key': {'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'},
            'UpdateExpression': 'SET ' + ', '.join(update_expr),
            'ExpressionAttributeValues': expr_values,
            'ReturnValues': 'ALL_NEW',
        }
        if expr_names:
            update_kwargs['ExpressionAttributeNames'] = expr_names

        result  = payroll_table.update_item(**update_kwargs)
        updated = result.get('Attributes', {})

        return respond(200, {
            'employeeId':    emp_id,
            'name':          updated.get('name', ''),
            'role':          updated.get('role', ''),
            'monthlySalary': float(updated.get('monthly_salary', 0)),
            'suspended':     updated.get('suspended', False),
            'updatedAt':     now,
            'auditWritten':  bool(old_values),  # true if anything actually changed
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to update employee'})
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

## fn-Payroll-ToggleSuspension
**PATCH /payroll/employees/{employeeId}/suspension**

> Toggle suspension on/off.
> Suspended employees cannot have attendance, advances, or extra payments recorded.

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        emp_id = event['pathParameters']['employeeId']

        body      = json.loads(event.get('body', '{}'))
        suspended = body.get('suspended')

        if suspended is None or not isinstance(suspended, bool):
            return respond(400, {
                'message': 'suspended (boolean) is required',
                'code': 'VALIDATION_ERROR'
            })

        # Verify employee exists in this workshop
        emp_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(404, {'message': 'Employee not found', 'code': 'EMPLOYEE_NOT_FOUND'})

        now = datetime.now(timezone.utc).isoformat()
        payroll_table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'},
            UpdateExpression='SET suspended = :s, updated_at = :ua',
            ExpressionAttributeValues={':s': suspended, ':ua': now}
        )

        status_label = 'Suspended' if suspended else 'Active'
        status_class = 'bg-rose-500' if suspended else 'bg-emerald-500'

        return respond(200, {
            'employeeId':  emp_id,
            'suspended':   suspended,
            'status':      status_label,
            'statusClass': status_class,
            'updatedAt':   now,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to update suspension status'})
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

## fn-Payroll-DeleteEmployee
**DELETE /payroll/employees/{employeeId}**

> Hard delete the employee record.
> Blocked with 409 if the employee has any payroll history (attendance / advances / extra payments).

```python
import boto3
import os
import json
from decimal import Decimal
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, _ = get_claims_and_validate(event)

        emp_id = event['pathParameters']['employeeId']

        # Verify employee exists
        emp_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(404, {'message': 'Employee not found', 'code': 'EMPLOYEE_NOT_FOUND'})

        # Check for payroll history using GSI2 (EMPLOYEE#<empId> as GSI2_PK)
        history = payroll_table.query(
            IndexName='GSI2',
            KeyConditionExpression=Key('GSI2_PK').eq(f'EMPLOYEE#{emp_id}'),
            Limit=1
        )
        if history.get('Items'):
            return respond(409, {
                'message': 'Cannot delete employee with payroll history. Suspend them instead.',
                'code': 'EMPLOYEE_HAS_RECORDS'
            })

        payroll_table.delete_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
        )

        return respond(204, {})

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to delete employee'})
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

## fn-Payroll-BulkMarkAttendance
**POST /payroll/attendance**

> Bulk upsert — marks attendance for multiple employees on a single date.
> Admin can use any past or present date (backdating allowed).
> Blocked with 409 if the payroll cycle for that month is FINALIZED.
> Blocked with 422 if any employee is suspended.

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS     = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}
VALID_STATUS = {'Present', 'Half Day', 'Leave'}

def lambda_handler(event, context):
    try:
        workshop_id, user_sub = get_claims_and_validate(event)

        body = json.loads(event.get('body', '{}'))

        att_date   = body.get('date', '')
        attendance = body.get('attendance', [])

        if not att_date:
            return respond(400, {'message': 'date is required (YYYY-MM-DD)', 'code': 'MISSING_DATE'})

        try:
            datetime.strptime(att_date, '%Y-%m-%d')
        except ValueError:
            return respond(400, {'message': 'Invalid date format. Use YYYY-MM-DD', 'code': 'INVALID_DATE'})

        if not attendance or not isinstance(attendance, list):
            return respond(400, {'message': 'attendance array is required and must not be empty', 'code': 'VALIDATION_ERROR'})

        month = att_date[:7]

        # Check cycle is not FINALIZED
        cycle_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'PAYROLLCYCLE#{month}'}
        )
        if 'Item' in cycle_resp and cycle_resp['Item'].get('status') == 'FINALIZED':
            return respond(409, {
                'message': 'Payroll is finalized for this month. Attendance cannot be changed.',
                'code': 'CYCLE_FINALIZED'
            })

        now     = datetime.now(timezone.utc).isoformat()
        saved   = []
        skipped = []

        for record in attendance:
            emp_id = record.get('employeeId', '')
            status = record.get('status', '')

            if not emp_id or status not in VALID_STATUS:
                skipped.append({'employeeId': emp_id, 'reason': f'Invalid status or missing employeeId'})
                continue

            # Check employee exists and is not suspended
            emp_resp = payroll_table.get_item(
                Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
            )
            if 'Item' not in emp_resp:
                skipped.append({'employeeId': emp_id, 'reason': 'Employee not found'})
                continue

            if emp_resp['Item'].get('suspended', False):
                skipped.append({'employeeId': emp_id, 'reason': 'Employee is currently suspended'})
                continue

            emp_name = emp_resp['Item'].get('name', '')

            payroll_table.put_item(Item={
                'PK':              f'WORKSHOP#{workshop_id}',
                'SK':              f'ATTENDANCE#{att_date}#{emp_id}',
                'GSI1_PK':         f'WORKSHOP#{workshop_id}',
                'GSI1_SK':         f'ATTENDANCE#{month}',
                'GSI2_PK':         f'EMPLOYEE#{emp_id}',
                'GSI2_SK':         f'ATTENDANCE#{att_date}',
                'entity_type':     'ATTENDANCE',
                'employee_id':     emp_id,
                'employee_name':   emp_name,
                'attendance_date': att_date,
                'month':           month,
                'status':          status,
                'marked_by':       user_sub,
                'created_at':      now,
                'updated_at':      now,
            })
            saved.append({'employeeId': emp_id, 'status': status})

        return respond(200, {
            'message':  f'{len(saved)} attendance record(s) saved',
            'date':     att_date,
            'saved':    saved,
            'skipped':  skipped,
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

## fn-Payroll-Summary
**GET /payroll/summary?month=2026-05**

> Returns payroll aggregates + per-employee net payable for the billing month.
> Employees fetched from PayrollData (EMPLOYEE# entities).

```python
import boto3
import os
import json
from decimal import Decimal
import calendar
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, _ = get_claims_and_validate(event)

        params = event.get('queryStringParameters') or {}
        month  = params.get('month', '')

        if not month:
            return respond(400, {'message': 'month is required (YYYY-MM)', 'code': 'MISSING_MONTH'})

        try:
            datetime.strptime(month, '%Y-%m')
        except ValueError:
            return respond(400, {'message': 'Invalid month format. Use YYYY-MM', 'code': 'INVALID_MONTH'})

        year, mon  = map(int, month.split('-'))
        total_days = calendar.monthrange(year, mon)[1]

        # Fetch all payroll employees from PayrollData
        emp_resp  = payroll_table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('EMPLOYEE#')
        )
        employees = [e for e in emp_resp.get('Items', []) if not e.get('suspended', False)]

        # Fetch all payroll data for the month
        all_att = _query_gsi1(workshop_id, f'ATTENDANCE#{month}')
        all_adv = _query_gsi1(workshop_id, f'ADVANCE#{month}')
        all_ext = _query_gsi1(workshop_id, f'EXTRAPAY#{month}')

        total_advances    = 0
        total_extra       = 0
        total_net_payable = 0
        summaries         = []

        for emp in employees:
            emp_id = emp['employee_id']
            salary = float(emp.get('monthly_salary', 0))

            att_map      = {i['attendance_date']: i['status']
                            for i in all_att if i.get('employee_id') == emp_id}
            present_days = sum(1 for s in att_map.values() if s == 'Present')
            half_days    = sum(1 for s in att_map.values() if s == 'Half Day')
            payable_days = present_days + (half_days * 0.5)

            advance_paid = sum(float(i['amount']) for i in all_adv if i.get('employee_id') == emp_id)
            extra_paid   = sum(float(i['amount']) for i in all_ext if i.get('employee_id') == emp_id)

            net_payable = round(max(salary - advance_paid + extra_paid, 0), 2)

            total_advances    += advance_paid
            total_extra       += extra_paid
            total_net_payable += net_payable

            summaries.append({
                'employeeId':    emp_id,
                'name':          emp.get('name', ''),
                'monthlySalary': salary,
                'presentDays':   present_days,
                'payableDays':   payable_days,
                'advancePaid':   round(advance_paid, 2),
                'extraPaid':     round(extra_paid, 2),
                'netPayable':    net_payable,
            })

        return respond(200, {
            'billingMonth':        month,
            'totalEmployeesCount': len(employees),
            'totalAdvancesPaid':   round(total_advances, 2),
            'totalExtraPaid':      round(total_extra, 2),
            'totalNetPayable':     round(total_net_payable, 2),
            'employeeSummaries':   summaries,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch payroll summary'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def _query_gsi1(workshop_id, sk_prefix):
    resp = payroll_table.query(
        IndexName='GSI1',
        KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                               Key('GSI1_SK').begins_with(sk_prefix)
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

## fn-Payroll-EmployeeHistory
**GET /payroll/employees/{employeeId}/history**

> Returns the full audit trail for an employee — every field change ever made.
> Each record shows: what changed, old value, new value, who changed it, when.
> Sorted newest-first.
> Salary rule: always use CURRENT salary for payroll calculation (Option A).

```python
import boto3
import os
import json
from decimal import Decimal
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb      = boto3.resource('dynamodb', region_name=os.environ['REGION'])
payroll_table = dynamodb.Table(os.environ['PAYROLL_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        workshop_id, _ = get_claims_and_validate(event)

        emp_id = event['pathParameters']['employeeId']

        # Verify employee exists first
        emp_resp = payroll_table.get_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'EMPLOYEE#{emp_id}'}
        )
        if 'Item' not in emp_resp:
            return respond(404, {'message': 'Employee not found', 'code': 'EMPLOYEE_NOT_FOUND'})

        current = emp_resp['Item']

        # Fetch all audit records from GSI1
        # GSI1_SK = EMPAUDIT#<empId>  — all audits for this employee
        audit_resp = payroll_table.query(
            IndexName='GSI1',
            KeyConditionExpression=Key('GSI1_PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('GSI1_SK').begins_with(f'EMPAUDIT#{emp_id}'),
            ScanIndexForward=False  # newest first
        )
        audit_records = audit_resp.get('Items', [])

        history = [
            {
                'changedAt':  r.get('changed_at', ''),
                'changedBy':  r.get('changed_by', ''),
                'oldValues':  r.get('old_values', {}),
                'newValues':  r.get('new_values', {}),
            }
            for r in audit_records
        ]

        return respond(200, {
            'employeeId':     emp_id,
            'name':           current.get('name', ''),
            'role':           current.get('role', ''),
            'monthlySalary':  float(current.get('monthly_salary', 0)),
            'suspended':      current.get('suspended', False),
            'createdAt':      current.get('created_at', ''),
            'updatedAt':      current.get('updated_at', ''),
            'totalChanges':   len(history),
            'history':        history,
        })

    except PermissionError as e:
        return respond(403, {'message': str(e), 'code': 'FORBIDDEN'})
    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch employee history'})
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
