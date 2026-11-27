# MODULE 12: Inventory Frontend Integration Plan
## React Frontend ↔ `GarageAPI` (`ap-south-2`) | Replacing `localStorage`

> **Backend Spec:** [`inventory.openapi.json`](file:///d:/G/garage/inventory.openapi.json)
> **Lambda Handler:** [`backend/lambdas/fn-InventoryHandler/lambda_function.py`](file:///d:/G/garage/backend/lambdas/fn-InventoryHandler/lambda_function.py)

---

## 1. API Configuration & Headers

- **Base URL:** `https://<api-id>.execute-api.ap-south-2.amazonaws.com/<stage>` (e.g. `prod` or `dev`)
- **Required Headers:**
  - `Authorization: Bearer <Cognito ID Token>` (all requests)
  - `Content-Type: application/json` (`POST`, `PATCH`)
  - `Idempotency-Key: <uuid>` (required on `POST /inventory`, `PATCH /inventory/{itemId}`, and `POST /inventory/{itemId}/consumptions`)

### Idempotency-Key Rules for Frontend
1. Generate a UUID (`crypto.randomUUID()`) **when the user clicks Submit** (or per form session).
2. **Reuse the exact same `Idempotency-Key`** if retrying after a network timeout, `500`, or `401` token refresh.
3. Generate a **new `Idempotency-Key`** only when the user starts a new operation or modifies the form after a `VERSION_CONFLICT` / `IDEMPOTENCY_CONFLICT`.

---

## 2. Endpoints & Data Contracts

### A. List Inventory (`GET /inventory`)
- **Query Params:** `limit` (`1–100`, default `25`), `cursor` (optional), `search` (optional, case-insensitive on `name` & `sku`)
- **Response (`200`):**
  ```json
  {
    "items": [
      {
        "id": "INV-1234567890AB",
        "name": "Engine oil 5W-30",
        "sku": "OIL-5W30",
        "category": "Lubricants",
        "unit": "litres",
        "stock": 20,
        "price": 650,
        "supplier": "Workshop supplier",
        "location": "Rack A",
        "notes": "",
        "version": 1,
        "createdAt": "2026-11-27T18:00:00+00:00",
        "updatedAt": "2026-11-27T18:00:00+00:00"
      }
    ],
    "nextCursor": "eyJjcmVhdGVkQXQiOi..."
  }
  ```

### B. Add Inventory Item (`POST /inventory`)
- **Headers:** `Authorization`, `Content-Type`, `Idempotency-Key`
- **Body:**
  - Required: `name` (1–200), `sku` (1–100), `unit` (1–30), `stock` (`>= 0`, max 6 decimal places), `price` (`>= 0`, max 2 decimal places, INR)
  - Optional: `category`, `supplier`, `location`, `notes`
- **Response (`201`):** Returns the created `Inventory` object (`version: 1`).

### C. Get Single Item (`GET /inventory/{itemId}`)
- **Response (`200`):** Returns the `Inventory` object.

### D. Update Item / Adjust Stock (`PATCH /inventory/{itemId}`)
- **Headers:** `Authorization`, `Content-Type`, `Idempotency-Key`
- **Body:** Must include `expectedVersion` (`>= 1`) + at least one field to update (`name`, `sku`, `category`, `unit`, `stock`, `price`, `supplier`, `location`, `notes`).
- **Important:** `stock` is the **new absolute available balance** (not an increment/decrement). `unit` cannot be changed once consumptions exist (`409 UNIT_LOCKED`).
- **Response (`200`):** Returns updated `Inventory` object with `version` incremented by 1.

### E. List Consumption History (`GET /inventory/{itemId}/consumptions`)
- **Query Params:** `limit` (`1–100`, default `25`), `cursor` (optional)
- **Response (`200`):**
  ```json
  {
    "items": [
      {
        "id": "CONS-1234567890AB",
        "jobId": "abc-uuid",
        "number": "MC-JC-000012",
        "model": "Swift",
        "registration": "KA01AB1234",
        "quantity": 3.5,
        "unit": "litres",
        "date": "2026-11-27T18:10:00+00:00"
      }
    ],
    "nextCursor": null
  }
  ```

### F. Allocate Stock to Job Card (`POST /inventory/{itemId}/consumptions`)
- **Headers:** `Authorization`, `Content-Type`, `Idempotency-Key`
- **Body:**
  ```json
  {
    "jobId": "existing-job-card-id",
    "quantity": 3.5,
    "expectedVersion": 2
  }
  ```
- **Job Card Requirement:** Job card is loaded via existing `GET /jobcards` / `GET /jobcards/{id}`. It must have `job_card_no`, `car_model`, and `vehicle_number` populated on the server.
- **Response (`201`):** Returns `{ "item": <updated Inventory>, "consumption": <new Consumption> }`.

---

## 3. UI Implementation Steps (Replacing `localStorage`)

1. **Create API Service (`src/api/inventoryApi.js`):**
   - Centralize `fetch` calls with automatic Cognito `Bearer` token injection and `401` token refresh retry.
   - Remove all `localStorage` read/write helpers for inventory items and consumptions.
2. **Inventory List Screen:**
   - Fetch `GET /inventory?limit=25` on mount.
   - Debounce search input (`300ms`) → reset `items` and `cursor`, call `GET /inventory?limit=25&search=<term>`.
   - Add **"Load More"** button when `nextCursor !== null`.
3. **Add Item Form:**
   - Trim text fields before submitting; block blank `name`, `sku`, `unit`.
   - Enforce `step="0.000001"` on `stock` and `step="0.01"` on `price`.
   - Store a pending `idempotencyKey` per submission attempt so retries don't duplicate items.
4. **Edit Item / Stock Adjustment Form:**
   - Load latest details via `GET /inventory/{itemId}` and hold `item.version` as `expectedVersion`.
   - Show current stock and let user enter the **new absolute stock** (or provide a +/- helper in UI that computes `newStock = currentStock + delta` before sending `stock: newStock`).
   - Disable `unit` input if item already has consumptions (or handle `409 UNIT_LOCKED`).
5. **Allocate Stock Modal:**
   - Populate job-card dropdown from `GET /jobcards` (show `job_card_no — vehicle_number (car_model)`).
   - Validate `0 < quantity <= item.stock` (max 6 decimal places).
   - On `201`, update the item's `stock` and `version` in state from `res.item`, and prepend `res.consumption` to the history list.
6. **Consumption History Panel:**
   - Load `GET /inventory/{itemId}/consumptions?limit=25` when opening an item's detail/history view.
   - Support "Load More" using `nextCursor`.

---

## 4. Error Handling Matrix

All errors follow `{ "code": "...", "message": "..." }`:

| HTTP | `code` | Frontend Action |
|---|---|---|
| `400` | `VALIDATION_ERROR` | Display `error.message` on the form |
| `401` | `UNAUTHENTICATED` | Refresh Cognito ID token and retry (keep same `Idempotency-Key`) |
| `403` | `FORBIDDEN` | Show "You don't have permission for this action" |
| `404` | `NOT_FOUND` | Show `error.message` and refresh list |
| `409` | `SKU_EXISTS` | Highlight SKU field with `error.message` |
| `409` | `VERSION_CONFLICT` | Call `GET /inventory/{itemId}`, update UI with latest `stock`/`version`, prompt user to review, and generate a new `Idempotency-Key` |
| `409` | `INSUFFICIENT_STOCK` | Refresh item and show updated available stock |
| `409` | `UNIT_LOCKED` | Lock `unit` field and display `error.message` |
| `409` | `IDEMPOTENCY_CONFLICT` | Generate a fresh `Idempotency-Key` if user intentionally changed inputs |
| `500` | `INTERNAL_ERROR` | Show retry button (reusing same `Idempotency-Key`) |

---

## 5. Drop-in Frontend API Client (`inventoryApi.js`)

```javascript
const API_BASE = 'https://<api-id>.execute-api.ap-south-2.amazonaws.com/<stage>';

async function request(path, { method = 'GET', token, body, idempotencyKey } = {}) {
  const headers = {
    Authorization: `Bearer ${token}`,
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (idempotencyKey) {
    headers['Idempotency-Key'] = idempotencyKey;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.message || 'Request failed');
    err.status = res.status;
    err.code = data.code || 'INTERNAL_ERROR';
    throw err;
  }
  return data;
}

export const inventoryApi = {
  list(token, { limit = 25, cursor = null, search = '' } = {}) {
    const params = new URLSearchParams({ limit: String(limit) });
    if (cursor) params.set('cursor', cursor);
    if (search.trim()) params.set('search', search.trim());
    return request(`/inventory?${params.toString()}`, { token });
  },

  getById(token, itemId) {
    return request(`/inventory/${encodeURIComponent(itemId)}`, { token });
  },

  create(token, payload, idempotencyKey = crypto.randomUUID()) {
    return request('/inventory', {
      method: 'POST',
      token,
      body: payload,
      idempotencyKey,
    });
  },

  update(token, itemId, payloadWithExpectedVersion, idempotencyKey = crypto.randomUUID()) {
    return request(`/inventory/${encodeURIComponent(itemId)}`, {
      method: 'PATCH',
      token,
      body: payloadWithExpectedVersion,
      idempotencyKey,
    });
  },

  listConsumptions(token, itemId, { limit = 25, cursor = null } = {}) {
    const params = new URLSearchParams({ limit: String(limit) });
    if (cursor) params.set('cursor', cursor);
    return request(`/inventory/${encodeURIComponent(itemId)}/consumptions?${params.toString()}`, { token });
  },

  allocate(token, itemId, { jobId, quantity, expectedVersion }, idempotencyKey = crypto.randomUUID()) {
    return request(`/inventory/${encodeURIComponent(itemId)}/consumptions`, {
      method: 'POST',
      token,
      body: { jobId, quantity, expectedVersion },
      idempotencyKey,
    });
  },
};
```
