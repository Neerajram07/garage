# Master Blueprint: Garage Management System (GMS)
### Tech Stack: AWS Cognito + DynamoDB + Lambda + API Gateway + React

---

## System Overview

```
[React Frontend (S3/Amplify)]
        |
        | (HTTPS)
        ▼
[AWS API Gateway]  ←── Cognito JWT Authorizer
        |
        ▼
[AWS Lambda Functions]
        |
        ▼
[Amazon DynamoDB (MotoCultData)]

[AWS Cognito User Pool] ──► [Post Confirmation Lambda Trigger] ──► DynamoDB
```

---

## PART 1: AWS Resource Names & Settings (Exact)

Use these **exact names** everywhere for consistency.

| AWS Resource | Name to Use |
|---|---|
| DynamoDB Table | `MotoCultData` |
| DynamoDB PK | `PK` (String) |
| DynamoDB SK | `SK` (String) |
| DynamoDB GSI 1 | `GSI1` (GSI1_PK + GSI1_SK) |
| DynamoDB GSI 2 | `GSI2` (GSI2_PK + GSI2_SK) |
| Cognito User Pool | `GarageUserPool` |
| Cognito App Client | `GarageWebClient` |
| Lambda: Sync User | `fn-SyncUserToDynamo` |
| Lambda: Create User | `fn-AdminCreateUser` |
| Lambda: Customers | `fn-CustomersHandler` |
| Lambda: Vehicles | `fn-VehiclesHandler` |
| Lambda: Job Cards | `fn-JobCardsHandler` |
| Lambda: Invoices | `fn-InvoicesHandler` |
| Lambda: Payments | `fn-PaymentsHandler` |
| Lambda: Inventory | `fn-InventoryHandler` |
| Lambda: Reports | `fn-ReportsHandler` |
| API Gateway | `GarageAPI` |
| IAM Role (Lambda) | `gms-lambda-execution-role` |
| S3 Bucket (Frontend) | `garage-frontend-app` |

---

## PART 2: DynamoDB — Full Table Design

**Table Name:** `MotoCultData`
**Billing Mode:** On-Demand (Pay-per-request)
**PK:** `PK` (String) | **SK:** `SK` (String)

### Access Pattern Strategy (NoSQL Key Design)

All data for one workshop lives under `WORKSHOP#<WorkshopID>`. This makes the system **multi-tenant** from day one — you can serve multiple garages later without changing the schema.

---

### Entity 1: Workshop (The Root)

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | e.g. `WORKSHOP#WS001` |
| SK | `#METADATA` | Always `#METADATA` |
| entity_type | `WORKSHOP` | |
| workshop_name | String | e.g. "The Moto Cult" |
| owner_name | String | |
| mobile_no | String | |
| email | String | |
| gstin | String | GST Number |
| address | String | |
| logo_url | String | S3 URL |
| subscription_plan | String | `Basic`, `Pro`, `Enterprise` |
| created_at | String | ISO-8601 |

---

### Entity 2: Users (Staff)

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `USER#<CognitoSubID>` | UUID from Cognito |
| entity_type | `USER` | |
| cognito_sub | String | |
| email | String | |
| name | String | |
| role | String | `Admin`, `ServiceAdvisor`, `Technician`, `Receptionist` |
| mobile_no | String | |
| status | String | `Active`, `Inactive` |
| created_at | String | ISO-8601 |
| GSI1_PK | `USER#<CognitoSubID>` | For fetching user by their own ID |
| GSI1_SK | `#PROFILE` | |

---

### Entity 3: Customers

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `CUSTOMER#<CustomerID>` | UUID v4 |
| entity_type | `CUSTOMER` | |
| customer_id | String | |
| name | String | Required |
| mobile_no | String | Required |
| alt_mobile_no | String | |
| email | String | |
| customer_type | String | `Individual`, `Corporate`, `Fleet`, `SEZ` |
| address_line1 | String | |
| city | String | |
| state | String | |
| pincode | String | |
| birth_date | String | YYYY-MM-DD |
| created_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `MOBILE#<MobileNo>` | For search by mobile number |

