/**
 * Voice input with the browser's Web Speech API (no audio leaves the browser through our
 * code; the browser's own speech service may be used). Text input always works too.
 *
 * Why the transcript is rebuilt on every event (instead of appending each event's text):
 *   * `onresult` fires many times per utterance. Each event carries the WHOLE result list
 *     of the session, so appending it every time duplicated words ("my my income my income").
 *   * Interim results (still changing) are shown separately and never written into the
 *     answer box; only final results are.
 *   * Some mobile browsers (Chrome on Android) send cumulative finals ("my income",
 *     "my income is 2 lakh") or repeat the same final twice: `joinFinals` keeps one copy.
 *   * Text the student typed before pressing the mic (`base`) is kept in front.
 */
import { useCallback, useRef, useState } from "react";

interface SpeechAlternative {
  transcript: string;
}
interface SpeechResult extends ArrayLike<SpeechAlternative> {
  isFinal?: boolean;
}
export interface SpeechResultEvent {
  resultIndex?: number;
  results: ArrayLike<SpeechResult>;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechCtor = new () => SpeechRecognitionInstance;

export type SpeechLang = "en" | "mr" | "hi";

const LANG_MAP: Record<SpeechLang, string> = {
  en: "en-IN",
  mr: "mr-IN",
  hi: "hi-IN",
};

function getCtor(): SpeechCtor | null {
  const w = window as unknown as {
    SpeechRecognition?: SpeechCtor;
    webkitSpeechRecognition?: SpeechCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

const norm = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();

/** Join final transcripts, dropping repeats and cumulative copies (pure, unit-tested). */
export function joinFinals(parts: string[]): string {
  let out = "";
  for (const raw of parts) {
    const part = raw.trim().replace(/\s+/g, " ");
    if (!part) continue;
    const a = norm(out);
    const b = norm(part);
    if (a === "" || b.startsWith(a)) out = part; // first, or a longer cumulative copy
    else if (a.endsWith(b)) continue; // the same words again
    else out = `${out} ${part}`;
  }
  return out;
}

/** Final text and interim text of one recognition event (pure, unit-tested). */
export function readEvent(event: SpeechResultEvent): { final: string; interim: string } {
  const finals: string[] = [];
  const interim: string[] = [];
  for (let i = 0; i < event.results.length; i += 1) {
    const result = event.results[i];
    const text = result?.[0]?.transcript ?? "";
    // Browsers always set isFinal; a result without it is treated as final.
    if (result?.isFinal === false) interim.push(text);
    else finals.push(text);
  }
  return { final: joinFinals(finals), interim: interim.join(" ").trim() };
}

/** `base` + spoken text, with exactly one space between them. */
export function withBase(base: string, spoken: string): string {
  const b = base.trim();
  if (!spoken) return b;
  return b ? `${b} ${spoken}` : spoken;
}

export function useSpeechInput(onText: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);
  const recRef = useRef<SpeechRecognitionInstance | null>(null);
  const supported = typeof window !== "undefined" && getCtor() !== null;

  const stop = useCallback(() => {
    recRef.current?.stop();
    setListening(false);
    setInterim("");
  }, []);

  /** Start listening. `base` = what is already typed in the answer box (kept). */
  const start = useCallback(
    (lang: SpeechLang, base = "") => {
      const Ctor = getCtor();
      if (!Ctor) return;
      recRef.current?.stop(); // never two sessions at once (double events)
      setError(null);
      setInterim("");
      const rec = new Ctor();
      rec.lang = LANG_MAP[lang];
      rec.interimResults = true;
      rec.continuous = false;
      let lastFinal = "";
      rec.onresult = (event) => {
        if (recRef.current !== rec) return; // an old session still sending events
        const { final, interim: now } = readEvent(event);
        setInterim(now);
        if (final && final !== lastFinal) {
          lastFinal = final;
          onText(withBase(base, final));
        }
      };
      rec.onerror = (event) => {
        setError(event.error || "speech_error");
        setListening(false);
        setInterim("");
      };
      rec.onend = () => {
        setListening(false);
        setInterim("");
      };
      recRef.current = rec;
      setListening(true);
      rec.start();
    },
    [onText],
  );

  return { supported, listening, interim, start, stop, error };
}
