export interface RecordingIdentity {
    id: string;
    title: string;
    artist: string;
    musicbrainz_id: string | null;
}

export interface AcousticMatch extends RecordingIdentity {
    matching_fingerprints: number;
    distinct_hashes: number;
    query_coverage: number;
    offset_seconds: number;
}

export interface ExactRecognitionResult {
    status: "empty_index" | "no_match" | "match" | "ambiguous" | "too_many_matches";
    indexed_recordings: number;
    query_fingerprints: number;
    matches: AcousticMatch[];
    experimental_available?: boolean;
}

export interface ExperimentalRecognitionResult {
    method: "experimental_ml";
    model_id: string;
    catalogue: string;
    indexed_recordings: number;
    status: "candidate" | "inconclusive";
    // Similarity evidence, not a probability or an exact source offset.
    candidate: (RecordingIdentity & { decision_score: number; score_margin: number }) | null;
}

export type RecognitionResult = ExactRecognitionResult | ExperimentalRecognitionResult;
export type RecognitionMode = "exact" | "experimental";
