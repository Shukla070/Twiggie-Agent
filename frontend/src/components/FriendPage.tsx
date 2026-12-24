import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, call, rupees, type Dish, type GroupView, type Menu } from "../lib/api";
import { statusText } from "../lib/steps";
import { ALLERGENS, DIETS, FoodMark } from "./FoodMark";
import { DietFields, type Eating } from "./ProfileFields";

const REFRESH_MS = 4000;

/** What a friend sees after opening the link of a group order. They need no account. */
export function FriendPage({ code }: { code: string }) {
  const [token, setToken] = useState(() => localStorage.getItem(`friend-${code}`));
  const [group, setGroup] = useState<GroupView | null>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [gone, setGone] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  const ask = useCallback(
    <T,>(method: string, path: string, body?: unknown) =>
      call<T>(method, `/groups/${code}${path}`, body, token ? { "X-Friend-Token": token } : {}),
    [code, token],
  );

  const wholeOrder = useRef<HTMLElement>(null);
  const newest = useRef(0);
  const loaded = useRef(false);
  const refresh = useCallback(async () => {
    const mine = ++newest.current;
    try {
      const latest = await ask<GroupView>("GET", "");
      // A slow answer to an older request must not replace a newer one.
      if (mine === newest.current) setGroup(latest);
      loaded.current = true;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) setGone(error.message);
      // Later the page just tries again after a few seconds.
      else if (!loaded.current) setProblem((error as Error).message);
    }
  }, [ask]);

  const joined = group?.you != null;
  const ordered = group?.order_status != null;
  const yourDishes =
    group?.lines.reduce((sum, line) => sum + (line.yours ? line.quantity : 0), 0) ?? 0;

  useEffect(() => {
    refresh();
    const timer = setInterval(() => document.hidden || refresh(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (!joined || ordered) return;
    ask<Menu>("GET", "/menu")
      .then(setMenu)
      .catch((error: Error) => setProblem(error.message));
  }, [joined, ordered, ask]);

  /** Do something, then show the new state. */
  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem((error as Error).message);
    }
    await refresh();
    setBusy(false);
  }

  const join = (name: string, eating: Eating) =>
    act(async () => {
      const joined = await ask<{ token: string }>("POST", "/join", { name, ...eating });
      localStorage.setItem(`friend-${code}`, joined.token);
      setToken(joined.token);
    });

  const leave = () =>
    act(async () => {
      await ask("DELETE", "/me");
      localStorage.removeItem(`friend-${code}`);
      setToken(null);
      setMenu(null);
    });

  if (gone) {
    return (
      <main className="grid h-full place-content-center justify-items-center gap-4 p-6 text-center">
        <p>{gone}</p>
        <a className="btn" href="/">
          Go to Twiggy
        </a>
      </main>
    );
  }
  if (!group) return problem ? <p className="p-6">{problem}</p> : null;

  return (
    <div className="mx-auto max-w-5xl px-5 py-8">
      <p className="text-leaf text-xl font-bold">Twiggy Genie</p>
      <h1 className="mt-3 text-4xl leading-tight font-extrabold tracking-tight text-balance break-words [font-stretch:115%]">
        {ordered
          ? `${group.host_name} has ordered from ${group.restaurant_name}`
          : `${group.host_name} is ordering from ${group.restaurant_name}`}
      </h1>
      {problem && (
        <p role="alert" className="text-mirch mt-4 font-semibold">
          {problem}
        </p>
      )}

      {!joined && !ordered ? (
        <JoinForm busy={busy} host={group.host_name} onJoin={join} />
      ) : (
        <div className="mt-6 grid gap-8 md:grid-cols-[1fr_21rem] md:gap-10">
          <main>
            {ordered ? (
              <p role="status" className="text-lg">
                Status: <strong>{statusText[group.order_status!]}</strong>
              </p>
            ) : (
              <>
                <EatingLine you={group.you!} busy={busy} onLeave={leave} />
                {menu && (
                  <DishList
                    menu={menu}
                    lines={group.lines}
                    busy={busy}
                    onChange={(dish, quantity) =>
                      act(() => ask("PUT", `/items/${dish}`, { quantity }))
                    }
                  />
                )}
              </>
            )}
          </main>
          <aside aria-label="The whole order" ref={wholeOrder}>
            <WholeOrder group={group} />
          </aside>
          {!ordered && yourDishes > 0 && (
            <button
              className="btn sticky bottom-4 w-full justify-between md:hidden"
              onClick={() => wholeOrder.current?.scrollIntoView({ behavior: "smooth" })}
            >
              <span>
                {yourDishes} {yourDishes === 1 ? "dish" : "dishes"} chosen
              </span>
              <span>See the order</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}

type JoinProps = { busy: boolean; host: string; onJoin: (name: string, eating: Eating) => void };

function JoinForm({ busy, host, onJoin }: JoinProps) {
  const [name, setName] = useState("");
  const [eating, setEating] = useState<Eating>({ diet: "veg", allergens: [] });

  function submit(event: FormEvent) {
    event.preventDefault();
    onJoin(name, eating);
  }

  return (
    <form onSubmit={submit} className="mt-6 grid max-w-xl gap-5">
      <p>
        Tell us what you eat, then choose your dishes. You only get to choose what is safe for you.
        No account needed.
      </p>
      <label className="block">
        <span className="font-semibold">Your name</span>
        <input
          className="field mt-1"
          autoComplete="given-name"
          required
          maxLength={30}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <DietFields value={eating} onChange={setEating} />
      <p className="text-soft text-base">
        {host} and the others see your name and your dishes, not your allergies.
      </p>
      <button className="btn justify-self-start" disabled={busy}>
        Show me the menu
      </button>
    </form>
  );
}

type EatingLineProps = { you: NonNullable<GroupView["you"]>; busy: boolean; onLeave: () => void };

function EatingLine({ you, busy, onLeave }: EatingLineProps) {
  const avoids = you.allergens.map((a) => ALLERGENS[a as keyof typeof ALLERGENS].toLowerCase());
  return (
    <p className="mb-5 flex flex-wrap items-center gap-x-2">
      <FoodMark diet={you.diet} />
      <span className="min-w-0 break-words">
        {you.name}: {DIETS[you.diet]}
        {avoids.length > 0 && `, no ${avoids.join(", ")}`}
      </span>
      <button
        className="text-leaf min-h-10 font-semibold disabled:opacity-50"
        disabled={busy}
        onClick={onLeave}
      >
        Leave or start again
      </button>
    </p>
  );
}

type DishListProps = {
  menu: Menu;
  lines: GroupView["lines"];
  busy: boolean;
  onChange: (dishId: string, quantity: number) => void;
};

function DishList({ menu, lines, busy, onChange }: DishListProps) {
  if (!menu.can_order) return <p>{menu.dishes.length ? menu.message : "No dish here fits you."}</p>;
  const chosen = (dish: Dish) =>
    lines.find((line) => line.yours && line.dish_id === dish.id)?.quantity ?? 0;
  return (
    <>
      <ul className="border-line divide-line divide-y border-y">
        {menu.dishes.map((dish) => {
          const quantity = chosen(dish);
          return (
            <li key={dish.id} className="flex items-center gap-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 font-semibold">
                  <FoodMark diet={dish.veg_type === "veg" ? "veg" : "nonveg"} />
                  {dish.name}
                </p>
                <p className="text-soft text-base">
                  {rupees(dish.price)}, spice {dish.spice_level} of 5
                  {dish.allergens.length > 0 &&
                    `, contains ${dish.allergens.join(", ").replaceAll("_", " ")}`}
                </p>
              </div>
              {quantity === 0 ? (
                <button
                  className="btn-quiet"
                  aria-label={`Add ${dish.name}`}
                  disabled={busy}
                  onClick={() => onChange(dish.id, 1)}
                >
                  Add
                </button>
              ) : (
                <div className="flex items-center gap-2">
                  <button
                    className="btn-quiet px-3.5"
                    aria-label={quantity === 1 ? `Remove ${dish.name}` : `One less ${dish.name}`}
                    disabled={busy}
                    onClick={() => onChange(dish.id, quantity - 1)}
                  >
                    −
                  </button>
                  <span className="min-w-5 text-center font-semibold">{quantity}</span>
                  <button
                    className="btn-quiet px-3.5"
                    aria-label={`One more ${dish.name}`}
                    disabled={busy}
                    onClick={() => onChange(dish.id, quantity + 1)}
                  >
                    +
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {menu.blocked_dishes.length > 0 && (
        <details className="text-soft mt-4">
          <summary className="cursor-pointer">
            {menu.blocked_dishes.length} more {menu.blocked_dishes.length === 1 ? "dish is" : "dishes are"}{" "}
            not for you
          </summary>
          <ul className="mt-2 grid gap-1 text-base">
            {menu.blocked_dishes.map((dish) => (
              <li key={dish.id}>
                {dish.name}: {dish.reasons.join(", ")}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function WholeOrder({ group }: { group: GroupView }) {
  const sum = (lines: GroupView["lines"]) => lines.reduce((all, line) => all + line.line_total, 0);
  const yours = sum(group.lines.filter((line) => line.yours));
  return (
    <div className="ticket">
      <p className="text-base font-medium">{group.restaurant_name}</p>
      <ul className="mt-2 grid gap-2">
        {group.lines.map((line) => (
          <li key={`${line.friend}-${line.dish_id}`} className={line.yours ? "" : "text-soft"}>
            <span className="flex justify-between gap-4">
              <span>
                {line.quantity} × {line.name}
              </span>
              <span>{rupees(line.line_total)}</span>
            </span>
            <span className="block break-words">for {line.yours ? "you" : line.person}</span>
          </li>
        ))}
      </ul>
      <div className="dashes mt-3 flex justify-between pt-2 text-base font-medium">
        <span>Total</span>
        <span>{rupees(sum(group.lines))}</span>
      </div>
      {yours > 0 && (
        <p className="flex justify-between">
          <span>Your share</span>
          <span>{rupees(yours)}</span>
        </p>
      )}
      {group.order_status === null && (
        <p className="text-soft mt-2">Only {group.host_name} can place the order.</p>
      )}
    </div>
  );
}
