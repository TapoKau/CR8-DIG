import type useMusicSearch from "../hooks/useMusicSearch";
import TrackCard from "./TrackCard";
import TrackArtwork from "./TrackArtwork";
import CacheNotice from "./CacheNotice";

type Music = ReturnType<typeof useMusicSearch>;

export default function MusicSearch({ music, onLineage, saved, onSave }: {
    music: Music;
    onLineage: () => void;
    saved: boolean;
    onSave: () => void;
}) {
    const selected = music.selectedTrack;
    return (
        <section className="music-search" aria-label="Music discovery">
            <form className="music-search-form" onSubmit={event => {
                event.preventDefault();
                void music.search();
            }}>
                <input className="search-bar" type="search" placeholder="Search songs or artists"
                    aria-label="Search songs or artists" value={music.query}
                    onChange={event => music.setQuery(event.target.value)} />
                <button type="submit" className="search-submit" disabled={music.loading || !music.query.trim()}>
                    Search
                </button>
            </form>
            {music.pending === "search" && <p role="status">Finding recordings…</p>}
            {music.error && <p className="error-message" role="alert">{music.error}</p>}
            {music.hasSearched && music.results.length === 0 && <p>No recordings found.</p>}
            {selected && <div className="selected-release">
                <TrackArtwork track={selected} />
                <div className="track-info">
                    <strong>{selected.title}</strong>
                    <span>{selected.artist}</span>
                    <a href={"https://musicbrainz.org/recording/" + encodeURIComponent(selected.id)}
                        target="_blank" rel="noreferrer">MusicBrainz ↗</a>
                </div>
                {music.relationships && <button type="button" className="small-action"
                    aria-pressed={saved} onClick={onSave}>{saved ? "Saved ✓" : "Save +"}</button>}
            </div>}
            {music.history.length > 0 && <button className="text-action" onClick={music.back}>← Previous record</button>}
            {music.pending === "track" && <p role="status">Finding samples…</p>}
            {music.relationships && <div className="sample-results">
                {music.fromCrate && <p className="subtle">Saved results from this device.</p>}
                {music.relationships.cache && <CacheNotice evidence={music.relationships.cache} />}
                <h3>Samples from</h3>
                {music.relationships.samples_from.length === 0 && <p className="subtle">{music.relationships.cache ? "No sources in this cached result." : "No documented samples."}</p>}
                {music.relationships.samples_from.map(track => <TrackCard key={track.id} track={track}
                    disabled={music.loading} onClick={() => void music.selectTrack(track)} />)}
                <h3>Sampled by</h3>
                {music.relationships.sampled_by.length === 0 && <p className="subtle">{music.relationships.cache ? "No later uses in this cached result." : "No documented uses."}</p>}
                {music.relationships.sampled_by.map(track => <TrackCard key={track.id} track={track}
                    disabled={music.loading} onClick={() => void music.selectTrack(track)} />)}
                <button className="secondary lineage-link" onClick={onLineage}>Explore lineage →</button>
                <p className="subtle">Relationships: MusicBrainz · Artwork: Cover Art Archive</p>
            </div>}
            {music.results.length > 0 && <div className="search-results">
                {selected && <h3>Search results</h3>}
                {music.searchCache && <CacheNotice evidence={music.searchCache} />}
                {music.results.map(track => <TrackCard key={track.id} track={track}
                    selected={selected?.id === track.id} disabled={music.loading}
                    onClick={() => void music.selectTrack(track)} />)}
            </div>}
        </section>
    );
}
