import { describe, expect, it } from "vitest";
import { errorMessage } from "./api";
import { addEvent, fromSaved, previewOf, readEvents, type ChatEvent, type Turn } from "./chat";
import { describeStep } from "./steps";

const start = (id: string, name = "view_cart"): ChatEvent => ({
  ...{ type: "tool_start", id, name, arguments: {} },
});
const end = (id: string, name = "view_cart", result: unknown = {}): ChatEvent => ({
  ...{ type: "tool_end", id, name, arguments: {}, ok: true, result },
});
const text = (text: string): ChatEvent => ({ type: "text", text });
const play = (...events: ChatEvent[]): Turn => fromSaved({ message: "hi", events });

describe("addEvent", () => {
  it("joins text and replaces a running step", () => {
    const turn = play(start("a"), end("a"), text("Hel"), text("lo"));
    expect(turn.blocks).toMatchObject([
      { kind: "step", step: { id: "a", ok: true } },
      { kind: "text", text: "Hello" },
    ]);
  });

  it("shows a saved chat, which has no start events, in the same way", () => {
    expect(play(end("a"), end("b"), text("Hi"))).toEqual(
      play(start("a"), end("a"), start("b"), end("b"), text("Hi")),
    );
  });

  it("does not change the old turn, because React compares them", () => {
    const before = play(text("a"));
    addEvent(before, text("b"));
    expect(before.blocks).toEqual([{ kind: "text", text: "a" }]);
  });
});

describe("previewOf", () => {
  it("is empty if the cart changed after the preview", () => {
    const preview = end("p", "preview_order", { total: 343 });
    expect(previewOf(play(preview))).toEqual({ total: 343 });
    expect(previewOf(play(preview, end("c", "update_cart_item")))).toBeNull();
  });
});

describe("readEvents", () => {
  it("handles pieces that end in the middle of an event or a letter", async () => {
    const bytes = new TextEncoder().encode(
      `data: {"type":"text","text":"₹343 हाँ"}\n\ndata: {"type":"text","text":"b"}\n\n`,
    );
    for (const size of [1, 7, 1000]) {
      const body = new ReadableStream<Uint8Array<ArrayBuffer>>({
        start(controller) {
          for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
          controller.close();
        },
      });
      const events = [];
      for await (const event of readEvents(body)) events.push(event);
      expect(events).toEqual([text("₹343 हाँ"), text("b")]);
    }
  });
});

describe("describeStep", () => {
  const step = (name: string, args: object, ok: boolean | null, result: unknown) =>
    describeStep({ id: "1", name, arguments: args as Record<string, unknown>, ok, result });

  it("leaves out empty filters", () => {
    const args = { query: "dosa", max_price: 300, cuisine: [], min_spice: null, avoid_allergens: [] };
    const found = { restaurants_found: 1, exact_match: true };
    expect(step("search_restaurants", args, true, found)).toEqual({
      doing: "Search for dosa, under ₹300",
      outcome: "1 restaurant",
    });
  });

  it("shows how the dishes are sorted", () => {
    const args = { min_spice: 4, sort_by: "price_high" };
    expect(step("search_restaurants", args, null, null).doing).toBe(
      "Search for dishes, spice 4+, most expensive first",
    );
  });

  it("says when a large order is not placed yet", () => {
    const order = { order_id: "ORD-1" };
    expect(step("place_order", {}, true, { placed: true, order }).outcome).toBe("ORD-1");
    expect(step("place_order", {}, true, { placed: false }).outcome).toContain("second yes");
  });

  it("works while a step is running and when it failed", () => {
    expect(step("get_menu", { restaurant_id: "R001" }, null, null).outcome).toBe("");
    const error = "Error executing tool get_menu: There is no restaurant 'X'. [restaurant_not_found]";
    expect(step("get_menu", {}, false, error).outcome).toBe("There is no restaurant 'X'.");
  });
});

describe("errorMessage", () => {
  it("understands both kinds of errors", () => {
    expect(errorMessage({ error: { message: "The cart is empty." } })).toBe("The cart is empty.");
    const detail = [{ loc: ["body", "password"], msg: "String should have at least 8 characters" }];
    expect(errorMessage({ detail })).toBe("Password: String should have at least 8 characters");
    expect(errorMessage(null)).toContain("went wrong");
  });
});
