# MODULE 13: Expenses / Transactions API — Setup & Lambda Guide
## DynamoDB (`ExpensesData`) + `fn-ExpensesHandler` (Python 3.12) + API Gateway (`ap-south-2`)

> **OpenAPI Contract:** [`transactions.openapi.json`](file:///d:/G/garage/transactions.openapi.json)
> **Lambda Code:** [`backend/lambdas/fn-ExpensesHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-ExpensesHandler/lambda_function.py)

---

## PART 1: Create DynamoDB Table `ExpensesData`

1. Open **AWS Console** (`ap-south-2`) → **DynamoDB** → **Create table**.
2. Settings:
   - **Table name:** `ExpensesData`
   - **Partition key:** `PK` (`String`)
   - **Sort key:** `SK` (`String`)
   - **Capacity mode:** Customize settings → **On-demand**
3. Click **Create table** and wait for status **Active**.

---

## PART 2: Update IAM Permissions (`gms-lambda-execution-role`)

1. Open **IAM** → **Roles** → `gms-lambda-execution-role`.
2. Add an inline policy named `ExpensesDataAccessPolicy`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ExpensesTableFullAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query"
      ],
      "Resource": "arn:aws:dynamodb:ap-south-2:*:table/ExpensesData"
    }
  ]
}
```

---

## PART 3: Create Lambda Function `fn-ExpensesHandler`

1. Open **AWS Lambda** (`ap-south-2`) → **Create function**.
2. Settings:
   - **Function name:** `fn-ExpensesHandler`
   - **Runtime:** `Python 3.12`
   - **Architecture:** `x86_64`
   - **Execution role:** `gms-lambda-execution-role`
3. **Configuration → Environment variables:**
   - `EXPENSES_TABLE_NAME`: `ExpensesData`
   - `AWS_REGION`: `ap-south-2`
4. **Layers:**
   - Scroll to **Layers** → **Add a layer** → **Specify an ARN**:
     `arn:aws:lambda:ap-south-2:806100285759:layer:garage-cors-utils:3`
5. Paste the code from [`backend/lambdas/fn-ExpensesHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-ExpensesHandler/lambda_function.py) and click **Deploy**.

---

## PART 4: Configure API Gateway (`GarageAPI`)

Create these resources at the **root (`/`)** of `GarageAPI`:

```text
/
└── /expenses
      ├── GET      → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: CognitoAuthorizer]
      ├── POST     → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: CognitoAuthorizer]
      ├── OPTIONS  → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: NONE]
      └── /{id}
            ├── PUT      → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: CognitoAuthorizer]
            ├── DELETE   → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: CognitoAuthorizer]
            └── OPTIONS  → fn-ExpensesHandler  [Lambda Proxy: ON | Auth: NONE]
```

1. Select `/` → **Create resource** → Resource name: `expenses` (no slashes).
2. Add `GET`, `POST` (Lambda Proxy **ON**, Auth: `CognitoAuthorizer`) and `OPTIONS` (Lambda Proxy **ON**, Auth: `NONE`) pointing to `fn-ExpensesHandler`.
3. Select `/expenses` → **Create resource** → Resource name: `{id}`.
4. Add `PUT`, `DELETE` (Lambda Proxy **ON**, Auth: `CognitoAuthorizer`) and `OPTIONS` (Lambda Proxy **ON**, Auth: `NONE`) pointing to `fn-ExpensesHandler`.
5. Click **Deploy API** → Stage: **`dev`** → **Deploy**.

---

## PART 5: Frontend Note (`TransactionsApiService`)

In [`transactions.openapi.json`](file:///d:/G/garage/transactions.openapi.json), `TransactionsApiService` currently uses a relative `/api` base URL (which does not trigger your Cognito auth interceptor). Update its base URL to `environment.jobCardsApiBaseUrl` (`https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev`) so `GET /expenses`, `POST /expenses`, `PUT /expenses/{id}`, and `DELETE /expenses/{id}` automatically receive `Authorization: Bearer <idToken>`.
