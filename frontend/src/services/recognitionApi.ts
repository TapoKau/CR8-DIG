import type { RecognitionResult, RecognitionMode } from "../types/recognition";
import { apiEndpoint } from "./musicApi";

import { encodePcmMono, QUERY_SAMPLE_RATE, MAX_QUERY_SECONDS, MIN_QUERY_SECONDS } from "./pcm";

const MAX_INPUT_BYTES = 20 * 1024 * 1024;

// Decode the platform's native recording format, then downmix and resample
// locally. The server receives only the bounded mono query, never the original
// file, its title or browser-recorded container metadata.
export async function encodeQueryWav(blob: Blob): Promise<ArrayBuffer> {
    if (!blob.size || blob.size > MAX_INPUT_BYTES) {
        throw new Error("Choose a non-empty audio file under 20 MB.");
    }
    if (typeof AudioContext === "undefined" || typeof OfflineAudioContext === "undefined") {
        throw new Error("This browser does not support audio decoding. Try a recent browser.");
    }
    const context = new AudioContext();
    try {
        let decoded: AudioBuffer;
        try {
            decoded = await context.decodeAudioData(await blob.arrayBuffer());
        } catch {
            throw new Error("Could not decode this recording. Try a WAV file or another browser.");
        }
        if (decoded.duration < MIN_QUERY_SECONDS) {
            throw new Error("Record or choose at least 3 seconds of audio.");
        }
        const sourceFrames = Math.min(decoded.length, Math.floor(MAX_QUERY_SECONDS * decoded.sampleRate));
        const targetFrames = Math.min(MAX_QUERY_SECONDS * QUERY_SAMPLE_RATE,
            Math.floor(sourceFrames * QUERY_SAMPLE_RATE / decoded.sampleRate));
        const offline = new OfflineAudioContext(1, targetFrames, QUERY_SAMPLE_RATE);
        const mono = offline.createBuffer(1, sourceFrames, decoded.sampleRate);
        const samples = mono.getChannelData(0);
        // Downmix explicitly: don't let multichannel speaker-layout defaults
        // silently discard channels that could contain the sample.
        for (let channel = 0; channel < decoded.numberOfChannels; channel++) {
            const values = decoded.getChannelData(channel);
            for (let i = 0; i < sourceFrames; i++) samples[i] += values[i] / decoded.numberOfChannels;
        }
        const source = offline.createBufferSource();
        source.buffer = mono;
        source.connect(offline.destination);
        source.start();
        const rendered = await offline.startRendering();
        return encodePcmMono(rendered.getChannelData(0));
    } finally {
        await context.close().catch(() => undefined);
    }
}

export async function identifyClip(blob: Blob, mode: RecognitionMode = "exact"): Promise<RecognitionResult> {
    const endpoint = apiEndpoint(mode === "experimental" ? "/recognition?mode=experimental" : "/recognition");
    const wav = await encodeQueryWav(blob);
    let response: Response;
    try {
        response = await fetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "audio/wav" },
            body: wav,
            signal: AbortSignal.timeout(30000),
        });
    } catch {
        throw new Error("Could not reach the recognition API. Check that the backend is online.");
    }
    if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "Recognition failed.");
    }
    return response.json() as Promise<RecognitionResult>;
}
