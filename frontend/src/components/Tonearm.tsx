interface TonearmProps {
    isPlaying: boolean;
}

export default function Tonearm({
    isPlaying
}: TonearmProps) {
    return (
        <div
            className={`tonearm ${
                isPlaying ? "engaged" : ""
            }`}
            aria-hidden="true"
        >
            <svg viewBox="0 0 100 260">

                <circle
                    cx="75"
                    cy="25"
                    r="22"
                    fill="#50392E"
                />

                <circle
                    cx="75"
                    cy="25"
                    r="13"
                    fill="#B9A78D"
                />

                <path
                    d="M75 25 L75 175 L35 235"
                    fill="none"
                    stroke="#50392E"
                    strokeWidth="12"
                    strokeLinecap="round"
                />

                <path
                    d="M75 25 L75 175 L35 235"
                    fill="none"
                    stroke="#C8BAA4"
                    strokeWidth="7"
                    strokeLinecap="round"
                />

                <path
                    d="M42 225 L28 245"
                    stroke="#50392E"
                    strokeWidth="16"
                    strokeLinecap="round"
                />

            </svg>
        </div>
    );
}