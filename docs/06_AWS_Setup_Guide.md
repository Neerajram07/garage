# MODULE 6: Complete AWS Setup Guide
## DynamoDB + Lambda + API Gateway — Exact Steps for MotoCultData

> **Region:** `ap-south-2` (Hyderabad)
> **Table:** `MotoCultData`
> **Env var key for region:** `REGION` (NOT `AWS_REGION`)

---

## ⚠️ IMPORTANT — Before You Start

All Lambda environment variables must use `REGION` (not `AWS_REGION`).
AWS reserves `AWS_REGION` as a system variable, so we use `REGION` to avoid conflicts.

| Variable Name | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |
| `COGNITO_USER_POOL_ID` | *(your User Pool ID — set after Module 1)* |

---

---

# PART A: DynamoDB Table Creation

---

## STEP 1 — Create the `MotoCultData` Table

1. Open [AWS Console](https://console.aws.amazon.com/) → Make sure **Region = Asia Pacific (Hyderabad) `ap-south-2`** is selected in the top-right.
2. Search for **DynamoDB** → Click **Create table**.
3. Fill in:

   | Field | Value |
   |---|---|
   | Table name | `MotoCultData` |
   | Partition key | `PK` → Type: **String** |
   | Sort key | `SK` → Type: **String** |

4. Under **Table settings** → Select **Customize settings**.
5. Under **Read/write capacity** → Select **On-demand**.
6. Leave all other settings as default.
7. Click **Create table** → Wait for status to show **Active** (~30 seconds).

✅ Table created.

---

## STEP 2 — Add GSI 1

1. Click on `MotoCultData` table → Go to **Indexes** tab → Click **Create index**.
2. Fill in:

   | Field | Value |
   |---|---|
   | Partition key | `GSI1_PK` → Type: **String** |
   | Sort key | `GSI1_SK` → Type: **String** |
   | Index name | `GSI1` |
   | Attribute projections | `All` |

3. Click **Create index** → Wait for **Active** status.

---

## STEP 3 — Add GSI 2

1. Click **Create index** again.
2. Fill in:

   | Field | Value |
   |---|---|
   | Partition key | `GSI2_PK` → Type: **String** |
   | Sort key | `GSI2_SK` → Type: **String** |
   | Index name | `GSI2` |
   | Attribute projections | `All` |

3. Click **Create index** → Wait for **Active** status.

✅ Both GSIs created. Your table structure is now complete.

---

## STEP 4 — Insert the Workshop Root Record

1. In DynamoDB Console → Click `MotoCultData` → Click **Explore table items** → Click **Create item**.
2. Click the **JSON view** toggle (top right of the editor).
3. Paste the following (edit the values for The Moto Cult):

```json
{
  "PK":                {"S": "WORKSHOP#WS001"},
  "SK":                {"S": "#METADATA"},
  "entity_type":       {"S": "WORKSHOP"},
  "workshop_id":       {"S": "WS001"},
  "workshop_name":     {"S": "The Moto Cult"},
  "owner_name":        {"S": "Owner Name Here"},
  "mobile_no":         {"S": "9999999999"},
  "email":             {"S": "owner@themotocult.com"},
  "gstin":             {"S": "22AAAAA0000A1Z5"},
  "address":           {"S": "Full Address Here"},
  "logo_url":          {"S": ""},
  "subscription_plan": {"S": "Basic"},
  "created_at":        {"S": "2026-05-26T00:00:00.000Z"}
}
```

4. Click **Create item**.

✅ Workshop root record created.

---

---

# PART B: Lambda Functions Creation

---

## Lambda Setup — Common Rules for ALL Functions

- **Runtime:** Python 3.12
- **Architecture:** x86_64
- **Permissions:** Use existing role → `gms-lambda-execution-role`
- **After pasting code:** Click **Deploy**
- **Environment variables to add on every function:**

  | Key | Value |
  |---|---|
  | `REGION` | `ap-south-2` |
  | `DYNAMODB_TABLE_NAME` | `MotoCultData` |

---

## LAMBDA 1 — `fn-SyncUserToDynamo` (Cognito Post-Confirmation Trigger)

> This should already exist from Module 1. If not, create it now.

### Create:
1. Lambda → Create function → Name: `fn-SyncUserToDynamo` → Python 3.12 → Role: `gms-lambda-execution-role`

### Code:

```python
import boto3
import os
from datetime import datetime, timezone

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

def lambda_handler(event, context):
    try:
        user_attrs = {attr['Name']: attr['Value'] for attr in event['request']['userAttributes']}

        cognito_sub  = user_attrs.get('sub', '')
        email        = user_attrs.get('email', '')
        name         = user_attrs.get('name', '')
        workshop_id  = user_attrs.get('custom:workshop_id', 'WS001')
        role         = user_attrs.get('custom:role', 'ServiceAdvisor')
        created_at   = datetime.now(timezone.utc).isoformat()

        item = {
            'PK':          f'WORKSHOP#{workshop_id}',
            'SK':          f'USER#{cognito_sub}',
            'GSI1_PK':     f'USER#{cognito_sub}',
            'GSI1_SK':     '#PROFILE',
            'entity_type': 'USER',
            'cognito_sub': cognito_sub,
            'email':       email,
            'name':        name,
            'role':        role,
            'workshop_id': workshop_id,
            'status':      'Active',
            'created_at':  created_at,
        }

        table.put_item(Item=item)
        print(f"User synced to DynamoDB: {email} / {cognito_sub}")

    except Exception as e:
        print(f"ERROR syncing user: {e}")
        raise e

    return event  # Must return event for Cognito trigger
```

### Environment Variables:
| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |

Click **Deploy**. Then link this to Cognito Post-Confirmation trigger (if not done yet).

---

## LAMBDA 2 — `fn-AdminCreateUser`

### Create:
Lambda → Create function → Name: `fn-AdminCreateUser` → Python 3.12 → Role: `gms-lambda-execution-role`

### Code:

```python
import boto3
import os
import json
from botocore.exceptions import ClientError

cognito = boto3.client('cognito-idp', region_name=os.environ['REGION'])
USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']

ALLOWED_ROLES = ['Admin', 'ServiceAdvisor', 'Technician', 'Receptionist']

def lambda_handler(event, context):
    headers = {
        'Content-Type': 'application/json',
        'Access-Control-Allow-Origin': '*',
    }

    try:
        body = json.loads(event.get('body', '{}'))

        required = ['email', 'name', 'role', 'workshop_id']
        for field in required:
            if not body.get(field):
                return {
                    'statusCode': 400,
                    'headers': headers,
                    'body': json.dumps({'error': f'Missing required field: {field}'})
                }

        if body['role'] not in ALLOWED_ROLES:
            return {
                'statusCode': 400,
                'headers': headers,
                'body': json.dumps({'error': f"Invalid role. Must be one of: {ALLOWED_ROLES}"})
            }

        email       = body['email'].strip().lower()
        name        = body['name'].strip()
        role        = body['role']
        workshop_id = body['workshop_id']

        response = cognito.admin_create_user(
            UserPoolId=USER_POOL_ID,
            Username=email,
            TemporaryPassword='Welcome@1234!',
            MessageAction='SUPPRESS',
            UserAttributes=[
                {'Name': 'email',               'Value': email},
                {'Name': 'name',                'Value': name},
                {'Name': 'email_verified',      'Value': 'true'},
                {'Name': 'custom:workshop_id',  'Value': workshop_id},
                {'Name': 'custom:role',         'Value': role},
            ]
        )

        username = response['User']['Username']

        return {
            'statusCode': 201,
            'headers': headers,
            'body': json.dumps({
                'message': 'User created successfully',
                'username': username,
                'email': email,
                'role': role,
                'workshop_id': workshop_id,
                'temp_password': 'Welcome@1234!',
                'status': 'FORCE_CHANGE_PASSWORD'
            })
        }

    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'UsernameExistsException':
            return {
                'statusCode': 409,
                'headers': headers,
                'body': json.dumps({'error': 'A user with this email already exists'})
            }
        print(f'Cognito error: {e}')
        return {
            'statusCode': 500,
            'headers': headers,
            'body': json.dumps({'error': 'Internal server error', 'detail': str(e)})
        }

    except Exception as e:
        print(f'Unexpected error: {e}')
        return {
            'statusCode': 500,
            'headers': headers,
            'body': json.dumps({'error': 'Internal server error'})
        }
```

### Environment Variables:
| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |
| `COGNITO_USER_POOL_ID` | `ap-south-2_XXXXXXXX` *(your actual Pool ID)* |

Click **Deploy**.

---

## LAMBDA 3 — `fn-AdminListUsers`

### Create:
Lambda → Create function → Name: `fn-AdminListUsers` → Python 3.12 → Role: `gms-lambda-execution-role`

### Code:

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

def lambda_handler(event, context):
    headers = {
        'Content-Type': 'application/json',
        'Access-Control-Allow-Origin': '*',
    }

    try:
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id', '')

        if not workshop_id:
            return {
                'statusCode': 403,
                'headers': headers,
                'body': json.dumps({'error': 'workshop_id not found in token'})
            }

        response = table.query(
            KeyConditionExpression=Key('PK').eq(f'WORKSHOP#{workshop_id}') &
                                   Key('SK').begins_with('USER#')
        )

        users = response.get('Items', [])

        return {
            'statusCode': 200,
            'headers': headers,
            'body': json.dumps({'users': users, 'count': len(users)})
        }

    except ClientError as e:
        print(f'DynamoDB error: {e}')
        return {
            'statusCode': 500,
            'headers': headers,
            'body': json.dumps({'error': 'Could not fetch users'})
        }
```

### Environment Variables:
| Key | Value |
|---|---|
| `REGION` | `ap-south-2` |
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |

Click **Deploy**.

---

## LAMBDAS 4–10 — Placeholder Functions (Create Now, Code Later)

For each function below, repeat these steps:
1. Lambda → **Create function**
2. Name: *(see table below)*
3. Runtime: **Python 3.12**
4. Role: **`gms-lambda-execution-role`**
5. Paste this placeholder code:

```python
import json

def lambda_handler(event, context):
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({'message': 'Function not yet implemented'})
    }
