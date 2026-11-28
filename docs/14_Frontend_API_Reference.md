# MotoCult Garage — Unified Frontend API Reference

> **Base URL:** `https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev`  
> **Region:** `ap-south-2` (Hyderabad)  
> **Auth:** `Authorization: Bearer <Cognito ID Token>` (`idToken`, not `accessToken` — `custom:workshop_id` is only in the ID token)

---

## 1. Global Conventions

- **Headers:**
  - `Authorization: Bearer <idToken>` on all endpoints.
  - `Content-Type: application/json` on JSON `POST`, `PUT`, `PATCH` requests.
  - **Do NOT set `Content-Type`** manually for photo `PUT` (`FormData` sets `multipart/form-data; boundary=...` automatically).
  - `Idempotency-Key: crypto.randomUUID()` required on `POST /inventory`, `PATCH /inventory/{itemId}`, and `POST /inventory/{itemId}/consumptions`. Reuse the same key when retrying after a timeout or `401` refresh.
- **CORS:** `http://localhost:4200` and `https://dsrlkpnt47ogy.cloudfront.net` are supported with `Access-Control-Allow-Credentials: true`.

---

## 2. All Endpoints Overview

### A. Job Cards & Photos (`/jobcards`)

| Method | Path | Purpose | Key Body / Notes |
|---|---|---|---|
| `GET` | `/jobcards` | List job cards | Optional `?status=DRAFT\|RFE\|ESTIMATE\|WIP\|READY\|INVOICED\|DELIVERED\|CANCELLED` |
| `POST` | `/jobcards` | Create draft (Step 1) | `{ vehicle: { vehicleNumber, ... } }` → returns `job_card_id`, `job_card_no` |
| `GET` | `/jobcards/{id}` | Get full job card | Includes `vehicle`, `customer`, `work`, `payment`, `photos`, `photosComplete`, `missingViews`, `status`, `statusHistory` |
| `PUT` | `/jobcards/{id}/vehicle` | Update vehicle details | `{ vehicle: { ... } }` |
| `PUT` | `/jobcards/{id}/customer` | Save customer (Step 2) | `{ customer: { customerName, mobile, ... } }` |
| `PUT` | `/jobcards/{id}/work` | Save work/problems (Step 3) | `{ work: { noProblemMentioned, problems: [] } }` (keeps status `DRAFT` until photos uploaded) |
| `PUT` | `/jobcards/{id}/photos/{view}` | Upload/replace photo | `view` ∈ `front \| back \| left \| right`; `FormData` with `file` (`JPEG/PNG/WebP`, max `10 MiB`) |
| `DELETE` | `/jobcards/{id}/photos/{view}` | Delete draft photo | `204 No Content`; blocked on posted cards (`status !== 'DRAFT'`) |
| `PUT` | `/jobcards/{id}/status` | Finalize / update status | `{ status: "RFE", note?: "..." }`; returns `422 REQUIRED_PHOTOS_MISSING` if any of 4 photos missing |
| `GET` | `/jobcards/{id}/payments` | List payments | Returns payment records for job card |
| `POST` | `/jobcards/{id}/payments` | Add payment | `{ method, amount, paymentDate, bankName?, chequeNumber? }` |

*(Optional direct-to-S3 fallback if needed for large files: `POST /jobcards/{id}/photos/{view}/upload-url` and `POST /jobcards/{id}/photos/{view}/complete`.)*

---

### B. Inventory (`/inventory`)

| Method | Path | Purpose | Key Body / Notes |
|---|---|---|---|
| `GET` | `/inventory` | List & search items | `?limit=25&cursor=...&search=...` → `{ items, nextCursor }` |
| `POST` | `/inventory` | Add item | **Requires `Idempotency-Key`**. Required: `name`, `sku`, `unit`, `stock` (6 dp), `price` (2 dp INR). Optional: `category`, `supplier`, `location`, `notes` |
| `GET` | `/inventory/{itemId}` | Get item metadata & stock | Returns `Inventory` (includes `version`) |
| `PATCH` | `/inventory/{itemId}` | Edit metadata / set stock | **Requires `Idempotency-Key`** + `expectedVersion`. `stock` is absolute balance; `unit` locked after consumptions (`409 UNIT_LOCKED`) |
| `GET` | `/inventory/{itemId}/consumptions` | Consumption history | `?limit=25&cursor=...` → `{ items, nextCursor }` |
| `POST` | `/inventory/{itemId}/consumptions` | Allocate stock to job card | **Requires `Idempotency-Key`**. `{ jobId, quantity, expectedVersion }` → `{ item, consumption }` |

