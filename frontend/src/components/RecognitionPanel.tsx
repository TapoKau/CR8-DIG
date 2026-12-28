import type useRecognition from "../hooks/useRecognition";
import type { RecordingIdentity } from "../types/recognition";

type Props = {
    recognition: ReturnType<typeof useRecognition>;
    clip: Blob;
    onExplore: (match: RecordingIdentity) => void;
    musicLoading: boolean;
};

export default function RecognitionPanel({ recognition, clip, onExplore, musicLoading }: Props) {
    const { result, pending, error } = recognition;
    const experimental = result && "method" in result ? result : null;
    const exact = result && !("method" in result) ? result : null;
    const canExploreAltered = recognition.experimentalAvailable;
    return <section className="recognition-panel" aria-label="Audio recognition">
        <div className="recognition-header">
            <h3>Identify audio</h3>
            <button type="button" className="primary" disabled={pending}
                onClick={() => void recognition.identify(clip)}>{pending ? "Matching…" : "Identify clip"}</button>
        </div>
        {recognition.metricAvailable && <button type="button" className="secondary"
            disabled={pending} onClick={() => void recognition.identify(clip, "metric")}>
            Find altered sample (experimental V2)
        </button>}
        {canExploreAltered && !recognition.metricAvailable && <button type="button" className="secondary"
            disabled={pending} onClick={() => void recognition.identify(clip, "experimental")}>
            Find altered sample (experimental)
        </button>}
        {!result && !pending && <p className="subtle">Sends the first 15 seconds to your CR8 DIG API.</p>}
        {pending && <p role="status" className="subtle">Comparing audio…</p>}
        {error && <p className="error-message" role="alert">{error}</p>}
        {experimental && <div aria-live="polite" className="recognition-results">
            <p className="match-heading">{experimental.method === "metric_ml" ? "Experimental V2 sample search" : "Experimental sample search"}</p>
            {experimental.candidate ? <div className="acoustic-match">
                <strong>{experimental.candidate.title}</strong>
                <span>{experimental.candidate.artist}</span>
                <span className="subtle">Possible source — not a confirmed sample.</span>
                {experimental.candidate.musicbrainz_id &&
                    <button className="secondary small-action" disabled={musicLoading}
                        onClick={() => { if (experimental.candidate) onExplore(experimental.candidate); }}>
                        Explore documented relationships
                    </button>}
            </div> : <p>No sufficiently distinct candidate found.</p>}
            {experimental.input_quality === "quiet" && <p className="subtle" role="status">Very quiet recording. Try recording closer to the speaker.</p>}
            {experimental.input_quality === "clipped" && <p className="subtle" role="status">Possible clipping. Lower the speaker volume or move farther away.</p>}
            <p className="subtle">{experimental.catalogue} · {experimental.indexed_recordings} references</p>
        </div>}
        {exact && <div aria-live="polite" className="recognition-results">
            {exact.status === "empty_index" && <p>No recordings indexed yet. Add a WAV to the reference library or run the demo index.</p>}
            {exact.status === "no_match" && <p>No reliable match in your reference library.</p>}
            {exact.status === "too_many_matches" && <p>Too many repetitive matches. Try a more distinctive clip.</p>}
            {exact.status === "ambiguous" && <p>Several recordings have similar evidence. No single recording confirmed.</p>}
            {exact.status === "match" && <p className="match-heading">Reference match</p>}
            {exact.matches.slice(0, exact.status === "match" ? 1 : 3).map(match => (
                <div key={match.id} className="acoustic-match">
                    <strong>{match.title}</strong>
                    <span>{match.artist}</span>
                    <span className="subtle">{match.matching_fingerprints} aligned fingerprints · offset {match.offset_seconds.toFixed(2)}s</span>
                    <span className="subtle">{Math.round(match.query_coverage * 100)}% of query fingerprints aligned (not confidence).</span>
                    {match.musicbrainz_id && <button className="secondary small-action" disabled={musicLoading}
                        onClick={() => onExplore(match)}>Explore documented samples →</button>}
                </div>
            ))}
            <p className="subtle">{exact.indexed_recordings} indexed recording{exact.indexed_recordings === 1 ? "" : "s"} · Exact reference library</p>
        </div>}
    </section>;
}
