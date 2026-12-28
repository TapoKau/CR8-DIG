export interface Track {
    id: string;
    title: string;
    artist: string;
    duration: number | null;
    release_date: string | null;
    search_score: number | null;
    source?: string;
    release_id?: string | null;
    artwork_url?: string | null;
}

export interface CacheEvidence {
    mode: "cached";
    coverage: "catalogue_subset" | "recording_lookup" | "reciprocal_subset";
    oldest_fetched_at: string;
}

export interface SearchResponse {
    query: string;
    count: number;
    results: Track[];
    cache?: CacheEvidence;
}

export interface SampleRelationships {
    recording_id: string;
    recording?: Track;
    source: string;
    samples_from: Track[];
    sampled_by: Track[];
    cache?: CacheEvidence;
}

export interface CrateEntry {
    track: Track;
    relationships: SampleRelationships;
    savedAt: string;
}
