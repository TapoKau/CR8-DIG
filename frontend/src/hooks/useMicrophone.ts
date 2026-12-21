import { useEffect, useRef, useState } from "react";

const RECORDING_MS = 12000;

export default function useMicrophone(onCapture?: (recording: Blob) => void) {
    const recorderRef = useRef<MediaRecorder | null>(null);
    const streamRef = useRef<MediaStream | null>(null);
    const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
    const startingRef = useRef(false);
    const [isRecording, setIsRecording] = useState(false);
    const [isStarting, setIsStarting] = useState(false);
    const [error, setError] = useState("");

    function clearTimer() {
        if (timerRef.current !== null) clearTimeout(timerRef.current);
        timerRef.current = null;
    }

    async function startRecording() {
        if (streamRef.current || startingRef.current) return;
        startingRef.current = true;
        setIsStarting(true);
        setError("");
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }
            });
            streamRef.current = stream;
            const recorder = new MediaRecorder(stream);
            recorderRef.current = recorder;
            const chunks: Blob[] = [];
            let failed = false;
            recorder.ondataavailable = event => {
                if (event.data.size > 0) chunks.push(event.data);
            };
            recorder.onerror = () => {
                failed = true;
                clearTimer();
                setError("Microphone recording stopped unexpectedly.");
                if (recorder.state !== "inactive") recorder.stop();
                else stream.getTracks().forEach(track => track.stop());
                setIsRecording(false);
                streamRef.current = null;
                recorderRef.current = null;
            };
            recorder.onstop = () => {
                clearTimer();
                const clip = new Blob(chunks, { type: recorder.mimeType });
                setIsRecording(false);
                stream.getTracks().forEach(track => track.stop());
                streamRef.current = null;
                recorderRef.current = null;
                if (!failed && clip.size) onCapture?.(clip);
            };
            recorder.start();
            setIsRecording(true);
            timerRef.current = setTimeout(() => {
                if (recorder.state === "recording") recorder.stop();
            }, RECORDING_MS);
        } catch {
            clearTimer();
            streamRef.current?.getTracks().forEach(track => track.stop());
            streamRef.current = null;
            recorderRef.current = null;
            setError("Unable to access your microphone.");
        } finally {
            startingRef.current = false;
            setIsStarting(false);
        }
    }

    function stopRecording() {
        clearTimer();
        const recorder = recorderRef.current;
        if (recorder?.state === "recording") recorder.stop();
    }

    useEffect(() => () => {
        if (timerRef.current !== null) clearTimeout(timerRef.current);
        const recorder = recorderRef.current;
        if (recorder) {
            recorder.onstop = null;
            recorder.ondataavailable = null;
            recorder.onerror = null;
            if (recorder.state !== "inactive") recorder.stop();
        }
        streamRef.current?.getTracks().forEach(track => track.stop());
    }, []);

    return { isRecording, isStarting, error, startRecording, stopRecording };
}
