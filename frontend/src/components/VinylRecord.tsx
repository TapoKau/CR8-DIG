import { useState } from "react";

interface VinylRecordProps {
    title: string;
    artist: string;
    isPlaying: boolean;
    artworkUrl?: string;
}

export default function VinylRecord({ title, artist, isPlaying, artworkUrl }: VinylRecordProps) {
    const [failedUrl, setFailedUrl] = useState<string | undefined>();
    return (
        <div className={"vinyl-record" + (isPlaying ? " spinning" : "")}>
            <div className="record-label">
                {artworkUrl && artworkUrl !== failedUrl && <img className="label-artwork" src={artworkUrl}
                    alt="" onError={() => setFailedUrl(artworkUrl)} />}
                <span className="record-title" title={title}>{title}</span>
                <div className="spindle-hole" />
                {artist && <span className="record-artist" title={artist}>{artist}</span>}
            </div>
        </div>
    );
}
