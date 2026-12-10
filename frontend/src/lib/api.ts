export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
/** Where you watch and help the agent's browser (noVNC, when it runs in Docker), if set. */
export const BROWSER_VIEW_URL = process.env.NEXT_PUBLIC_BROWSER_VIEW_URL || null;

export type TaskStatus =
  | "queued"
  | "searching"
  | "selecting"
  | "adding_to_cart"
  | "checkout"
  | "filling_details"
  | "awaiting_approval"
  | "placing_order"
  | "cancelling_order"
  | "needs_user"
  | "completed"
  | "rejected"
  | "cancelled"
  | "failed";

export const TERMINAL: TaskStatus[] = ["completed", "rejected", "cancelled", "failed"];

export interface Product {
  id: string;
  title: string;
  url: string;
  price: number | null;
  price_text: string | null;
  rating: string | null;
  image: string | null;
  available: boolean;
  sponsored: boolean;
  extra: Record<string, unknown>;
  reason?: string;
}

export interface CheckoutSummary {
  items?: { title: string; quantity?: number | string; price?: string }[];
  subtotal?: string | null;
  shipping?: string | null;
  tax?: string | null;
  total?: string | null;
  shipping_address?: string | null;
  payment_method?: string | null;
  ready_to_place?: boolean | null;
  issues?: string[];
  page_url?: string;
}

