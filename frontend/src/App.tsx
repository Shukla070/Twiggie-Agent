import { useCallback, useEffect, useState } from "react";
import { FriendPage } from "./components/FriendPage";
import { Genie } from "./components/Genie";
import { Welcome } from "./components/Welcome";
import { ApiError, call, type Profile } from "./lib/api";
import { codeFromLink } from "./lib/group";

export function App() {
  const code = codeFromLink(location.hash);
  return code ? <FriendPage code={code} /> : <Home />;
}

function Home() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "offline">("loading");

  useEffect(() => {
    call<Profile>("GET", "/profile")
      .then(setProfile)
      .then(() => setState("ready"))
      .catch((error) => {
        const loggedOut = error instanceof ApiError && error.status === 401;
        setState(loggedOut ? "ready" : "offline");
      });
  }, []);

  const loggedOut = useCallback(() => setProfile(null), []);

  if (state === "loading") return null;
  if (state === "offline") {
    return (
      <main className="grid h-full place-content-center justify-items-center gap-4 p-6 text-center">
        <p>Twiggy can't be reached right now.</p>
        <button className="btn" onClick={() => location.reload()}>
          Try again
        </button>
      </main>
    );
  }
  if (!profile) return <Welcome onReady={setProfile} />;
  return (
    <Genie key={profile.email} profile={profile} onProfile={setProfile} onLoggedOut={loggedOut} />
  );
}
