import type { HostGroup, Order } from "../lib/api";
import { namesIn } from "../lib/group";
import { Dialog } from "./Dialog";
import { OrderTicket } from "./Tickets";

type Props = {
  orders: Record<string, Order>;
  groups: HostGroup[];
  onCancel: (id: string) => void;
  onClose: () => void;
};

/** All orders, also those from an earlier chat or from another AI app. */
export function OrdersDialog({ orders, groups, onCancel, onClose }: Props) {
  const placedAt = (order: Order) => order.history[0]?.at ?? "";
  const newestFirst = Object.values(orders).sort((a, b) => placedAt(b).localeCompare(placedAt(a)));
  return (
    <Dialog title="Your orders" onClose={onClose}>
      {newestFirst.length === 0 && <p>No orders yet. They show up here once you say yes.</p>}
      {newestFirst.map((order) => (
        <OrderTicket
          key={order.order_id}
          order={order}
          names={namesIn(groups.find((group) => group.order_id === order.order_id))}
          onCancel={() => onCancel(order.order_id)}
        />
      ))}
    </Dialog>
  );
}
