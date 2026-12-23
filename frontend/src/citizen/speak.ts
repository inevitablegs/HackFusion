// Read replies aloud with the browser's speechSynthesis (no download, no key).
// Prefers a voice installed on the device; Marathi falls back to a Hindi voice (same script)
// when the device has no Marathi voice. Returns null when nothing suitable exists.

const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;

export const ttsSupported = () => !!synth;

function pickVoice(lang: string): SpeechSynthesisVoice | null {
  if (!synth) return null;
  const voices = synth.getVoices();
  const want = [lang, lang === "mr" ? "hi" : null, lang === "en" ? "en" : null].filter(Boolean) as string[];
  for (const code of want) {
    const matches = voices.filter((v) => v.lang.toLowerCase().startsWith(code));
    const best = matches.find((v) => v.localService) ?? matches[0];
    if (best) return best;
  }
  return null;
}

/** Voices load asynchronously in Chrome/Edge: resolve once they are available (or after 1.5 s). */
export function voicesReady(): Promise<void> {
  if (!synth || synth.getVoices().length) return Promise.resolve();
  return new Promise((resolve) => {
    const done = () => resolve();
    synth.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1500);
  });
}

export function canSpeak(lang: string): boolean {
  return pickVoice(lang) !== null;
}

export function speak(text: string, lang: string, onEnd: () => void): () => void {
  if (!synth) return () => undefined;
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const voice = pickVoice(lang);
  if (voice) {
    u.voice = voice;
    u.lang = voice.lang;
  }
  u.rate = 0.95;
  u.onend = onEnd;
  u.onerror = onEnd;
  synth.speak(u);
  return () => {
    synth.cancel();
    onEnd();
  };
}
