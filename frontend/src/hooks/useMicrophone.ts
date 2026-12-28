import { useEffect, useRef, useState } from "react";

const RECORDING_MS = 12000;

export default function useMicrophone(onCapture?: (recording: Blob) => void) {
    const recorderRef = useRef<MediaRecorder | null>(null);
    const streamRef = useRef<MediaStream | null>(null);
    const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const startingRef = useRef(false);
    const generation = useRef(0);
    const mounted = useRef(true);
    const [isRecording, setIsRecording] = useState(false);
    const [isStarting, setIsStarting] = useState(false);
    const [error, setError] = useState("");

    function clearTimer() {
        if (timerRef.current !== null) clearTimeout(timerRef.current);
        timerRef.current = null;
    }

    async function startRecording() {
        if (streamRef.current || startingRef.current) return;
        setError("");
        if (!window.isSecureContext) {
            setError("Microphone recording requires HTTPS. Open the deployed site.");
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
            setError("Recording is not supported in this browser. You can still upload audio.");
            return;
        }
        startingRef.current = true;
        const attempt = ++generation.current;
        const active = () => mounted.current && attempt === generation.current;
        setIsStarting(true);
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }
            });
            // A permission prompt can outlive the component. Never start
            // capturing after unmount or after a superseded request.
            if (!active()) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            streamRef.current = stream;
            const recorder = new MediaRecorder(stream);
            recorderRef.current = recorder;
            const chunks: Blob[] = [];
            let failed = false;
            function finish() {
                stream.getTracks().forEach(track => track.stop());
                if (!active()) return;
                clearTimer();
                setIsRecording(false);
                streamRef.current = null;
                recorderRef.current = null;
            }
            recorder.ondataavailable = event => {
                if (active() && event.data.size > 0) chunks.push(event.data);
            };
            recorder.onerror = () => {
                failed = true;
                if (active()) setError("Microphone recording stopped unexpectedly.");
                if (recorder.state !== "inactive") recorder.stop();
                else finish();
            };
            recorder.onstop = () => {
                const clip = new Blob(chunks, { type: recorder.mimeType });
                finish();
                if (!active() || failed) return;
                if (clip.size) onCapture?.(clip);
                else setError("No audio was captured. Try recording again.");
            };
            recorder.start();
            setIsRecording(true);
            timerRef.current = setTimeout(() => {
                if (recorder.state === "recording") recorder.stop();
            }, RECORDING_MS);
        } catch (error) {
            if (!active()) return;
            clearTimer();
            streamRef.current?.getTracks().forEach(track => track.stop());
            streamRef.current = null;
            recorderRef.current = null;
            const name = error instanceof DOMException ? error.name : "";
            setError(name === "NotAllowedError" ? "Microphone permission denied. Allow access in your browser settings."
                : name === "NotFoundError" ? "No microphone was found."
                : name === "NotReadableError" ? "The microphone is unavailable. Close other recording apps and try again."
                : "Unable to access your microphone. You can still upload audio.");
        } finally {
            if (active()) {
                startingRef.current = false;
                setIsStarting(false);
            }
        }
    }

    function stopRecording() {
        clearTimer();
        const recorder = recorderRef.current;
        if (recorder?.state === "recording") recorder.stop();
    }

    useEffect(() => {
        mounted.current = true;
        return () => {
            mounted.current = false;
            generation.current++;
            startingRef.current = false;
            if (timerRef.current !== null) clearTimeout(timerRef.current);
            const recorder = recorderRef.current;
            if (recorder) {
                recorder.onstop = null;
                recorder.ondataavailable = null;
                recorder.onerror = null;
                if (recorder.state !== "inactive") recorder.stop();
            }
            streamRef.current?.getTracks().forEach(track => track.stop());
            streamRef.current = null;
            recorderRef.current = null;
            timerRef.current = null;
        };
    }, []);

    return { isRecording, isStarting, error, startRecording, stopRecording };
}
