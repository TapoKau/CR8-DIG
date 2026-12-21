import type { RecognitionResult, RecognitionMode } from "../types/recognition";
import { apiEndpoint } from "./musicApi";

const MAX_SECONDS = 15;
const MAX_INPUT_BYTES = 20 * 1024 * 1024;

// Browsers record in different formats. Convert a complete, decoded clip to
// mono PCM WAV so the Python endpoint does not depend on a platform codec.
export async function encodeQueryWav(blob: Blob): Promise<ArrayBuffer> {
    if (!blob.size || blob.size > MAX_INPUT_BYTES) {
        throw new Error("Choose a non-empty audio file under 20 MB.");
    }
    if (typeof AudioContext === "undefined") {
        throw new Error("This browser does not support audio decoding.");
    }
    const context = new AudioContext();
    try {
        let decoded: AudioBuffer;
        try {
            decoded = await context.decodeAudioData(await blob.arrayBuffer());
        } catch {
            throw new Error("Could not decode this recording. Try a WAV file or another browser.");
        }
        if (decoded.duration < 3) throw new Error("Record or choose at least 3 seconds of audio.");
        const frames = Math.min(decoded.length, Math.floor(MAX_SECONDS * decoded.sampleRate));
        const output = new ArrayBuffer(44 + frames * 2);
        const view = new DataView(output);
        function text(offset: number, value: string) {
            for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
        }
        text(0, "RIFF"); view.setUint32(4, output.byteLength - 8, true);
        text(8, "WAVE"); text(12, "fmt ");
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true); // PCM
        view.setUint16(22, 1, true); // mono
        view.setUint32(24, decoded.sampleRate, true);
        view.setUint32(28, decoded.sampleRate * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        text(36, "data"); view.setUint32(40, frames * 2, true);
        const channels = Array.from({ length: decoded.numberOfChannels }, (_, i) => decoded.getChannelData(i));
        for (let frame = 0; frame < frames; frame++) {
            let value = 0;
            for (const channel of channels) value += channel[frame];
            value = Math.max(-1, Math.min(1, value / channels.length));
            view.setInt16(44 + frame * 2, value < 0 ? value * 32768 : value * 32767, true);
        }
        return output;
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