**Inventory Error Codes (`{ code, message }`):** `VALIDATION_ERROR` (`400`), `UNAUTHENTICATED` (`401`), `FORBIDDEN` (`403`), `NOT_FOUND` (`404`), `SKU_EXISTS` (`409`), `VERSION_CONFLICT` (`409`), `INSUFFICIENT_STOCK` (`409`), `UNIT_LOCKED` (`409`), `IDEMPOTENCY_CONFLICT` (`409`), `INTERNAL_ERROR` (`500`).

---

### C. Payroll (`/payroll`)

| Method | Path | Purpose | Key Query / Body |
|---|---|---|---|
| `GET` | `/payroll/overview` | Dashboard overview | `?month=YYYY-MM` |
| `GET` | `/payroll/summary` | Monthly aggregates | `?month=YYYY-MM` |
| `GET` | `/payroll/employees` | List employees | Optional `?status=active\|suspended` |
| `POST` | `/payroll/employees` | Create employee | `{ name, role, monthlySalary, ... }` |
| `PUT` | `/payroll/employees/{employeeId}` | Update employee | Writes audit record before saving |
| `GET` | `/payroll/employees/{employeeId}/history` | Employee audit trail | Full change history |
| `PATCH` | `/payroll/employees/{employeeId}/suspension` | Suspend / reinstate | Toggle suspension status |
| `DELETE` | `/payroll/employees/{employeeId}` | Delete employee | Hard delete |
| `GET` | `/payroll/attendance` | Get daily attendance | `?date=YYYY-MM-DD` |
| `POST` | `/payroll/attendance` | Bulk mark attendance | Bulk attendance payload for a date |
| `PUT` | `/payroll/attendance` | Update attendance | Single/batch attendance update |
| `GET` | `/payroll/advances` | List advances | `?month=YYYY-MM` or `?employeeId=&startDate=&endDate=` |
| `POST` | `/payroll/advances` | Record advance | Advance payment payload |
| `GET` | `/payroll/extra-payments` | List extra payments | `?month=YYYY-MM` or `?employeeId=` |
| `POST` | `/payroll/extra-payments` | Record extra payment | Overtime / bonus payload |
| `POST` | `/payroll/cycles/{cycleId}/calculate` | Calculate cycle | Moves cycle to `CALCULATED` |
| `POST` | `/payroll/cycles/{cycleId}/finalize` | Finalize & lock cycle | Locks cycle (no more edits) |
| `GET` | `/payroll/cycles/{cycleId}/payslips` | Get payslips | Printable payslips per employee |

---

### D. Admin & Users (`/admin`)

| Method | Path | Purpose | Key Body / Notes |
|---|---|---|---|
| `GET` | `/admin/roles` | List valid roles | Populate role dropdowns |
| `POST` | `/admin/users` | Create staff user | `{ email, name, role, workshop_id, payrollEmployeeId? }` |
| `PUT` | `/admin/users/{userId}` | Update staff user | Update user details/role |
| `PATCH` | `/admin/users/{userId}/status` | Activate / deactivate | `{ "status": "Active" \| "Inactive" }` (Admin only) |
| `DELETE` | `/admin/users/{userId}` | Delete staff user | Remove user |

---

### E. Detailed Schemas (Attendance, Cycles, Payslips, User Status)

> **Backend Source Docs:** `docs/07_Payroll_Lambda_Code.md`, `docs/08_AdminCreateUser_Setup.md`, `docs/05_JobCard_Lambda_Code.md`, `inventory.openapi.json`