---

### Entity 4: Vehicles

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `VEHICLE#<RegistrationNo>` | e.g. `VEHICLE#TN09AB1234` |
| entity_type | `VEHICLE` | |
| registration_no | String | |
| customer_id | String | Links to Customer |
| make | String | Brand |
| model | String | |
| year | Number | |
| fuel_type | String | `Petrol`, `Diesel`, `Electric`, `CNG`, `Hybrid` |
| colour | String | |
| vin | String | |
| engine_no | String | |
| insurance_expiry | String | Date |
| created_at | String | ISO-8601 |
| GSI1_PK | `CUSTOMER#<CustomerID>` | |
| GSI1_SK | `VEHICLE#<RegistrationNo>` | |

---

### Entity 5: Job Cards

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `JOBCARD#<JobCardID>` | UUID v4 |
| entity_type | `JOBCARD` | |
| job_card_no | String | e.g. `GMS-J000001` |
| vehicle_reg_no | String | |
| customer_id | String | |
| customer_name | String | Denormalized |
| customer_mobile | String | Denormalized |
| service_advisor_id | String | |
| technician_id | String | |
| status | String | `RFE`, `Estimate`, `WIP`, `Ready`, `Invoiced`, `Delivered`, `Cancelled` |
| odometer_in | Number | |
| odometer_out | Number | |
| fuel_level | String | `E`, `1/4`, `1/2`, `3/4`, `F` |
| arrival_date | String | ISO-8601 |
| est_delivery_date | String | ISO-8601 |
| actual_delivery_date | String | ISO-8601 |
| complaints | List | Array of strings |
| internal_notes | String | |
| created_at | String | ISO-8601 |
| updated_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `STATUS#<Status>#<CreatedAt>` | Filter Kanban by status |
| GSI2_PK | `CUSTOMER#<CustomerID>` | |
| GSI2_SK | `JOBCARD#<CreatedAt>` | Customer service history |

---

### Entity 6: Estimates

| Attribute | Value | Notes |
|---|---|---|
| PK | `JOBCARD#<JobCardID>` | |
| SK | `ESTIMATE#<EstimateID>` | |
| entity_type | `ESTIMATE` | |
| estimate_no | String | e.g. `GMS-E000001` |
| status | String | `Draft`, `Sent`, `Approved`, `Rejected` |
| items | List | Array of parts/labour objects |
| grand_total | Number | |
| created_at | String | ISO-8601 |

---

### Entity 7: Invoices

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `INVOICE#<InvoiceID>` | UUID v4 |
| entity_type | `INVOICE` | |
| invoice_no | String | e.g. `GMS-I000001` |
| job_card_id | String | |
| customer_id | String | |
| customer_name | String | Denormalized |
| vehicle_reg_no | String | Denormalized |
| invoice_date | String | ISO-8601 |
| sub_total | Number | |
| total_discount | Number | |
| total_tax | Number | |
| grand_total | Number | |
| amount_paid | Number | |
| balance_amount | Number | |
| invoice_status | String | `Draft`, `Sent`, `PartiallyPaid`, `Paid`, `Cancelled` |
| created_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `INVOICE#<InvoiceDate>` | |

---

### Entity 8: Invoice Items

| Attribute | Value | Notes |
|---|---|---|
| PK | `INVOICE#<InvoiceID>` | |
| SK | `ITEM#<ItemID>` | UUID v4 |
| entity_type | `INVOICE_ITEM` | |
| item_type | String | `Part`, `Labour`, `Consumable` |
| item_name | String | |
| hsn_sac_code | String | |
| quantity | Number | |
| unit_price | Number | |
| discount_value | Number | |
| discount_type | String | `Percentage`, `Fixed` |
| tax_percent | Number | |
| tax_amount | Number | |
| total_amount | Number | |