```

6. Add environment variables:

   | Key | Value |
   |---|---|
   | `REGION` | `ap-south-2` |
   | `DYNAMODB_TABLE_NAME` | `MotoCultData` |

7. Click **Deploy**.

**Functions to create:**

| # | Function Name | Will Handle |
|---|---|---|
| 4 | `fn-AdminUpdateUser` | Update role / deactivate a user |
| 5 | `fn-CustomersHandler` | Create, list, update customers |
| 6 | `fn-VehiclesHandler` | Create, list, update vehicles |
| 7 | `fn-JobCardsHandler` | Create, list, update job cards |
| 8 | `fn-InvoicesHandler` | Create and manage invoices |
| 9 | `fn-PaymentsHandler` | Record payments against invoices |
| 10 | `fn-InventoryHandler` | Manage spare parts stock |
| 11 | `fn-ReportsHandler` | Revenue, expense reports |

---

---

# PART C: API Gateway Creation

---

## STEP 1 — Create the REST API

1. AWS Console → Search **API Gateway** → Click **Create API**
2. Choose **REST API** (NOT HTTP API, NOT WebSocket) → Click **Build**
3. Fill in:

   | Field | Value |
   |---|---|
   | API name | `GarageAPI` |
   | Description | Garage Management System API |
   | Endpoint Type | **Regional** |

4. Click **Create API**

---

## STEP 2 — Add Cognito Authorizer

1. In the left panel → Click **Authorizers** → Click **Create New Authorizer**
2. Fill in:

   | Field | Value |
   |---|---|
   | Name | `CognitoAuthorizer` |
   | Type | **Cognito** |
   | Cognito User Pool | Select `GarageUserPool` |
   | Token Source | `Authorization` |

3. Click **Create**

---

## STEP 3 — Build the API Resources & Methods

You will repeat this pattern for each endpoint:

**Pattern (memorize this):**
1. Click **Resources** in left panel
2. Click **Actions** → **Create Resource** → Enter the path name → Click **Create Resource**
3. With the resource selected → **Actions** → **Create Method** → Select the HTTP method → Click ✓
4. Integration type: **Lambda Function** → Select the Lambda → Click **Save** → Click **OK**
5. Click **Method Request** → Under **Authorization** → Select `CognitoAuthorizer`

---

### Build this full structure:

```
GarageAPI/
│
├── /admin
│   └── /users
│       ├── GET    → fn-AdminListUsers      [CognitoAuthorizer]
│       ├── POST   → fn-AdminCreateUser     [CognitoAuthorizer]
│       └── /{userId}
│           └── PUT → fn-AdminUpdateUser    [CognitoAuthorizer]
│
├── /customers
│   ├── GET    → fn-CustomersHandler        [CognitoAuthorizer]
│   ├── POST   → fn-CustomersHandler        [CognitoAuthorizer]
│   └── /{id}
│       └── PUT → fn-CustomersHandler       [CognitoAuthorizer]
│
├── /vehicles
│   ├── GET    → fn-VehiclesHandler         [CognitoAuthorizer]
│   ├── POST   → fn-VehiclesHandler         [CognitoAuthorizer]
│   └── /{id}
│       └── PUT → fn-VehiclesHandler        [CognitoAuthorizer]
│
├── /jobcards
│   ├── GET    → fn-JobCardsHandler         [CognitoAuthorizer]
│   ├── POST   → fn-JobCardsHandler         [CognitoAuthorizer]
│   └── /{id}
│       └── PUT → fn-JobCardsHandler        [CognitoAuthorizer]
│
├── /invoices
│   ├── GET    → fn-InvoicesHandler         [CognitoAuthorizer]
│   ├── POST   → fn-InvoicesHandler         [CognitoAuthorizer]
│   └── /{id}
│       ├── PUT → fn-InvoicesHandler        [CognitoAuthorizer]
│       └── /payments
│           └── POST → fn-PaymentsHandler   [CognitoAuthorizer]
│
├── /inventory
│   ├── GET    → fn-InventoryHandler        [CognitoAuthorizer]
│   └── POST   → fn-InventoryHandler        [CognitoAuthorizer]
│
└── /reports
    ├── /revenue
    │   └── GET → fn-ReportsHandler         [CognitoAuthorizer]
    └── /expenses
        └── GET → fn-ReportsHandler         [CognitoAuthorizer]
