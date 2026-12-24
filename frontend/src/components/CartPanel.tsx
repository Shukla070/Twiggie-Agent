import { rupees, type Cart, type HostGroup, type LineItem } from "../lib/api";
import { byPerson, namesIn } from "../lib/group";
import { GroupBox } from "./GroupBox";

type Props = {
  cart: Cart | null;
  busy: boolean;
  previewOpen: boolean;
  group: HostGroup | undefined; // set while friends can choose
  onChange: (dishId: string, quantity: number) => void;
  onPreview: () => void;
  onShare: () => void;
  onStopSharing: () => void;
  onRemoveFriend: (friendNumber: number) => void;
};

export function CartPanel(props: Props) {
  const { group, onStopSharing, onRemoveFriend } = props;
  return (
    <>
      {group && <GroupBox group={group} onRemove={onRemoveFriend} onStop={onStopSharing} />}
      <CartTicket {...props} />
    </>
  );
}

function CartTicket({ cart, busy, previewOpen, group, onChange, onPreview, onShare }: Props) {
  if (!cart?.items.length) {
    return (
      <div className="ticket text-soft">
        <p className="text-ink text-base font-medium">Your cart is empty</p>
        <p className="mt-1">Dishes appear here as soon as Genie adds them.</p>
      </div>
    );
  }
  const people = byPerson(cart.items, namesIn(group));
  const step = "border-line hover:border-soft grid size-8 place-items-center rounded border disabled:opacity-50";
  const ownDishes = (items: LineItem[]) => (
    <ul className="grid gap-3">
      {items.map((item) => (
        <li key={item.dish_id}>
          <p className="flex justify-between gap-4">
            <span>{item.name}</span>
            <span>{rupees(item.line_total)}</span>
          </p>
          <div className="mt-1 flex items-center gap-2.5">
            <button
              className={step}
              disabled={busy}
              aria-label={item.quantity === 1 ? `Remove ${item.name}` : `One less ${item.name}`}
              onClick={() => onChange(item.dish_id, item.quantity - 1)}
            >
              −
            </button>
            <span className="min-w-5 text-center">{item.quantity}</span>
            <button
              className={step}
              disabled={busy || item.quantity >= 20}
              aria-label={`One more ${item.name}`}
              onClick={() => onChange(item.dish_id, item.quantity + 1)}
            >
              +
            </button>
            <span className="text-soft">{rupees(item.unit_price)} each</span>
          </div>
        </li>
      ))}
    </ul>
  );
  return (
    <div className="ticket">
      <p className="text-base font-medium">{cart.restaurant_name}</p>
      {people.map(({ number, person, items }) => (
        <div key={number} className="mt-3">
          {people.length > 1 && <p className="text-soft mb-1 break-words">{person}</p>}
          {number === 0 ? ownDishes(items) : <FriendDishes items={items} />}
        </div>
      ))}
      <div className="dashes mt-4 flex justify-between pt-2 text-base font-medium">
        <span>Total</span>
        <span>{rupees(cart.total)}</span>
      </div>
      {cart.eta_minutes && <p className="text-soft">About {cart.eta_minutes} min</p>}
      {cart.above_usual_budget && (
        <p className="mt-1">
          {rupees(cart.total - cart.usual_budget)} above your usual {rupees(cart.usual_budget)}
        </p>
      )}
      {cart.problems.map((problem) => (
        <p key={problem} className="text-mirch mt-1">
          {problem}
        </p>
      ))}
      {!previewOpen && (
        <button
          className="btn mt-4 w-full font-sans text-base"
          disabled={busy || cart.problems.length > 0}
          onClick={onPreview}
        >
          Preview this order
        </button>
      )}
      {!group && (
        <button
          className="btn-quiet mt-2 w-full font-sans text-base"
          disabled={busy}
          onClick={onShare}
        >
          Order with friends
        </button>
      )}
    </div>
  );
}

/** Only the friend can change these, so there are no buttons. */
function FriendDishes({ items }: { items: LineItem[] }) {
  return (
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
  );
}
