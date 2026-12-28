import type { CacheEvidence } from "../types/music";

export default function CacheNotice({ evidence }: { evidence: CacheEvidence }) {
    const date = new Date(evidence.oldest_fetched_at);
    const observed = Number.isNaN(date.getTime()) ? "unknown date" : date.toLocaleDateString();
    const scope = evidence.coverage === "reciprocal_subset"
        ? "Known links only; other samples may be missing."
        : evidence.coverage === "catalogue_subset"
            ? "Searching a limited saved catalogue."
            : "Previously retrieved relationships; other samples may be missing.";
    return <p className="subtle" role="status">
        Cached MusicBrainz data · {observed}. {scope}
    </p>;
}
