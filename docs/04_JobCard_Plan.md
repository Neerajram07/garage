# MODULE 4: Job Card — Table Design, Lambdas & API Plan
## Production-Ready | DynamoDB + Python Lambda

---

## 1. What We Are Building

A **3-step draft Job Card** system where:
- Step 1 → Vehicle details saved → Draft created
- Step 2 → Customer details saved → Draft updated
- Step 3 → Work/Problems saved → Job Card activated (status: RFE)
- Payment → Can be added at any point after creation

---

## 2. DynamoDB Table: `MotoCultData`

### Job Card Record

| Attribute | DynamoDB Key | Value / Example |
|---|---|---|
| `PK` | Partition Key | `WORKSHOP#WS9FF058FD` |
| `SK` | Sort Key | `JOBCARD#<uuid>` |
| `GSI1_PK` | GSI1 Partition | `WORKSHOP#WS9FF058FD` |
| `GSI1_SK` | GSI1 Sort | `STATUS#DRAFT#2026-05-24T15:50:00Z` |
| `GSI2_PK` | GSI2 Partition | `MOBILE#9876543210` |
| `GSI2_SK` | GSI2 Sort | `JOBCARD#2026-05-24T15:50:00Z` |

### All Fields (Full Schema)

```
IDENTITY
  entity_type       : "JOBCARD"
  job_card_id       : "abc123-uuid"
  job_card_no       : "MC-JC-000001"       ← human readable, auto-incremented
  workshop_id       : "WS9FF058FD"
  created_by        : "<cognito_sub>"       ← who created it
  status            : DRAFT | RFE | ESTIMATE | WIP | READY | INVOICED | DELIVERED | CANCELLED
  draft_step        : VEHICLE | CUSTOMER | WORK | COMPLETE

VEHICLE
  vehicle_number    : "KA01AB1234"
  meter_reading     : 54890
  daily_running     : 35
  chassis_number    : "MA3FJEB1S00679281"
  engine_number     : "K12MN7782"
  company           : "Maruti"
  car_model         : "Swift"
  year              : "2022"
  variant           : "Petrol / Top model"
  car_colour        : "White"
  fuel_type         : "Petrol"
  inside_workshop   : true
  work_type         : "Service"
  advisor           : "Rakesh"
  delivery_date     : "2026-05-25"

CUSTOMER
  customer_name     : "Rahul Verma"
  mobile            : "9876543210"
  alternate_number  : "9123456780"
  customer_email    : "rahul@example.com"
  house             : "12A"
  area              : "MG Road"
  city              : "Bengaluru"
  state             : "Karnataka"
  pincode           : "560001"
  driver_name       : "Kiran"
  birth_date        : "1992-08-16"
  customer_type     : "individual"

WORK
  no_problem_mentioned : false
  problems             : ["Engine noise on startup", "Brake pedal feels hard"]

TIMESTAMPS
  created_at        : "2026-05-24T15:50:00Z"
  updated_at        : "2026-05-24T15:55:00Z"
```

### Payment Records (child of Job Card)

```
PK            : "JOBCARD#<job_card_id>"
SK            : "PAYMENT#<payment_id>"
entity_type   : "PAYMENT"
payment_id    : "<uuid>"
method        : "Cash" | "Card" | "UPI" | "Cheque" | "NetBanking"
bank_name     : ""
cheque_number : ""
amount        : 1000
payment_date  : "2026-05-24"
created_by    : "<cognito_sub>"
created_at    : "2026-05-24T15:50:00Z"
```

---

## 3. Access Patterns & GSI Usage

| What you want to query | How |
|---|---|
| All job cards for a workshop | `PK = WORKSHOP#WS9FF058FD`, SK begins_with `JOBCARD#` |
| Job cards by status (kanban) | GSI1: `GSI1_PK = WORKSHOP#WS9FF058FD`, `GSI1_SK` begins_with `STATUS#WIP` |
| Job cards by status + date range | GSI1: `GSI1_PK`, `GSI1_SK` between `STATUS#WIP#2026-05-01` and `STATUS#WIP#2026-05-31` |
| All job cards for a mobile number | GSI2: `GSI2_PK = MOBILE#9876543210` |
| Fetch one job card | `PK = WORKSHOP#<id>`, `SK = JOBCARD#<id>` |
| All payments for a job card | `PK = JOBCARD#<id>`, SK begins_with `PAYMENT#` |

---

## 4. Lambda Functions — Naming Convention & Responsibilities

**Convention:** `fn-JobCard-<Action>` — easy to search in AWS console

