# MODULE 15: Expenses / Transactions — Frontend Integration Guide
## Connecting `TransactionsApiService` to `GarageAPI` (`ap-south-2`)

> **API Spec:** [`transactions.openapi.json`](file:///d:/G/garage/transactions.openapi.json)
> **Live Base URL:** `https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev`

---

## 1. Required Frontend Change (`TransactionsApiService`)

Previously, `TransactionsApiService` used a relative `/api` base URL (which did not trigger your Cognito auth interceptor).
- **Update base URL** to `environment.jobCardsApiBaseUrl` (`https://bj4viti1t9.execute-api.ap-south-2.amazonaws.com/dev`).
- Your auth interceptor will then automatically attach `Authorization: Bearer <Cognito ID Token>` (`idToken`).
- **CORS:** Already live and verified for `http://localhost:4200` and `https://dsrlkpnt47ogy.cloudfront.net`.

---

## 2. Live Endpoints & Contracts

### A. List Expenses (`GET /expenses`)
- **Optional Query Params:** `search`, `status` (`Paid | Partial | Unpaid | All`), `dateFrom`, `dateTo`, `sortBy`, `sortDirection` (`asc | desc`), `page`, `pageSize`
- Calling `GET /expenses` with no params returns the **complete workshop list** (newest `billDate` first).
- **Response (`200`):**
  ```json
  {
    "data": [
      {
        "id": "EXP-E8A88E6E",
        "vendor": "City Fuel Station",
        "jobcard": "Workshop",
        "voucherNumber": "VCH-2026-019",
        "billNumber": "FUEL-5513",
        "remarks": "Fuel for workshop vehicles.",
        "expenseType": "Fuel",
        "billDate": "2026-11-29",
        "invoiceAmount": 7400,
        "amountPaid": 3000,
        "payableAmount": 4400,
        "status": "Partial",
        "createdAt": "2026-11-28T19:07:13.250899+00:00",
        "updatedAt": "2026-11-28T19:07:13.250899+00:00"
      }
    ],
    "message": "Expenses fetched successfully",
    "meta": {
      "page": 0,
      "pageSize": 1,
      "total": 1
    }
  }
  ```

### B. Create Expense (`POST /expenses`)
- **Request Body:** Full `Expense` JSON (supports optional client-generated `id`; server generates `EXP-XXXXXXXX` if omitted).
  - Required / Validated:
    - `expenseType`: `"Salary" | "Rent" | "Fuel" | "Electricity" | "Consumables" | "Washing" | "Tax" | "Miscellaneous"`
    - `billDate`: `"YYYY-MM-DD"`
    - `invoiceAmount`: number `>= 0`
    - `amountPaid`: number `>= 0` and `<= invoiceAmount`
    - Optional `receipt`: `{ name, type ("application/pdf" | "image/jpeg" | "image/png" | "image/webp"), size (<= 5242880), previewUrl? }`
  - Server trims strings and computes authoritative `payableAmount = max(invoiceAmount - amountPaid, 0)` and `status` (`Unpaid` / `Partial` / `Paid`).
- **Response (`200`):** `{ "data": <Expense>, "message": "Expense created successfully" }`

### C. Update Expense (`PUT /expenses/{id}`)
- **Request Body:** Full `Expense` JSON.
- **Response (`200`):** `{ "data": <Expense>, "message": "Expense updated successfully" }`
- **Errors:** `400` validation error, `404` if expense ID does not exist in this workshop.

### D. Delete Expense (`DELETE /expenses/{id}`)
- **Response (`200`):** `{ "message": "Expense deleted successfully" }`
- **Errors:** `404` if expense ID does not exist in this workshop.

---

## 3. Store Behavior Notes
- Since the backend is now live and returning real HTTP errors (`400`, `401`, `404`, `500`), surface `error.message` in the UI instead of silently suppressing create/update errors or falling back to mock data.
