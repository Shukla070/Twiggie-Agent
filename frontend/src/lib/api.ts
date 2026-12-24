/** Talks to the backend. The types mirror backend/app/schemas.py. */

export type Diet = "nonveg" | "eggetarian" | "veg" | "jain";

export type Profile = {
  email: string;
  name: string;
  city: string;
  address: string;
  diet: Diet;
  allergens: string[];
  budget: number;
};
export type ProfileFields = Omit<Profile, "email">;

export type LineItem = {
  friend: number | null; // in a group order: who chose it
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
};

export type Cart = {
  restaurant_name: string | null;
  items: LineItem[];
  total: number;
  eta_minutes: number | null;
  usual_budget: number;
  above_usual_budget: boolean;
  problems: string[];
};

export type Preview = {
  restaurant_name: string;
  items: LineItem[];
  total: number;
  address: string;
  eta_minutes: number;
  usual_budget: number;
  above_usual_budget: boolean;
  needs_second_yes: boolean;
};

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export type Order = {
  order_id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: LineItem[];
  total: number;
  address: string;
  eta_minutes: number;
  can_cancel: boolean;
  history: { status: OrderStatus; at: string }[];
};

export type HostGroup = {
  code: string;
  order_id: string | null; // null while friends can still choose
  friends: { number: number; name: string }[];
};

/** A group order as a friend sees it. */
export type GroupView = {
  host_name: string;
  restaurant_name: string;
  order_status: OrderStatus | null;
  you: { number: number; name: string; diet: Diet; allergens: string[] } | null;
  lines: (LineItem & { person: string; yours: boolean })[];
};

export type Dish = {
  id: string;
  name: string;
  price: number;
  veg_type: "veg" | "egg" | "nonveg";
  spice_level: number;
  allergens: string[];
};

export type Menu = {
  can_order: boolean;
  message: string;
  dishes: Dish[];
  blocked_dishes: { id: string; name: string; reasons: string[] }[];
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Our own errors are {error: {message}}. Input errors from FastAPI are {detail: [{loc, msg}]}. */
export function errorMessage(body: unknown): string {
  const { error, detail } = (body ?? {}) as {
    error?: { message?: string };
    detail?: { loc: (string | number)[]; msg: string }[];
  };
  if (error?.message) return error.message;
  if (Array.isArray(detail) && detail[0]) {
    const field = String(detail[0].loc.at(-1)).replace("_", " ");
    return `${field[0]?.toUpperCase()}${field.slice(1)}: ${detail[0].msg.replace("Value error, ", "")}`;
  }
  return "Something went wrong. Please try again.";
}

export async function request(
  method: string,
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? headers : { ...headers, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
  });
  if (!response.ok) {
    throw new ApiError(errorMessage(await response.json().catch(() => null)), response.status);
  }
  return response;
}

export async function call<T>(
  method: string,
  path: string,
  body?: unknown,
  headers?: Record<string, string>,
): Promise<T> {
  const response = await request(method, path, body, headers);
  return response.status === 204 ? (undefined as T) : response.json();
}

export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;
