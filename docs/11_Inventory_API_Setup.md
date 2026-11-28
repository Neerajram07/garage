# MODULE 11: Inventory API — Complete AWS Setup & Implementation Guide
## DynamoDB (`InventoryData`) + `fn-InventoryHandler` (Python 3.12) + API Gateway (`ap-south-2`)

> **OpenAPI Contract:** [`inventory.openapi.json`](file:///d:/G/garage/inventory.openapi.json)
> **Lambda Code:** [`backend/lambdas/fn-InventoryHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-InventoryHandler/lambda_function.py)

---

## PART 1: Create DynamoDB Table `InventoryData`

Using a dedicated `InventoryData` table keeps inventory items, SKU uniqueness locks, immutable consumptions, stock adjustment audits, and 24-hour idempotency keys cleanly separated from `JobCardData`.

### Step 1.1 — Create the Table
1. Open **AWS Console** (`ap-south-2`) → **DynamoDB** → **Create table**.
2. Settings:
   - **Table name:** `InventoryData`
   - **Partition key:** `PK` (`String`)
   - **Sort key:** `SK` (`String`)
   - **Capacity mode:** Customize settings → **On-demand**
3. Click **Create table** and wait for status **Active**.

### Step 1.2 — Enable TTL for Idempotency Cleanup
1. Open `InventoryData` → **Additional settings** tab → **Time to Live (TTL)** → Click **Turn on**.
2. **TTL attribute name:** `ttl`
3. Click **Turn on TTL**.

---

## PART 2: Update IAM Permissions (`gms-lambda-execution-role`)

`fn-InventoryHandler` reads job cards from `JobCardData` (to snapshot `job_card_no`, `car_model`, and `vehicle_number` during allocation) and performs atomic transactions on `InventoryData`.

1. Open **IAM** → **Roles** → `gms-lambda-execution-role`.
2. Add an inline policy named `InventoryDataAccessPolicy`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InventoryTableFullAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query"
      ],
      "Resource": "arn:aws:dynamodb:ap-south-2:*:table/InventoryData"
    },
    {
      "Sid": "JobCardReadForAllocation",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem"
      ],
      "Resource": "arn:aws:dynamodb:ap-south-2:*:table/JobCardData"
    }
  ]
}
```

---

## PART 3: Create Lambda Function `fn-InventoryHandler`

1. Open **AWS Lambda** (`ap-south-2`) → **Create function**.
2. Settings:
   - **Function name:** `fn-InventoryHandler`
   - **Runtime:** `Python 3.12`
   - **Architecture:** `x86_64`
   - **Execution role:** `gms-lambda-execution-role`
3. **Configuration → General configuration:**
   - **Memory:** `256 MB`
   - **Timeout:** `15 seconds`
4. **Configuration → Environment variables:**
   - `INVENTORY_TABLE_NAME`: `InventoryData`
   - `JOBCARD_TABLE_NAME`: `JobCardData`
   - `AWS_REGION`: `ap-south-2`
5. **Layers:** Attach **`garage-cors-utils`** (Version `3`, ARN `arn:aws:lambda:ap-south-2:806100285759:layer:garage-cors-utils:3`) so `cors_utils` handles dynamic origin CORS (`http://localhost:4200` and CloudFront) alongside `Idempotency-Key`.
6. Paste the code from [`backend/lambdas/fn-InventoryHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-InventoryHandler/lambda_function.py) and click **Deploy**.

> **Important API Gateway Notes:**
> - Turn **ON** **Lambda Proxy integration** on all `GET`, `POST`, `PATCH`, and `OPTIONS` methods (with **Authorization = `NONE`** on `OPTIONS`, and `CognitoAuthorizer` on `GET`/`POST`/`PATCH`).
> - Pointing `OPTIONS` to `fn-InventoryHandler` (Lambda Proxy) lets `handle_preflight(event)` return `200 OK` with `Access-Control-Allow-Credentials: true` and `Idempotency-Key` in `Access-Control-Allow-Headers`.
> - `fn-InventoryHandler` automatically decodes `isBase64Encoded` JSON bodies if `*/*` is enabled in API Gateway Binary Media Types.

---

## PART 4: Configure API Gateway (`GarageAPI`)

Create the following resource tree at the **root (`/`)** of `GarageAPI`:

```text
/
└── /inventory
      ├── GET      → fn-InventoryHandler  [CognitoAuthorizer]
      ├── POST     → fn-InventoryHandler  [CognitoAuthorizer]
      ├── OPTIONS  → CORS
      └── /{itemId}
            ├── GET      → fn-InventoryHandler  [CognitoAuthorizer]
            ├── PATCH    → fn-InventoryHandler  [CognitoAuthorizer]
            ├── OPTIONS  → CORS
            └── /consumptions
                  ├── GET      → fn-InventoryHandler  [CognitoAuthorizer]
                  ├── POST     → fn-InventoryHandler  [CognitoAuthorizer]
                  └── OPTIONS  → CORS
```

### Step-by-Step Resource & Method Creation

1. **Create `/inventory`**:
   - Select `/` → **Create resource** → Resource name: `inventory` (no slashes).
   - Add `GET` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - Add `POST` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - **Enable CORS** on `/inventory`:
     - Access-Control-Allow-Methods: `GET,POST,OPTIONS`
     - Access-Control-Allow-Headers: `Content-Type,Authorization,Idempotency-Key,X-Amz-Date,X-Api-Key,X-Amz-Security-Token`

2. **Create `/inventory/{itemId}`**:
   - Select `/inventory` → **Create resource** → Resource name: `{itemId}` (no slashes).
   - Add `GET` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - Add `PATCH` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - **Enable CORS** on `/inventory/{itemId}`:
     - Access-Control-Allow-Methods: `GET,PATCH,OPTIONS`
     - Access-Control-Allow-Headers: `Content-Type,Authorization,Idempotency-Key,X-Amz-Date,X-Api-Key,X-Amz-Security-Token`

3. **Create `/inventory/{itemId}/consumptions`**:
   - Select `/inventory/{itemId}` → **Create resource** → Resource name: `consumptions` (no slashes).
   - Add `GET` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - Add `POST` (Lambda Proxy → `fn-InventoryHandler` → Auth: `CognitoAuthorizer`).
   - **Enable CORS** on `/inventory/{itemId}/consumptions`:
     - Access-Control-Allow-Methods: `GET,POST,OPTIONS`
     - Access-Control-Allow-Headers: `Content-Type,Authorization,Idempotency-Key,X-Amz-Date,X-Api-Key,X-Amz-Security-Token`

4. **Deploy API**:
   - Click **Deploy API** → Select your stage (`prod` or `dev`) → **Deploy**.