---

### Entity 9: Payments

| Attribute | Value | Notes |
|---|---|---|
| PK | `INVOICE#<InvoiceID>` | |
| SK | `PAYMENT#<PaymentID>` | UUID v4 |
| entity_type | `PAYMENT` | |
| receipt_no | String | e.g. `GMS-R000001` |
| payment_type | String | `Cash`, `Card`, `UPI`, `NetBanking`, `Cheque` |
| upi_ref | String | |
| bank_name | String | |
| cheque_no | String | |
| amount | Number | |
| payment_date | String | ISO-8601 |
| collected_by | String | User ID |
| remarks | String | |

---

### Entity 10: Inventory / Spare Parts

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `PART#<PartID>` | UUID v4 |
| entity_type | `PART` | |
| part_name | String | |
| part_number | String | SKU/OEM |
| category | String | |
| unit | String | `Pcs`, `Ltr`, `Set` |
| selling_price | Number | |
| purchase_price | Number | |
| current_stock | Number | |
| min_stock_alert | Number | |
| hsn_code | String | |
| tax_percent | Number | |
| created_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `PART#<PartNumber>` | |

---

### Entity 11: Expenses

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `EXPENSE#<ExpenseID>` | UUID v4 |
| entity_type | `EXPENSE` | |
| expense_type | String | `Salary`, `Rent`, `Utilities`, `Parts Purchase`, `Other` |
| vendor_name | String | |
| amount | Number | |
| expense_date | String | ISO-8601 |
| bill_no | String | |
| notes | String | |
| created_by | String | User ID |

---

### Entity 12: Roles (RBAC — Custom Permissions)

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `ROLE#<RoleName>` | e.g. `ROLE#FloorManager` |
| entity_type | `ROLE` | |
| role_name | String | Display name |
| permissions | List | e.g. `["VIEW_JOBCARDS", "EDIT_STATUS"]` |
| created_at | String | ISO-8601 |

---

## PART 3: Lambda Functions

### Group A — Cognito Triggers
| Function Name | Trigger | What it does |
|---|---|---|
| `fn-SyncUserToDynamo` | Post Confirmation | Writes USER record to DynamoDB |

### Group B — Admin
| Function | Method | Endpoint |
|---|---|---|
| `fn-AdminCreateUser` | POST | `/admin/users` |
| `fn-AdminListUsers` | GET | `/admin/users` |
| `fn-AdminUpdateUser` | PUT | `/admin/users/{userId}` |

### Group C — Core Business
| Function | Methods | Endpoint |
|---|---|---|
| `fn-CustomersHandler` | GET, POST, PUT | `/customers`, `/customers/{id}` |
| `fn-VehiclesHandler` | GET, POST, PUT | `/vehicles`, `/vehicles/{id}` |
| `fn-JobCardsHandler` | GET, POST, PUT | `/jobcards`, `/jobcards/{id}` |
| `fn-InvoicesHandler` | GET, POST, PUT | `/invoices`, `/invoices/{id}` |
| `fn-PaymentsHandler` | GET, POST | `/invoices/{id}/payments` |
| `fn-InventoryHandler` | GET, POST, PUT | `/inventory` |
| `fn-ReportsHandler` | GET | `/reports/revenue`, `/reports/expenses` |

---

## PART 4: Scalability Considerations

| Design Decision | Why It Scales |
|---|---|
| Multi-tenant `WORKSHOP#<ID>` PK | Serve multiple garages from one table |
| Custom Cognito attributes | JWT carries workshop context without extra DB calls |
| Denormalized customer_name on Job Card | Fast list views |
| GSI on `STATUS#<Status>#<Date>` | Efficient Kanban board queries |
| Separate Invoice + Invoice Items | Unlimited line items |
| `min_stock_alert` on Inventory | Ready for low-stock Lambda alerts |
| `ROLE#<RoleName>` entity | Custom permissions per workshop |
