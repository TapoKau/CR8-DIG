export const QUERY_SAMPLE_RATE = 22050;
export const MAX_QUERY_SECONDS = 15;
export const MIN_QUERY_SECONDS = 3;

// A fixed wire format makes uploads independent of a phone's hardware rate.
// The largest accepted payload is 661544 bytes, well below the API's 4 MB cap.
export function encodePcmMono(samples: Float32Array): ArrayBuffer {
    if (samples.length < MIN_QUERY_SECONDS * QUERY_SAMPLE_RATE ||
        samples.length > MAX_QUERY_SECONDS * QUERY_SAMPLE_RATE) {
        throw new Error("Choose a clip between 3 and 15 seconds.");
    }
    const output = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(output);
    function text(offset: number, value: string) {
        for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
    }
    text(0, "RIFF"); view.setUint32(4, output.byteLength - 8, true);
    text(8, "WAVE"); text(12, "fmt ");
    view.setUint32(16, 16, true); view.setUint16(20, 1, true);
    view.setUint16(22, 1, true); view.setUint32(24, QUERY_SAMPLE_RATE, true);
    view.setUint32(28, QUERY_SAMPLE_RATE * 2, true); view.setUint16(32, 2, true);
    view.setUint16(34, 16, true); text(36, "data");
    view.setUint32(40, samples.length * 2, true);
    for (let i = 0; i < samples.length; i++) {
        const value = samples[i];
        if (!Number.isFinite(value)) throw new Error("The audio contains invalid samples.");
        const clipped = Math.max(-1, Math.min(1, value));
        view.setInt16(44 + i * 2, Math.round(clipped < 0 ? clipped * 32768 : clipped * 32767), true);
    }
    return output;
}
