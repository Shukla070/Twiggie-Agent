/** Speak instead of typing. Uses what the browser offers, so there is no extra service or key. */

import { useEffect, useRef, useState } from "react";

type Recognition = {
  lang: string;
  interimResults: boolean;
  start(): void;
  abort(): void;
  onresult: (event: {
    results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>;
  }) => void;
  onend: () => void;
  onerror: (event: { error: string }) => void;
};

const Speech = ((window as unknown as Record<string, unknown>).SpeechRecognition ??
  (window as unknown as Record<string, unknown>).webkitSpeechRecognition) as
  | (new () => Recognition)
  | undefined;

export const LANGUAGES = { "en-IN": "EN", "hi-IN": "हिं" } as const;
export type Language = keyof typeof LANGUAGES;

export function useVoice(onHeard: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [heard, setHeard] = useState("");
  const [problem, setProblem] = useState("");
  const recognition = useRef<Recognition | null>(null);

  useEffect(() => () => recognition.current?.abort(), []);

  function start(language: Language) {
    if (!Speech) return;
    window.speechSynthesis?.cancel(); // do not listen to our own voice
    const session = new Speech();
    recognition.current = session;
    session.lang = language;
    session.interimResults = true;
    let text = "";
    session.onresult = ({ results }) => {
      text = Array.from(results, (result) => result[0]?.transcript ?? "").join(" ");
      setHeard(text);
    };
    session.onerror = ({ error }) => {
      if (error === "not-allowed") setProblem("Allow the microphone in your browser to speak.");
      else if (error !== "no-speech" && error !== "aborted") setProblem("I couldn't hear that.");
    };
    session.onend = () => {
      setListening(false);
      setHeard("");
      if (text.trim()) onHeard(text.trim());
    };
    setProblem("");
    setListening(true);
    session.start();
  }

  return {
    supported: Speech !== undefined,
    listening,
    heard,
    problem,
    start,
    stop: () => recognition.current?.abort(),
  };
}

export function speak(text: string, language: Language) {
  if (!("speechSynthesis" in window)) return;
  const plain = text.replace(/[*#`]/g, "").replace(/ORD-\w+/g, "").replace(/\p{Emoji_Presentation}/gu, "");
  const speech = new SpeechSynthesisUtterance(plain);
  speech.lang = language;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(speech);
}