export interface Task {
  id: string;
  /** "buy" places an order; "cancel" cancels the order of order_task_id on its store. */
  kind: "buy" | "cancel";
  order_task_id: string | null;
  query: string;
  site: string;
  quantity: number;
  max_price: string | null;
  notes: string | null;
  input_type: "text" | "voice" | "image" | "chat";
  transcript: string | null;
  image_description: string | null;
  has_image: boolean;
  shipping_address: AddressFields | null;
  payment: Payment | null;
  status: TaskStatus;
  status_message: string | null;
  candidates: Product[] | null;
  selected_product: Product | null;
  checkout_summary: CheckoutSummary | null;
  order_confirmation: string | null;
  order_number: string | null;
  order_cancelled_at: string | null;
  can_cancel_order: boolean;
  has_screenshot: boolean;
  approval_expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TaskEvent {
  id: number;
  level: "info" | "warning" | "error";
  message: string;
  created_at: string;
}

export interface TaskDetail extends Task {
  events: TaskEvent[];
}

export interface Site {
  key: string;
  name: string;
  base_url: string;
}

const SITE_NAMES: Record<string, string> = { daraz: "Daraz" };

/** Display name of a store key ("daraz" -> "Daraz"). */
export function siteName(key: string): string {
  return SITE_NAMES[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}

export interface Payment {
  method: "cod" | null;
  note: string;
  available: string[];
}

export interface AddressFields {
  label: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  line1: string;
  line2: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  area?: string | null;
}

export interface Address extends AddressFields {
  id: string;
  is_default: boolean;
  created_at: string;
}

export type AddressInput = AddressFields & { is_default: boolean };

export interface NewTask {
  query: string;
  site: string;
  quantity: number;
  max_price?: number | null;
  notes?: string | null;
  address_id?: string | null;
}

export interface MediaTaskFields {
  site: string;
  quantity?: number | null;
  max_price?: number | null;
  notes?: string | null;
  address_id?: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  at: string;
  via?: "text" | "voice";
  image?: string;
  action?: "ask" | "confirm" | "start";
  quick_replies?: string[];
  task_id?: string;
}

export interface ChatDraft {
  query?: string;
  notes?: string | null;
  quantity?: number;
  max_price?: number | null;
  site?: string;
}

export interface Chat {
  id: string;
  messages: ChatMessage[];
  draft: ChatDraft;
  site: string;
  address_id: string | null;
  task_id: string | null;
}

export interface ChatInput {
  text?: string;
  audio?: Blob | null;
  image?: Blob | null;
  site?: string;
  address_id?: string | null;
}

export interface ChromeAccount {
  email: string | null;
  profiles: { email: string; name: string }[];
  uses_your_chrome: boolean;
  signin_open: boolean;
}

function audioName(audio: Blob): string {
  const ext = audio.type.includes("mp4") ? "m4a" : audio.type.includes("ogg") ? "ogg" : "webm";
  return `voice.${ext}`;
}

export const PAYMENT_LABEL: Record<string, string> = {
  cod: "Cash on Delivery",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    // Let the browser set the multipart boundary for FormData bodies.
    headers: isForm ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail =
        typeof body.detail === "string"
          ? body.detail
          : (body.detail?.map((d: { msg: string }) => d.msg).join(", ") ?? detail);
    } catch {}
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

function mediaForm(field: string, file: Blob, filename: string, f: MediaTaskFields): FormData {
  const form = new FormData();
  form.append(field, file, filename);
  form.append("site", f.site);
  if (f.quantity) form.append("quantity", String(f.quantity));
  if (f.max_price) form.append("max_price", String(f.max_price));
  if (f.notes) form.append("notes", f.notes);
  if (f.address_id) form.append("address_id", f.address_id);
  return form;
}

export const api = {
  sites: () => request<Site[]>("/sites"),
  tasks: () => request<Task[]>("/tasks"),
  task: (id: string) => request<TaskDetail>(`/tasks/${id}`),
  cancelOrder: (id: string) => request<Task>(`/tasks/${id}/cancel-order`, { method: "POST" }),
  markCancelled: (id: string) => request<Task>(`/tasks/${id}/mark-cancelled`, { method: "POST" }),
  deleteHistory: () => request<{ deleted: number }>("/tasks/history", { method: "DELETE" }),
  create: (body: NewTask) => request<Task>("/tasks", { method: "POST", body: JSON.stringify(body) }),
  createFromVoice: (audio: Blob, f: MediaTaskFields) =>
    request<Task>("/tasks/voice", { method: "POST", body: mediaForm("audio", audio, audioName(audio), f) }),
  createFromImage: (image: Blob, f: MediaTaskFields) =>
    request<Task>("/tasks/image", { method: "POST", body: mediaForm("image", image, "photo.jpg", f) }),
  imageUrl: (id: string) => `${API_URL}/tasks/${id}/image`,
  chromeAccount: () => request<ChromeAccount>("/settings/chrome-account"),
  setChromeAccount: (email: string | null) =>
    request<ChromeAccount>("/settings/chrome-account", { method: "PUT", body: JSON.stringify({ email }) }),
  openSigninBrowser: () => request<ChromeAccount>("/settings/signin-browser", { method: "POST" }),
  closeSigninBrowser: () => request<ChromeAccount>("/settings/signin-browser", { method: "DELETE" }),
  addresses: () => request<Address[]>("/addresses"),
  createAddress: (a: AddressInput) =>
    request<Address>("/addresses", { method: "POST", body: JSON.stringify(a) }),
  updateAddress: (id: string, a: AddressInput) =>
    request<Address>(`/addresses/${id}`, { method: "PUT", body: JSON.stringify(a) }),
  makeDefault: (id: string) => request<Address>(`/addresses/${id}/default`, { method: "POST" }),
  deleteAddress: (id: string) => request<void>(`/addresses/${id}`, { method: "DELETE" }),
  action: (id: string, action: "approve" | "reject" | "cancel" | "resume") =>
    request<Task>(`/tasks/${id}/${action}`, { method: "POST" }),
  createChat: (site: string, address_id?: string | null) =>
    request<Chat>("/chats", { method: "POST", body: JSON.stringify({ site, address_id: address_id || null }) }),
  chat: (id: string) => request<Chat>(`/chats/${id}`),
  sendChat: (id: string, m: ChatInput) => {
    const form = new FormData();
    if (m.text) form.append("text", m.text);
    if (m.audio) form.append("audio", m.audio, audioName(m.audio));
    if (m.image) form.append("image", m.image, "photo.jpg");
    if (m.site) form.append("site", m.site);
    if (m.address_id) form.append("address_id", m.address_id);
    return request<Chat>(`/chats/${id}/messages`, { method: "POST", body: form });
  },
  chatImageUrl: (id: string, name: string) => `${API_URL}/chats/${id}/images/${name}`,
  speech: async (text: string): Promise<Blob> => {
    const res = await fetch(`${API_URL}/speech`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!res.ok) throw new Error(`speech ${res.status}`);
    return res.blob();
  },
  screenshotUrl: (id: string, version: string) =>
    `${API_URL}/tasks/${id}/screenshot?v=${encodeURIComponent(version)}`,
};
