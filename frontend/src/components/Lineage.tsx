import type useMusicSearch from "../hooks/useMusicSearch";
import TrackCard from "./TrackCard";
import TrackArtwork from "./TrackArtwork";
import CacheNotice from "./CacheNotice";

export default function Lineage({ music, onDig, saved, onSave }: {
    music: ReturnType<typeof useMusicSearch>;
    onDig: () => void;
    saved: boolean;
    onSave: () => void;
}) {
    const { selectedTrack, relationships } = music;
    if (!selectedTrack) return <section className="view-panel">
        <h2>Lineage</h2>
        <p>Choose a record to trace its samples.</p>
        <button className="primary" onClick={onDig}>Find a record</button>
    </section>;
    return <section className="view-panel">
        <div className="section-heading">
            <h2>Lineage</h2>
            {music.history.length > 0 && <button className="text-action" onClick={music.back}>← Previous</button>}
        </div>
        {music.error && <p role="alert" className="error-message">{music.error}</p>}
        {music.loading && <p role="status">Finding samples…</p>}
        {relationships?.cache && <CacheNotice evidence={relationships.cache} />}
        <div className="lineage-graph">
            <div className="graph-group">
                <h3>Original sources</h3>
                {relationships && !relationships.samples_from.length && <p className="subtle">{relationships.cache ? "No sources in this cached result." : "No documented sources."}</p>}
                {relationships?.samples_from.map(track => <TrackCard key={track.id} track={track} disabled={music.loading}
                    onClick={() => void music.selectTrack(track)} />)}
            </div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <div className="focus-node">
                <TrackArtwork track={selectedTrack} />
                <div className="track-info"><strong>{selectedTrack.title}</strong><span>{selectedTrack.artist}</span></div>
                {relationships && <button className="small-action" aria-pressed={saved} onClick={onSave}>{saved ? "Saved ✓" : "Save +"}</button>}
            </div>
            <div className="graph-connector" aria-hidden="true"><span>↓</span></div>
            <div className="graph-group">
                <h3>Later uses</h3>
                {relationships && !relationships.sampled_by.length && <p className="subtle">{relationships.cache ? "No later uses in this cached result." : "No documented uses."}</p>}
                {relationships?.sampled_by.map(track => <TrackCard key={track.id} track={track} disabled={music.loading}
                    onClick={() => void music.selectTrack(track)} />)}
            </div>
        </div>
        {music.fromCrate && <p className="subtle">Saved results from this device.</p>}
        <p className="subtle">Documented sample relationships, not audio matches. <a href={"https://musicbrainz.org/recording/" + encodeURIComponent(selectedTrack.id)} target="_blank" rel="noreferrer">MusicBrainz ↗</a></p>
    </section>;
}
