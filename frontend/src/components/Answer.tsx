import type { Order } from "../lib/api";
import { needsSecondYes, placedOrderOf, previewOf, stepsOf, type Step, type Turn } from "../lib/chat";
import { describeStep } from "../lib/steps";
import { RichText } from "./RichText";
import { OrderTicket, PreviewTicket, SecondYes } from "./Tickets";

type Props = {
  turn: Turn;
  working: boolean;
  canSayYes: boolean;
  orders: Record<string, Order>;
  onSay: (text: string) => void;
  onCancelOrder: (id: string) => void;
};

/** One message of the person and everything Genie did for it. */
export function Answer({ turn, working, canSayYes, orders, onSay, onCancelOrder }: Props) {
  const preview = previewOf(turn);
  const placed = placedOrderOf(turn);
  const steps = stepsOf(turn);
  const waiting = working && turn.blocks.at(-1)?.kind !== "text" && steps.at(-1)?.ok !== null;
  return (
    <li className="grid gap-3">
      <p className="bg-haldi-pale ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm px-4 py-2 break-words whitespace-pre-line">
        {turn.message}
      </p>
      {turn.blocks.map((block, index) =>
        block.kind === "text" ? (
          <RichText key={index} text={block.text} />
        ) : (
          <StepLine key={index} step={block.step} />
        ),
      )}
      {waiting && <p className="text-soft animate-pulse">Thinking...</p>}
      {preview && !working && (
        <PreviewTicket preview={preview} active={canSayYes} onYes={() => onSay("yes")} />
      )}
      {needsSecondYes(turn) && canSayYes && (
        <SecondYes onYes={() => onSay("yes")} onNo={() => onSay("no, don't order it")} />
      )}
      {placed && (
        <OrderTicket
          order={orders[placed.order_id] ?? placed}
          onCancel={() => onCancelOrder(placed.order_id)}
        />
      )}
      {turn.error && (
        <p role="alert" className="text-mirch font-semibold">
          {turn.error}
        </p>
      )}
      {turn.done && (
        <p className="text-soft text-sm">
          {turn.done.seconds.toFixed(1)} s, {steps.length} tool {steps.length === 1 ? "call" : "calls"}
          , ${turn.done.cost_usd.toFixed(4)}
        </p>
      )}
    </li>
  );
}

/** A tool call in plain words. Open it to see exactly what was sent. */
function StepLine({ step }: { step: Step }) {
  const { doing, outcome } = describeStep(step);
  const colour = step.ok === null ? "border-line" : step.ok ? "border-leaf" : "border-mirch";
  return (
    <details className={`text-soft -my-1 border-l-3 pl-3 text-base ${colour}`}>
      <summary className="cursor-pointer list-none py-0.5 [&::-webkit-details-marker]:hidden">
        {doing}
        {step.ok === null ? "..." : ": "}
        <span className={step.ok ? "text-ink" : "text-mirch"}>{outcome}</span>
      </summary>
      <pre className="bg-ticket my-1.5 overflow-x-auto rounded-md p-3 font-mono text-[13px] leading-normal">
        {step.name}({JSON.stringify(step.arguments, null, 2)})
      </pre>
    </details>
  );
}

