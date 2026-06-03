# MODULE 8: Admin Create User — Complete Setup Guide
## How Employee Accounts Are Created | Cognito + DynamoDB Flow

> **Region:** `ap-south-2`
> **Function Name:** `fn-AdminCreateUser`
> **Table:** `MotoCultData`

> [!IMPORTANT]
> **Promotion Feature — Coming Soon (Phase 2)**
> This module will be updated to support a `payrollEmployeeId` optional field.
> When provided, instead of creating a new payroll record, the Lambda will **link** the new
> Cognito app user to an existing `EMPLOYEE#` record in `PayrollData` — preserving all
> payroll history when a payroll-only employee is promoted to an app user.
> See [Master Blueprint](file:///d:/Standalone%20Project/Garage/docs/00_Master_Blueprint.md) — Employee Lifecycle section for the full design.

---

# PART 1: The Big Question — Why Cognito?

## Without Cognito — What Would Happen?

If you didn't use Cognito, you would have to build:
- ❌ Your own login page with username/password storage
- ❌ Your own password hashing (bcrypt, etc.)
- ❌ Your own JWT token generation and validation
- ❌ Your own password reset flow
- ❌ Your own session management
- ❌ Your own security — if done wrong, gets hacked

**This is thousands of lines of code and a massive security risk.**

## With Cognito — What You Get for Free

- ✅ Secure password storage (AWS manages it, you never see it)
- ✅ JWT tokens that API Gateway validates automatically
- ✅ Temporary password + force-change on first login
- ✅ Password reset via email (built-in)
- ✅ Brute-force protection built in
- ✅ MFA support if you ever need it

> **Cognito IS the employee credentials system. There is no alternative.**

---

# PART 2: How Employee Creation Works — Step by Step

## The Full Flow (Read This Carefully)

```
ADMIN (logged in to the app)
    │
    │  Fills in: Name, Email, Role, Workshop
    │  Clicks "Create Employee"
    ▼
Angular App  →  POST /admin/users  →  API Gateway
                                          │
                                          │  Validates Admin's JWT token
                                          ▼
                                    fn-AdminCreateUser (Lambda)
                                          │
                              ┌───────────┴──────────────┐
                              │                          │
                              ▼                          ▼
                        Cognito                    MotoCultData
                   Creates user account          Writes USER# record
                   Generates temp password       (name, role, workshop)
                   Sends email to employee
                              │
                              ▼
                    Employee receives email:
                    "Your temp password is: Welcome@1234!"
                              │
                              ▼
                    Employee logs in for first time
                              │
                              ▼
                    Cognito forces password change
                              │
                              ▼
                    Employee sets their own password
                              │
                              ▼
                    ✅ Employee is fully active
```

---

## What the Employee Receives

When Admin creates an employee, the employee gets an email like this:

```
From: noreply@verificationemail.com
To: ravi@themotocult.com

Your account has been created for The Moto Cult garage app.

Username:          ravi@themotocult.com
Temporary Password: Welcome@1234!

Please login and change your password immediately.
Login URL: https://your-app.com/login
```

> **Note:** The email content can be customized in Cognito → User Pool → Messaging.

---

## Two Things Happen When Admin Creates an Employee (Current Phase)

| # | Where | What |
|---|---|---|
| 1 | **Cognito** | User account created with temp password — this is the LOGIN credential |
| 2 | **MotoCultData** | `USER#<cognitoSub>` record written — stores name, role, workshop, `payroll_employee_id` |

Both must happen. If only Cognito is created but DynamoDB fails, the employee can log in but the app won't know their role or workshop.

> [!NOTE]
> **Phase 2 Addition:** A 3rd step will be added — when `payrollEmployeeId` is passed in the request,
> the Lambda will also update `EMPLOYEE#<id>` in `PayrollData` to set `cognito_sub = <new sub>`,
> linking the app account to the existing payroll history.

---

# PART 3: The Lambda Function — `fn-AdminCreateUser`

## Create the Function

1. AWS Console → **Lambda** → **Create function**
2. Settings:

   | Field | Value |
   |---|---|
   | Function name | `fn-AdminCreateUser` |
   | Runtime | Python 3.12 |
   | Architecture | x86_64 |
   | Permissions | Use existing role → `gms-lambda-execution-role` |

3. Click **Create function**

---

## Environment Variables

Go to **Configuration** → **Environment variables** → **Edit** → Add:

| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |
| `COGNITO_USER_POOL_ID` | `ap-south-2_XXXXXXXXX` *(your actual pool ID)* |

---

## The Code

Paste this into the Lambda code editor and click **Deploy**:

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

cognito  = boto3.client('cognito-idp', region_name=os.environ['REGION'])
dynamodb = boto3.resource('dynamodb',  region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']

# Roles are fetched from DynamoDB at runtime (not hardcoded).
# Seed roles first — see PART 10: Roles Setup.

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        # ── Step 1: Verify Admin ─────────────────────────────────────────────
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims.get('custom:workshop_id', '')
        caller_role = claims.get('custom:role', '')
        caller_sub  = claims.get('sub', '')

        if not workshop_id:
            return respond(403, {'message': 'workshop_id missing from token', 'code': 'FORBIDDEN'})
        if caller_role.lower() != 'admin':
            return respond(403, {'message': 'Only Admin can create users', 'code': 'FORBIDDEN'})

        # ── Step 2: Parse body ───────────────────────────────────────────────
        body   = json.loads(event.get('body', '{}'))
        errors = {}

        # createCredentials toggle:
        #   true  (default) → Cognito account created + welcome email sent to employee
        #   false           → Cognito account created silently, NO email sent
        #                     Admin shares credentials manually
        create_credentials = bool(body.get('createCredentials', True))

        # ── Step 3: Validate required fields ────────────────────────────────
        if not body.get('email', '').strip():
            errors['email'] = ['email is required']
        if not body.get('name', '').strip():
            errors['name']  = ['name is required']
        if not body.get('role', '').strip():
            errors['role']  = ['role is required']
        if not body.get('monthlySalary'):
            errors['monthlySalary'] = ['monthlySalary is required']
        else:
            try:
                salary = float(body['monthlySalary'])
                if salary <= 0:
                    errors['monthlySalary'] = ['monthlySalary must be greater than 0']
            except (ValueError, TypeError):
                errors['monthlySalary'] = ['monthlySalary must be a number']

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        # ── Step 4: Validate role from DynamoDB ──────────────────────────────
        role_name = body['role'].strip()
        role_item_resp = table.get_item(Key={'PK': 'ROLES', 'SK': f'ROLE#{role_name}'})
        if 'Item' not in role_item_resp:
            return respond(400, {
                'message': f'Invalid role: "{role_name}". Call GET /admin/roles to see valid roles.',
                'code':    'INVALID_ROLE'
            })
        role_item = role_item_resp['Item']

        # Staff role cannot log in — they go through POST /payroll/employees
        if not role_item.get('can_login', True):
            return respond(422, {
                'message': f'Role "{role_name}" does not support app login. Use POST /payroll/employees for Staff members.',
                'code':    'ROLE_CANNOT_LOGIN'
            })

        email         = body['email'].strip().lower()
        name          = body['name'].strip()
        monthly_salary = Decimal(str(body['monthlySalary']))
        mobile_no     = body.get('mobileNo', '')
        # Custom password optional — defaults to Welcome@1234!
        password      = body.get('password', 'Welcome@1234!').strip() or 'Welcome@1234!'

        # ── Step 5: Create user in Cognito ───────────────────────────────────
        try:
            cognito_kwargs = {
                'UserPoolId':        USER_POOL_ID,
                'Username':          email,
                'TemporaryPassword': password,
                'UserAttributes': [
                    {'Name': 'email',              'Value': email},
                    {'Name': 'name',               'Value': name},
                    {'Name': 'email_verified',     'Value': 'true'},
                    {'Name': 'custom:workshop_id', 'Value': workshop_id},
                    {'Name': 'custom:role',        'Value': role_name},
                ]
            }
            if create_credentials:
                cognito_kwargs['DesiredDeliveryMediums'] = ['EMAIL']   # Send welcome email
            else:
                cognito_kwargs['MessageAction'] = 'SUPPRESS'            # Silent — no email

            cog_resp       = cognito.admin_create_user(**cognito_kwargs)
            cognito_user   = cog_resp['User']
            cognito_sub    = next((a['Value'] for a in cognito_user['Attributes'] if a['Name'] == 'sub'), None)
            cognito_status = cognito_user['UserStatus']

        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'UsernameExistsException':
                return respond(409, {'message': f'An account with email {email} already exists', 'code': 'USER_ALREADY_EXISTS'})
            if error_code == 'InvalidPasswordException':
                return respond(400, {'message': 'Password does not meet Cognito policy requirements', 'code': 'INVALID_PASSWORD'})
            print(f'Cognito error: {e}')
            return respond(500, {'message': 'Failed to create user in Cognito', 'code': 'COGNITO_ERROR'})

        # ── Step 6: Write USER# to DynamoDB ─────────────────────────────────
        now = datetime.now(timezone.utc).isoformat()
        try:
            table.put_item(Item={
                'PK':             f'WORKSHOP#{workshop_id}',
                'SK':             f'USER#{cognito_sub}',
                'GSI1_PK':        f'USER#{cognito_sub}',
                'GSI1_SK':        '#PROFILE',
                'entity_type':    'USER',
                'cognito_sub':    cognito_sub,
                'email':          email,
                'name':           name,
                'role':           role_name,
                'workshop_id':    workshop_id,
                'monthly_salary': monthly_salary,
                'mobile_no':      mobile_no,
                'status':         'Active',
                'created_by':     caller_sub,
                'created_at':     now,
                'updated_at':     now,
            })
        except ClientError as e:
            # Rollback Cognito if DynamoDB fails
            print(f'DynamoDB write failed: {e}. Rolling back Cognito.')
            try:
                cognito.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
            except Exception as rb_err:
                print(f'Rollback failed: {rb_err}')
            return respond(500, {'message': 'Failed to save user profile. Please try again.', 'code': 'DB_ERROR'})

        # ── Step 7: Return success ───────────────────────────────────────────
        return respond(201, {
            'message':          'Employee created successfully',
            'employeeId':        cognito_sub,
            'email':             email,
            'name':              name,
            'role':              role_name,
            'monthlySalary':     float(body['monthlySalary']),
            'workshopId':        workshop_id,
            'cognitoStatus':     cognito_status,
            'credentialsSent':   create_credentials,
            'createdAt':         now,
            'note':              f'Welcome email sent to {email}' if create_credentials else 'No email sent. Share credentials manually with the employee.',
        })

    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {
        'statusCode': status_code,
        'headers':    HEADERS,
        'body':       json.dumps(body, default=str),
    }
```


---



# PART 4: What Happens Behind the Scenes

## When Admin Submits the Form

```
Admin sends:
{
  "email":         "ravi@themotocult.com",
  "name":          "Ravi Kumar",
  "role":          "Technician",
  "monthlySalary": 15000,
  "mobileNo":      "9876543210"
}
```

## Lambda Does These 4 Things in Order

```
Step 1 — Verify Admin's token
         → Reads custom:role from JWT → must be "Admin"
         → If not Admin → returns 403 immediately

Step 2 — Validate the request body
         → email, name, role, monthlySalary all present?
         → role must be Admin/ServiceAdvisor/Technician/Receptionist
         → salary must be > 0
         → If invalid → returns 400 with field-level errors

Step 3 — Create in Cognito
         → Calls AWS Cognito admin_create_user API
         → Cognito creates account with email as username
         → Temporary password = Welcome@1234!
         → Sends welcome email to ravi@themotocult.com
         → Cognito status = FORCE_CHANGE_PASSWORD

Step 4 — Save to DynamoDB
         → Writes USER# record with name, role, salary, workshop
         → If this fails → ROLLS BACK the Cognito user (very important)

Step 5 — Returns success with employee details
```

## The Response Admin Gets

```json
{
  "message":       "Employee created successfully",
  "employeeId":    "a1b2c3d4-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":         "ravi@themotocult.com",
  "name":          "Ravi Kumar",
  "role":          "Technician",
  "monthlySalary": 15000,
  "workshopId":    "WS001",
  "cognitoStatus": "FORCE_CHANGE_PASSWORD",
  "note":          "A welcome email with temporary password has been sent to ravi@themotocult.com"
}
```

---

# PART 5: What the Employee Experiences

```
Day 1:
Employee gets email →  Username: ravi@themotocult.com
                        Password: Welcome@1234!

Employee opens app → Logs in with temp password
                   → App shows "Change Password" screen (forced by Cognito)
                   → Employee sets new password: "MySecret@789!"
                   → ✅ Employee is now fully logged in

From Day 2 onwards:
Employee logs in with their own password every time.
If forgotten → clicks "Forgot Password" → gets reset email from Cognito.
```

---

# PART 6: Error Scenarios

| Situation | What Happens |
|---|---|
| Admin tries to create user (not Admin role) | `403` — Only Admin can create users |
| Email already exists in Cognito | `409` — Account with this email already exists |
| Missing required fields | `400` — Lists exactly which fields are missing |
| Salary = 0 or negative | `400` — monthlySalary must be greater than 0 |
| Cognito created but DynamoDB fails | Lambda **rolls back** the Cognito user → `500` — Try again |
| Invalid role value | `400` — Must be one of: [Admin, ServiceAdvisor, Technician, Receptionist] |

---

# PART 7: API Gateway Setup

## Route to Create

| Field | Value |
|---|---|
| Resource | `/admin/users` |
| Method | `POST` |
| Lambda | `fn-AdminCreateUser` |
| Authorization | `CognitoAuthorizer` |

## Request Body Schema

```json
{
  "email":         "ravi@themotocult.com",
  "name":          "Ravi Kumar",
  "role":          "Technician",
  "monthlySalary": 15000,
  "mobileNo":      "9876543210"
}
```

---

# PART 8: Test in Lambda Console

Go to Lambda → `fn-AdminCreateUser` → **Test** tab → Create event:

```json
{
  "requestContext": {
    "authorizer": {
      "claims": {
        "sub":                 "admin-cognito-sub",
        "custom:workshop_id":  "WS001",
        "custom:role":         "Admin"
      }
    }
  },
  "queryStringParameters": null,
  "pathParameters":        null,
  "body": "{\"email\": \"ravi@themotocult.com\", \"name\": \"Ravi Kumar\", \"role\": \"Technician\", \"monthlySalary\": 15000, \"mobileNo\": \"9876543210\"}"
}
```

**Expected result:**
```json
{
  "statusCode": 201,
  "body": {
    "message":       "Employee created successfully",
    "email":         "ravi@themotocult.com",
    "cognitoStatus": "FORCE_CHANGE_PASSWORD"
  }
}
```

**Then verify:**
1. AWS Console → **Cognito** → `GarageUserPool` → **Users** → `ravi@themotocult.com` should appear with status `FORCE_CHANGE_PASSWORD` ✅
2. AWS Console → **DynamoDB** → `MotoCultData` → Explore items → Filter `PK = WORKSHOP#WS001` → Look for `SK = USER#<sub>` ✅

---

# PART 9: Summary — Cognito vs DynamoDB Roles

| | Cognito | DynamoDB (MotoCultData) |
|---|---|---|
| **Stores** | Email, password (hashed), custom attributes | Name, role, salary, mobile, workshop |
| **Used for** | Logging in, JWT token generation | App features, payroll, role checks |
| **Who manages it** | AWS (fully managed) | Your Lambda functions |
| **Can you see the password?** | ❌ Never — AWS only | ❌ Password not stored here |
| **What's the employee ID?** | `sub` (UUID from Cognito) | `SK = USER#<sub>` (same ID used as key) |

> **The `sub` (Cognito's unique user ID) is the bridge** — it's stored in both Cognito AND DynamoDB, linking the login account to the profile.

---

# PART 10: Roles Setup (Dynamic Roles from DynamoDB)

## Why Dynamic Roles?

Roles are stored in `MotoCultData` table as `ROLE#` records.
- ✅ Add a new role anytime — zero code changes, zero redeployment
- ✅ Frontend calls `GET /admin/roles` to populate role dropdowns automatically
- ✅ Lambda validates against the same DB record — always in sync

---

## Role Data Structure

| Attribute | Value | Notes |
|---|---|---|
| PK | `ROLES` | Global — not per workshop |
| SK | `ROLE#Admin` | e.g. `ROLE#HR`, `ROLE#ServiceAdvisor` |
| role_name | `Admin` | Exact string used in JWT `custom:role` |
| can_login | `true` / `false` | **false = Staff (payroll-only, no app access)** |
| description | String | Shown in frontend role guide |
| color | String | e.g. `red`, `blue`, `green` |

---

## Seed Script — Run Once in AWS Lambda Console

Go to **Lambda → Create a one-time test function** OR run this from the AWS CLI.
Paste into the Lambda test event body and run once to seed all roles:

```python
import boto3
from datetime import datetime, timezone

dynamodb = boto3.resource('dynamodb', region_name='ap-south-2')
table    = dynamodb.Table('MotoCultData')   # <-- your table name

roles = [
    {
        'role_name':   'Staff',
        'can_login':   False,   # Payroll-only. No app credentials.
        'description': 'Default role. No login credentials to the platform.',
        'color':       'gray',
        'sort_order':  1,
    },
    {
        'role_name':   'ServiceAdvisor',
        'can_login':   True,
        'description': 'Can only create new Job Cards.',
        'color':       'blue',
        'sort_order':  2,
    },
    {
        'role_name':   'ServiceManager',
        'can_login':   True,
        'description': 'Can create and edit Job Cards, add spare parts, and handle billing.',
        'color':       'green',
        'sort_order':  3,
    },
    {
        'role_name':   'HR',
        'can_login':   True,
        'description': 'Can manage payroll, mark attendance, and record advances.',
        'color':       'purple',
        'sort_order':  4,
    },
    {
        'role_name':   'Admin',
        'can_login':   True,
        'description': 'All permissions plus add employees, edit details, suspend or remove employees.',
        'color':       'red',
        'sort_order':  5,
    },
]

now = datetime.now(timezone.utc).isoformat()
for role in roles:
    table.put_item(Item={
        'PK':          'ROLES',
        'SK':          f"ROLE#{role['role_name']}",
        'role_name':   role['role_name'],
        'can_login':   role['can_login'],
        'description': role['description'],
        'color':       role['color'],
        'sort_order':  role['sort_order'],
        'created_at':  now,
    })
    print(f"Seeded: {role['role_name']}")

print('All roles seeded successfully.')
```

> **How to run:** Go to Lambda → your `fn-AdminCreateUser` → **Test** tab → paste above as a standalone script in a new test Lambda or run it locally with your AWS credentials.

---

## fn-Admin-GetRoles
**GET /admin/roles**

> Returns the full list of roles from DynamoDB.
> Frontend uses this to populate role dropdowns dynamically.
> Admin-only endpoint.

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        user_role   = claims.get('custom:role', '')
        workshop_id = claims.get('custom:workshop_id', '')

        if not workshop_id:
            return respond(403, {'message': 'workshop_id missing from token', 'code': 'FORBIDDEN'})
        if user_role.lower() != 'admin':
            return respond(403, {'message': 'Only Admin can view roles', 'code': 'FORBIDDEN'})

        resp  = table.query(
            KeyConditionExpression=Key('PK').eq('ROLES') & Key('SK').begins_with('ROLE#')
        )
        items = resp.get('Items', [])

        # Sort by sort_order for consistent UI ordering
        items.sort(key=lambda x: x.get('sort_order', 99))

        roles = [
            {
                'roleName':    r['role_name'],
                'canLogin':    r.get('can_login', True),
                'description': r.get('description', ''),
                'color':       r.get('color', 'gray'),
            }
            for r in items
        ]

        return respond(200, {'roles': roles, 'count': len(roles)})

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return respond(500, {'message': 'Failed to fetch roles'})
    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})


def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}
```

**Expected Response:**
```json
{
  "roles": [
    { "roleName": "Staff",          "canLogin": false, "color": "gray",   "description": "Default role. No login credentials to the platform." },
    { "roleName": "ServiceAdvisor", "canLogin": true,  "color": "blue",   "description": "Can only create new Job Cards." },
    { "roleName": "ServiceManager", "canLogin": true,  "color": "green",  "description": "Can create and edit Job Cards, add spare parts, and handle billing." },
    { "roleName": "HR",             "canLogin": true,  "color": "purple", "description": "Can manage payroll, mark attendance, and record advances." },
    { "roleName": "Admin",          "canLogin": true,  "color": "red",    "description": "All permissions plus add employees, edit details, suspend or remove employees." }
  ],
  "count": 5
}
```

---

# PART 11: Manage App Users (Disable / Delete)

When an employee leaves the company, you need to revoke their app access.

### 1. fn-Admin-ToggleUserStatus
**PATCH /admin/users/{userId}/status**

> Toggles an employee's access (Active / Inactive).
> This is safer than deleting, as it preserves their history (job cards, payroll).
> Disabling them in Cognito instantly blocks them from logging in.

```python
import boto3
import os
import json
from datetime import datetime, timezone
from botocore.exceptions import ClientError