```

---

## STEP 4 — Enable CORS on Every Resource

For each resource (e.g. `/customers`, `/jobcards`, `/admin`, etc.):
1. Click on the resource
2. **Actions** → **Enable CORS**
3. Leave all defaults → Click **Enable CORS and replace existing CORS headers**
4. Click **Yes, replace existing values**

> Repeat this for EVERY resource including sub-resources like `/admin/users` and `/jobcards/{id}`

---

## STEP 5 — Deploy the API

1. **Actions** → **Deploy API**
2. **Deployment stage:** Select `[New Stage]`
3. **Stage name:** `dev`
4. Click **Deploy**
5. **⚠️ COPY AND SAVE the Invoke URL** — it will look like:
   ```
   https://xxxxxxxxxx.execute-api.ap-south-2.amazonaws.com/dev
   ```
   This URL goes into your frontend `.env` file as `REACT_APP_API_URL`.

---

---

# PART D: Verification Checklist

Run through this after completing all steps above:

### DynamoDB ✅
- [ ] Table `MotoCultData` exists in `ap-south-2` — Status: **Active**
- [ ] GSI1 (`GSI1_PK` + `GSI1_SK`) — Status: **Active**
- [ ] GSI2 (`GSI2_PK` + `GSI2_SK`) — Status: **Active**
- [ ] Workshop root record `PK=WORKSHOP#WS001, SK=#METADATA` exists

