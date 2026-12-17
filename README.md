# CR8 DIG

For the crate diggers and music lovers.

CR8 DIG is an independent computer science portfolio project exploring music
discovery, acoustic analysis and how recordings and genres influence each other.

## Inspiration

Inspired by WhoSampled, Shazam and Cornell Lab of Ornithology's Merlin Bird ID.
The project's vinyl interface is original, and CR8 DIG is not affiliated with
or endorsed by these platforms.

## Current prototype

- Python digital signal processing: synthetic audio, FFT, dominant frequencies,
  spectrograms, spectral peaks, fingerprint creation and synthetic offset matching.
- MusicBrainz recording search and documented sampling relationships in both directions.
- Cover Art Archive artwork with a vinyl fallback if images are unavailable.
- Clickable sample results and Lineage: navigate source recordings and later uses.
- Roots: a small, sourced historical genre influence graph, including South African music.
- My crate: save and reopen relationship metadata in browser storage. No audio files
  are stored. A saved entry can be reopened once the app is loaded, even if the
  music service is unavailable; full offline startup is not implemented.
- Mobile-first turntable with playback-driven vinyl rotation and local audio
  upload/microphone recording. The player does not stream catalog songs.

## Run locally (Windows PowerShell)

From the project root, use the existing CR8 DIG virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Visit http://localhost:5173/. The frontend defaults to http://localhost:8000.
Set VITE_API_URL in frontend/.env.local if using a different backend.
For microphone capture on a phone, use HTTPS (localhost is an exception).
Set MUSICBRAINZ_CONTACT to a project contact URL or email if deploying.

Run tests and check the frontend build:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
cd frontend
npm run build
```

## Data and limitations

Recording metadata and documented samples come from MusicBrainz; artwork comes
from the Cover Art Archive. Coverage is incomplete and a missing relationship
does not prove a song has no samples. The Roots graph is an editorial starter
set, with links to historical sources, not a comprehensive taxonomy or a
prediction about a particular recording. 

Audio recording and uploads currently play locally. The experimental fingerprint
matcher is not connected to a comprehensive reference library or the browser.
Recognizing commercial songs, pasted streaming links, tempo/pitch-altered
samples, a learned similarity model and true offline recognition remain future
development milestones. Use authorized audio to build and evaluate the index.

## Technologies

Python, NumPy, SciPy, Librosa, Matplotlib, FastAPI, Pytest, React, TypeScript,
Vite, MusicBrainz and the Cover Art Archive.
