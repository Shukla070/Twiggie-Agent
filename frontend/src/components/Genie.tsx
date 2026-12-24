import { useEffect, useRef, useState } from "react";
import { call, rupees, type Profile } from "../lib/api";
import { placedOrderOf } from "../lib/chat";
import { useGenie } from "../lib/useGenie";
import { speak, type Language } from "../lib/useVoice";
import { Answer } from "./Answer";
import { CartPanel } from "./CartPanel";
import { Composer } from "./Composer";
import { ConnectDialog } from "./ConnectDialog";
import { Dialog } from "./Dialog";
import { ALLERGENS, DIETS, FoodMark } from "./FoodMark";
import { OrdersDialog } from "./OrdersDialog";
import { ProfileDialog } from "./ProfileDialog";

type Props = {
  profile: Profile;
  onProfile: (profile: Profile) => void;
  onLoggedOut: () => void;
};

/** Ideas for an empty chat that fit the time of day. */
function ideas(hour: number): string[] {
  if (hour >= 5 && hour < 11) return ["A light breakfast under 200", "Masala dosa for two"];
  if (hour >= 11 && hour < 16) return ["A filling lunch under 300", "Something mild with rice"];
  if (hour >= 16 && hour < 19) return ["An evening snack under 150", "Something sweet with my chai"];
  return ["Something spicy for dinner under 300", "Dinner that arrives in 30 minutes"];
}

export function Genie({ profile, onProfile, onLoggedOut }: Props) {
  const genie = useGenie(onLoggedOut);
  const { turns, busy, cart } = genie;
  const [open, setOpen] = useState<"profile" | "orders" | "connect" | "cart" | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const close = () => setOpen(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [turns, busy]); // the ticket appears when the answer is finished

  async function say(text: string, spokenIn?: Language) {
    close();
    const turn = await genie.send(text);
    if (turn && spokenIn) {
      speak(turn.blocks.map((b) => (b.kind === "text" ? b.text : "")).join(" "), spokenIn);
    }
  }

  function openOrders() {
    genie.loadOrders(); // another AI app may have ordered in the meantime
    setOpen("orders");
  }

  async function logOut() {
    await call("POST", "/auth/logout").catch(() => {});
    onLoggedOut();
  }

  const avoids = profile.allergens.map((a) => ALLERGENS[a as keyof typeof ALLERGENS].toLowerCase());
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  const cartPanel = (
    <CartPanel
      cart={cart}
      busy={busy}
      previewOpen={genie.awaitingYes}
      group={genie.openGroup}
      onChange={genie.changeQuantity}
      onShare={genie.startGroup}
      onStopSharing={genie.stopGroup}
      onRemoveFriend={genie.removeFriend}
      // Whoever clicks sees the total, so an earlier "under 250" no longer counts.
      onPreview={() => say(`Preview my cart. ${rupees(cart!.total)} is fine.`)}
    />
  );
  const quiet = "hover:text-leaf min-h-10 font-semibold disabled:opacity-50";

  return (
    <div className="mx-auto grid h-full max-w-6xl grid-rows-[auto_1fr] px-4 sm:px-6">
      <header className="border-line flex flex-wrap items-center gap-x-3 border-b sm:gap-x-5 py-2">
        <h1 className="text-leaf mr-auto text-xl font-bold">Twiggy Genie</h1>
        <button
          className="border-line bg-ticket hover:border-soft order-last my-1 flex min-h-10 w-full items-center gap-2 rounded-md border px-3 sm:order-none sm:w-auto"
          onClick={() => setOpen("profile")}
        >
          <FoodMark diet={profile.diet} />
          <span className="truncate">
            {DIETS[profile.diet]}
            {avoids.length > 0 && `, no ${avoids.join(", ")}`}, {profile.city}
          </span>
          <span className="text-leaf ml-auto pl-2 font-semibold">Edit</span>
        </button>
        <button className={quiet} onClick={openOrders}>
          Orders
        </button>
        <button className={quiet} onClick={() => setOpen("connect")}>
          Connect<span className="hidden md:inline"> an AI app</span>
        </button>
        <button className={quiet} disabled={busy || !turns.length} onClick={genie.startAgain}>
          New chat
        </button>
      </header>

      <div className="grid min-h-0 lg:grid-cols-[1fr_21rem] lg:gap-10">
        <main className="flex min-h-0 flex-col">
          <div className="-mx-4 min-h-0 flex-1 overflow-y-auto px-4 pt-6 sm:-mx-6 sm:px-6 lg:mr-0">
            {turns.length === 0 ? (
              <div className="grid max-w-xl gap-5 pt-4 sm:pt-12">
                <h2 className="text-4xl leading-tight font-extrabold tracking-tight [font-stretch:115%]">
                  What do you feel like, {profile.name.split(" ")[0]}?
                </h2>
                <p className="text-soft">
                  Say it your way, also in Hindi or Hinglish. Every dish is checked against your diet
                  and allergies.
                </p>
                <div className="flex flex-wrap gap-2">
                  {[...ideas(new Date().getHours()), "Kuch teekha khilao, 250 ke andar"].map(
                    (idea) => (
                      <button key={idea} className="btn-quiet" onClick={() => say(idea)}>
                        {idea}
                      </button>
                    ),
                  )}
                </div>
              </div>
            ) : (
              <ol aria-live="polite" className="grid max-w-2xl gap-8">
                {turns.map((turn, index) => {
                  const isLast = index === turns.length - 1;
                  // The first order after a preview is the one that was previewed.
                  const next = turns.slice(index + 1).map(placedOrderOf).find((order) => order);
                  return (
                    <Answer
                      key={index}
                      turn={turn}
                      working={busy && isLast}
                      canSayYes={genie.awaitingYes && isLast}
                      orders={genie.orders}
                      groups={genie.groups}
                      previewGroup={
                        next
                          ? genie.groups.find((group) => group.order_id === next.order_id)
                          : genie.openGroup
                      }
                      onSay={say}
                      onCancelOrder={genie.cancelOrder}
                    />
                  );
                })}
              </ol>
            )}
            <div ref={end} className="h-6" />
          </div>
          <div className="pb-4">
            {genie.problem && (
              <p role="alert" className="text-mirch mb-2 font-semibold">
                {genie.problem}
              </p>
            )}
            {(count > 0 || genie.openGroup) && (
              <button
                className="btn-quiet mb-2 w-full justify-between lg:hidden"
                onClick={() => setOpen("cart")}
              >
                <span>
                  {count} in the cart, {rupees(cart?.total ?? 0)}
                </span>
                <span className="text-leaf">View cart</span>
              </button>
            )}
            <Composer busy={busy} onSend={say} />
          </div>
        </main>
        <aside aria-label="Your cart" className="hidden overflow-y-auto py-6 lg:block">
          <h2 className="mb-3 text-lg font-bold">Your cart</h2>
          {cartPanel}
        </aside>
      </div>

      {open === "profile" && (
        <ProfileDialog
          profile={profile}
          onSaved={onProfile}
          onLogOut={logOut}
          onClose={close}
        />
      )}
      {open === "orders" && (
        <OrdersDialog
          orders={genie.orders}
          groups={genie.groups}
          onCancel={genie.cancelOrder}
          onClose={close}
        />
      )}
      {open === "connect" && <ConnectDialog onClose={close} />}
      {open === "cart" && (
        <Dialog title="Your cart" onClose={close}>
          {cartPanel}
        </Dialog>
      )}
    </div>
  );
}