| Lambda Name | Method | Endpoint | Responsibility |
|---|---|---|---|
| `fn-JobCard-InitDraft` | POST | `/jobcards` | Step 1: Create draft with vehicle data |
| `fn-JobCard-SaveCustomer` | PUT | `/jobcards/{id}/customer` | Step 2: Add customer data to draft |
| `fn-JobCard-SaveWork` | PUT | `/jobcards/{id}/work` | Step 3: Add work/problems to draft |
| `fn-JobCard-PhotosHandler` | PUT/DELETE | `/jobcards/{id}/photos/{view}` | Step 4: Upload, replace, or delete photos (front, back, left, right) |
| `fn-JobCard-List` | GET | `/jobcards` | List all with optional status filter |
| `fn-JobCard-GetById` | GET | `/jobcards/{id}` | Get single full job card with photos & fresh URLs |
| `fn-JobCard-UpdateStatus` | PUT | `/jobcards/{id}/status` | Step 5: Finalize card (validates all 4 photos) & workflow stages |
| `fn-JobCard-AddPayment` | POST | `/jobcards/{id}/payments` | Add payment anytime |
| `fn-JobCard-GetPayments` | GET | `/jobcards/{id}/payments` | List all payments for a job card |

---

## 5. Step-by-Step Save Flow

```
User opens "New Job Card"

PAGE 1 — Vehicle Details
  User fills vehicle form → clicks NEXT
  → POST /jobcards
  → fn-JobCard-InitDraft runs
  → Saves record: status=DRAFT, draft_step=VEHICLE
  → Returns: { job_card_id: "abc123" }
  → Frontend stores job_card_id in local state

PAGE 2 — Customer Details
  User fills customer form → clicks NEXT
  → PUT /jobcards/abc123/customer
  → fn-JobCard-SaveCustomer runs
  → Updates: draft_step=CUSTOMER
  → GSI1_SK stays: STATUS#DRAFT#<date>

PAGE 3 — Work / Problems
  User fills problems → clicks SUBMIT
  → PUT /jobcards/abc123/work
  → fn-JobCard-SaveWork runs
  → Updates: status=RFE, draft_step=COMPLETE
  → GSI1_SK changes to: STATUS#RFE#<date>
  → Job Card now appears in Kanban board ✅

PAYMENT (anytime)
  → POST /jobcards/abc123/payments
  → fn-JobCard-AddPayment runs
  → Saves payment as child record
```

---

## 6. Job Card Number Generation

Human-readable job card numbers like `MC-JC-000001` need to be sequential.
DynamoDB does not have auto-increment, so we use a **Counter record**:

```
PK: WORKSHOP#WS9FF058FD
SK: COUNTER#JOBCARD
current_value: 42
```

In the Lambda, we use `ADD` (atomic increment) to get the next number:
```python
response = table.update_item(
    Key={'PK': f'WORKSHOP#{workshop_id}', 'SK': 'COUNTER#JOBCARD'},
    UpdateExpression='ADD current_value :inc',
    ExpressionAttributeValues={':inc': 1},
    ReturnValues='UPDATED_NEW'
)
job_card_number = f"MC-JC-{int(response['Attributes']['current_value']):06d}"
# Result: MC-JC-000001, MC-JC-000002, etc.
```

---

## 7. How It Connects to User (JWT Token)

Every Lambda reads `workshop_id` and `cognito_sub` from the **JWT token** — not from the request body:

```python
claims = event['requestContext']['authorizer']['claims']
workshop_id = claims['custom:workshop_id']  # WS9FF058FD
user_sub    = claims['sub']                 # c4669418-...
user_name   = claims['name']               # Archana P Babu
```

This means:
- A user can only create/view job cards for THEIR workshop
- No way to spoof another workshop's data
- `created_by` is always the logged-in user's sub

---

## 8. API Gateway Routes to Add

Add these to `GarageAPI` in API Gateway:

```
/jobcards
  POST   → fn-JobCard-InitDraft      [CognitoAuthorizer]
  GET    → fn-JobCard-List           [CognitoAuthorizer]

/jobcards/{id}
  GET    → fn-JobCard-GetById        [CognitoAuthorizer]

/jobcards/{id}/customer
  PUT    → fn-JobCard-SaveCustomer   [CognitoAuthorizer]

/jobcards/{id}/work
  PUT    → fn-JobCard-SaveWork       [CognitoAuthorizer]

/jobcards/{id}/photos/{view}
  PUT    → fn-JobCard-PhotosHandler  [CognitoAuthorizer]
  DELETE → fn-JobCard-PhotosHandler  [CognitoAuthorizer]

/jobcards/{id}/status
  PUT    → fn-JobCard-UpdateStatus   [CognitoAuthorizer]

/jobcards/{id}/payments
  POST   → fn-JobCard-AddPayment     [CognitoAuthorizer]
  GET    → fn-JobCard-GetPayments    [CognitoAuthorizer]
```

---

## 9. Environment Variables for All Job Card Lambdas

| Key | Value |
|---|---|
| `DYNAMODB_TABLE_NAME` | `MotoCultData` |
| `AWS_REGION` | `ap-south-1` |

---

## ➡️ Next: Lambda Code (05_JobCard_Lambda_Code.md)
