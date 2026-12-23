// Voice input through the browser's Web Speech API (Chrome and Edge; Marathi, Hindi and English).
// Note: Chrome and Edge send the audio to their own cloud speech service (free, no key).
// Nothing is sent to our server except the recognised text.

type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};

type RecognitionCtor = new () => Recognition;

export const VOICE_LANGS = [
  { code: "mr-IN", label: "मराठी" },
  { code: "hi-IN", label: "हिंदी" },
  { code: "en-IN", label: "English" },
];

function ctor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const voiceSupported = () => ctor() !== null;

/** Starts listening; calls onText with the full transcript so far. Returns a stop function. */
export function listen(lang: string, onText: (text: string, final: boolean) => void, onEnd: (error?: string) => void): () => void {
  const C = ctor();
  if (!C) {
    onEnd("Voice input is not supported in this browser. Try Chrome or Edge.");
    return () => undefined;
  }
  const r = new C();
  r.lang = lang;
  r.interimResults = true;
  r.continuous = true;
  r.onresult = (e) => {
    let text = "";
    let final = true;
    for (let i = 0; i < e.results.length; i++) {
      text += e.results[i][0].transcript;
      final = final && e.results[i].isFinal;
    }
    onText(text.trim(), final);
  };
  r.onerror = (e) => onEnd(e.error === "not-allowed" ? "Microphone permission was denied." : `Voice error: ${e.error}`);
  r.onend = () => onEnd();
  r.start();
  return () => r.stop();
}
