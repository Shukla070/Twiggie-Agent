import type { Order } from "../lib/api";
import { Dialog } from "./Dialog";
import { OrderTicket } from "./Tickets";

type Props = {
  orders: Record<string, Order>;
  onCancel: (id: string) => void;
  onClose: () => void;
};

/** All orders, also those from an earlier chat or from another AI app. */
export function OrdersDialog({ orders, onCancel, onClose }: Props) {
  const placedAt = (order: Order) => order.history[0]?.at ?? "";
  const newestFirst = Object.values(orders).sort((a, b) => placedAt(b).localeCompare(placedAt(a)));
  return (
    <Dialog title="Your orders" onClose={onClose}>
      {newestFirst.length === 0 && <p>No orders yet. They show up here once you say yes.</p>}
      {newestFirst.map((order) => (
        <OrderTicket
          key={order.order_id}
          order={order}
          onCancel={() => onCancel(order.order_id)}
        />
      ))}
    </Dialog>
  );
}
