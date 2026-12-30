import { useRef, useState } from "react";
import { identifyClip } from "../services/recognitionApi";
import type { RecognitionResult, RecognitionMode } from "../types/recognition";

export default function useRecognition() {
    const [result, setResult] = useState<RecognitionResult | null>(null);
    const [experimentalAvailable, setExperimentalAvailable] = useState(false);
    const [metricAvailable, setMetricAvailable] = useState(false);
    const [pending, setPending] = useState(false);
    const [error, setError] = useState("");
    const requestId = useRef(0);

    function reset() {
        requestId.current++;
        setResult(null);
        setExperimentalAvailable(false);
        setMetricAvailable(false);
        setPending(false);
        setError("");
    }

    async function identify(clip: Blob, mode: RecognitionMode = "exact") {
        if (pending) return;
        const id = ++requestId.current;
        setPending(true);
        setResult(null);
        setError("");
        try {
            const response = await identifyClip(clip, mode);
            if (id === requestId.current) {
                setResult(response);
                if ("method" in response) {
                    // Keep capabilities learned from the exact response when
                    // switching between independently configured engines.
                    if (response.method === "experimental_ml") setExperimentalAvailable(true);
                    if (response.method === "metric_ml") setMetricAvailable(true);
                } else {
                    setExperimentalAvailable(Boolean(response.experimental_available));
                    setMetricAvailable(Boolean(response.metric_available));
                }
            }
        } catch (error) {
            if (id === requestId.current) setError(error instanceof Error ? error.message : "Recognition failed.");
        } finally {
            if (id === requestId.current) setPending(false);
        }
    }
    return { result, pending, error, experimentalAvailable, metricAvailable, identify, reset };
}
