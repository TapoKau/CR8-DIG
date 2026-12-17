interface VinylRecordProps {
    title: string;
    artist: string;
    isPlaying: boolean;
}

export default function VinylRecord({
    title,
    artist,
    isPlaying
}: VinylRecordProps) {
    return (
        <div
            className={`vinyl-record ${
                isPlaying ? "spinning" : ""
            }`}
        >
            <div className="record-label">
                <span className="record-title">
                    {title}
                </span>

                <div className="spindle-hole" />

                <span className="record-artist">
                    {artist}
                </span>
            </div>
        </div>
    );
}