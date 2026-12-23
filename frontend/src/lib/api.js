// Base API URL pointing to the FastAPI backend v1 routes with whitespace trimmed
const rawApiUrl = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim();
const API_BASE = rawApiUrl + "/api/v1";

// Helper handling JSON fetch requests with timeout and structured error parsing
async function request(path, options = {}, timeoutMs = 8000) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    });
    clearTimeout(timer);

    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const error = new Error(typeof data?.detail === "string" ? data.detail : res.statusText);
      error.status = res.status;
      error.detail = data?.detail;
      throw error;
    }
    return data;
  } catch (err) {
    clearTimeout(timer);
    if (err.name === "AbortError") {
      const timeoutError = new Error("Connection to cafe server timed out. Please check if backend is running.");
      timeoutError.status = 504;
      throw timeoutError;
    }
    if (!err.status) {
      const connError = new Error("Unable to reach the cafe server. Please check your connection or backend status.");
      connError.status = 503;
      throw connError;
    }
    throw err;
  }
}

// First call of every visit. The page retries it while a sleeping server starts up, so each try is kept short.
export const getCafes = (timeoutMs = 20000) => request("/cafes", {}, timeoutMs);

// Session endpoints
export const createSession = (cafeId) =>
  request("/sessions", { method: "POST", body: JSON.stringify({ cafe_id: cafeId }) });
export const getSessionStatus = (sessionId) => request(`/sessions/${sessionId}`);
export const closeSession = (sessionId) => request(`/sessions/${sessionId}/close`, { method: "POST" });
export const getSpecials = (sessionId) => request(`/sessions/${sessionId}/specials`);
export const saveAllergies = (sessionId, allergens) =>
  request(`/sessions/${sessionId}/allergies`, { method: "PUT", body: JSON.stringify({ allergens }) });
export const getSessionMessages = (sessionId) => request(`/sessions/${sessionId}/messages`);

// Chat endpoint returning assistant message, suggestions, and cart snapshot (30s timeout for multi-step LLM + embedding)
export const sendChatMessage = (sessionId, message, selectedOptions = null) =>
  request(
    "/chat",
    {
      method: "POST",
      body: JSON.stringify({
        session_id: sessionId,
        message,
        ...(selectedOptions ? { selected_options: selectedOptions } : {}),
      }),
    },
    30000
  );

// Cart endpoints for optimistic concurrency
export const getCart = (sessionId) => request(`/cart/${sessionId}`);

export const addToCart = (sessionId, { itemId, quantity = 1, specialRequest = null, expectedVersion }) =>
  request(`/cart/${sessionId}/items`, {
    method: "POST",
    body: JSON.stringify({
      item_id: itemId,
      quantity,
      special_request: specialRequest,
      expected_version: expectedVersion,
    }),
  });

export const updateCartItem = (sessionId, { itemId, quantity, specialRequest, expectedVersion }) =>
  request(`/cart/${sessionId}`, {
    method: "PATCH",
    body: JSON.stringify({
      item_id: itemId,
      quantity,
      special_request: specialRequest,
      expected_version: expectedVersion,
    }),
  });

export const removeCartItem = (sessionId, itemId, expectedVersion) =>
  request(`/cart/${sessionId}/items/${itemId}?expected_version=${expectedVersion}`, {
    method: "DELETE",
  });

// Order placement endpoint using client-generated idempotency key
export const placeOrder = (payload, idempotencyKey) =>
  request("/orders", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });

// Customer order retrieval and cancellation endpoints protected by per-order token
export const getCustomerOrder = (orderId, orderToken) =>
  request(`/orders/${orderId}`, {
    method: "GET",
    headers: { "X-Order-Token": orderToken },
  });

export const updateOrderAllergies = (orderId, orderToken, allergens) =>
  request(`/orders/${orderId}/allergies`, {
    method: "PUT",
    headers: { "X-Order-Token": orderToken },
    body: JSON.stringify({ allergens }),
  });

export const cancelCustomerOrder = (orderId, orderToken) =>
  request(`/orders/${orderId}/cancel`, {
    method: "POST",
    headers: { "X-Order-Token": orderToken },
  });

// Staff JWT authentication and cafe-scoped management endpoints
export const staffLogin = (username, password) =>
  request("/staff/login", { method: "POST", body: JSON.stringify({ username, password }) });

// Newest first; the backend caps a page at 100 orders.
export const staffGetOrders = (token, status = "", limit = 100) => {
  const params = new URLSearchParams({ limit: String(limit) });
  if (status) params.set("status", status);
  return request(`/staff/orders?${params}`, { headers: { Authorization: `Bearer ${token}` } });
};

export const staffUpdateOrderStatus = (token, orderId, status) =>
  request(`/staff/orders/${orderId}`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ status }),
  });

// The backend caps a page of staff menu items at 200.
export const staffGetMenu = (token, limit = 200) =>
  request(`/staff/menu?limit=${limit}`, { headers: { Authorization: `Bearer ${token}` } });

export const staffToggleAvailability = (token, itemId, isAvailable) =>
  request(`/staff/menu/${itemId}/availability`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ is_available: isAvailable }),
  });

export const staffGetReviewItems = (token) =>
  request("/staff/menu/review", { headers: { Authorization: `Bearer ${token}` } });

export const staffReviewItem = (token, itemId, payload) =>
  request(`/staff/menu/${itemId}`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(payload),
  });
