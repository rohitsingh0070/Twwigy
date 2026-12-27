import { api } from "../services/api";

const BROWSER_LOCALE_MAP: Record<string, string> = {
  en: "en-IN",
  hi: "hi-IN",
  hinglish: "hi-IN",
  kn: "kn-IN",
  ta: "ta-IN",
  te: "te-IN",
  ml: "ml-IN",
  bn: "bn-IN",
  mr: "mr-IN",
  gu: "gu-IN",
  pa: "pa-IN",
};

let currentAudio: HTMLAudioElement | null = null;

export function stopSpeaking(): void {
  if (currentAudio) {
    currentAudio.pause();
    currentAudio.currentTime = 0;
    currentAudio = null;
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

export async function speakGenieReply(
  token: string,
  text: string,
  language = "en",
  onEnd?: () => void
): Promise<void> {
  stopSpeaking();
  const clean = text.replace(/[*_`#•]+/g, " ").replace(/\s+/g, " ").trim();
  if (!clean) {
    onEnd?.();
    return;
  }

  // Primary: server-side natural multilingual MP3 via gTTS
  try {
    const blob = await api.speakText(token, clean, language);
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    currentAudio = audio;
    audio.onended = () => {
      URL.revokeObjectURL(url);
      if (currentAudio === audio) currentAudio = null;
      onEnd?.();
    };
    audio.onerror = () => {
      URL.revokeObjectURL(url);
      if (currentAudio === audio) currentAudio = null;
      onEnd?.();
    };
    await audio.play();
    return;
  } catch {
    // Graceful fallback: browser SpeechSynthesis
  }

  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    const utter = new SpeechSynthesisUtterance(clean);
    utter.lang = BROWSER_LOCALE_MAP[language.toLowerCase()] || "en-IN";
    utter.rate = 1.0;
    utter.onend = () => onEnd?.();
    utter.onerror = () => onEnd?.();
    window.speechSynthesis.speak(utter);
  } else {
    onEnd?.();
  }
}
