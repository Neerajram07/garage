# MODULE 1: Authentication Setup
## AWS Cognito + IAM + Lambda Trigger (Complete Guide)

> **Goal of this module:** Set up the complete authentication system so that:
> - The workshop owner (Super Admin) can create staff users
> - New staff get a temporary password via email
> - On first login, staff are forced to set a new password
> - After password change, user profile is automatically saved to DynamoDB
> - Every role has controlled access via their JWT token

---

## Pre-requisite Check

Before starting, make sure you have:
- [ ] An AWS account with admin access
- [ ] Chosen your AWS region — **use one region consistently** (recommended: `ap-south-1` for India)
- [ ] A valid email address to test receiving the temporary password

---

## STEP 1: Create the IAM Role for Lambda

> **Why first?** Lambda functions need this role to talk to DynamoDB and Cognito. The role must exist before you create any Lambda function.

1. Open AWS Console → search for **IAM** → click **Roles** in the left sidebar.
2. Click **Create role**.
3. On "Select trusted entity":
   - Trusted entity type: **AWS service**
   - Use case: **Lambda**
   - Click **Next**
4. On "Add permissions", search and **check** each of these policies one by one:
   - `AmazonDynamoDBFullAccess`
   - `AmazonCognitoFullAccess`
   - `CloudWatchLogsFullAccess`
   - Click **Next**
5. On "Name, review, and create":
   - **Role name:** `gms-lambda-execution-role`
   - Description: `Execution role for all GMS Lambda functions`
   - Click **Create role**

✅ **Done. You now have the IAM role.**

---

## STEP 2: Create the Lambda Trigger Function

> **Why before Cognito?** Cognito requires you to select the Lambda function when setting up triggers. If the function doesn't exist yet, you cannot attach it.

1. Open AWS Console → search for **Lambda** → click **Create function**.
2. Select **Author from scratch**.
3. Fill in the details:
   - **Function name:** `fn-SyncUserToDynamo`
   - **Runtime:** `Python 3.12`
   - **Architecture:** `x86_64`
4. Under "Permissions":
   - Select **Use an existing role**
   - From the dropdown, choose: `gms-lambda-execution-role`
5. Click **Create function**.
6. You will land on the function's code editor. **Replace the entire default code** with this:

```python
import boto3
import os
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.client('dynamodb', region_name=os.environ['AWS_REGION'])
TABLE_NAME = os.environ['DYNAMODB_TABLE_NAME']

def lambda_handler(event, context):
    user_attributes = event['request']['userAttributes']

    sub   = user_attributes.get('sub', '')
    email = user_attributes.get('email', '')

    # --- Name: read from what user typed on the Reset Password page ---
    # Cognito stores it under 'name' after the challenge response is submitted
    name = user_attributes.get('name', '').strip()
    if not name or name.lower() in ('unknown', 'cognito:default_val', ''):
        name = email.split('@')[0]  # fallback: use part before @ if name missing

    # --- Workshop ID: use existing (for staff users) or auto-generate (for first admin) ---
    workshop_id = user_attributes.get('custom:workshop_id', '').strip()
    if not workshop_id or workshop_id == 'WS_UNASSIGNED':
        import uuid
        workshop_id = 'WS' + str(uuid.uuid4()).replace('-', '')[:8].upper()
        print(f'Auto-generated workshop_id: {workshop_id}')

    # --- Role: use existing (for staff) or default to Admin (for first onboarding) ---
    role = user_attributes.get('custom:role', '').strip()
    if not role or role == 'Staff':
        role = 'Admin'

    now = datetime.now(timezone.utc).isoformat()

    item = {
        'PK':          {'S': f'WORKSHOP#{workshop_id}'},
        'SK':          {'S': f'USER#{sub}'},
        'GSI1_PK':     {'S': f'USER#{sub}'},
        'GSI1_SK':     {'S': '#PROFILE'},
        'entity_type': {'S': 'USER'},
        'cognito_sub': {'S': sub},
        'email':       {'S': email},
        'name':        {'S': name},
        'role':        {'S': role},
        'workshop_id': {'S': workshop_id},
        'status':      {'S': 'Active'},
        'created_at':  {'S': now},
    }

    try:
        dynamodb.put_item(
            TableName=TABLE_NAME,
            Item=item,
            ConditionExpression='attribute_not_exists(PK)'  # Prevent overwrite
        )
        print(f'User {sub} ({email}) synced → WORKSHOP#{workshop_id} | Role: {role}')
    except ClientError as e:
        if e.response['Error']['Code'] != 'ConditionalCheckFailedException':
            print(f'Error syncing user: {e}')
            raise

    # IMPORTANT: Always return event unchanged or Cognito will fail the login
    return event
```

7. After pasting the code, click **Deploy** (orange button).
8. Now add Environment Variables. Click the **Configuration** tab → **Environment variables** → **Edit** → **Add environment variable**:
   - Key: `DYNAMODB_TABLE_NAME` | Value: `AutoroxData`
   - Key: `AWS_REGION` | Value: `ap-south-1` *(or your region)*
   - Click **Save**.

