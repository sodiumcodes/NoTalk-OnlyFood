// Display helpers only: values always come from the backend, these never compute prices.

// Format a backend-supplied amount as ₹ with two decimals (e.g. ₹249.00)
export function formatPrice(value) {
  const n = Number(value);
  return `₹${Number.isFinite(n) ? n.toFixed(2) : "0.00"}`;
}

// Short clock time for chat timestamps (e.g. 2:12 PM)
export function formatTime(iso) {
  try {
    const d = iso ? new Date(iso) : new Date();
    if (Number.isNaN(d.getTime())) return "";
    return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  } catch {
    return "";
  }
}

// Time for today's orders, otherwise a short date (e.g. 28 Nov)
export function formatOrderWhen(iso) {
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const now = new Date();
    if (d.toDateString() === now.toDateString()) {
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);
    if (d.toDateString() === yesterday.toDateString()) return "Yesterday";
    return d.toLocaleDateString([], { day: "numeric", month: "short" });
  } catch {
    return "";
  }
}

export function orderTypeLabel(order) {
  if (order?.order_type === "dine_in") {
    return order.table_number ? `Dine-In • Table ${order.table_number}` : "Dine-In";
  }
  const who = [order?.customer_name, order?.contact].filter(Boolean).join(", ");
  return who ? `Takeaway (${who})` : "Takeaway";
}

export const capitalize = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
