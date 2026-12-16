"use client";

import { useState } from "react";
import Link from "next/link";
import Icon from "./Icon";

// Turns an API error into a message a staff member can act on.
function friendlyLoginError(err) {
  const status = err?.status;
  const detail = typeof err?.detail === "string" ? err.detail : "";
  if (status === 401) return "Incorrect username or password.";
  if (status === 429) return "Too many attempts. Please wait a minute and try again.";
  if (status === 503 && /disabled|jwt/i.test(detail)) return "Staff login is not set up on this server yet.";
  if ((status === 503 || status === 504) && !detail) {
    return "Can't reach the server. It may be waking up, try again in a moment.";
  }
  return err?.message || "Login failed. Please try again.";
}

const inputClass =
  "min-h-[44px] w-full rounded-md border border-border-subtle bg-surface py-sm font-body text-body-md text-espresso " +
  "placeholder:text-taupe focus:border-terracotta focus:ring-2 focus:ring-terracotta/25 focus:outline-none";

// Staff sign-in card (design screen J). onLogin(username, password) must return a promise.
export default function StaffLogin({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const canSubmit = username.trim() !== "" && password !== "" && !loading;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!canSubmit) return;
    setError("");
    setLoading(true);
    try {
      await onLogin(username.trim(), password);
    } catch (err) {
      setError(friendlyLoginError(err));
      setLoading(false);
      return;
    }
    // On success the parent swaps this screen out; only reset if it is still mounted.
    setLoading(false);
  };

  return (
    <div className="min-h-screen bg-cream px-lg py-2xl flex flex-col items-center justify-center gap-lg">
      <section className="w-full max-w-[390px] bg-surface rounded-xl border border-border-subtle shadow-md p-2xl flex flex-col gap-xl">
        <header className="flex flex-col items-center text-center gap-sm">
          <div className="w-14 h-14 rounded-2xl bg-terracotta-tint border border-terracotta/20 flex items-center justify-center">
            <Icon name="coffee" className="w-7 h-7 text-terracotta" />
          </div>
          <h1 className="font-headline text-headline-lg text-espresso">Staff Login</h1>
          <p className="font-body text-body-sm text-taupe-accessible">Sign in to manage kitchen orders &amp; menu</p>
        </header>

        <form className="flex flex-col gap-lg" onSubmit={handleSubmit} noValidate>
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-md text-espresso">Username</span>
            <input
              type="text"
              name="username"
              autoComplete="username"
              autoFocus
              autoCapitalize="none"
              spellCheck={false}
              placeholder="Enter cafe staff username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className={`${inputClass} px-lg`}
            />
          </label>

          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-md text-espresso">Password</span>
            <div className="relative flex items-center">
              <input
                type={showPassword ? "text" : "password"}
                name="password"
                autoComplete="current-password"
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={`${inputClass} pl-lg pr-3xl`}
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                aria-pressed={showPassword}
                className="absolute right-sm w-9 h-9 rounded-md text-taupe-accessible hover:text-espresso inline-flex items-center justify-center cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-terracotta/25"
              >
                <Icon name={showPassword ? "eye-off" : "eye"} className="w-4 h-4" />
              </button>
            </div>
          </label>

          {error && (
            <p role="alert" className="font-body text-body-sm text-brick-red flex items-center gap-xs">
              <Icon name="alert-circle" className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </p>
          )}

          <button
            type="submit"
            disabled={!canSubmit}
            className="min-h-[48px] w-full rounded-md bg-primary text-on-primary hover:bg-terracotta-hover font-label text-label-lg shadow-sm cursor-pointer transition-colors duration-state-change inline-flex items-center justify-center gap-sm disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-primary"
          >
            {loading ? (
              <>
                <Icon name="loader" className="w-4 h-4 animate-spin" />
                Signing in…
              </>
            ) : (
              "Sign In"
            )}
          </button>
        </form>
      </section>

      <Link href="/" className="font-label text-label-md text-taupe-accessible hover:text-espresso transition-colors duration-state-change">
        ← Back to ordering
      </Link>
    </div>
  );
}
