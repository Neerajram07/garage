# MODULE 3: Lambda Functions & API Gateway
## Building the Backend APIs (Python)

> **Goal of this module:** Create all the Lambda functions that power the backend,
> connect them to API Gateway, and secure every route with Cognito.
> After this module, your backend is fully functional and ready for the frontend.

---

## Pre-requisite Check

- [ ] Module 1 done: Cognito `GarageUserPool` + `fn-SyncUserToDynamo` trigger working
- [ ] Module 2 done: DynamoDB `AutoroxData` table with GSI1 + GSI2 created
- [ ] Workshop root record `WORKSHOP#WS001` inserted in DynamoDB
- [ ] You have your **User Pool ID** and **App Client ID** saved

---

## Overview — All Lambda Functions to Create

| # | Function Name | Purpose |
|---|---|---|
| 1 | `fn-AdminCreateUser` | Admin creates staff users with correct role & workshop |
| 2 | `fn-AdminListUsers` | List all staff for a workshop |
| 3 | `fn-AdminUpdateUser` | Update role / deactivate a user |
| 4 | `fn-CustomersHandler` | Create, list, update customers |
| 5 | `fn-VehiclesHandler` | Create, list, update vehicles |
| 6 | `fn-JobCardsHandler` | Create, list, update job cards + status changes |
| 7 | `fn-InvoicesHandler` | Create and manage invoices |
| 8 | `fn-PaymentsHandler` | Record payments against invoices |
| 9 | `fn-InventoryHandler` | Manage spare parts stock |
| 10 | `fn-ReportsHandler` | Revenue, expense reports |

> We will build them one by one. Start with Admin functions (most important for login flow).

---

## STEP 1: Create `fn-AdminCreateUser` Lambda

This is the most critical function — it allows the workshop owner to create
staff accounts with the correct `name`, `role`, and `workshop_id` set from day one.

### 1.1 — Create the Function

1. AWS Console → **Lambda** → **Create function**
2. Settings:
   - **Function name:** `fn-AdminCreateUser`
   - **Runtime:** `Python 3.12`
   - **Architecture:** `x86_64`
   - **Permissions:** Use existing role → `gms-lambda-execution-role`
3. Click **Create function**

### 1.2 — Paste the Code

Replace the default code with:

```python
import boto3
import os
import json
import uuid
from botocore.exceptions import ClientError

cognito = boto3.client('cognito-idp', region_name=os.environ['AWS_REGION'])
USER_POOL_ID = os.environ['COGNITO_USER_POOL_ID']

ALLOWED_ROLES = ['Admin', 'ServiceAdvisor', 'Technician', 'Receptionist']

def lambda_handler(event, context):
    headers = {
        'Content-Type': 'application/json',
        'Access-Control-Allow-Origin': '*',
    }

    try:
        body = json.loads(event.get('body', '{}'))

        # --- Validate required fields ---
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

        # --- Create user in Cognito ---
        response = cognito.admin_create_user(
            UserPoolId=USER_POOL_ID,
            Username=email,                      # Use email as username
            TemporaryPassword='Welcome@1234!',   # User must change on first login
            MessageAction='SUPPRESS',            # We handle email ourselves (or change to RESEND)
            UserAttributes=[
                {'Name': 'email',                    'Value': email},
                {'Name': 'name',                     'Value': name},
                {'Name': 'email_verified',           'Value': 'true'},
                {'Name': 'custom:workshop_id',       'Value': workshop_id},
                {'Name': 'custom:role',              'Value': role},
            ]
        )

        cognito_user = response['User']
        username = cognito_user['Username']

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

### 1.3 — Set Environment Variables

**Configuration tab → Environment variables → Edit → Add:**

| Key | Value |
|---|---|
| `AWS_REGION` | `ap-south-1` |
| `COGNITO_USER_POOL_ID` | `<your pool id e.g. ap-south-1_XXXXX>` |
| `DYNAMODB_TABLE_NAME` | `AutoroxData` |

Click **Save** → Click **Deploy**.

---

## STEP 2: Create `fn-AdminListUsers` Lambda

### 2.1 — Create the Function

Same steps as above:
- **Function name:** `fn-AdminListUsers`
- **Runtime:** `Python 3.12`
- **Role:** `gms-lambda-execution-role`

### 2.2 — Paste the Code

```python
import boto3
import os
import json
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

dynamodb = boto3.resource('dynamodb', region_name=os.environ['AWS_REGION'])
table = dynamodb.Table(os.environ['DYNAMODB_TABLE_NAME'])

def lambda_handler(event, context):
    headers = {
        'Content-Type': 'application/json',
        'Access-Control-Allow-Origin': '*',
    }

    try:
        # Get workshop_id from the caller's JWT token claims
        claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
        workshop_id = claims.get('custom:workshop_id', '')

        if not workshop_id:
            return {
                'statusCode': 403,
                'headers': headers,
                'body': json.dumps({'error': 'workshop_id not found in token'})
            }

        # Query all users for this workshop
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

