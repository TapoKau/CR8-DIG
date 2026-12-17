import type useRecognition from "../hooks/useRecognition";
import type { AcousticMatch } from "../types/recognition";

type Props = {
    recognition: ReturnType<typeof useRecognition>;
    clip: Blob;
    onExplore: (match: AcousticMatch) => void;
    musicLoading: boolean;
};

export default function RecognitionPanel({ recognition, clip, onExplore, musicLoading }: Props) {
    const { result, pending, error } = recognition;
    return <section className="recognition-panel" aria-label="Audio recognition">
        <div className="recognition-header">
            <h3>Identify audio</h3>
            <button type="button" className="primary" disabled={pending}
                onClick={() => void recognition.identify(clip)}>{pending ? "Matching…" : "Identify clip"}</button>
        </div>
        {!result && !pending && <p className="subtle">Sends the first 15 seconds to your CR8 DIG API.</p>}
        {pending && <p role="status" className="subtle">Comparing acoustic fingerprints…</p>}
        {error && <p className="error-message" role="alert">{error}</p>}
        {result && <div aria-live="polite" className="recognition-results">
            {result.status === "empty_index" && <p>No recordings indexed yet. Add a WAV to the reference library or run the demo index.</p>}
            {result.status === "no_match" && <p>No reliable match in your reference library.</p>}
            {result.status === "too_many_matches" && <p>Too many repetitive matches. Try a more distinctive clip.</p>}
            {result.status === "ambiguous" && <p>Several recordings have similar evidence. No single recording confirmed.</p>}
            {result.status === "match" && <p className="match-heading">Reference match</p>}
            {result.matches.slice(0, result.status === "match" ? 1 : 3).map(match => (
                <div key={match.id} className="acoustic-match">
                    <strong>{match.title}</strong>
                    <span>{match.artist}</span>
                    <span className="subtle">{match.matching_fingerprints} aligned fingerprints · offset {match.offset_seconds.toFixed(2)}s</span>
                    <span className="subtle">{Math.round(match.query_coverage * 100)}% of query fingerprints aligned (not confidence).</span>
                    {match.musicbrainz_id && <button className="secondary small-action" disabled={musicLoading}
                        onClick={() => onExplore(match)}>Explore documented samples →</button>}
                </div>
            ))}
            <p className="subtle">{result.indexed_recordings} indexed recording{result.indexed_recordings === 1 ? "" : "s"} · Local library only</p>
        </div>}
    </section>;
}
