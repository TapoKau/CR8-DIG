import { useRef, useState } from "react";
import { searchMusic, getSampleRelationships } from "../services/musicApi";
import type { Track, SampleRelationships, CrateEntry, CacheEvidence } from "../types/music";

export default function useMusicSearch() {
    const [query, setQuery] = useState("");
    const [results, setResults] = useState<Track[]>([]);
    const [searchCache, setSearchCache] = useState<CacheEvidence | null>(null);
    const [selectedTrack, setSelectedTrack] = useState<Track | null>(null);
    const [relationships, setRelationships] = useState<SampleRelationships | null>(null);
    const [pending, setPending] = useState<"search" | "track" | null>(null);
    const [error, setError] = useState("");
    const [hasSearched, setHasSearched] = useState(false);
    const [history, setHistory] = useState<CrateEntry[]>([]);
    const [fromCrate, setFromCrate] = useState(false);
    const requestId = useRef(0);
    const loading = pending !== null;

    async function search() {
        const term = query.trim();
        if (!term || loading) return;
        const id = ++requestId.current;
        setPending("search");
        setError("");
        setResults([]);
        setSearchCache(null);
        setSelectedTrack(null);
        setRelationships(null);
        setHasSearched(false);
        setHistory([]);
        setFromCrate(false);
        try {
            const data = await searchMusic(term);
            if (id !== requestId.current) return;
            setResults(data.results);
            setSearchCache(data.cache ?? null);
            setHasSearched(true);
        } catch (error) {
            if (id === requestId.current) setError(error instanceof Error ? error.message : "Search failed.");
        } finally {
            if (id === requestId.current) setPending(null);
        }
    }

    async function selectTrack(track: Track) {
        if (loading) return;
        const id = ++requestId.current;
        if (selectedTrack && relationships && selectedTrack.id !== track.id) {
            const previous = { track: selectedTrack, relationships, savedAt: new Date().toISOString() };
            setHistory(items => [...items, previous].slice(-30));
        }
        setSelectedTrack(track);
        setRelationships(null);
        setFromCrate(false);
        setPending("track");
        setError("");
        try {
            const data = await getSampleRelationships(track.id);
            if (id !== requestId.current) return;
            setRelationships(data);
            setSelectedTrack({
                ...track,
                ...data.recording,
                artwork_url: data.recording?.artwork_url || track.artwork_url,
                release_id: data.recording?.release_id || track.release_id,
            });
        } catch (error) {
            if (id === requestId.current) setError(error instanceof Error ? error.message : "Sample discovery failed.");
        } finally {
            if (id === requestId.current) setPending(null);
        }
    }

    function back() {
        const previous = history[history.length - 1];
        if (!previous) return;
        ++requestId.current;
        setPending(null);
        setError("");
        setSelectedTrack(previous.track);
        setRelationships(previous.relationships);
        setFromCrate(false);
        setHistory(items => items.slice(0, -1));
    }

    function openSaved(entry: CrateEntry) {
        ++requestId.current;
        setPending(null);
        setError("");
        setSelectedTrack(entry.track);
        setRelationships(entry.relationships);
        setFromCrate(true);
        setHistory([]);
    }

    return {
        query, setQuery, results, searchCache, selectedTrack, relationships,
        loading, pending, error, hasSearched, search, selectTrack,
        history, back, openSaved, fromCrate,
    };
}
