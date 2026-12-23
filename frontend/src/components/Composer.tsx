import { useRef, useState, type KeyboardEvent } from "react";
import { LANGUAGES, useVoice, type Language } from "../lib/useVoice";

type Props = { busy: boolean; onSend: (text: string, spokenIn?: Language) => void };

export function Composer({ busy, onSend }: Props) {
  const [text, setText] = useState("");
  const [language, setLanguage] = useState<Language>("en-IN");
  const box = useRef<HTMLTextAreaElement>(null);
  const voice = useVoice((heard) => onSend(heard, language));

  function send() {
    if (!text.trim() || busy) return;
    onSend(text.trim());
    setText("");
    box.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent) {
    // While a Hindi keyboard is composing a letter, Enter picks the letter.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <div>
      {voice.problem && <p className="text-mirch mb-1">{voice.problem}</p>}
      <form
        className="border-line bg-ticket focus-within:border-leaf flex items-end gap-2 rounded-lg border p-2"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <textarea
          ref={box}
          rows={1}
          autoFocus
          aria-label="Message to Genie"
          className="field-sizing-content max-h-40 min-h-11 w-full min-w-0 resize-none px-2 py-2.5 text-[17px] leading-normal outline-none"
          placeholder={voice.listening ? "Listening..." : "Message Genie"}
          maxLength={2000}
          value={voice.listening ? voice.heard : text}
          readOnly={voice.listening}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {voice.supported && (
          <>
            <button
              type="button"
              className="text-soft hover:text-ink min-h-11 min-w-9 font-semibold"
              aria-label={`Voice language: ${language === "en-IN" ? "English" : "Hindi"}. Change it`}
              onClick={() => setLanguage(language === "en-IN" ? "hi-IN" : "en-IN")}
            >
              {LANGUAGES[language]}
            </button>
            <button
              type="button"
              disabled={busy}
              aria-label={voice.listening ? "Stop listening" : "Speak"}
              className={`grid size-11 shrink-0 place-items-center rounded-md disabled:opacity-50 ${
                voice.listening ? "bg-mirch animate-pulse text-white" : "text-soft hover:text-ink"
              }`}
              onClick={() => (voice.listening ? voice.stop() : voice.start(language))}
            >
              <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" />
              </svg>
            </button>
          </>
        )}
        <button className="btn" disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