#### 1. Attendance
- **`PUT /payroll/attendance`** (single upsert)
  - **Request:** `{ "employeeId": "string", "attendanceDate": "YYYY-MM-DD", "status": "PRESENT" | "HALF_DAY" | "LEAVE", "note"?: "string" }`
  - **Errors:** `400 VALIDATION_ERROR` / `INVALID_DATE`, `403 EMPLOYEE_NOT_FOUND`, `409` if cycle is `FINALIZED`
- **`POST /payroll/attendance`** (bulk upsert for a date)
  - **Request:** `{ "date": "YYYY-MM-DD", "attendance": [{ "employeeId": "string", "status": "Present" | "Half Day" | "Leave" }] }`
  - **Errors:** `400 MISSING_DATE` / `INVALID_DATE` / `VALIDATION_ERROR`, `409 CYCLE_FINALIZED`, `422` if employee is suspended

#### 2. Payroll Cycles (`cycleId` format: `<workshopId>#<YYYY-MM>`, e.g. `WS001#2026-05`)
- **`POST /payroll/cycles/{cycleId}/calculate`** (empty body)
  - **Response (`200`):**
    ```json
    {
      "message": "Payroll calculated successfully",
      "cycleId": "WS001#2026-05",
      "month": "2026-05",
      "currency": "INR",
      "status": "CALCULATED",
      "summary": {
        "employeeCount": 5,
        "advancePaid": 2000,
        "extraPay": 500,
        "grossPay": 75000,
        "netPay": 73500
      }
    }
    ```
  - **Errors:** `400 INVALID_CYCLE_ID` / `INVALID_MONTH`, `403 FORBIDDEN`, `404 CYCLE_NOT_FOUND`, `409 CYCLE_FINALIZED`
- **`POST /payroll/cycles/{cycleId}/finalize`** (empty body; cycle must be `CALCULATED` first)
  - **Response (`200`):** `{ "message": "...", "cycleId": "...", "month": "2026-05", "status": "FINALIZED", "finalizedBy": "<sub>", "finalizedAt": "<ISO-8601>" }`
  - **Errors:** `400 NOT_CALCULATED`, `403 FORBIDDEN`, `404 CYCLE_NOT_FOUND`, `409 CYCLE_FINALIZED`

#### 3. Payslips (`GET /payroll/cycles/{cycleId}/payslips`)
- **Response (`200`):**
  ```json
  {
    "cycleId": "WS001#2026-05",
    "month": "2026-05",
    "status": "CALCULATED",
    "currency": "INR",
    "count": 1,
    "payslips": [
      {
        "cycleId": "WS001#2026-05",
        "month": "2026-05",
        "employeeId": "string",
        "employeeName": "string",
        "role": "string",
        "monthlySalary": 15000,
        "totalDays": 31,
        "presentDays": 28,
        "halfDays": 1,
        "leaveDays": 2,
        "payableDays": 28.5,
        "grossPay": 13790.32,
        "advancePaid": 1000,
        "extraPay": 500,
        "netPay": 13290.32,
        "advances": [{ "id": "...", "amount": 1000, "paymentMode": "...", "paymentDate": "...", "note": "..." }],
        "extraPayments": [{ "id": "...", "paymentType": "...", "workDate": "...", "amount": 500, "reason": "..." }],
        "attendanceByDate": { "2026-05-01": "PRESENT" },
        "cycleStatus": "CALCULATED"
      }
    ]
  }
  ```

#### 4. Admin User Status (`PATCH /admin/users/{userId}/status`)
- **Request:** `{ "status": "Active" | "Inactive" }` *(Admin role only)*
- **Response (`200`):** `{ "userId": "...", "email": "...", "status": "Active", "message": "User successfully marked as Active" }`
- **Errors:** `400`, `403`, `404 User not found`

#### 5. Expenses / Transactions (`/expenses`)
> Note: Point `TransactionsApiService` to `https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev` (instead of `/api`) so the Cognito auth interceptor sends `Authorization: Bearer <idToken>`.

