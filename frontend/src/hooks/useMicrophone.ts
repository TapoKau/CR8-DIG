import { useEffect, useRef, useState } from "react";

export default function useMicrophone() {
    const recorderRef = useRef<MediaRecorder | null>(null);
    const streamRef = useRef<MediaStream | null>(null);
    const chunksRef = useRef<Blob[]>([]);

    const [isRecording, setIsRecording] = useState(false);
    const [isStarting, setIsStarting] = useState(false);
    const [recording, setRecording] = useState<Blob | null>(null);
    const [error, setError] = useState("");

    async function startRecording() {
        if (streamRef.current || isStarting) return;

        setIsStarting(true);
        setError("");
        setRecording(null);

        try {
            const stream =
                await navigator.mediaDevices.getUserMedia({
                    audio: {
                        echoCancellation: false,
                        noiseSuppression: false,
                        autoGainControl: false
                    }
                });

            streamRef.current = stream;

            const recorder = new MediaRecorder(stream);

            recorderRef.current = recorder;
            chunksRef.current = [];

            recorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    chunksRef.current.push(event.data);
                }
            };

            recorder.onstop = () => {
                const audioBlob = new Blob(
                    chunksRef.current,
                    { type: recorder.mimeType }
                );

                setRecording(audioBlob);
                setIsRecording(false);

                stream.getTracks().forEach(
                    track => track.stop()
                );

                streamRef.current = null;
                recorderRef.current = null;
            };

            recorder.start();
            setIsRecording(true);

        } catch {
            streamRef.current?.getTracks().forEach(
                track => track.stop()
            );

            streamRef.current = null;
            recorderRef.current = null;

            setError("Unable to access your microphone.");
        } finally {
            setIsStarting(false);
        }
    }

    function stopRecording() {
        const recorder = recorderRef.current;

        if (recorder?.state === "recording") {
            recorder.stop();
        }
    }

    useEffect(() => {
        return () => {
            const recorder = recorderRef.current;

            if (recorder) {
                recorder.onstop = null;
                recorder.ondataavailable = null;

                if (recorder.state !== "inactive") {
                    recorder.stop();
                }
            }

            streamRef.current?.getTracks().forEach(
                track => track.stop()
            );
        };
    }, []);

    return {
        isRecording,
        isStarting,
        recording,
        error,
        startRecording,
        stopRecording
    };
}