"use client";

import { useState, useRef } from "react";
import Dialog from "./Dialog";
import Icon from "./Icon";
import { placeOrder } from "../lib/api";
import { formatPrice } from "../lib/format";

const TABLE_MIN = 1;
const TABLE_MAX = 50;
const NAME_MAX = 50;

// Random id kept in this browser across visits, so a returning customer can reuse their own table.
function getDeviceId() {
  try {
    let id = window.localStorage.getItem("cafe_device_id");
    if (!id) {
      id = window.crypto?.randomUUID?.() || null;
      if (id) window.localStorage.setItem("cafe_device_id", id);
    }
    return id;
  } catch {
    return null;
  }
}

const isValidTable = (v) => /^\d+$/.test(v) && Number(v) >= TABLE_MIN && Number(v) <= TABLE_MAX;
const normalizePhone = (v) => v.replace(/[\s\-().]/g, "");
const isValidPhone = (v) => /^\+?\d{10,15}$/.test(normalizePhone(v));

// Checkout: dine-in/takeaway, table/contact validation and idempotent confirm (design screen F)
export default function OrderModal({ sessionId, cart, itemCount, isOpen, onClose, onSuccess, onStaleCart }) {
  const [orderType, setOrderType] = useState("dine_in");
  const [tableNumber, setTableNumber] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [contact, setContact] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [nameError, setNameError] = useState("");
  const [bannerError, setBannerError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // One idempotency key per cart version: retries of the same attempt reuse it, a changed cart gets a new one
  const idempotencyRef = useRef({ key: null, version: null });
  const getIdempotencyKey = () => {
    if (!idempotencyRef.current.key || idempotencyRef.current.version !== cart.version) {
      idempotencyRef.current = {
        key: "order_" + Math.random().toString(36).substring(2) + Date.now(),
        version: cart.version,
      };
    }
    return idempotencyRef.current.key;
  };

  const hasUnavailable = (cart.unavailable_lines?.length || 0) > 0;

  const handleClose = () => {
    if (submitting) return;
    setBannerError("");
    setFieldError("");
    setNameError("");
    onClose();
  };

  const switchType = (type) => {
    setOrderType(type);
    setFieldError("");
    setNameError("");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFieldError("");
    setNameError("");
    setBannerError("");

    const table = tableNumber.trim();
    const name = customerName.trim().replace(/\s+/g, " ");
    if (orderType === "dine_in" && !isValidTable(table)) {
      setFieldError(`Enter a table number from ${TABLE_MIN} to ${TABLE_MAX}.`);
      return;
    }
    if (orderType === "takeaway") {
      let bad = false;
      if (!name) {
        setNameError("Please enter your name.");
        bad = true;
      } else if (name.length > NAME_MAX) {
        setNameError(`Name can be at most ${NAME_MAX} characters.`);
        bad = true;
      }
      if (!isValidPhone(contact)) {
        setFieldError("Enter a valid phone number.");
        bad = true;
      }
      if (bad) return;
    }

    setSubmitting(true);
    try {
      const payload = {
        session_id: sessionId,
        order_type: orderType,
        cart_version: cart.version,
        table_number: orderType === "dine_in" ? Number(table) : null,
        customer_name: orderType === "takeaway" ? name : null,
        contact: orderType === "takeaway" ? normalizePhone(contact) : null,
        device_id: getDeviceId(),
      };
      const orderResult = await placeOrder(payload, getIdempotencyKey());
      onSuccess(orderResult);
    } catch (err) {
      if (err.status === 409) {
        if (err.detail?.code === "table_in_use") {
          setFieldError(err.detail.message);
        } else if (err.detail?.code === "item_unavailable") {
          onStaleCart(err.detail.cart);
          setBannerError(err.detail.message);
        } else if (typeof err.detail === "object" && err.detail?.version) {
          onStaleCart(err.detail);
          setBannerError("Cart was modified. Please review updated items and retry.");
        } else {
          setBannerError(err.message || "Could not place the order. Please review your cart.");
        }
      } else if (err.status === 429) {
        setBannerError("Too many requests. Please wait a moment before retrying.");
      } else if (err.status === 503 || err.status === 504) {
        setBannerError("Checkout is temporarily unavailable. Please tap Confirm to retry.");
      } else {
        setBannerError(err.message || "Failed to place order.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const segBtn = (active) =>
    `min-h-[40px] rounded-sm font-label text-label-lg cursor-pointer transition-all duration-state-change ${
      active ? "bg-surface text-espresso shadow-sm" : "text-taupe-accessible hover:text-espresso"
    }`;
  const inputCls = (hasError) =>
    `min-h-[44px] rounded-md border bg-surface px-lg py-sm font-body text-body-md text-espresso placeholder:text-taupe focus:ring-2 focus:outline-none disabled:opacity-60 ${
      hasError
        ? "border-brick-red focus:border-brick-red focus:ring-brick-red/20"
        : "border-border-subtle focus:border-terracotta focus:ring-terracotta/25"
    }`;

  const lines = cart.lines || [];

  return (
    <Dialog isOpen={isOpen} onClose={handleClose} labelledBy="checkout-title" className="bg-surface lg:max-w-[460px]">
      <form noValidate onSubmit={handleSubmit} className="p-xl lg:p-2xl flex flex-col gap-lg overflow-y-auto">
        <header className="flex items-start justify-between">
          <div>
            <h2 id="checkout-title" className="font-headline text-headline-md text-espresso">Confirm Order</h2>
            <p className="font-body text-body-sm text-taupe-accessible tabular-nums">
              {itemCount} item(s) • Total: {formatPrice(cart.total || 0)}
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close checkout"
            className="w-10 h-10 -mr-sm -mt-xs rounded-full hover:bg-surface-warm inline-flex items-center justify-center cursor-pointer"
          >
            <Icon name="x" className="w-5 h-5" />
          </button>
        </header>

        {bannerError && (
          <div role="alert" className="rounded-lg border border-brick-red/30 bg-brick-red-tint p-md flex items-start gap-sm text-on-brick-red-tint">
            <Icon name="alert-circle" className="w-4 h-4 text-brick-red shrink-0 mt-0.5" />
            <span className="font-body text-body-sm">{bannerError}</span>
          </div>
        )}

        <div className="grid grid-cols-2 bg-surface-warm p-xs rounded-md border border-border-subtle" role="tablist">
          <button type="button" role="tab" aria-selected={orderType === "dine_in"} onClick={() => switchType("dine_in")} className={segBtn(orderType === "dine_in")}>
            Dine-In
          </button>
          <button type="button" role="tab" aria-selected={orderType === "takeaway"} onClick={() => switchType("takeaway")} className={segBtn(orderType === "takeaway")}>
            Takeaway
          </button>
        </div>

        {orderType === "dine_in" ? (
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-md text-espresso">Table Number *</span>
            <input
              type="number"
              inputMode="numeric"
              min={TABLE_MIN}
              max={TABLE_MAX}
              step={1}
              value={tableNumber}
              onChange={(e) => {
                setTableNumber(e.target.value);
                setFieldError("");
              }}
              // Whole numbers only: no signs, decimals or exponents
              onKeyDown={(e) => {
                if (["e", "E", "+", "-", ".", ","].includes(e.key)) e.preventDefault();
              }}
              onWheel={(e) => e.currentTarget.blur()}
              placeholder="e.g. 7"
              disabled={submitting}
              aria-invalid={!!fieldError}
              className={inputCls(!!fieldError)}
            />
            {fieldError && <span className="font-body text-body-sm text-brick-red">{fieldError}</span>}
          </label>
        ) : (
          <>
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-md text-espresso">Name *</span>
              <input
                type="text"
                autoComplete="given-name"
                maxLength={NAME_MAX}
                value={customerName}
                onChange={(e) => {
                  setCustomerName(e.target.value);
                  setNameError("");
                }}
                placeholder="e.g. Priya"
                disabled={submitting}
                aria-invalid={!!nameError}
                className={inputCls(!!nameError)}
              />
              {nameError && <span className="font-body text-body-sm text-brick-red">{nameError}</span>}
            </label>
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-md text-espresso">Phone *</span>
              <input
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                value={contact}
                onChange={(e) => {
                  setContact(e.target.value);
                  setFieldError("");
                }}
                placeholder="e.g. 9876543210"
                disabled={submitting}
                aria-invalid={!!fieldError}
                className={inputCls(!!fieldError)}
              />
              {fieldError && <span className="font-body text-body-sm text-brick-red">{fieldError}</span>}
            </label>
          </>
        )}

        {lines.length > 0 && (
          <div className="hidden lg:flex rounded-lg bg-cream border border-border-subtle p-md flex-col gap-xs">
            {lines.map((l) => (
              <div key={l.item_id} className="flex justify-between gap-md font-body text-body-sm text-espresso">
                <span className="truncate">
                  {l.quantity}x {l.name}
                </span>
                <span className="tabular-nums font-label shrink-0">{formatPrice(l.line_total)}</span>
              </div>
            ))}
          </div>
        )}

        <div className="grid grid-cols-2 gap-md pt-sm lg:pt-xs">
          <button
            type="button"
            onClick={handleClose}
            disabled={submitting}
            className="min-h-[48px] lg:min-h-[44px] rounded-md bg-surface border border-border-subtle text-espresso hover:bg-surface-warm disabled:opacity-50 font-label text-label-lg cursor-pointer transition-colors duration-state-change"
          >
            Back
          </button>
          <button
            type="submit"
            disabled={submitting || hasUnavailable}
            className="min-h-[48px] lg:min-h-[44px] rounded-md bg-primary text-on-primary hover:bg-terracotta-hover disabled:bg-terracotta/80 disabled:cursor-not-allowed font-label text-label-lg shadow-sm inline-flex items-center justify-center gap-xs cursor-pointer transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-terracotta focus-visible:ring-offset-2"
          >
            {submitting ? (
              <>
                <Icon name="loader" className="w-4 h-4 animate-spin" />
                <span>Placing…</span>
              </>
            ) : (
              <span>Confirm Order</span>
            )}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
