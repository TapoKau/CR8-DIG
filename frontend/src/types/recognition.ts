export interface AcousticMatch {
    id: string;
    title: string;
    artist: string;
    musicbrainz_id: string | null;
    matching_fingerprints: number;
    distinct_hashes: number;
    query_coverage: number;
    offset_seconds: number;
}

export interface RecognitionResult {
    status: "empty_index" | "no_match" | "match" | "ambiguous" | "too_many_matches";
    indexed_recordings: number;
    query_fingerprints: number;
    matches: AcousticMatch[];
}