### 2.3 — Environment Variables (same as before)

| Key | Value |
|---|---|
| `AWS_REGION` | `ap-south-1` |
| `DYNAMODB_TABLE_NAME` | `AutoroxData` |

Click **Save** → Click **Deploy**.

---

## STEP 3: Create Remaining Lambda Functions (Placeholder)

Create the following functions now with **placeholder code** so they exist
in AWS. We will fill in the actual logic module by module.

For each function below:
1. AWS Console → Lambda → Create function
2. Runtime: `Python 3.12`
3. Role: `gms-lambda-execution-role`
4. Paste this placeholder code:

```python
import json

def lambda_handler(event, context):
    return {
        'statusCode': 200,
        'headers': {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'},
        'body': json.dumps({'message': 'Function not yet implemented'})
    }
```

5. Add environment variables: `AWS_REGION`, `DYNAMODB_TABLE_NAME`
6. Deploy

**Functions to create:**
- `fn-AdminUpdateUser`
- `fn-CustomersHandler`
- `fn-VehiclesHandler`
- `fn-JobCardsHandler`
- `fn-InvoicesHandler`
- `fn-PaymentsHandler`
- `fn-InventoryHandler`
- `fn-ReportsHandler`

---

## STEP 4: Create API Gateway

### 4.1 — Create the REST API

1. AWS Console → search **API Gateway** → Click **Create API**
2. Choose **REST API** (not HTTP API, not WebSocket) → Click **Build**
3. Settings:
   - **Protocol:** REST
   - **Create new API:** New API
   - **API name:** `GarageAPI`
   - **Endpoint type:** Regional
4. Click **Create API**

### 4.2 — Add Cognito Authorizer

1. In the left panel click **Authorizers** → **Create New Authorizer**
2. Fill in:
   - **Name:** `CognitoAuthorizer`
   - **Type:** Cognito
   - **Cognito User Pool:** Select `GarageUserPool`
   - **Token Source:** `Authorization`
3. Click **Create**

---

### 4.3 — Create API Resources & Methods

You will repeat this pattern for every endpoint. Here is the exact pattern:

**Pattern for creating one endpoint:**
1. Click **Resources** in the left panel
2. Click **Actions** → **Create Resource**
3. Enter the resource path (e.g. `admin`)
4. Click **Create Resource**
5. With the resource selected → **Actions** → **Create Method** → Select `POST`
6. Integration type: **Lambda Function**
7. Lambda function: Select the matching function (e.g. `fn-AdminCreateUser`)
8. Click **Save** → Click **OK** on the permission popup
9. Click the method → click **Method Request** → Under **Authorization**, select `CognitoAuthorizer`

---

### 4.4 — Full API Structure to Build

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

### 4.5 — Enable CORS on Every Resource

For each resource (e.g. `/customers`, `/jobcards`):
1. Click on the resource
2. **Actions** → **Enable CORS**
3. Leave defaults → Click **Enable CORS and replace existing CORS headers**
4. Click **Yes, replace existing values**

### 4.6 — Deploy the API

1. **Actions** → **Deploy API**
2. **Deployment stage:** `[New Stage]`
3. **Stage name:** `dev`
4. Click **Deploy**
5. **COPY and SAVE the Invoke URL** shown at the top — it will look like:
   ```
   https://xxxxxxxxxx.execute-api.ap-south-1.amazonaws.com/dev
   ```
   This is your backend API URL for the frontend.

---

## STEP 5: Test the API

### 5.1 — Test `fn-AdminCreateUser` via Lambda Console

1. Go to Lambda → `fn-AdminCreateUser` → **Test** tab
2. Create a new test event named `CreateUserTest` with:

```json
{
  "body": "{\"email\": \"teststaf@workshop.com\", \"name\": \"Test Staff\", \"role\": \"Technician\", \"workshop_id\": \"WS001\"}"
}
```

3. Click **Test** → Check the response
4. Expected result:
```json
{
  "statusCode": 201,
  "body": {
    "message": "User created successfully",
    "email": "teststaff@workshop.com",
    "role": "Technician",
    "workshop_id": "WS001"
  }
}
```

5. Go to Cognito → GarageUserPool → Users → confirm the new user appears with `FORCE_CHANGE_PASSWORD` status ✅

---

## Module 3 Summary

| Resource | Name | Status |
|---|---|---|
| Lambda | `fn-AdminCreateUser` | ✅ Code deployed |
| Lambda | `fn-AdminListUsers` | ✅ Code deployed |
| Lambda | All others (8 functions) | ✅ Placeholder deployed |
| API Gateway | `GarageAPI` (stage: `dev`) | ✅ Deployed |
| Cognito Authorizer | `CognitoAuthorizer` | ✅ Attached to all routes |

---

## ➡️ Next Module: Module 4 — Frontend Setup (React + AWS Amplify)

Once all steps above are done, proceed to `04_Frontend_Setup.md`.
