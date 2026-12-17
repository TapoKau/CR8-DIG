import { useState } from "react";
import type { Track } from "../types/music";

export default function TrackArtwork({ track }: { track: Track }) {
    const [failedUrl, setFailedUrl] = useState<string | null>(null);
    const url = track.artwork_url;
    return (
        <span className="track-artwork" aria-hidden="true">
            {url && failedUrl !== url
                ? <img src={url} alt="" loading="lazy" onError={() => setFailedUrl(url)} />
                : <span className="artwork-disc" />}
        </span>
    );
}