cognito  = boto3.client('cognito-idp', region_name=os.environ['REGION'])
dynamodb = boto3.resource('dynamodb',  region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']
HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims.get('custom:workshop_id', '')
        user_role   = claims.get('custom:role', '')
        
        if not workshop_id:
            return respond(403, {'message': 'workshop_id missing from token'})
        if user_role.lower() != 'admin':
            return respond(403, {'message': 'Access denied: Admin only'})

        user_id = event['pathParameters']['userId']
        body    = json.loads(event.get('body', '{}'))
        
        new_status = body.get('status')
        if new_status not in ['Active', 'Inactive']:
            return respond(400, {'message': 'status must be Active or Inactive'})

        # 1. Fetch user from DynamoDB to get their email (username in Cognito)
        resp = table.get_item(Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'})
        if 'Item' not in resp:
            return respond(404, {'message': 'User not found'})
            
        email = resp['Item'].get('email')
        if not email:
            return respond(400, {'message': 'User has no email associated'})

        # 2. Update Cognito Status
        try:
            if new_status == 'Inactive':
                cognito.admin_disable_user(UserPoolId=USER_POOL_ID, Username=email)
            else:
                cognito.admin_enable_user(UserPoolId=USER_POOL_ID, Username=email)
        except ClientError as e:
            print(f"Cognito Error: {e}")
            return respond(500, {'message': 'Failed to update user login access in Cognito'})

        # 3. Update DynamoDB Status
        now = datetime.now(timezone.utc).isoformat()
        table.update_item(
            Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'},
            UpdateExpression="SET #st = :s, updated_at = :u",
            ExpressionAttributeNames={'#st': 'status'},
            ExpressionAttributeValues={':s': new_status, ':u': now}
        )

        return respond(200, {
            'userId': user_id,
            'email':  email,
            'status': new_status,
            'message': f'User successfully marked as {new_status}'
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'message': 'Internal server error'})

def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}
```

---

### 2. fn-Admin-DeleteUser
**DELETE /admin/users/{userId}**

> **Warning:** This permanently deletes the user's login and profile.
> Only use this if the user was created by mistake. If they have job cards or history, you should use the `PATCH` suspend API instead!

```python
import boto3
import os
import json
from botocore.exceptions import ClientError

cognito  = boto3.client('cognito-idp', region_name=os.environ['REGION'])
dynamodb = boto3.resource('dynamodb',  region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']
HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims.get('custom:workshop_id', '')
        user_role   = claims.get('custom:role', '')
        
        if not workshop_id:
            return respond(403, {'message': 'workshop_id missing from token'})
        if user_role.lower() != 'admin':
            return respond(403, {'message': 'Access denied: Admin only'})

        user_id = event['pathParameters']['userId']

        # 1. Fetch user to get email
        resp = table.get_item(Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'})
        if 'Item' not in resp:
            return respond(404, {'message': 'User not found'})
            
        email = resp['Item'].get('email')

        # 2. Delete from Cognito
        if email:
            try:
                cognito.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
            except ClientError as e:
                # If already deleted in Cognito, ignore the error and proceed to delete from DB
                if e.response['Error']['Code'] != 'UserNotFoundException':
                    print(f"Cognito Error: {e}")
                    return respond(500, {'message': 'Failed to delete user from Cognito'})

        # 3. Delete from DynamoDB
        table.delete_item(Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'})

        return respond(200, {
            'message': 'User deleted successfully',
            'userId':  user_id
        })

    except Exception as e:
        print(f'Error: {e}')
        return respond(500, {'message': 'Internal server error'})

def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}
```

---

### 3. fn-Admin-UpdateUser
**PUT /admin/users/{userId}**

> Update an app user's name, role, salary, or mobile number.
> Synchronizes name and role modifications to Cognito instantly.
> **Admin-only endpoint.**

```python
import boto3
import os
import json
from decimal import Decimal
from datetime import datetime, timezone
from botocore.exceptions import ClientError

cognito  = boto3.client('cognito-idp', region_name=os.environ['REGION'])
dynamodb = boto3.resource('dynamodb',  region_name=os.environ['REGION'])
table    = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']
HEADERS = {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'}

def lambda_handler(event, context):
    try:
        # ── Step 1: Verify Admin ─────────────────────────────────────────────
        claims      = event['requestContext']['authorizer']['claims']
        workshop_id = claims.get('custom:workshop_id', '')
        caller_role = claims.get('custom:role', '')

        if not workshop_id:
            return respond(403, {'message': 'workshop_id missing from token', 'code': 'FORBIDDEN'})
        if caller_role.lower() != 'admin':
            return respond(403, {'message': 'Only Admin can update users', 'code': 'FORBIDDEN'})

        # ── Step 2: Parse path and body ──────────────────────────────────────
        user_id = event['pathParameters']['userId']
        body    = json.loads(event.get('body', '{}'))
        errors  = {}

        # ── Step 3: Fetch existing user profile ──────────────────────────────
        user_resp = table.get_item(Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'})
        if 'Item' not in user_resp:
            return respond(404, {'message': 'User not found in workshop', 'code': 'USER_NOT_FOUND'})
        user_profile = user_resp['Item']
        email = user_profile.get('email', '')

        # ── Step 4: Validate update attributes ───────────────────────────────
        update_expr = []
        expr_values = {}
        expr_names  = {}
        cognito_attrs = []

        if 'name' in body:
            name = body['name'].strip()
            if not name:
                errors['name'] = ['name cannot be empty']
            else:
                update_expr.append('#nm = :nm')
                expr_names['#nm'] = 'name'
                expr_values[':nm'] = name
                cognito_attrs.append({'Name': 'name', 'Value': name})

        if 'role' in body:
            role_name = body['role'].strip()
            if not role_name:
                errors['role'] = ['role cannot be empty']
            else:
                # Validate role exists in DB
                role_resp = table.get_item(Key={'PK': 'ROLES', 'SK': f'ROLE#{role_name}'})
                if 'Item' not in role_resp:
                    errors['role'] = [f'Invalid role: {role_name}']
                else:
                    role_item = role_resp['Item']
                    if not role_item.get('can_login', True):
                        errors['role'] = [f'Role "{role_name}" does not support app login']
                    else:
                        update_expr.append('role = :role')
                        expr_values[':role'] = role_name
                        cognito_attrs.append({'Name': 'custom:role', 'Value': role_name})

        if 'monthlySalary' in body:
            try:
                salary = float(body['monthlySalary'])
                if salary <= 0:
                    errors['monthlySalary'] = ['monthlySalary must be greater than 0']
                else:
                    update_expr.append('monthly_salary = :sal')
                    expr_values[':sal'] = Decimal(str(salary))
            except (ValueError, TypeError):
                errors['monthlySalary'] = ['monthlySalary must be a valid number']

        if 'mobileNo' in body:
            mobile_no = body['mobileNo'].strip()
            update_expr.append('mobile_no = :mob')
            expr_values[':mob'] = mobile_no

        if errors:
            return respond(400, {'message': 'Validation failed', 'code': 'VALIDATION_ERROR', 'details': errors})

        if not update_expr:
            return respond(400, {'message': 'No fields provided to update', 'code': 'NO_FIELDS'})

        # ── Step 5: Update Cognito if name/role changed ──────────────────────
        if cognito_attrs and email:
            try:
                cognito.admin_update_user_attributes(
                    UserPoolId=USER_POOL_ID,
                    Username=email,
                    UserAttributes=cognito_attrs
                )
            except ClientError as e:
                print(f"Cognito Error: {e}")
                return respond(500, {'message': 'Failed to update user login attributes in Cognito', 'code': 'COGNITO_ERROR'})

        # ── Step 6: Update DynamoDB USER# profile ─────────────────────────────
        now = datetime.now(timezone.utc).isoformat()
        update_expr.append('updated_at = :ua')
        expr_values[':ua'] = now

        update_kwargs = {
            'Key': {'PK': f'WORKSHOP#{workshop_id}', 'SK': f'USER#{user_id}'},
            'UpdateExpression': 'SET ' + ', '.join(update_expr),
            'ExpressionAttributeValues': expr_values,
            'ReturnValues': 'ALL_NEW',
        }
        if expr_names:
            update_kwargs['ExpressionAttributeNames'] = expr_names

        try:
            result = table.update_item(**update_kwargs)
            updated_profile = result.get('Attributes', {})
        except ClientError as e:
            print(f"DynamoDB Error: {e}")
            return respond(500, {'message': 'Failed to update user profile in DynamoDB', 'code': 'DB_ERROR'})

        # ── Step 7: Return success ───────────────────────────────────────────
        return respond(200, {
            'message':       'User profile updated successfully',
            'userId':        user_id,
            'email':         updated_profile.get('email', ''),
            'name':          updated_profile.get('name', ''),
            'role':          updated_profile.get('role', ''),
            'monthlySalary': float(updated_profile.get('monthly_salary', 0)),
            'mobileNo':      updated_profile.get('mobile_no', ''),
            'updatedAt':     now,
        })

    except Exception as e:
        print(f'Unexpected error: {e}')
        return respond(500, {'message': 'Internal server error'})

def respond(status_code, body):
    return {'statusCode': status_code, 'headers': HEADERS, 'body': json.dumps(body, default=str)}
```

