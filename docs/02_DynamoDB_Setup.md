# MODULE 2: DynamoDB Table Setup
## Creating the MotoCultData Table for Login & User Management

> **Goal of this module:** Create the DynamoDB table with the correct structure,
> indexes (GSIs), and verify that the `fn-SyncUserToDynamo` Lambda trigger
> is correctly writing user records after Cognito confirmation.

---

## Pre-requisite Check

Before starting Module 2, confirm:
- [ ] Module 1 is fully complete (IAM Role, Lambda, Cognito User Pool all created)
- [ ] You have saved your **User Pool ID** and **App Client ID**
- [ ] You know your **AWS Region** — this project uses `ap-south-2`

---

## STEP 1: Create the DynamoDB Table

1. Open AWS Console → search for **DynamoDB** → Click **Create table**.

2. **Table details:**
   | Field | Value |
   |---|---|
   | Table name | `MotoCultData` |
   | Partition key name | `PK` |
   | Partition key type | `String` |
   | Sort key name | `SK` |
   | Sort key type | `String` |

3. **Table settings:** Select **Customize settings**.

4. **Read/write capacity:**
   - Capacity mode: **On-demand**
   *(No need to estimate capacity — pay only for what you use)*

5. **Encryption at rest:** Leave as default (AWS Owned Key).

6. Do NOT create any indexes yet — we will do that in the next step.

7. Click **Create table** and wait for the status to show **Active** (takes ~30 seconds).

✅ **Table created.**

---

## STEP 2: Add Global Secondary Indexes (GSIs)

GSIs allow you to query DynamoDB by attributes other than the PK and SK.
We need **2 GSIs** for the login/user module.

### How to add a GSI:
1. Click on your `MotoCultData` table.
2. Go to the **Indexes** tab.
3. Click **Create index**.

---

### GSI 1 — For looking up a user by their Cognito ID

| Field | Value |
|---|---|
| Partition key | `GSI1_PK` |
| Partition key type | `String` |
| Sort key | `GSI1_SK` |
| Sort key type | `String` |
| Index name | `GSI1` |
| Attribute projections | `All` |

Click **Create index**. Wait for status to become **Active**.

---

### GSI 2 — For job cards and customer history (add now, use later)

| Field | Value |
|---|---|
| Partition key | `GSI2_PK` |
| Partition key type | `String` |
| Sort key | `GSI2_SK` |
| Sort key type | `String` |
| Index name | `GSI2` |
| Attribute projections | `All` |

Click **Create index**. Wait for status to become **Active**.

✅ **Both GSIs created. Your table structure is complete.**

---

## STEP 3: Verify the Table Structure

After creation, your table should look like this:

```
Table: MotoCultData
├── Primary Key
│   ├── PK  (Partition Key - String)
│   └── SK  (Sort Key - String)
│
├── GSI1
│   ├── GSI1_PK  (Partition Key - String)
│   └── GSI1_SK  (Sort Key - String)
│
└── GSI2
    ├── GSI2_PK  (Partition Key - String)
    └── GSI2_SK  (Sort Key - String)
```

Go to the **Indexes** tab and confirm both `GSI1` and `GSI2` show status: **Active**.

---

## STEP 4: Understand How User Data Will Be Stored

When a user first logs in and changes their temporary password, Cognito fires the
`fn-SyncUserToDynamo` trigger. This Lambda writes the following item to DynamoDB:

**Example record for a Service Advisor named "Ravi Kumar":**

```json
{
  "PK":           "WORKSHOP#WS001",
  "SK":           "USER#a1b2c3d4-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "GSI1_PK":      "USER#a1b2c3d4-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "GSI1_SK":      "#PROFILE",
  "entity_type":  "USER",
  "cognito_sub":  "a1b2c3d4-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":        "ravi@themotocult.com",
  "name":         "Ravi Kumar",
  "role":         "ServiceAdvisor",
  "workshop_id":  "WS001",
  "status":       "Active",
  "created_at":   "2026-04-26T07:30:00.000Z"
}
```

**How to query this data:**

| What you want | How to query |
|---|---|
| All staff of a workshop | `PK = WORKSHOP#WS001` AND `SK begins_with USER#` |
| A specific user by their Cognito ID | GSI1: `GSI1_PK = USER#<sub>` AND `GSI1_SK = #PROFILE` |

