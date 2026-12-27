/** Says in plain words what a tool call does and what came back. */

import { rupees, type Cart, type Order, type Preview } from "./api";
import type { Step } from "./chat";

type Search = { restaurants_found: number; exact_match: boolean };
type Menu = { restaurant: { name: string }; dishes: unknown[]; blocked_dishes: unknown[] };

const has = (value: unknown) =>
  value !== undefined && value !== null && value !== "" && String(value) !== "";

function searchLimits(a: Step["arguments"]): string {
  const limits = [
    has(a.max_price) && `under ${rupees(Number(a.max_price))}`,
    has(a.max_eta_minutes) && `within ${a.max_eta_minutes} min`,
    has(a.min_spice) && Number(a.min_spice) > 0 && `spice ${a.min_spice}+`,
    has(a.max_spice) && Number(a.max_spice) < 5 && `spice up to ${a.max_spice}`,
    has(a.min_rating) && Number(a.min_rating) > 0 && `rated ${a.min_rating}+`,
    a.sort_by === "price" && "cheapest first",
    a.sort_by === "price_high" && "most expensive first",
    has(a.avoid_allergens) && `no ${[a.avoid_allergens].flat().join(", ").replaceAll("_", " ")}`,
  ].filter(Boolean);
  return limits.length ? `, ${limits.join(", ")}` : "";
}

export function describeStep(step: Step): { doing: string; outcome: string } {
  const a = step.arguments;
  const outcome = (text: () => string) =>
    step.ok === null ? "" : step.ok ? text() : errorText(step.result);

  switch (step.name) {
    case "search_restaurants": {
      const what = has(a.query) ? a.query : has(a.cuisine) ? `${a.cuisine} food` : "dishes";
      const found = step.result as Search;
      return {
        doing: `Search for ${what}${searchLimits(a)}`,
        outcome: outcome(() => {
          const places = `${found.restaurants_found} restaurant${found.restaurants_found === 1 ? "" : "s"}`;
          return found.exact_match ? places : `no exact match, ${places} with similar dishes`;
        }),
      };
    }
    case "get_menu": {
      const menu = step.result as Menu;
      return {
        doing: `Read the menu of ${step.ok ? menu.restaurant.name : a.restaurant_id}`,
        outcome: outcome(
          () => `${menu.dishes.length} dishes fit you, ${menu.blocked_dishes.length} don't`,
        ),
      };
    }
    case "add_to_cart":
    case "update_cart_item":
    case "view_cart": {
      const cart = step.result as Cart;
      const doing = { add_to_cart: "Add to the cart", update_cart_item: "Change the cart" };
      return {
        doing: doing[step.name as keyof typeof doing] ?? "Look at the cart",
        outcome: outcome(() =>
          cart.items.length
            ? `${cart.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}, ${rupees(cart.total)}`
            : "the cart is empty",
        ),
      };
    }
    case "start_group_order":
      return { doing: "Open the cart for friends", outcome: outcome(() => "the link is ready") };
    case "preview_order":
      return {
        doing: "Prepare the order for your yes",
        outcome: outcome(() => rupees((step.result as Preview).total)),
      };
    case "place_order": {
      const result = step.result as { placed: boolean; order: Order };
      return {
        doing: "Place the order after your yes",
        outcome: outcome(() =>
          result.placed ? result.order.order_id : "a second yes is needed first",
        ),
      };
    }
    case "track_order":
    case "cancel_order": {
      const order = step.result as Order;
      return {
        doing: step.name === "track_order" ? "Check the order" : "Cancel the order",
        outcome: outcome(() => statusText[order.status].toLowerCase()),
      };
    }
    default:
      return { doing: step.name, outcome: outcome(() => "done") };
  }
}

/** "Error executing tool x: The total is ₹686... [over_limit]" -> "The total is ₹686..." */
const errorText = (result: unknown) =>
  String(result)
    .replace(/^Error executing tool \w+: /, "")
    .replace(/ \[\w+\]$/, "")
    .split("\n")[0] ?? "";

export const statusText: Record<Order["status"], string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Being prepared",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
