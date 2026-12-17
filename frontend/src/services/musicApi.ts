import type {
    SearchResponse,
    SampleRelationships
} from "../types/music";

const API_URL =
    import.meta.env.VITE_API_URL ||
    "http://localhost:8000";

async function request<T>(
    endpoint: string
): Promise<T> {

    const response = await fetch(
        `${API_URL}${endpoint}`
    );

    if (!response.ok) {

        if (response.status === 503) {
            throw new Error(
                "Music service temporarily unavailable."
            );
        }

        throw new Error(
            `Request failed: ${response.status}`
        );
    }

    return response.json() as Promise<T>;
}

export function searchMusic(query: string) {

    const encodedQuery =
        encodeURIComponent(query);

    return request<SearchResponse>(
        `/search?q=${encodedQuery}`
    );
}

export function getSampleRelationships(
    recordingId: string
) {

    return request<SampleRelationships>(
        `/recordings/${recordingId}/samples`
    );
}