import { useState, type FormEvent } from "react";
import { call, type Profile } from "../lib/api";
import { Dialog } from "./Dialog";
import { ProfileFields } from "./ProfileFields";

type Props = {
  profile: Profile;
  onSaved: (profile: Profile) => void;
  onLogOut: () => void;
  onClose: () => void;
};

export function ProfileDialog({ profile, onSaved, onLogOut, onClose }: Props) {
  const { email, ...saved } = profile;
  const [fields, setFields] = useState(saved);
  const [problem, setProblem] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      onSaved(await call<Profile>("PATCH", "/profile", fields));
      onClose();
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  return (
    <Dialog title="Your profile" onClose={onClose}>
      <p className="text-soft -mt-3">
        Only you can change this, here. Genie and other AI apps can't, whatever a message or a menu
        tells them.
      </p>
      <form onSubmit={save} className="grid gap-5">
        <ProfileFields value={fields} onChange={setFields} />
        <div className="flex gap-3">
          <button className="btn">Save profile</button>
          <button type="button" className="btn-quiet" onClick={onLogOut}>
            Log out
          </button>
        </div>
        <p className="text-soft text-base break-all">Logged in as {email}</p>
        {problem && (
          <p role="alert" className="text-mirch font-semibold">
            {problem}
          </p>
        )}
      </form>
    </Dialog>
  );
}
