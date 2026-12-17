import { useRef } from "react";

import VinylRecord from "./components/VinylRecord";
import Tonearm from "./components/Tonearm";

import useAudioPlayer from "./hooks/useAudioPlayer";
import useMicrophone from "./hooks/useMicrophone";

import MusicSearch from "./components/MusicSearch";
import useMusicSearch from "./hooks/useMusicSearch";

import "./styles/global.css";
import "./styles/turntable.css";
import "./App.css";

export default function App() {

    const music = useMusicSearch();

    // References
    const fileInputRef = useRef<HTMLInputElement>(null);

    // Audio hooks
    const player = useAudioPlayer();
    const microphone = useMicrophone();

    // Handle microphone recording
    async function handleListen() {
        if (microphone.isRecording) {
            microphone.stopRecording();
        } else {
            player.audioRef.current?.pause();
            await microphone.startRecording();
        }
    }

    // Load captured audio into the player
    function handleRecordedAudio() {
        if (!microphone.recording) return;

        const file = new File(
            [microphone.recording],
            "Recorded audio",
            {
                type: microphone.recording.type
            }
        );

        player.loadTrack(file);
    }

    return (
        <main className="app-layout">

            {/* DISCOVERY SECTION */}

            <section className="discovery">

                {/* Header */}

                <header className="header">

                    <h1>
                        cr8 dig<span>.</span>
                    </h1>

                    <button
                        className="menu-button"
                        aria-label="Open navigation menu"
                        disabled
                    >
                        ☰
                    </button>

                </header>

                {/* Music discovery */}

                <MusicSearch music={music} />

                {/* Decorative waveform */}

                <div
                    className="waveform"
                    aria-hidden="true"
                >
                    {Array.from(
                        { length: 65 },
                        (_, i) => (
                            <span
                                key={i}
                                style={{
                                    height: `${
                                        5 +
                                        60 *
                                        Math.abs(
                                            Math.sin(i * 1.7) *
                                            Math.cos(i * 0.12)
                                        )
                                    }px`
                                }}
                            />
                        )
                    )}
                </div>

                {/* Main actions */}

                <div className="actions">

                    {/* Listen button */}

                    <button
                        className={
                            microphone.isRecording
                                ? "primary recording"
                                : "primary"
                        }
                        disabled={microphone.isStarting}
                        onClick={handleListen}
                    >
                        {microphone.isStarting
                            ? "Connecting..."
                            : microphone.isRecording
                                ? "Stop"
                                : "Listen"}
                    </button>

                    {/* Upload button */}

                    <button
                        className="secondary"
                        disabled={
                            microphone.isRecording ||
                            microphone.isStarting
                        }
                        onClick={() =>
                            fileInputRef.current?.click()
                        }
                    >
                        Upload
                    </button>

                </div>

                {/* Hidden file input */}

                <input
                    ref={fileInputRef}
                    type="file"
                    accept="audio/*"
                    hidden
                    onChange={(event) => {
                        const file =
                            event.target.files?.[0];

                        if (file) {
                            player.loadTrack(file);
                        }

                        event.target.value = "";
                    }}
                />

                {/* Microphone status */}

                {microphone.isRecording && (
                    <p
                        className="recording-status"
                        role="status"
                    >
                        Listening...
                    </p>
                )}

                {/* Captured recording */}

                {microphone.recording &&
                    !microphone.isRecording &&
                    !microphone.isStarting && (
                    <button
                        className="secondary recording-preview"
                        onClick={handleRecordedAudio}
                    >
                        Play recording
                    </button>
                )}

                {/* Microphone errors */}

                {microphone.error && (
                    <p
                        className="error-message"
                        role="alert"
                    >
                        {microphone.error}
                    </p>
                )}

                {/* Audio playback errors */}

                {player.error && (
                    <p
                        className="error-message"
                        role="alert"
                    >
                        {player.error}
                    </p>
                )}

            </section>

            {/* TURNTABLE SECTION */}

            <section
                className="turntable"
                aria-label="Record player"
            >

                {/* Vinyl record */}

                <VinylRecord
                    title={player.title}
                    artist=""
                    isPlaying={player.isPlaying}
                />

                {/* Turntable tonearm */}

                <Tonearm
                    isPlaying={player.isPlaying}
                />

                {/* Playback control */}

                <button
                    className="play-button"
                    disabled={
                        !player.audioUrl ||
                        microphone.isRecording ||
                        microphone.isStarting
                    }
                    aria-label={
                        player.isPlaying
                            ? "Pause recording"
                            : "Play recording"
                    }
                    onClick={player.togglePlayback}
                >
                    {player.isPlaying ? "Ⅱ" : "▶"}
                </button>

                {/* Browser audio engine */}

                <audio
                    ref={player.audioRef}
                    src={player.audioUrl || undefined}

                    onPlaying={() =>
                        player.setIsPlaying(true)
                    }

                    onPause={() =>
                        player.setIsPlaying(false)
                    }

                    onEnded={() =>
                        player.setIsPlaying(false)
                    }

                    onWaiting={() =>
                        player.setIsPlaying(false)
                    }

                    onError={() => {
                        player.setIsPlaying(false);

                        player.setError(
                            "This audio file could not be loaded."
                        );
                    }}
                />

            </section>

        </main>
    );
}