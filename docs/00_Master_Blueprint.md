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

### Entity 2: Users (Staff — App Access)

> These are employees who **can log in** to the app. Created via `fn-AdminCreateUser`.
> Stored in `MotoCultData`. Has a Cognito account.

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
| monthly_salary | Number | Base salary used for payroll |
| status | String | `Active`, `Inactive` |
| payroll_employee_id | String | **Link to `EMPLOYEE#` in PayrollData** — set if promoted from payroll-only |
| created_at | String | ISO-8601 |
| GSI1_PK | `USER#<CognitoSubID>` | For fetching user by their own ID |
| GSI1_SK | `#PROFILE` | |

---

### Entity 2b: Payroll-Only Employees (No App Access)

> Staff who exist **only for payroll tracking** — no Cognito account, cannot log in.
> Stored in `PayrollData`. Created via `POST /payroll/employees`.
> Can be **promoted** later by Admin via `fn-AdminCreateUser` with `payrollEmployeeId` field.

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `EMPLOYEE#<EmpID>` | e.g. `EMPLOYEE#EMP-A1B2C3D4` |
| entity_type | `PAYROLL_EMPLOYEE` | |
| employee_id | String | e.g. `EMP-A1B2C3D4` |
| name | String | |
| role | String | e.g. `Technician`, `Helper`, `Cleaner` |
| monthly_salary | Number | |
| suspended | Boolean | `false` by default |
| cognito_sub | String | **null until promoted** — set when Admin gives app credentials |
| created_by | String | Admin User ID |
| created_at | String | ISO-8601 |
| updated_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `EMPLOYEE#<EmpID>` | |

---

### Employee Lifecycle (Payroll → App User)

```
STAGE 1: Payroll-Only Employee
  Admin: POST /payroll/employees
  → EMPLOYEE#EMP-001 created in PayrollData
  → No Cognito account
  → Cannot log in
  → Payroll/attendance tracking active ✅

         (after weeks/months/years...)

STAGE 2: Promotion to App User
  Admin: POST /admin/users  with { payrollEmployeeId: "EMP-001" }
  → Cognito account created (username + temp password)
  → USER#<cognitoSub> created in MotoCultData
  → EMPLOYEE#EMP-001 updated: cognito_sub = <sub>  (link set)
  → USER#<sub> gets:  payroll_employee_id = "EMP-001" (back-link)
  → All existing payroll history PRESERVED ✅
  → Employee can now log in ✅
```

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

### Entity 13: Attendance (Admin-Only)

> **Rule:** Admin can mark or edit attendance for **any date** — today, past weeks, past months. No restriction on backdating.

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `ATTENDANCE#<UserID>#<Date>` | e.g. `ATTENDANCE#uuid123#2026-05-20` |
| entity_type | `ATTENDANCE` | |
| user_id | String | Cognito Sub of staff member |
| user_name | String | Denormalized for fast display |
| date | String | `YYYY-MM-DD` — can be any past/present date |
| status | String | `Present`, `Absent`, `Half Day`, `On Leave`, `Holiday` |
| check_in | String | `HH:MM` — optional |
| check_out | String | `HH:MM` — optional |
| overtime_hours | Number | Extra hours worked, if any |
| notes | String | e.g. "Applied retroactively" |
| marked_by | String | Admin User ID who created/edited the record |
| created_at | String | ISO-8601 timestamp of when record was saved |
| updated_at | String | ISO-8601 timestamp of last edit |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `ATTENDANCE#<Date>#<UserID>` | Query all staff attendance for a given date |
| GSI2_PK | `USER#<UserID>` | |
| GSI2_SK | `ATTENDANCE#<Date>` | Query attendance history for one staff member |

---

### Entity 14: Payroll (Admin-Only)

> **Rule:** Admin-only. Payroll records are generated per staff member per month. Linked to attendance data.

| Attribute | Value | Notes |
|---|---|---|
| PK | `WORKSHOP#<WorkshopID>` | |
| SK | `PAYROLL#<UserID>#<Month>` | e.g. `PAYROLL#uuid123#2026-05` |
| entity_type | `PAYROLL` | |
| user_id | String | Cognito Sub of staff member |
| user_name | String | Denormalized |
| month | String | `YYYY-MM` — payroll period |
| base_salary | Number | Fixed monthly salary |
| working_days | Number | Total working days in the month |
| present_days | Number | Days marked Present or Half Day (0.5) |
| absent_days | Number | Days marked Absent |
| overtime_hours | Number | Total overtime hours in the month |
| overtime_pay | Number | Calculated overtime payout |
| gross_salary | Number | `(base_salary / working_days) * present_days + overtime_pay` |
| deductions | Number | PF, ESI, advances, etc. |
| deduction_notes | String | Breakdown of deductions |
| net_salary | Number | `gross_salary - deductions` |
| payment_status | String | `Pending`, `Paid`, `On Hold` |
| payment_date | String | ISO-8601 — date salary was disbursed |
| payment_mode | String | `Bank Transfer`, `Cash`, `Cheque`, `UPI` |
| transaction_ref | String | UTR / cheque no / reference |
| generated_by | String | Admin User ID |
| created_at | String | ISO-8601 |
| updated_at | String | ISO-8601 |
| GSI1_PK | `WORKSHOP#<WorkshopID>` | |
| GSI1_SK | `PAYROLL#<Month>#<UserID>` | List all payroll for a given month |
| GSI2_PK | `USER#<UserID>` | |
| GSI2_SK | `PAYROLL#<Month>` | Payroll history for one staff member |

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
| `fn-AttendanceHandler` | GET, POST, PUT | `/admin/attendance`, `/admin/attendance/{userId}/{date}` |
| `fn-PayrollHandler` | GET, POST, PUT | `/admin/payroll`, `/admin/payroll/{userId}/{month}` |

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
| `ATTENDANCE#<UserID>#<Date>` SK | Backdated entry allowed — no date restriction |
| GSI2 on `USER#<UserID>` for Attendance | Per-staff monthly attendance history in one query |
| `PAYROLL#<UserID>#<Month>` SK | One payroll record per staff per month, idempotent |
| `gross_salary` formula stored on record | Audit trail — payroll locked after disbursement |
