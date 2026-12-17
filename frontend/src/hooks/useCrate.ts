import { useState } from "react";
import type { CrateEntry } from "../types/music";

const KEY = "cr8-dig.crate.v1";

function readCrate(): CrateEntry[] {
    try {
        const value: unknown = JSON.parse(localStorage.getItem(KEY) || "[]");
        if (!Array.isArray(value)) return [];
        return value.filter((entry): entry is CrateEntry =>
            entry && typeof entry.track?.id === "string" &&
            typeof entry.track?.title === "string" &&
            Array.isArray(entry.relationships?.samples_from) &&
            Array.isArray(entry.relationships?.sampled_by) &&
            typeof entry.savedAt === "string"
        );
    } catch {
        return [];
    }
}

export default function useCrate() {
    const [entries, setEntries] = useState(readCrate);
    const [error, setError] = useState("");
    function commit(next: CrateEntry[]) {
        try {
            localStorage.setItem(KEY, JSON.stringify(next));
            setEntries(next);
            setError("");
        } catch {
            setError("Could not save this crate on your device.");
        }
    }
    function toggle(entry: CrateEntry) {
        if (entries.some(item => item.track.id === entry.track.id)) {
            remove(entry.track.id);
        } else {
            commit([entry, ...entries]);
        }
    }
    function remove(id: string) {
        commit(entries.filter(item => item.track.id !== id));
    }
    return { entries, error, toggle, remove };
}