---

## STEP 5: Test the Full Login Flow

Now we will verify the entire auth pipeline works end-to-end.

### 5.1 — Manually check if the test user from Module 1 was saved

1. In DynamoDB console → click `MotoCultData` table → click **Explore table items**.
2. If you completed the test in Module 1 (created a test user and they received the email), but **they haven't changed the password yet**, there will be NO record yet in DynamoDB.
   - **This is expected behavior.** The trigger only fires AFTER the user changes their temporary password (Post Confirmation).
3. You can manually write a test item to confirm the table is working:
   - Click **Create item**
   - Switch to **JSON view** and paste:
   ```json
   {
     "PK": {"S": "WORKSHOP#WS001"},
     "SK": {"S": "USER#TEST001"},
     "entity_type": {"S": "USER"},
     "email": {"S": "test@example.com"},
     "name": {"S": "Test User"},
     "role": {"S": "Admin"},
     "status": {"S": "Active"},
     "created_at": {"S": "2026-04-26T00:00:00.000Z"}
   }
   ```
   - Click **Create item**.
4. If the item appears in the table — your table is working correctly. Delete this test item after verification.

### 5.2 — Verify Lambda has DynamoDB permissions

1. Go to Lambda → `fn-SyncUserToDynamo` → **Configuration** tab → **Permissions**.
2. Click the Role link (should say `gms-lambda-execution-role`).
3. In IAM, confirm `AmazonDynamoDBFullAccess` is listed under policies.

### 5.3 — Check Lambda environment variables

1. Go to Lambda → `fn-SyncUserToDynamo` → **Configuration** tab → **Environment variables**.
2. Confirm both are present:
   - `DYNAMODB_TABLE_NAME` = `MotoCultData`
   - `REGION` = `ap-south-2`

---

## STEP 6: Create the First Real Workshop Record

Before anything else works, we need a workshop record in DynamoDB.
This acts as the "root" parent for all data in the system.

1. Go to DynamoDB → `MotoCultData` → **Explore table items** → **Create item**.
2. Switch to **JSON view** and paste (edit the values to match your client's real info):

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
  "created_at":        {"S": "2026-04-26T00:00:00.000Z"}
}
```

3. Click **Create item**.

> **Note:** The `workshop_id` value `WS001` must match the `custom:workshop_id` attribute
> you set when creating users in Cognito. This is how all data for this garage is linked together.

✅ **Workshop root record created.**

---

## Module 2 Summary — What Was Created

| Resource | Name | Status |
|---|---|---|
| DynamoDB Table | `MotoCultData` | ✅ Created |
| GSI 1 | `GSI1` (GSI1_PK + GSI1_SK) | ✅ Created |
| GSI 2 | `GSI2` (GSI2_PK + GSI2_SK) | ✅ Created |
| Workshop Root Record | `WORKSHOP#WS001 / #METADATA` | ✅ Created |

---

## Complete Login Module Checklist

Run through this checklist to confirm Module 1 + Module 2 are fully done:

- [ ] IAM Role `gms-lambda-execution-role` created with DynamoDB + Cognito + CloudWatch policies
- [ ] Lambda `fn-SyncUserToDynamo` created, code deployed, environment variables set
- [ ] Cognito `GarageUserPool` created with self-registration DISABLED
- [ ] Custom attributes `custom:workshop_id` and `custom:role` added to the User Pool
- [ ] App Client `GarageWebClient` created (SPA type, no client secret)
- [ ] Post Confirmation trigger linked to `fn-SyncUserToDynamo`
- [ ] User Pool ID and App Client ID saved securely
- [ ] DynamoDB table `MotoCultData` created (On-Demand, PK=`PK`, SK=`SK`)
- [ ] GSI1 created (`GSI1_PK` + `GSI1_SK`, Projection=All)
- [ ] GSI2 created (`GSI2_PK` + `GSI2_SK`, Projection=All)
- [ ] Workshop root record `WORKSHOP#WS001` inserted into the table

---

## ➡️ Next Module: Module 3 — Lambda Functions & API Gateway

Once all items above are checked, proceed to `03_Lambda_API_Setup.md`.
