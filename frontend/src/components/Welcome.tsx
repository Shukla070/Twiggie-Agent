import { useState, type FormEvent } from "react";
import { call, type Profile, type ProfileFields as Fields } from "../lib/api";
import { NEW_PROFILE, ProfileFields } from "./ProfileFields";

const DEMO: Fields = {
  name: "Demo",
  city: "Bengaluru",
  address: "12 MG Road",
  diet: "veg",
  allergens: ["peanut"],
  budget: 500,
};

export function Welcome({ onReady }: { onReady: (profile: Profile) => void }) {
  const [mode, setMode] = useState<"start" | "signup" | "login">("start");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fields, setFields] = useState(NEW_PROFILE);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function enter(path: string, body: object) {
    setBusy(true);
    setProblem("");
    try {
      onReady(await call<Profile>("POST", path, body));
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === "login") enter("/auth/login", { email, password });
    else enter("/auth/signup", { email, password, ...fields });
  }

  /** A real account with a random name, so visitors do not see each other's orders. */
  function tryDemo() {
    const id = crypto.randomUUID();
    enter("/auth/signup", { email: `demo-${id}@example.com`, password: id, ...DEMO });
  }

  return (
    <div className="mx-auto grid min-h-full max-w-6xl content-start gap-10 px-5 py-8 md:grid-cols-[1.1fr_1fr] md:content-center md:gap-16 md:py-12">
      <div>
        <p className="text-leaf text-xl font-bold">Twiggy Genie</p>
        <h1 className="mt-4 text-5xl leading-[1.02] font-extrabold tracking-tight text-balance [font-stretch:118%] sm:text-6xl">
          Say what you feel like. Nothing is ordered until you say yes.
        </h1>
        <p className="text-soft mt-5 max-w-[46ch] text-lg">
          Genie knows your diet and allergies, looks through 120 restaurants, and shows you a ticket
          like this one before it orders.
        </p>
        <div className="mt-8 max-w-sm -rotate-1" aria-label="An example">
          <p className="bg-haldi-pale ml-auto w-fit rounded-xl rounded-br-sm px-4 py-2">
            something spicy under 300, no peanuts
          </p>
          <div className="ticket mt-3">
            <p className="font-medium">Sweet Corner 85</p>
            <p className="mt-2 flex justify-between gap-4">
              <span>1 × Mysore Masala Dosa</span>
              <span>₹272</span>
            </p>
            <div className="dashes mt-3 flex justify-between pt-2 font-medium">
              <span>Total</span>
              <span>₹272</span>
            </div>
            <p className="text-soft">About 20 min</p>
          </div>
        </div>
      </div>

      <main className="self-center">
        {mode === "start" ? (
          <div className="grid gap-3">
            <button className="btn-yes min-h-14 text-lg" onClick={tryDemo} disabled={busy}>
              {busy ? "Setting the table..." : "Try the demo"}
            </button>
            <p className="text-soft mb-3 text-base">
              No sign-up. You get a test account: vegetarian, allergic to peanut, in Bengaluru. No
              real food, no real money.
            </p>
            <button className="btn-quiet" onClick={() => setMode("signup")}>
              Create an account
            </button>
            <button className="btn-quiet" onClick={() => setMode("login")}>
              Log in
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="grid gap-5">
            <h2 className="text-2xl font-bold">
              {mode === "login" ? "Log in" : "Create an account"}
            </h2>
            <label className="block">
              <span className="font-semibold">Email</span>
              <input
                className="field mt-1"
                type="email"
                autoComplete="email"
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label className="block">
              <span className="font-semibold">Password</span>
              <input
                className="field mt-1"
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                required
                minLength={mode === "login" ? 1 : 8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              {mode === "signup" && (
                <span className="text-soft text-base">At least 8 characters</span>
              )}
            </label>
            {mode === "signup" && <ProfileFields value={fields} onChange={setFields} />}
            <div className="flex gap-3">
              <button className="btn" disabled={busy}>
                {mode === "login" ? "Log in" : "Create account"}
              </button>
              <button type="button" className="btn-quiet" onClick={() => setMode("start")}>
                Back
              </button>
            </div>
          </form>
        )}
        {problem && (
          <p role="alert" className="text-mirch mt-4 font-semibold">
            {problem}
          </p>
        )}
      </main>
    </div>
  );
}
