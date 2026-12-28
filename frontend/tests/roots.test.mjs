import test from "node:test";
import assert from "node:assert/strict";
import { genres, influences, traceInfluence } from "../src/data/roots.ts";

test("editorial graph edges are unique and referenced", () => {
    const ids = new Set();
    for (const edge of influences) {
        assert.ok(genres.includes(edge.from) && genres.includes(edge.to));
        assert.notEqual(edge.from, edge.to);
        assert.ok(edge.note && edge.source && edge.url.startsWith("https://"));
        const id = edge.from + ":" + edge.to;
        assert.ok(!ids.has(id));
        ids.add(id);
    }
});

test("trace a cross-generation path and do not reverse an influence", () => {
    const path = traceInfluence("Blues", "Amapiano");
    assert.ok(path?.length > 1);
    assert.equal(path[0].from, "Blues");
    assert.equal(path.at(-1).to, "Amapiano");
    path.forEach((edge, i) => { if (i) assert.equal(path[i-1].to, edge.from); });
    assert.equal(traceInfluence("Amapiano", "Blues"), null);
    assert.deepEqual(traceInfluence("House", "House"), []);
});

test("breadth-first search chooses a shortest route and terminates on cycles", () => {
    const edge = (from, to) => ({ from, to, note: "fixture", source: "fixture", url: "https://example.org" });
    const edges = [edge("Gospel", "Soul"), edge("Soul", "Gospel"),
        edge("Soul", "House"), edge("House", "Amapiano"), edge("Gospel", "Amapiano")];
    assert.equal(traceInfluence("Gospel", "Amapiano", edges).length, 1);
    assert.equal(traceInfluence("Gospel", "Reggae", edges), null);
});
