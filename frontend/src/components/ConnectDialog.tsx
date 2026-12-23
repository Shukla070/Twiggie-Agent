import { useState } from "react";
import { call } from "../lib/api";
import { Dialog } from "./Dialog";

/** Use the same account from another AI app, through our MCP server. */
export function ConnectDialog({ onClose }: { onClose: () => void }) {
  const [token, setToken] = useState("");
  const [note, setNote] = useState("");
  const config = JSON.stringify(
    {
      mcpServers: {
        twiggy: {
          url: `${location.origin}/mcp`,
          headers: { Authorization: `Bearer ${token || "YOUR_TOKEN"}` },
        },
      },
    },
    null,
    2,
  );

  const attempt = (work: () => Promise<void>) => () =>
    work().catch((error: Error) => setNote(error.message));

  const create = attempt(async () => {
    setToken((await call<{ token: string }>("POST", "/mcp-token")).token);
    setNote("Copy it now. We only store a fingerprint of it, so it can't be shown again.");
  });
  const revoke = attempt(async () => {
    await call("DELETE", "/mcp-token");
    setToken("");
    setNote("All tokens are switched off.");
  });
  const copy = attempt(async () => {
    await navigator.clipboard.writeText(config);
    setNote("Copied.");
  });

  return (
    <Dialog title="Use Twiggy in your AI app" onClose={onClose}>
      <p className="-mt-3">
        Cursor and other apps that support MCP can order for you with the same rules: your diet, your
        allergies, and never without a confirmation. Add this to the app's MCP settings.
      </p>
      <pre className="bg-ticket overflow-x-auto rounded-md p-4 font-mono text-[13px] leading-normal">
        {config}
      </pre>
      <div className="flex flex-wrap gap-3">
        {token ? (
          <button className="btn" onClick={copy}>
            Copy settings
          </button>
        ) : (
          <button className="btn" onClick={create}>
            Create a token
          </button>
        )}
        <button className="btn-quiet" onClick={revoke}>
          Switch off all tokens
        </button>
      </div>
      {note && <p role="status">{note}</p>}
    </Dialog>
  );
}
