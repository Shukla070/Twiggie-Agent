/** Turns the event stream of Genie into what the page shows. Pure functions, so easy to test. */

import type { Order, Preview } from "./api";

export type Step = {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  ok: boolean | null; // null while it is running
  result: unknown;
};

export type ChatEvent =
  | { type: "text"; text: string }
  | { type: "tool_start"; id: string; name: string; arguments: Record<string, unknown> }
  | ({ type: "tool_end" } & Step)
  | { type: "done"; awaiting_yes: boolean; seconds: number; cost_usd: number }
  | { type: "error"; message: string };

export type Block = { kind: "text"; text: string } | { kind: "step"; step: Step };

export type Turn = {
  message: string;
  blocks: Block[];
  done?: { seconds: number; cost_usd: number };
  error?: string;
};

export function addEvent(turn: Turn, event: ChatEvent): Turn {
  switch (event.type) {
    case "text": {
      const last = turn.blocks.at(-1);
      if (last?.kind !== "text") {
        return { ...turn, blocks: [...turn.blocks, { kind: "text", text: event.text }] };
      }
      const longer: Block = { kind: "text", text: last.text + event.text };
      return { ...turn, blocks: [...turn.blocks.slice(0, -1), longer] };
    }
    case "tool_start": {
      const { type: _, ...call } = event;
      const step: Step = { ...call, ok: null, result: null };
      return { ...turn, blocks: [...turn.blocks, { kind: "step", step }] };
    }
    case "tool_end": {
      const { type: _, ...step } = event;
      // Replace the running step. A saved chat has no "tool_start", so there it is added.
      const at = turn.blocks.findLastIndex((b) => b.kind === "step" && b.step.ok === null);
      const blocks = [...turn.blocks];
      blocks.splice(at === -1 ? blocks.length : at, at === -1 ? 0 : 1, { kind: "step", step });
      return { ...turn, blocks };
    }
    case "done":
      return { ...turn, done: { seconds: event.seconds, cost_usd: event.cost_usd } };
    case "error":
      return { ...turn, error: event.message };
  }
}

export function fromSaved(saved: { message: string; events: ChatEvent[] }): Turn {
  return saved.events.reduce(addEvent, { message: saved.message, blocks: [] });
}

export const stepsOf = (turn: Turn): Step[] =>
  turn.blocks.flatMap((block) => (block.kind === "step" ? [block.step] : []));

/** The last preview of a turn, if the cart was not changed after it. */
export function previewOf(turn: Turn): Preview | null {
  const last = stepsOf(turn).findLast(
    (step) => step.ok && ["preview_order", "add_to_cart", "update_cart_item"].includes(step.name),
  );
  return last?.name === "preview_order" ? (last.result as Preview) : null;
}

type PlaceResult = { placed: boolean; order: Order | null };

export function placedOrderOf(turn: Turn): Order | null {
  const step = stepsOf(turn).find((step) => step.ok && step.name === "place_order");
  return (step?.result as PlaceResult | undefined)?.order ?? null;
}

/** True if a large order was answered with "please confirm once more". */
export const needsSecondYes = (turn: Turn): boolean =>
  stepsOf(turn).some(
    (step) => step.ok && step.name === "place_order" && !(step.result as PlaceResult).placed,
  );

/** Reads server-sent events. A piece from the network can end in the middle of an event. */
export async function* readEvents(body: ReadableStream<Uint8Array<ArrayBuffer>>): AsyncGenerator<ChatEvent> {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    waiting += value;
    const events = waiting.split("\n\n");
    waiting = events.pop() ?? "";
    for (const event of events) yield JSON.parse(event.slice("data: ".length));
  }
}
