import test from "node:test";
import assert from "node:assert/strict";
import { encodePcmMono, QUERY_SAMPLE_RATE, MAX_QUERY_SECONDS } from "../src/services/pcm.ts";

test("a maximum-duration phone clip meets PCM and request bounds", () => {
    const samples = new Float32Array(QUERY_SAMPLE_RATE * MAX_QUERY_SECONDS);
    samples.set([-2, -.5, 0, .5, 2]);
    const result = new DataView(encodePcmMono(samples));
    assert.equal(result.byteLength, 661544);
    assert.equal(result.getUint32(4, true), result.byteLength - 8);
    assert.equal(result.getUint16(22, true), 1);
    assert.equal(result.getUint32(24, true), 22050);
    assert.equal(result.getUint32(40, true), samples.length * 2);
    assert.equal(result.getInt16(44, true), -32768);
    assert.equal(result.getInt16(46, true), -16384);
    assert.equal(result.getInt16(52, true), 32767);
});

test("invalid samples and out-of-bounds duration fail closed", () => {
    assert.throws(() => encodePcmMono(new Float32Array(22050)), /between/);
    assert.throws(() => encodePcmMono(new Float32Array(22050 * 16)), /between/);
    const samples = new Float32Array(22050 * 3);
    samples[100] = NaN;
    assert.throws(() => encodePcmMono(samples), /invalid samples/);
});
