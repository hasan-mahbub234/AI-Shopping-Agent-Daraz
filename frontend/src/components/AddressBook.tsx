"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Address, type AddressInput, type ChromeAccount } from "@/lib/api";

const EMPTY: AddressInput = {
  label: "Home",
  first_name: "",
  last_name: "",
  email: "",
  phone: "",
  line1: "",
  line2: "",
  city: "",
  state: "",
  postal_code: "",
  country: "US",
  area: "",
  is_default: false,
};

const input =
  "w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm outline-none transition focus:border-zinc-900 focus:ring-2 focus:ring-zinc-900/10";

export function AddressBook() {
  const [list, setList] = useState<Address[] | null>(null);
  const [editing, setEditing] = useState<Address | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setList(await api.addresses());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    api
      .addresses()
      .then(setList)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  if (!list) return <p className="text-sm text-zinc-500">{error ?? "Loading…"}</p>;

  return (
    <div className="space-y-4">
      {error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}

      {list.map((a) =>
        editing !== "new" && editing?.id === a.id ? (
          <AddressForm
            key={a.id}
            initial={{ ...a, line2: a.line2 ?? "", area: a.area ?? "" }}
            onCancel={() => setEditing(null)}
            onSave={(v) => run(() => api.updateAddress(a.id, v)).then(() => setEditing(null))}
          />
        ) : (
          <article key={a.id} className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-zinc-200 bg-white p-5">
            <div className="text-sm leading-6">
              <p className="font-medium">
                {a.label}
                {a.is_default && (
                  <span className="ml-2 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">
                    Default
                  </span>
                )}
              </p>
              <p>
                {a.first_name} {a.last_name}
              </p>
              <p className="text-zinc-600">
                {a.line1}
                {a.line2 ? `, ${a.line2}` : ""}{a.area ? `, ${a.area}` : ""}, {a.city}, {a.state} {a.postal_code}, {a.country}
              </p>
              <p className="text-zinc-600">
                {a.email} · {a.phone}
              </p>
            </div>
            <div className="flex gap-2 text-sm">
              {!a.is_default && (
                <button type="button" onClick={() => run(() => api.makeDefault(a.id))} className="rounded-lg border border-zinc-300 px-3 py-1.5 hover:border-zinc-500">
                  Make default
                </button>
              )}
              <button type="button" onClick={() => setEditing(a)} className="rounded-lg border border-zinc-300 px-3 py-1.5 hover:border-zinc-500">
                Edit
              </button>
              <button
                type="button"
                onClick={() => confirm(`Delete "${a.label}"?`) && run(() => api.deleteAddress(a.id))}
                className="rounded-lg border border-zinc-300 px-3 py-1.5 text-rose-700 hover:border-rose-400"
              >
                Delete
              </button>
            </div>
          </article>
        ),
      )}

      {editing === "new" ? (
        <AddressForm
          initial={{ ...EMPTY, is_default: list.length === 0 }}
          onCancel={() => setEditing(null)}
          onSave={(v) => run(() => api.createAddress(v)).then(() => setEditing(null))}
        />
      ) : (
        <button
          type="button"
          onClick={() => setEditing("new")}
          className="w-full rounded-2xl border border-dashed border-zinc-300 p-4 text-sm text-zinc-600 hover:border-zinc-500"
        >
          + Add address
        </button>
      )}
    </div>
  );
}

function AddressForm({
  initial,
  onSave,
  onCancel,
}: {
  initial: AddressInput;
  onSave: (v: AddressInput) => Promise<void>;
  onCancel: () => void;
}) {
  const [v, setV] = useState<AddressInput>(initial);
  const [busy, setBusy] = useState(false);
  // Email choices: the Google accounts signed in to your Chrome profiles (as on the Account page).
  const [chrome, setChrome] = useState<ChromeAccount | null>(null);

  useEffect(() => {
    api
      .chromeAccount()
      .then((c) => {
        setChrome(c);
        // Addresses always use the email of the account the agent shops as.
        if (c.email) setV((cur) => ({ ...cur, email: c.email! }));
      })
      .catch(() => setChrome({ email: null, profiles: [], uses_your_chrome: false }));
  }, []);

  const set = (k: keyof AddressInput) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setV({ ...v, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const field = (k: keyof AddressInput, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div className={props.className}>
      <label htmlFor={`addr-${k}`} className="mb-1 block text-xs font-medium text-zinc-600">
        {label}
      </label>
      <input id={`addr-${k}`} value={String(v[k] ?? "")} onChange={set(k)} required={props.required ?? true} {...props} className={input} />
    </div>
  );

  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        await onSave({ ...v, country: v.country.toUpperCase() });
        setBusy(false);
      }}
      className="grid grid-cols-2 gap-3 rounded-2xl border border-zinc-300 bg-white p-5 sm:grid-cols-6"
    >
      {field("label", "Label", { className: "col-span-2 sm:col-span-6", placeholder: "Home" })}
      {field("first_name", "First name", { className: "col-span-1 sm:col-span-3", autoComplete: "given-name" })}
      {field("last_name", "Last name", { className: "col-span-1 sm:col-span-3", autoComplete: "family-name" })}
      {chrome?.email ? (
        <div className="col-span-2 sm:col-span-3">
          <span className="mb-1 block text-xs font-medium text-zinc-600">Email (your shopping account)</span>
          <p className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm text-zinc-700">
            {chrome.email}{" "}
            <Link href="/account" className="text-xs text-zinc-500 underline hover:text-zinc-900">
              change
            </Link>
          </p>
        </div>
      ) : (
        field("email", "Email", { className: "col-span-2 sm:col-span-3", type: "email", autoComplete: "email" })
      )}
      {field("phone", "Phone", { className: "col-span-2 sm:col-span-3", type: "tel", autoComplete: "tel" })}
      {field("line1", "Address", { className: "col-span-2 sm:col-span-6", autoComplete: "address-line1" })}
      {field("line2", "Apartment, suite, landmark (optional)", { className: "col-span-2 sm:col-span-3", required: false, autoComplete: "address-line2" })}
      {field("area", "Area (optional; Daraz)", { className: "col-span-2 sm:col-span-3", required: false, placeholder: "GEC" })}
      {field("city", "City", { className: "col-span-2 sm:col-span-2", autoComplete: "address-level2" })}
      {field("state", "State / region", { className: "col-span-1 sm:col-span-2", placeholder: "CA", autoComplete: "address-level1" })}
      {field("postal_code", "ZIP / postal code (optional)", { className: "col-span-1 sm:col-span-2", required: false, autoComplete: "postal-code" })}
      {field("country", "Country code", { className: "col-span-1 sm:col-span-2", maxLength: 2, minLength: 2, placeholder: "US", autoComplete: "country" })}
      <label className="col-span-1 flex items-end gap-2 pb-2 text-sm sm:col-span-4">
        <input type="checkbox" checked={v.is_default} onChange={set("is_default")} className="size-4" />
        Use by default
      </label>
      <div className="col-span-2 flex justify-end gap-2 sm:col-span-6">
        <button type="button" onClick={onCancel} className="rounded-lg border border-zinc-300 px-4 py-2 text-sm hover:border-zinc-500">
          Cancel
        </button>
        <button type="submit" disabled={busy} className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white hover:bg-zinc-700 disabled:opacity-50">
          {busy ? "Saving…" : "Save address"}
        </button>
      </div>
    </form>
  );
}
