import { rupees, type LineItem, type Order, type OrderStatus, type Preview } from "../lib/api";
import { byPerson, type Names } from "../lib/group";
import { statusText } from "../lib/steps";

function Lines({ items, total, names }: { items: LineItem[]; total: number; names: Names }) {
  const people = byPerson(items, names);
  const isGroup = people.some((person) => person.number > 0);
  return (
    <>
      {people.map(({ number, person, items }) => (
        <div key={number} className="mt-2">
          {isGroup && <p className="text-soft break-words">For {number ? person : "you"}</p>}
          <ul className="grid gap-1">
            {items.map((item) => (
              <li key={item.dish_id} className="flex justify-between gap-4">
                <span>
                  {item.quantity} × {item.name}
                </span>
                <span>{rupees(item.line_total)}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <div className="dashes mt-3 flex justify-between pt-2 text-base font-medium">
        <span>Total</span>
        <span>{rupees(total)}</span>
      </div>
    </>
  );
}

/** What a yes would order. The numbers come from the server, not from the text of the model. */
export function PreviewTicket(props: {
  preview: Preview;
  active: boolean;
  names: Names;
  onYes: () => void;
}) {
  const { preview, active } = props;
  return (
    <section
      aria-label="Order preview"
      className={`ticket max-w-md ${active ? "prints" : "text-soft"}`}
    >
      <p className="text-base font-medium">{preview.restaurant_name}</p>
      <Lines items={preview.items} total={preview.total} names={props.names} />
      <p className="text-soft mt-1">About {preview.eta_minutes} min</p>
      <p className="text-soft">To: {preview.address}</p>
      {preview.above_usual_budget && (
        <p className="mt-2">
          {rupees(preview.total - preview.usual_budget)} above your usual {rupees(preview.usual_budget)}
        </p>
      )}
      {active ? (
        <button className="btn-yes mt-4 w-full font-sans text-base" onClick={props.onYes}>
          Yes, order for {rupees(preview.total)}
        </button>
      ) : (
        <p className="dashes mt-3 pt-2">This preview is no longer open.</p>
      )}
    </section>
  );
}

export function SecondYes({ onYes, onNo }: { onYes: () => void; onNo: () => void }) {
  return (
    <div className="flex flex-wrap gap-3">
      <button className="btn-yes" onClick={onYes}>
        Yes, I'm sure
      </button>
      <button className="btn-quiet" onClick={onNo}>
        No, don't order
      </button>
    </div>
  );
}

const JOURNEY: OrderStatus[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

/** A placed order. It updates by itself while the server pushes new statuses. */
export function OrderTicket(props: { order: Order; names: Names; onCancel: () => void }) {
  const { order, names, onCancel } = props;
  const cancelled = order.status === "CANCELLED";
  const reached = JOURNEY.indexOf(order.status);
  const time = (status: OrderStatus) => {
    const at = order.history.find((step) => step.status === status)?.at;
    return at && new Date(at).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
  };
  return (
    <section aria-label={`Order ${order.order_id}`} className="ticket prints max-w-md">
      <div className="flex justify-between gap-4">
        <p className="text-base font-medium">{order.restaurant_name}</p>
        <p className="text-soft">{order.order_id}</p>
      </div>
      <Lines items={order.items} total={order.total} names={names} />
      <p role="status" className={`mt-3 text-base font-medium ${cancelled ? "text-mirch" : ""}`}>
        {statusText[order.status]}
      </p>
      {!cancelled && (
        <ol className="mt-2 grid gap-1">
          {JOURNEY.map((status, index) => (
            <li key={status} className="flex items-center gap-2.5">
              <span
                className={`size-3 rounded-full border-2 ${
                  index <= reached ? "border-leaf bg-leaf" : "border-line"
                }`}
              />
              <span className={index <= reached ? "" : "text-soft"}>{statusText[status]}</span>
              <span className="text-soft ml-auto">{time(status)}</span>
            </li>
          ))}
        </ol>
      )}
      {order.can_cancel && (
        <button className="btn-quiet mt-4 w-full font-sans text-base" onClick={onCancel}>
          Cancel order
        </button>
      )}
    </section>
  );
}