| Method | Path | Purpose | Key Query / Body |
|---|---|---|---|
| `GET` | `/expenses` | List expenses | Optional `?search=&status=&dateFrom=&dateTo=&sortBy=&sortDirection=&page=&pageSize=` → `{ data: Expense[], message, meta }` |
| `POST` | `/expenses` | Create expense | `Expense` JSON (`expenseType`, `billDate`, `invoiceAmount`, `amountPaid`, `vendor`, `jobcard`, `voucherNumber`, `billNumber`, `remarks`, optional `receipt`) → `200 { data, message }` |
| `PUT` | `/expenses/{id}` | Update expense | `Expense` JSON → `200 { data, message }` (recomputes `payableAmount` & `status`) |
| `DELETE` | `/expenses/{id}` | Delete expense | `200 { message }` |

---

## 3. Single Drop-in API Client (`garageApi.js`)

```javascript
const API_BASE = 'https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev';

async function apiRequest(path, { method = 'GET', token, body, idempotencyKey, isFormData = false } = {}) {
  const headers = {
    Authorization: `Bearer ${token}`,
  };
  if (!isFormData && body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (idempotencyKey) {
    headers['Idempotency-Key'] = idempotencyKey;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body),
  });

  if (res.status === 204) return null;

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.message || data.error || 'Request failed');
    err.status = res.status;
    err.code = data.code || 'INTERNAL_ERROR';
    err.data = data;
    throw err;
  }
  return data;
}

const qs = (obj = {}) => {
  const params = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') {
      params.set(k, String(v));
    }
  });
  const s = params.toString();
  return s ? `?${s}` : '';
};

export const garageApi = {
  // ---------------- JOB CARDS & PHOTOS ----------------
  jobCards: {
    list: (token, status) => apiRequest(`/jobcards${qs({ status })}`, { token }),
    getById: (token, id) => apiRequest(`/jobcards/${encodeURIComponent(id)}`, { token }),
    initDraft: (token, vehicle) =>
      apiRequest('/jobcards', { method: 'POST', token, body: { vehicle } }),
    saveVehicle: (token, id, vehicle) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/vehicle`, { method: 'PUT', token, body: { vehicle } }),
    saveCustomer: (token, id, customer) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/customer`, { method: 'PUT', token, body: { customer } }),
    saveWork: (token, id, work) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/work`, { method: 'PUT', token, body: { work } }),
    updateStatus: (token, id, status, note) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/status`, { method: 'PUT', token, body: { status, note } }),
    getPayments: (token, id) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/payments`, { token }),
    addPayment: (token, id, payment) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/payments`, { method: 'POST', token, body: payment }),
    uploadPhoto: (token, id, view, file) => {
      const formData = new FormData();
      formData.append('file', file, file.name || `${view}.jpg`);
      return apiRequest(`/jobcards/${encodeURIComponent(id)}/photos/${encodeURIComponent(view)}`, {
        method: 'PUT',
        token,
        body: formData,
        isFormData: true,
      });
    },
    deletePhoto: (token, id, view) =>
      apiRequest(`/jobcards/${encodeURIComponent(id)}/photos/${encodeURIComponent(view)}`, {
        method: 'DELETE',
        token,
      }),
  },

  // ---------------- INVENTORY ----------------
  inventory: {
    list: (token, { limit = 25, cursor, search } = {}) =>
      apiRequest(`/inventory${qs({ limit, cursor, search })}`, { token }),
    getById: (token, itemId) =>
      apiRequest(`/inventory/${encodeURIComponent(itemId)}`, { token }),
    create: (token, payload, idempotencyKey = crypto.randomUUID()) =>
      apiRequest('/inventory', { method: 'POST', token, body: payload, idempotencyKey }),
    update: (token, itemId, payloadWithExpectedVersion, idempotencyKey = crypto.randomUUID()) =>
      apiRequest(`/inventory/${encodeURIComponent(itemId)}`, {
        method: 'PATCH',
        token,
        body: payloadWithExpectedVersion,
        idempotencyKey,
      }),
    listConsumptions: (token, itemId, { limit = 25, cursor } = {}) =>
      apiRequest(`/inventory/${encodeURIComponent(itemId)}/consumptions${qs({ limit, cursor })}`, { token }),
    allocate: (token, itemId, { jobId, quantity, expectedVersion }, idempotencyKey = crypto.randomUUID()) =>
      apiRequest(`/inventory/${encodeURIComponent(itemId)}/consumptions`, {
        method: 'POST',
        token,
        body: { jobId, quantity, expectedVersion },
        idempotencyKey,
      }),
  },

  // ---------------- PAYROLL ----------------
  payroll: {
    overview: (token, month) => apiRequest(`/payroll/overview${qs({ month })}`, { token }),
    summary: (token, month) => apiRequest(`/payroll/summary${qs({ month })}`, { token }),
    listEmployees: (token, status) => apiRequest(`/payroll/employees${qs({ status })}`, { token }),
    createEmployee: (token, payload) =>
      apiRequest('/payroll/employees', { method: 'POST', token, body: payload }),
    updateEmployee: (token, employeeId, payload) =>
      apiRequest(`/payroll/employees/${encodeURIComponent(employeeId)}`, { method: 'PUT', token, body: payload }),
    employeeHistory: (token, employeeId) =>
      apiRequest(`/payroll/employees/${encodeURIComponent(employeeId)}/history`, { token }),
    toggleSuspension: (token, employeeId, payload) =>
      apiRequest(`/payroll/employees/${encodeURIComponent(employeeId)}/suspension`, { method: 'PATCH', token, body: payload }),
    deleteEmployee: (token, employeeId) =>
      apiRequest(`/payroll/employees/${encodeURIComponent(employeeId)}`, { method: 'DELETE', token }),
    getAttendance: (token, date) => apiRequest(`/payroll/attendance${qs({ date })}`, { token }),
    markAttendance: (token, payload) =>
      apiRequest('/payroll/attendance', { method: 'POST', token, body: payload }),
    updateAttendance: (token, payload) =>
      apiRequest('/payroll/attendance', { method: 'PUT', token, body: payload }),
    listAdvances: (token, filters) => apiRequest(`/payroll/advances${qs(filters)}`, { token }),
    createAdvance: (token, payload) =>
      apiRequest('/payroll/advances', { method: 'POST', token, body: payload }),
    listExtraPayments: (token, filters) => apiRequest(`/payroll/extra-payments${qs(filters)}`, { token }),
    createExtraPayment: (token, payload) =>
      apiRequest('/payroll/extra-payments', { method: 'POST', token, body: payload }),
    calculateCycle: (token, cycleId) =>
      apiRequest(`/payroll/cycles/${encodeURIComponent(cycleId)}/calculate`, { method: 'POST', token }),
    finalizeCycle: (token, cycleId) =>
      apiRequest(`/payroll/cycles/${encodeURIComponent(cycleId)}/finalize`, { method: 'POST', token }),
    getPayslips: (token, cycleId) =>
      apiRequest(`/payroll/cycles/${encodeURIComponent(cycleId)}/payslips`, { token }),
  },

  // ---------------- ADMIN & USERS ----------------
  admin: {
    listRoles: (token) => apiRequest('/admin/roles', { token }),
    createUser: (token, payload) => apiRequest('/admin/users', { method: 'POST', token, body: payload }),
    updateUser: (token, userId, payload) =>
      apiRequest(`/admin/users/${encodeURIComponent(userId)}`, { method: 'PUT', token, body: payload }),
    updateUserStatus: (token, userId, payload) =>
      apiRequest(`/admin/users/${encodeURIComponent(userId)}/status`, { method: 'PATCH', token, body: payload }),
    deleteUser: (token, userId) =>
      apiRequest(`/admin/users/${encodeURIComponent(userId)}`, { method: 'DELETE', token }),
  },

  // ---------------- EXPENSES / TRANSACTIONS ----------------
  expenses: {
    list: (token, filters = {}) => apiRequest(`/expenses${qs(filters)}`, { token }),
    create: (token, payload) =>
      apiRequest('/expenses', { method: 'POST', token, body: payload }),
    update: (token, id, payload) =>
      apiRequest(`/expenses/${encodeURIComponent(id)}`, { method: 'PUT', token, body: payload }),
    remove: (token, id) =>
      apiRequest(`/expenses/${encodeURIComponent(id)}`, { method: 'DELETE', token }),
  },
};
```
