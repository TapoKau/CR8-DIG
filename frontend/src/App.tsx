import { useEffect, useRef, useState } from "react";

import VinylRecord from "./components/VinylRecord";
import Tonearm from "./components/Tonearm";

import useAudioPlayer from "./hooks/useAudioPlayer";
import useMicrophone from "./hooks/useMicrophone";

import MusicSearch from "./components/MusicSearch";
import useMusicSearch from "./hooks/useMusicSearch";

import Lineage from "./components/Lineage";
import Roots from "./components/Roots";
import Crate from "./components/Crate";
import useCrate from "./hooks/useCrate";
import useRecognition from "./hooks/useRecognition";
import RecognitionPanel from "./components/RecognitionPanel";
import type { RecordingIdentity } from "./types/recognition";

import "./styles/global.css";
import "./styles/turntable.css";
import "./App.css";

export default function App() {

    const music = useMusicSearch();
    const crate = useCrate();
    const [view, setView] = useState<"Dig" | "Lineage" | "Roots" | "Crate">("Dig");
    const tabs = ["Dig", "Lineage", "Roots", "Crate"] as const;
    const saved = crate.entries.some(entry => entry.track.id === music.selectedTrack?.id);

    function saveSelected() {
        if (music.selectedTrack && music.relationships) {
            crate.toggle({
                track: music.selectedTrack,
                relationships: music.relationships,
                savedAt: new Date().toISOString()
            });
        }
    }

    // References
    const fileInputRef = useRef<HTMLInputElement>(null);
    const discoveryRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        discoveryRef.current?.scrollTo({ top: 0 });
    }, [view, music.selectedTrack?.id]);

    // Audio hooks
    const player = useAudioPlayer();
    const recognition = useRecognition();
    const [clip, setClip] = useState<Blob | null>(null);
    const matched = recognition.result?.status === "match" ? recognition.result.matches[0] : undefined;

    function loadClip(file: File) {
        recognition.reset();
        setClip(file);
        player.loadTrack(file);
        setView("Dig");
        discoveryRef.current?.scrollTo({ top: 0 });
    }

    const microphone = useMicrophone(blob => loadClip(new File(
        [blob], "Recorded audio", { type: blob.type }
    )));

    function exploreMatch(match: RecordingIdentity) {
        if (!match.musicbrainz_id) return;
        void music.selectTrack({
            id: match.musicbrainz_id, title: match.title, artist: match.artist,
            duration: null, release_date: null, search_score: null
        });
        setView("Lineage");
    }

    function ejectClip() {
        recognition.reset();
        setClip(null);
        player.clearTrack();
    }

    // Handle microphone recording
    async function handleListen() {
        if (microphone.isRecording) {
            microphone.stopRecording();
        } else {
            ejectClip();
            setView("Dig");
            await microphone.startRecording();
        }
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

                </header>

                <nav className="main-nav" aria-label="Explore CR8 DIG">
                    {tabs.map(tab => <button key={tab} type="button"
                        aria-current={view === tab ? "page" : undefined}
                        className={view === tab ? "active" : ""}
                        onClick={() => setView(tab)}>{tab}</button>)}
                </nav>

                <div className="discovery-scroll" ref={discoveryRef}>
                    {crate.error && <p className="error-message" role="alert">{crate.error}</p>}
                    {view === "Dig" && clip && <RecognitionPanel recognition={recognition}
                        clip={clip} onExplore={exploreMatch} musicLoading={music.loading} />}
                    {view === "Dig" && <MusicSearch music={music} onLineage={() => setView("Lineage")}
                        saved={saved} onSave={saveSelected} />}
                    {view === "Lineage" && <Lineage music={music} onDig={() => setView("Dig")}
                        saved={saved} onSave={saveSelected} />}
                    {view === "Roots" && <Roots />}
                    {view === "Crate" && <Crate entries={crate.entries} onDig={() => setView("Dig")}
                        onRemove={crate.remove} onOpen={entry => {
                            music.openSaved(entry);
                            setView("Lineage");
                        }} />}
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
                        disabled={microphone.isStarting || recognition.pending}
                        onClick={handleListen}
                    >
                        {microphone.isStarting
                            ? "Connecting..."
                            : microphone.isRecording
                                ? "Stop"
                                : "Record 12s"}
                    </button>

                    {/* Upload button */}

                    <button
                        className="secondary"
                        disabled={
                            microphone.isRecording ||
                            microphone.isStarting || recognition.pending
                        }
                        onClick={() =>
                            fileInputRef.current?.click()
                        }
                    >
                        Upload audio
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
                            loadClip(file);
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
                        Recording audio…
                    </p>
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
                    title={player.audioUrl ? matched?.title || player.title : music.selectedTrack?.title || "cr8 dig."}
                    artist={player.audioUrl ? matched?.artist || "" : music.selectedTrack?.artist || ""}
                    artworkUrl={player.audioUrl ? undefined : music.selectedTrack?.artwork_url || undefined}
                    isPlaying={player.isPlaying}
                />

                {/* Turntable tonearm */}

                <Tonearm
                    isPlaying={player.isPlaying}
                />

                {player.audioUrl && (
                    <button className="eject-button" type="button" disabled={recognition.pending} onClick={ejectClip}>
                        Eject
                    </button>
                )}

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
                            ? "Pause audio"
                            : "Play audio"
                    }
                    onClick={player.togglePlayback}
                >
                    <span className={player.isPlaying ? "pause-icon" : "play-icon"} aria-hidden="true" />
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