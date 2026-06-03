# MODULE 9: Postman Testing Guide
## Complete API Test Order — Admin Create User → All Payroll APIs

> **Base URL:** `https://<your-api-id>.execute-api.ap-south-2.amazonaws.com/prod`
> **Workshop ID in token:** `WS001` (comes from your Admin's JWT automatically)

---

# STEP 0: Get Your Admin JWT Token

Before testing anything, log in as Admin to get a Bearer token.

**How to get the token:**
1. Open your Angular app → Login as Admin
2. Open Browser DevTools → Application → Local Storage → copy the `idToken`
3. In Postman → **Authorization** tab → Type: `Bearer Token` → paste the token

OR use AWS CLI:
```bash
aws cognito-idp initiate-auth \
  --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=admin@themotocult.com,PASSWORD=YourAdminPassword \
  --client-id <your-app-client-id>
```
Copy the `IdToken` from the response.

> **Add to Postman:** Create a Collection Variable called `token` and paste the IdToken.
> Then in each request: Authorization → Bearer Token → `{{token}}`

---

# STEP 1: Create App User (Technician with Cognito Login)

**This employee will be able to log in to the app.**

```
Method: POST
URL:    {{base_url}}/admin/users
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "email":         "ravi.kumar@themotocult.com",
  "name":          "Ravi Kumar",
  "role":          "Technician",
  "monthlySalary": 22000,
  "mobileNo":      "9876543210"
}
```

**Expected Response (201):**
```json
{
  "message":       "Employee created successfully",
  "employeeId":    "abc123-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":         "ravi.kumar@themotocult.com",
  "name":          "Ravi Kumar",
  "role":          "Technician",
  "monthlySalary": 22000,
  "cognitoStatus": "FORCE_CHANGE_PASSWORD"
}
```

> 📌 **Save the `employeeId` (cognito_sub)** — you'll use it later as reference.
> Let's call it `RAVI_SUB` = `abc123-xxxx-xxxx-xxxx-xxxxxxxxxxxx`

---

# STEP 1A: Create App User Silently (With Toggle & Custom Password)

**Creates a Cognito app login and user profile, but suppresses the welcome email and uses a custom password.**

```
Method: POST
URL:    {{base_url}}/admin/users
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "email":             "silence@themotocult.com",
  "name":              "Silent Sam",
  "role":              "ServiceAdvisor",
  "monthlySalary":     18000,
  "mobileNo":          "9876543211",
  "createCredentials": false,
  "password":          "SecretPass@999"
}
```

**Expected Response (201):**
```json
{
  "message":          "Employee created successfully",
  "employeeId":        "xyz789-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":             "silence@themotocult.com",
  "name":              "Silent Sam",
  "role":              "ServiceAdvisor",
  "monthlySalary":     18000,
  "cognitoStatus":     "FORCE_CHANGE_PASSWORD",
  "credentialsSent":   false,
  "note":              "No email sent. Share credentials manually with the employee."
}
```

---

# STEP 1B: Disable / Enable App User Access

**Admin can disable a user to revoke their app access instantly, or re-enable them.**

```
Method: PATCH
URL:    {{base_url}}/admin/users/{{RAVI_SUB}}/status
Auth:   Bearer {{token}}
```

**Body (raw JSON) — Disable:**
```json
{
  "status": "Inactive"
}
```

**Expected Response (200):**
```json
{
  "userId":  "abc123-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":   "ravi.kumar@themotocult.com",
  "status":  "Inactive",
  "message": "User successfully marked as Inactive"
}
```

**Body (raw JSON) — Re-enable:**
```json
{
  "status": "Active"
}
```

**Expected Response (200):**
```json
{
  "userId":  "abc123-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":   "ravi.kumar@themotocult.com",
  "status":  "Active",
  "message": "User successfully marked as Active"
}
```

---

# STEP 1C: Get All Dynamic Roles

**Retrieve all role definitions from DynamoDB to load dropdowns in your frontend.**

```
Method: GET
URL:    {{base_url}}/admin/roles
Auth:   Bearer {{token}}
```

**Expected Response (200):**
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

# STEP 1D: Hard Delete App User

**Permanently delete an app user from Cognito and DynamoDB (use only if created by mistake).**

```
Method: DELETE
URL:    {{base_url}}/admin/users/{{SILENT_SAM_SUB}}
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "message": "User deleted successfully",
  "userId":  "xyz789-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
}
```

---

# STEP 1E: Update App User Profile

**Updates an app user's profile details. Synchronizes name and role changes to Cognito automatically.**

```
Method: PUT
URL:    {{base_url}}/admin/users/{{RAVI_SUB}}
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "name":          "Ravi Kumar Senior",
  "role":          "ServiceAdvisor",
  "monthlySalary": 25000,
  "mobileNo":      "9876543210"
}
```

**Expected Response (200):**
```json
{
  "message":       "User profile updated successfully",
  "userId":        "abc123-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "email":         "ravi.kumar@themotocult.com",
  "name":          "Ravi Kumar Senior",
  "role":          "ServiceAdvisor",
  "monthlySalary": 25000,
  "mobileNo":      "9876543210",
  "updatedAt":     "2026-06-03T..."
}
```

---

---

# STEP 2: Create Payroll-Only Employee (Helper — No App Access)

**This employee has NO Cognito account. Only tracked for payroll.**

```
Method: POST
URL:    {{base_url}}/payroll/employees
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "name":          "Muthu Selvam",
  "designation":   "Workshop Helper",
  "monthlySalary": 12000
}
```

**Expected Response (201):**
```json
{
  "employeeId":    "EMP-A1B2C3D4",
  "name":          "Muthu Selvam",
  "role":          "Staff",
  "designation":   "Workshop Helper",
  "monthlySalary": 12000,
  "suspended":     false,
  "status":        "Active",
  "isAppUser":     false
}
```

> 📌 **Save the `employeeId`** → `MUTHU_ID` = `EMP-A1B2C3D4`

---

# STEP 3: List All Employees (Verify Both Created)

```
Method: GET
URL:    {{base_url}}/payroll/employees
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "employees": [
    {
      "employeeId":  "EMP-A1B2C3D4",
      "name":        "Muthu Selvam",
      "role":        "Staff",
      "designation": "Workshop Helper",
      "isAppUser":   false,
      "cognitoSub":  null
    }
  ],
  "count": 1
}
```

> ⚠️ Note: Ravi Kumar (Step 1) is in `MotoCultData`, NOT in `PayrollData`.
> He won't appear here until he's added to PayrollData as well.
> For now Muthu is your only payroll-tracked employee.

**Try filter:**
```
GET {{base_url}}/payroll/employees?status=active
GET {{base_url}}/payroll/employees?status=suspended
```

---

# STEP 4: Get Employees With Salary Breakdown (May 2026)

```
Method: GET
URL:    {{base_url}}/payroll/employees?month=2026-05
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "employees": [
    {
      "employeeId":      "EMP-A1B2C3D4",
      "name":            "Muthu Selvam",
      "monthlySalary":   12000,
      "totalWorkingDays": 31,
      "presentDays":     0,
      "halfDays":        0,
      "leaveDays":       0,
      "payableDays":     0,
      "todayAttendance": "Not Marked",
      "grossPay":        0,
      "advancePaid":     0,
      "extraPay":        0,
      "netPay":          0
    }
  ],
  "month": "2026-05"
}
```

> Attendance/advances are all 0 because nothing marked yet. This changes in next steps.

---

# STEP 5: Bulk Mark Attendance (Today — May 29, 2026)

```
Method: POST
URL:    {{base_url}}/payroll/attendance
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "date": "2026-05-29",
  "attendance": [
    { "employeeId": "EMP-A1B2C3D4", "status": "Present" }
  ]
}
```

**Expected Response (200):**
```json
{
  "date":    "2026-05-29",
  "marked":  1,
  "skipped": 0,
  "results": [
    { "employeeId": "EMP-A1B2C3D4", "status": "Present", "result": "marked" }
  ]
}
```

**Also mark some past dates (backdating — admin can do this):**

```json
{
  "date": "2026-05-28",
  "attendance": [
    { "employeeId": "EMP-A1B2C3D4", "status": "Present" }
  ]
}
```

```json
{
  "date": "2026-05-27",
  "attendance": [
    { "employeeId": "EMP-A1B2C3D4", "status": "Half Day" }
  ]
}
```

```json
{
  "date": "2026-05-26",
  "attendance": [
    { "employeeId": "EMP-A1B2C3D4", "status": "Leave" }
  ]
}
```

> Mark a few more Present dates for May (e.g., 2026-05-01 to 2026-05-25) to build up payroll data.

---

# STEP 6: Get Attendance For a Specific Date

```
Method: GET
URL:    {{base_url}}/payroll/attendance?date=2026-05-29
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "date": "2026-05-29",
  "attendance": [
    {
      "employeeId": "EMP-A1B2C3D4",
      "name":       "Muthu Selvam",
      "status":     "Present",
      "markedBy":   "<admin-cognito-sub>"
    }
  ],
  "count": 1
}
```

---

# STEP 7: Record an Advance Payment

```
Method: POST
URL:    {{base_url}}/payroll/advances
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "employeeId":  "EMP-A1B2C3D4",
  "amount":      2000,
  "date":        "2026-05-10",
  "paymentMode": "Cash",
  "note":        "Advance for house rent"
}
```

**Expected Response (201):**
```json
{
  "advanceId":   "ADV-XXXXXXXX",
  "employeeId":  "EMP-A1B2C3D4",
  "amount":      2000,
  "date":        "2026-05-10",
  "paymentMode": "Cash",
  "note":        "Advance for house rent"
}
```

> 📌 **Save the `advanceId`** for future reference.

---

# STEP 8: Get All Advances for Muthu

```
Method: GET
URL:    {{base_url}}/payroll/advances?employeeId=EMP-A1B2C3D4
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "advances": [
    {
      "advanceId":   "ADV-XXXXXXXX",
      "employeeId":  "EMP-A1B2C3D4",
      "amount":      2000,
      "date":        "2026-05-10",
      "paymentMode": "Cash",
      "note":        "Advance for house rent"
    }
  ],
  "count": 1
}
```

---

# STEP 9: Record an Extra Payment (Overtime / Sunday Work)

```
Method: POST
URL:    {{base_url}}/payroll/extra-payments
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "employeeId":  "EMP-A1B2C3D4",
  "amount":      500,
  "date":        "2026-05-18",
  "paymentType": "Overtime",
  "note":        "Worked on Sunday May 18"
}
```

**Expected Response (201):**
```json
{
  "extraPayId":  "EXT-XXXXXXXX",
  "employeeId":  "EMP-A1B2C3D4",
  "amount":      500,
  "date":        "2026-05-18",
  "paymentType": "Overtime",
  "note":        "Worked on Sunday May 18"
}
```

---

# STEP 10: Get Extra Payments for Muthu

```
Method: GET
URL:    {{base_url}}/payroll/extra-payments?employeeId=EMP-A1B2C3D4
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "extraPayments": [
    {
      "extraPayId":  "EXT-XXXXXXXX",
      "employeeId":  "EMP-A1B2C3D4",
      "amount":      500,
      "date":        "2026-05-18",
      "paymentType": "Overtime"
    }
  ],
  "count": 1
}
```

---

# STEP 11: Update Employee Details (Triggers Audit Record)

```
Method: PUT
URL:    {{base_url}}/payroll/employees/EMP-A1B2C3D4
Auth:   Bearer {{token}}
```

**Body (raw JSON) — promote his designation and give a raise:**
```json
{
  "designation":   "Senior Workshop Helper",
  "monthlySalary": 14000
}
```

**Expected Response (200):**
```json
{
  "employeeId":    "EMP-A1B2C3D4",
  "name":          "Muthu Selvam",
  "role":          "Staff",
  "designation":   "Senior Workshop Helper",
  "monthlySalary": 14000,
  "suspended":     false,
  "auditWritten":  true
}
```

> `auditWritten: true` means a history record was saved automatically.

---

# STEP 12: View Employee Change History

```
Method: GET
URL:    {{base_url}}/payroll/employees/EMP-A1B2C3D4/history
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "employeeId":    "EMP-A1B2C3D4",
  "name":          "Muthu Selvam",
  "role":          "Staff",
  "designation":   "Senior Workshop Helper",
  "monthlySalary": 14000,
  "totalChanges":  1,
  "history": [
    {
      "changedAt":  "2026-05-30T...",
      "changedBy":  "<admin-sub>",
      "oldValues":  { "designation": "Workshop Helper", "monthlySalary": 12000 },
      "newValues":  { "designation": "Senior Workshop Helper", "monthlySalary": 14000 }
    }
  ]
}
```

---

# STEP 13: Get Monthly Payroll Summary

```
Method: GET
URL:    {{base_url}}/payroll/summary?month=2026-05
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "billingMonth":        "2026-05",
  "totalEmployeesCount": 1,
  "totalAdvancesPaid":   2000,
  "totalExtraPaid":      500,
  "totalNetPayable":     8580,
  "employeeSummaries": [
    {
      "employeeId":    "EMP-A1B2C3D4",
      "name":          "Muthu Selvam",
      "monthlySalary": 14000,
      "presentDays":   20,
      "halfDays":      1,
      "leaveDays":     1,
      "payableDays":   20.5,
      "grossPay":      9290.32,
      "advancePaid":   2000,
      "extraPay":      500,
      "netPay":        7790.32
    }
  ]
}
```

---

# STEP 14: Suspend the Employee (Test Block)

```
Method: PATCH
URL:    {{base_url}}/payroll/employees/EMP-A1B2C3D4/suspension
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "suspended": true,
  "reason":    "On probation for absence"
}
```

**Expected Response (200):**
```json
{
  "employeeId": "EMP-A1B2C3D4",
  "suspended":  true,
  "status":     "Suspended"
}
```

**Now try to mark attendance for this suspended employee (should fail):**
```
POST {{base_url}}/payroll/attendance
Body: { "date": "2026-05-30", "attendance": [{ "employeeId": "EMP-A1B2C3D4", "status": "Present" }] }
```
**Expected: `422 EMPLOYEE_SUSPENDED`** ✅

**Reinstate the employee:**
```json
{
  "suspended": false,
  "reason":    "Back to work"
}
```

---

# STEP 15: Get Payroll Overview (Dashboard)

```
Method: GET
URL:    {{base_url}}/payroll/overview?month=2026-05
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "month":              "2026-05",
  "totalEmployees":     1,
  "totalPayable":       7790.32,
  "totalAdvances":      2000,
  "totalExtra":         500,
  "presentToday":       1,
  "absentToday":        0,
  "notMarkedToday":     0
}
```

---

# STEP 16: Calculate Payroll Cycle

```
Method: POST
URL:    {{base_url}}/payroll/cycles/CYCLE-2026-05-WS001/calculate
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "month": "2026-05"
}
```

**Expected Response (200):**
```json
{
  "cycleId":  "CYCLE-2026-05-WS001",
  "month":    "2026-05",
  "status":   "CALCULATED",
  "totalNetPayable": 7790.32
}
```

---

# STEP 17: Finalize the Payroll Cycle (LOCKS IT)

```
Method: POST
URL:    {{base_url}}/payroll/cycles/CYCLE-2026-05-WS001/finalize
Auth:   Bearer {{token}}
```

**Body (raw JSON):**
```json
{
  "confirmedBy": "Admin — Finalized May 2026 payroll"
}
```

**Expected Response (200):**
```json
{
  "cycleId":     "CYCLE-2026-05-WS001",
  "month":       "2026-05",
  "status":      "FINALIZED",
  "finalizedAt": "2026-05-30T..."
}
```

**Now try to mark attendance after finalize (should fail):**
```
POST {{base_url}}/payroll/attendance
```
**Expected: `409 CYCLE_FINALIZED`** ✅

---

# STEP 18: Get Payslips After Finalize

```
Method: GET
URL:    {{base_url}}/payroll/cycles/CYCLE-2026-05-WS001/payslips
Auth:   Bearer {{token}}
```

**Expected Response (200):**
```json
{
  "cycleId": "CYCLE-2026-05-WS001",
  "month":   "2026-05",
  "status":  "FINALIZED",
  "payslips": [
    {
      "employeeId":    "EMP-A1B2C3D4",
      "name":          "Muthu Selvam",
      "monthlySalary": 14000,
      "presentDays":   20,
      "grossPay":      9290.32,
      "advancePaid":   2000,
      "extraPay":      500,
      "netPay":        7790.32
    }
  ]
}
```

---

# STEP 19: Try to Delete Employee (Should Fail — Has Records)

```
Method: DELETE
URL:    {{base_url}}/payroll/employees/EMP-A1B2C3D4
Auth:   Bearer {{token}}
```

**Expected Response: `409 EMPLOYEE_HAS_RECORDS`**
```json
{
  "message": "Employee has existing payroll records. Suspend instead of deleting.",
  "code":    "EMPLOYEE_HAS_RECORDS"
}
```

> ✅ This is correct behaviour — employee with history cannot be hard deleted.

---

# STEP 20: Create a 2nd Payroll Employee and Delete (No History)

```
Method: POST
URL:    {{base_url}}/payroll/employees
Auth:   Bearer {{token}}
```

```json
{
  "name":          "Dummy Test Employee",
  "designation":   "Temp Worker",
  "monthlySalary": 8000
}
```

Note the ID (e.g., `EMP-TESTXXXX`), then immediately delete:

```
Method: DELETE
URL:    {{base_url}}/payroll/employees/EMP-TESTXXXX
Auth:   Bearer {{token}}
```

**Expected Response: `200 OK`** — deleted successfully (no records exist) ✅

---

# Quick Reference — Test Order Summary

| # | Method | Endpoint | Purpose |
|---|---|---|---|
| 1 | POST | `/admin/users` | Create Ravi (app user + Cognito) |
| 1A | POST | `/admin/users` | Create Sam (silently + custom password) |
| 1B | PATCH | `/admin/users/{userId}/status` | Toggle user status (Active / Inactive) |
| 1C | GET | `/admin/roles` | List all dynamic roles from DB |
| 1D | DELETE | `/admin/users/{userId}` | Hard delete user from Cognito & DB |
| 1E | PUT | `/admin/users/{userId}` | Update user profile details (sync with Cognito) |
| 2 | POST | `/payroll/employees` | Create Muthu (payroll-only) |
| 3 | GET | `/payroll/employees` | List all |
| 4 | GET | `/payroll/employees?month=2026-05` | With salary breakdown |
| 5 | POST | `/payroll/attendance` | Mark attendance (today + backdated) |
| 6 | GET | `/payroll/attendance?date=2026-05-29` | View attendance |
| 7 | POST | `/payroll/advances` | Record ₹2,000 advance |
| 8 | GET | `/payroll/advances?employeeId=EMP-A1B2C3D4` | List advances |
| 9 | POST | `/payroll/extra-payments` | Record ₹500 overtime |
| 10 | GET | `/payroll/extra-payments?employeeId=EMP-A1B2C3D4` | List extra payments |
| 11 | PUT | `/payroll/employees/EMP-A1B2C3D4` | Update designation + salary (audit written) |
| 12 | GET | `/payroll/employees/EMP-A1B2C3D4/history` | View change history |
| 13 | GET | `/payroll/summary?month=2026-05` | Monthly summary |
| 14 | PATCH | `/payroll/employees/EMP-A1B2C3D4/suspension` | Suspend → test block → reinstate |
| 15 | GET | `/payroll/overview?month=2026-05` | Dashboard overview |
| 16 | POST | `/payroll/cycles/CYCLE-2026-05-WS001/calculate` | Calculate payroll |
| 17 | POST | `/payroll/cycles/CYCLE-2026-05-WS001/finalize` | Finalize + lock |
| 18 | GET | `/payroll/cycles/CYCLE-2026-05-WS001/payslips` | View final payslips |
| 19 | DELETE | `/payroll/employees/EMP-A1B2C3D4` | Fail — has records (409) |
| 20 | DELETE | `/payroll/employees/EMP-TESTXXXX` | Pass — no records (200) |
