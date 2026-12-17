export interface Track {
    id: string;
    title: string;
    artist: string;
    duration: number | null;
    release_date: string | null;
    search_score: number | null;
    source?: string;
}

export interface SearchResponse {
    query: string;
    count: number;
    results: Track[];
}

export interface SampleRelationships {
    recording_id: string;
    source: string;
    samples_from: Track[];
    sampled_by: Track[];
}