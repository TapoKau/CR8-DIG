import { useState } from "react";

import {
    searchMusic,
    getSampleRelationships
} from "../services/musicApi";

import type {
    Track,
    SampleRelationships
} from "../types/music";

export default function useMusicSearch() {

    const [query, setQuery] = useState("");

    const [results, setResults] =
        useState<Track[]>([]);

    const [selectedTrack, setSelectedTrack] =
        useState<Track | null>(null);

    const [relationships, setRelationships] =
        useState<SampleRelationships | null>(null);

    const [loading, setLoading] =
        useState(false);

    const [error, setError] =
        useState("");

    const [hasSearched, setHasSearched] =
        useState(false);

    async function search() {

        if (!query.trim() || loading) return;

        setLoading(true);
        setError("");
        setResults([]);
        setSelectedTrack(null);
        setRelationships(null);
        setHasSearched(false);

        try {

            const data = await searchMusic(
                query.trim()
            );

            setResults(data.results);
            setHasSearched(true);

        } catch (error) {

            setError(
                error instanceof Error
                    ? error.message
                    : "Search failed."
            );

        } finally {

            setLoading(false);

        }
    }

    async function selectTrack(track: Track) {

        if (loading) return;

        setSelectedTrack(track);
        setRelationships(null);
        setLoading(true);
        setError("");

        try {

            const data =
                await getSampleRelationships(
                    track.id
                );

            setRelationships(data);

        } catch (error) {

            setError(
                error instanceof Error
                    ? error.message
                    : "Sample discovery failed."
            );

        } finally {

            setLoading(false);

        }
    }

    return {
        query,
        setQuery,
        results,
        selectedTrack,
        relationships,
        loading,
        error,
        hasSearched,
        search,
        selectTrack
    };
}