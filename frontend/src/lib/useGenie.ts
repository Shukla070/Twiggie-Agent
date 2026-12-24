/** Everything that changes while you use the page: the chat, the cart and your orders. */

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, call, request, type Cart, type HostGroup, type Order } from "./api";
import { addEvent, fromSaved, placedOrderOf, readEvents, type ChatEvent, type Turn } from "./chat";

const CART_TOOLS = ["add_to_cart", "update_cart_item", "view_cart"];
const REFRESH_MS = 4000; // while friends are choosing
const isActive = (order: Order) => !["DELIVERED", "CANCELLED"].includes(order.status);

export function useGenie(onLoggedOut: () => void) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [awaitingYes, setAwaitingYes] = useState(false);
  const [busy, setBusy] = useState(false);
  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Record<string, Order>>({});
  const [groups, setGroups] = useState<HostGroup[]>([]);
  const [problem, setProblem] = useState("");
  const following = useRef(new Map<string, EventSource>());

  const fail = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) onLoggedOut();
      else setProblem(error instanceof Error ? error.message : String(error));
    },
    [onLoggedOut],
  );

  /** Get every status change pushed by the server, until the order is finished. */
  const follow = useCallback((order: Order) => {
    setOrders((all) => ({ ...all, [order.order_id]: order }));
    if (!isActive(order) || following.current.has(order.order_id)) return;
    const source = new EventSource(`/api/orders/${order.order_id}/events`);
    following.current.set(order.order_id, source);
    source.onmessage = ({ data }) => {
      const latest: Order = JSON.parse(data);
      setOrders((all) => ({ ...all, [latest.order_id]: latest }));
      if (!isActive(latest)) {
        source.close(); // otherwise the browser would connect again
        following.current.delete(latest.order_id);
      }
    };
  }, []);

  const loadOrders = useCallback(
    () =>
      call<Order[]>("GET", "/orders")
        .then((all) => all.forEach(follow))
        .catch(fail),
    [fail, follow],
  );

  const loadGroups = useCallback(
    () => call<HostGroup[]>("GET", "/groups").then(setGroups).catch(fail),
    [fail],
  );

  /** Friends change the cart too, so look again every few seconds while the link is open. */
  const openGroup = groups.find((group) => !group.order_id);
  const isOpen = openGroup !== undefined;
  useEffect(() => {
    if (!isOpen || busy) return;
    let current = true;
    const look = async () => {
      if (document.hidden) return;
      const latest = await call<Cart>("GET", "/cart").catch(() => null);
      if (!latest || !current) return; // offline, or a message was sent in the meantime
      setCart(latest);
      // The preview on the screen no longer matches, so its yes button must go.
      if (JSON.stringify(cart?.items) !== JSON.stringify(latest.items)) setAwaitingYes(false);
      loadGroups();
    };
    const timer = setInterval(look, REFRESH_MS);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [isOpen, busy, cart, loadGroups]);

  useEffect(() => {
    const sources = following.current;
    call<{ turns: { message: string; events: ChatEvent[] }[]; awaiting_yes: boolean }>("GET", "/chat")
      .then((saved) => {
        setTurns(saved.turns.map(fromSaved));
        setAwaitingYes(saved.awaiting_yes);
      })
      .catch(fail);
    call<Cart>("GET", "/cart").then(setCart).catch(fail);
    loadOrders();
    loadGroups();
    return () => {
      sources.forEach((source) => source.close());
      sources.clear();
    };
  }, [fail, loadOrders, loadGroups]);

  async function send(message: string): Promise<Turn | null> {
    if (busy) return null;
    let turn: Turn = { message, blocks: [] };
    const update = (next: Turn) => {
      turn = next;
      setTurns((all) => [...all.slice(0, -1), next]);
    };
    setTurns((all) => [...all, turn]);
    setBusy(true);
    setAwaitingYes(false);
    setProblem("");
    try {
      const response = await request("POST", "/chat", { message });
      for await (const event of readEvents(response.body!)) {
        update(addEvent(turn, event));
        if (event.type === "tool_end" && event.ok) {
          if (CART_TOOLS.includes(event.name)) setCart(event.result as Cart);
          if (["track_order", "cancel_order"].includes(event.name)) follow(event.result as Order);
          const order = event.name === "place_order" && placedOrderOf(turn);
          if (order) follow(order);
        }
        if (event.type === "done") setAwaitingYes(event.awaiting_yes);
      }
      setCart(await call<Cart>("GET", "/cart"));
      await loadGroups();
    } catch (error) {
      if (error instanceof ApiError) {
        update({ ...turn, error: error.message });
        if (error.status === 401) onLoggedOut();
      } else {
        // The server finishes the answer even if we lose the connection.
        update({ ...turn, error: "The connection was lost. Reload the page to see the answer." });
      }
    } finally {
      setBusy(false);
    }
    return turn;
  }

  async function changeQuantity(dishId: string, quantity: number) {
    setProblem("");
    try {
      setCart(await call<Cart>("PUT", `/cart/items/${dishId}`, { quantity }));
      setAwaitingYes(false); // the preview no longer matches the cart
    } catch (error) {
      fail(error);
    }
  }

  /** Start or stop a group order, or remove a friend from it. */
  async function changeGroup(method: string, path = "") {
    setProblem("");
    try {
      await call(method, `/groups${path}`);
      setCart(await call<Cart>("GET", "/cart"));
      if (method === "DELETE") setAwaitingYes(false);
    } catch (error) {
      fail(error);
    }
    await loadGroups();
  }

  async function cancelOrder(orderId: string) {
    try {
      follow(await call<Order>("POST", `/orders/${orderId}/cancel`));
    } catch (error) {
      fail(error);
    }
  }

  async function startAgain() {
    try {
      await call("DELETE", "/chat");
      setTurns([]);
      setAwaitingYes(false);
    } catch (error) {
      fail(error);
    }
  }

  return {
    ...{ turns, awaitingYes, busy, cart, orders, groups, openGroup, problem },
    ...{ send, changeQuantity, loadOrders, cancelOrder, startAgain },
    startGroup: () => changeGroup("POST"),
    stopGroup: () => changeGroup("DELETE"),
    removeFriend: (number: number) => changeGroup("DELETE", `/friends/${number}`),
  };
}