### Lambda Functions ✅
- [ ] `fn-SyncUserToDynamo` — Code deployed, env vars set, Cognito trigger linked
- [ ] `fn-AdminCreateUser` — Code deployed, env vars set (including COGNITO_USER_POOL_ID)
- [ ] `fn-AdminListUsers` — Code deployed, env vars set
- [ ] `fn-AdminUpdateUser` — Placeholder deployed
- [ ] `fn-CustomersHandler` — Placeholder deployed
- [ ] `fn-VehiclesHandler` — Placeholder deployed
- [ ] `fn-JobCardsHandler` — Placeholder deployed
- [ ] `fn-InvoicesHandler` — Placeholder deployed
- [ ] `fn-PaymentsHandler` — Placeholder deployed
- [ ] `fn-InventoryHandler` — Placeholder deployed
- [ ] `fn-ReportsHandler` — Placeholder deployed

### API Gateway ✅
- [ ] `GarageAPI` created — REST API, Regional, ap-south-2
- [ ] `CognitoAuthorizer` created and linked to `GarageUserPool`
- [ ] All routes created and connected to correct Lambda functions
- [ ] CognitoAuthorizer applied on every method
- [ ] CORS enabled on every resource
- [ ] API deployed to `dev` stage
- [ ] Invoke URL saved

---

## Quick Test — fn-AdminCreateUser

1. Go to Lambda → `fn-AdminCreateUser` → **Test** tab
2. Create test event name: `CreateUserTest`
3. Paste:
```json
{
  "body": "{\"email\": \"teststaff@themotocult.com\", \"name\": \"Test Staff\", \"role\": \"Technician\", \"workshop_id\": \"WS001\"}"
}
```
4. Click **Test**
5. Expected: `statusCode: 201` with user created message
6. Verify in Cognito → Users → user should appear with `FORCE_CHANGE_PASSWORD` status

---

## ➡️ Next Step: Frontend Setup

Once all above is verified, proceed to connect the React frontend using:
- **API URL:** `https://xxxxxxxxxx.execute-api.ap-south-2.amazonaws.com/dev`
- **Cognito User Pool ID:** `ap-south-2_XXXXXXXX`
- **Cognito App Client ID:** *(from Module 1)*
