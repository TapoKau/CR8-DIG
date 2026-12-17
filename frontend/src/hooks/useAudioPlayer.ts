import { useEffect, useRef, useState } from "react";

export default function useAudioPlayer() {

    const audioRef = useRef<HTMLAudioElement>(null);

    const [audioUrl, setAudioUrl] = useState("");
    const [title, setTitle] = useState("No record selected");
    const [isPlaying, setIsPlaying] = useState(false);
    const [error, setError] = useState("");

    function loadTrack(file: File) {

        audioRef.current?.pause();

        const url = URL.createObjectURL(file);

        setAudioUrl(url);
        setTitle(file.name.replace(/\.[^.]+$/, ""));
        setIsPlaying(false);
        setError("");
    }

    function clearTrack() {
        audioRef.current?.pause();
        setAudioUrl("");
        setTitle("No record selected");
        setIsPlaying(false);
        setError("");
    }

    async function togglePlayback() {

        const audio = audioRef.current;

        if (!audio || !audioUrl) return;

        try {

            if (audio.paused) {
                await audio.play();
            } else {
                audio.pause();
            }

            setError("");

        } catch {

            setError("Unable to play this audio file.");

        }
    }

    useEffect(() => {

        return () => {

            if (audioUrl) {
                URL.revokeObjectURL(audioUrl);
            }

        };

    }, [audioUrl]);

    return {
        audioRef,
        audioUrl,
        title,
        isPlaying,
        setIsPlaying,
        loadTrack,
        clearTrack,
        togglePlayback,
        error,
        setError
    };
}