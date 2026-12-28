import type {
    SearchResponse,
    SampleRelationships
} from "../types/music";

export function apiEndpoint(endpoint: string): string {
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
    const configured = import.meta.env.VITE_API_URL?.trim();
    if (!configured && !local) {
        throw new Error("Cloud API is not connected yet.");
    }
    const url = new URL(configured || "http://localhost:8000");
    if (!local && (url.protocol !== "https:" ||
        ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))) {
        throw new Error("Cloud API requires a public HTTPS URL.");
    }
    if (url.username || url.password || url.search || url.hash || url.pathname !== "/") {
        throw new Error("Configure VITE_API_URL as the API origin only.");
    }
    return url.origin + endpoint;
}

async function request<T>(
    endpoint: string
): Promise<T> {

    const response = await fetch(
        apiEndpoint(endpoint)
    );

    if (!response.ok) {

        if (response.status === 429) {
            throw new Error("Request limit reached. Try again in a minute.");
        }
        if (response.status === 503) {
            // The API exposes only a safe retry interval, not provider internals.
            const seconds = Number(response.headers.get("Retry-After"));
            const wait = Number.isSafeInteger(seconds) && seconds > 0
                ? ` Try again in ${seconds < 60 ? `${seconds} seconds` : `${Math.ceil(seconds / 60)} minutes`}.`
                : " Try again shortly.";
            throw new Error(
                "Music service temporarily unavailable." + wait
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
