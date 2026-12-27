import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";

export type VoiceState = "idle" | "listening" | "processing" | "completed" | "error";

interface UseVoiceCommandOptions {
  token: string | null;
  onTranscribed: (text: string, language: string) => void;
}

export function useVoiceCommand({ token, onTranscribed }: UseVoiceCommandOptions) {
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [detectedLang, setDetectedLang] = useState<string | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);

  const cleanupStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    mediaRecorderRef.current = null;
  }, []);

  useEffect(() => () => cleanupStream(), [cleanupStream]);

  const stopRecording = useCallback(() => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
  }, []);

  const startRecording = useCallback(async () => {
    if (!token) {
      setVoiceState("error");
      setVoiceError("Please wait for your session to initialize before using voice.");
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceState("error");
      setVoiceError("Microphone recording is not supported in this browser.");
      return;
    }

    setVoiceError(null);
    chunksRef.current = [];

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : "";

      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = async () => {
        cleanupStream();
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        if (blob.size < 400) {
          setVoiceState("error");
          setVoiceError("No speech detected. Please speak closer to the microphone and try again.");
          return;
        }

        setVoiceState("processing");
        try {
          const result = await api.transcribeAudio(token, blob);
          if (!result.text.trim()) {
            setVoiceState("error");
            setVoiceError("Could not hear any clear speech. Please try again.");
            return;
          }
          setDetectedLang(result.language || "en");
          setVoiceState("completed");
          // Populate input for review/edit — NEVER auto-place an order!
          onTranscribed(result.text.trim(), result.language || "en");
          window.setTimeout(() => {
            setVoiceState((prev) => (prev === "completed" ? "idle" : prev));
          }, 2200);
        } catch (err) {
          setVoiceState("error");
          setVoiceError(
            err instanceof Error ? err.message : "Voice transcription failed. Please try again."
          );
        }
      };

      recorder.onerror = () => {
        cleanupStream();
        setVoiceState("error");
        setVoiceError("Microphone recording error occurred.");
      };

      recorder.start();
      setVoiceState("listening");
    } catch (err) {
      cleanupStream();
      setVoiceState("error");
      const name = err instanceof Error ? err.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setVoiceError("Microphone permission denied. Please allow mic access in your browser settings.");
      } else if (name === "NotFoundError") {
        setVoiceError("No microphone found on this device.");
      } else {
        setVoiceError("Could not access microphone. Please check your device settings.");
      }
    }
  }, [token, onTranscribed, cleanupStream]);

  const toggleRecording = useCallback(() => {
    if (voiceState === "listening") {
      stopRecording();
    } else if (voiceState !== "processing") {
      startRecording();
    }
  }, [voiceState, startRecording, stopRecording]);

  const clearVoiceError = useCallback(() => {
    setVoiceError(null);
    if (voiceState === "error") setVoiceState("idle");
  }, [voiceState]);

  return {
    voiceState,
    voiceError,
    detectedLang,
    startRecording,
    stopRecording,
    toggleRecording,
    clearVoiceError,
  };
}
