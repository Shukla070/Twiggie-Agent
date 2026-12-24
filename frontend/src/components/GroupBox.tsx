import { useState } from "react";
import type { HostGroup } from "../lib/api";
import { linkFor } from "../lib/group";

/** The link that the host sends to friends. */
export function ShareLink({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);
  const link = linkFor(code);

  async function copy() {
    // Without permission to copy, the link can still be selected by hand.
    await navigator.clipboard.writeText(link).then(() => setCopied(true), () => {});
  }

  return (
    <div className="flex max-w-md gap-2">
      <input
        className="field min-w-0 font-mono text-sm"
        readOnly
        aria-label="Link for your friends"
        value={link}
        onFocus={(event) => event.target.select()}
      />
      <button className="btn shrink-0" onClick={copy}>
        {copied ? "Copied" : "Copy link"}
      </button>
    </div>
  );
}

type Props = {
  group: HostGroup;
  onRemove: (friendNumber: number) => void;
  onStop: () => void;
};

/** What the host sees while friends are choosing. */
export function GroupBox({ group, onRemove, onStop }: Props) {
  return (
    <section aria-label="Group order" className="bg-leaf-pale mb-4 grid gap-3 rounded-lg p-4">
      <p>
        <strong>Friends can choose now.</strong> Send them this link. Every dish is checked for the
        person who eats it.
      </p>
      <ShareLink code={group.code} />
      {group.friends.length === 0 ? (
        <p className="text-soft">Nobody has joined yet.</p>
      ) : (
        <ul className="grid gap-1">
          {group.friends.map((friend) => (
            <li key={friend.number} className="flex items-center justify-between gap-3">
              <span className="min-w-0 break-words">{friend.name}</span>
              <button
                className="hover:text-mirch min-h-8 font-semibold"
                aria-label={`Remove ${friend.name} and their dishes`}
                onClick={() => onRemove(friend.number)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <button className="btn-quiet" onClick={onStop}>
        Stop and remove friends' dishes
      </button>
    </section>
  );
}