✅ **Done. Your trigger Lambda is ready.**

---

## STEP 3: Create the AWS Cognito User Pool

> Now we create the User Pool and use the exact settings for admin-only user creation with custom role attributes.

### 3.1 — Start Creation
1. Open AWS Console → search for **Cognito** → Click **Create user pool**.

### 3.2 — Step 1: Configure sign-in experience
- **Cognito user pool sign-in options:** Check **Email** only
- Uncheck all others (Username, Phone)
- Click **Next**

### 3.3 — Step 2: Configure security requirements
- **Password policy mode:** Custom
  - Min length: `8`
  - Require uppercase: ✅
  - Require numbers: ✅
  - Require special characters: ✅
- **Multi-factor authentication (MFA):** Select `No MFA`
  *(You can turn this on later for production)*
- **User account recovery:** Check `Email only`
- Click **Next**

### 3.4 — Step 3: Configure sign-up experience
- **Self-service sign-up:** ❌ **UNCHECK** "Enable self-registration"
  > This is critical — only admins can create users, users cannot sign up themselves.
- **Attribute verification:** Leave defaults (Email verification)
- **Required attributes:**
  - Click **Add attribute** and add: `name`
  - `email` is already required by default
- **Custom attributes (IMPORTANT for RBAC):**
  - Click **Add attribute**:
    - Name: `workshop_id` | Type: String | Mutable: ✅
  - Click **Add attribute** again:
    - Name: `role` | Type: String | Mutable: ✅
- Click **Next**

### 3.5 — Step 4: Configure message delivery
- **Email provider:** Select `Send email with Cognito`
  *(Free for up to 50 emails/day. Switch to SES before going live.)*
- **FROM email address:** Leave as default
- Click **Next**

### 3.6 — Step 5: Integrate your app
- **User pool name:** `GarageUserPool`
- **Hosted UI:** ❌ Do NOT enable
- **Initial app client:**
  - **App type:** `Single-page application (SPA)`
  - **App client name:** `GarageWebClient`
  - **Client secret:** Select **"Don't generate a client secret"**
  *(SPAs cannot securely hold secrets)*
- **Authentication flows (expand Advanced settings):**
  - Enable: `ALLOW_USER_PASSWORD_AUTH`
  - Enable: `ALLOW_REFRESH_TOKEN_AUTH`
  - Enable: `ALLOW_USER_SRP_AUTH`
- **Refresh token expiration:** 30 days
- **Access token expiration:** 60 minutes
- Click **Next**

### 3.7 — Step 6: Review and create
- Review all settings carefully.
- Click **Create user pool**.

✅ **User Pool created.**

---

## STEP 4: Attach the Lambda Trigger to Cognito

1. Go to your newly created `GarageUserPool`.
2. Click the **User pool properties** tab.
3. Scroll down to **Lambda triggers** → Click **Add Lambda trigger**.
4. Fill in:
   - **Trigger type:** `Authentication`
   - **Authentication:** `Post confirmation trigger`
   - **Lambda function:** Select `fn-SyncUserToDynamo`
5. Click **Add Lambda trigger**.

✅ **Trigger connected. Now every time a user confirms (sets their new password), their profile is auto-saved to DynamoDB.**

---

## STEP 5: Save Your Cognito Credentials

> You will need these when building the frontend and Lambda functions.

Go to your `GarageUserPool` → **App integration** tab → Scroll to the bottom.

Copy and save these values in a secure notepad:
```
User Pool ID:     us-east-1_XXXXXXXXX   (shown at the top of the pool page)
App Client ID:    XXXXXXXXXXXXXXXXXXXXXXXXXX  (shown in App clients section)
AWS Region:       ap-south-1  (or whichever you used)
```

---

## STEP 6: Verify the Setup (Test)

1. Go to your `GarageUserPool` → **Users** tab → Click **Create user**.
2. Fill in:
   - **Invitation message:** Send an email invitation ✅
   - **Email address:** Your own email
   - **Temporary password:** Set a temporary password manually (e.g. `TempPass@123`)
3. Click **Create user**.
4. Check your inbox — you should receive the temporary password email.
5. The user status should show as `FORCE_CHANGE_PASSWORD` — this confirms everything is working correctly.

> **Note:** You won't complete the full login flow until the frontend is built in a later module. This test just confirms Cognito is set up correctly.

---

## Module 1 Summary — What Was Created

| Resource | Name | Status |
|---|---|---|
| IAM Role | `gms-lambda-execution-role` | ✅ Created |
| Lambda Function | `fn-SyncUserToDynamo` | ✅ Created + Code Deployed |
| Cognito User Pool | `GarageUserPool` | ✅ Created |
| Cognito App Client | `GarageWebClient` | ✅ Created |
| Post Confirmation Trigger | Connected to `fn-SyncUserToDynamo` | ✅ Attached |

---

## ➡️ Next Module: Module 2 — DynamoDB Table Creation

Once you have completed all steps above, proceed to `02_DynamoDB_Setup.md`.
