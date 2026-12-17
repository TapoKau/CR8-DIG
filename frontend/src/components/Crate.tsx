import TrackCard from "./TrackCard";
import type { CrateEntry } from "../types/music";

export default function Crate({ entries, onOpen, onRemove, onDig }: {
    entries: CrateEntry[];
    onOpen: (entry: CrateEntry) => void;
    onRemove: (id: string) => void;
    onDig: () => void;
}) {
    return <section className="view-panel">
        <h2>My crate</h2>
        <p className="subtle">Saved sample relationships on this device. No audio files.</p>
        {!entries.length && <><p>Your crate is empty.</p><button className="primary" onClick={onDig}>Find a record</button></>}
        {entries.map(entry => <div className="crate-row" key={entry.track.id}>
            <TrackCard track={entry.track} onClick={() => onOpen(entry)} />
            <button className="small-action" aria-label={"Remove " + entry.track.title} onClick={() => onRemove(entry.track.id)}>Remove</button>
        </div>)}
    </section>;
}
