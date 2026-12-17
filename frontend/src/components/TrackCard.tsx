import type { Track } from "../types/music";
import TrackArtwork from "./TrackArtwork";

export default function TrackCard({ track, onClick, disabled, selected = false }: {
    track: Track;
    onClick: () => void;
    disabled?: boolean;
    selected?: boolean;
}) {
    return (
        <button type="button" className={"track-result" + (selected ? " selected-track" : "")}
            onClick={onClick} disabled={disabled} aria-current={selected ? "true" : undefined}>
            <TrackArtwork track={track} />
            <span className="track-info">
                <strong>{track.title}</strong>
                <span>{track.artist}{track.release_date ? " · " + track.release_date.slice(0, 4) : ""}</span>
            </span>
            <span aria-hidden="true" className="track-arrow">›</span>
        </button>
    );
}
