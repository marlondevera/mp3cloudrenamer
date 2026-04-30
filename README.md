# mp3cloudrenamer

mp3cloudrenamer is a Python utility that identifies MP3 tracks with AcoustID and MusicBrainz, rewrites clean ID3 tags, and organizes files either in album folders or a flat output layout.

## Name Ideas

If you want alternatives before publishing:

- mp3cloudrenamer
- MP3ID3TrackRenamer
- SmartMP3ID3Renamer
- SongShelf
- AudioSorter
- ID3Organizer
- TuneArrange

## Features

- Audio fingerprint matching with AcoustID
- Metadata enrichment from MusicBrainz
- Confidence and ambiguity handling for safer matching
- Fallback chain: MusicBrainz -> AcoustID -> existing ID3 -> filename -> Unknown
- Folder mode with optional track number prefix
- Flat mode output naming
- Dry run mode (no file changes)
- Tiny run mode with --limit N
- Per-file metadata source logging
- End-of-run summary counts (online, filename fallback, errors, total)
- Network timeout and faster retry fallback for MusicBrainz hiccups

## Requirements

- Python 3.10+
- fpcalc (Chromaprint)
- Python packages:
  - pyacoustid
  - musicbrainzngs
  - mutagen

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install pyacoustid musicbrainzngs mutagen
```

3. Install fpcalc (Chromaprint):

```bash
brew install chromaprint
```

Alternative for Windows (PC) with Chocolatey:

```powershell
choco install chromaprint
```

Verify installation:

```powershell
fpcalc -version
```

4. Set your AcoustID API key as an environment variable (do not put it in the code):

macOS/Linux:

```bash
export ACOUSTID_API_KEY="your_key_here"
```

Windows (PowerShell):

```powershell
$env:ACOUSTID_API_KEY = "your_key_here"
```

Get a free key at https://acoustid.org/login

5. Optionally set your MusicBrainz contact email (required by MusicBrainz usage policy):

macOS/Linux:

```bash
export MUSICBRAINZ_CONTACT_EMAIL="you@example.com"
```

Windows (PowerShell):

```powershell
$env:MUSICBRAINZ_CONTACT_EMAIL = "you@example.com"
```

Defaults to `maintainer@example.com` if not set.

## Usage

Folder mode (default):

```bash
python3 mp3cloudrenamer.py
```

Flat mode:

```bash
python3 mp3cloudrenamer.py --flat
```

Dry run preview:

```bash
python3 mp3cloudrenamer.py --dry-run
```

Flat plus dry run:

```bash
python3 mp3cloudrenamer.py --flat --dry-run
```

Tiny test run (first 3 MP3 files only):

```bash
python3 mp3cloudrenamer.py --dry-run --limit 3
```

Tiny real run (first 5 MP3 files only):

```bash
python3 mp3cloudrenamer.py --limit 5
```

## Output Details

Each processed file prints a metadata source label, for example:

- `Metadata source: AcoustID + MusicBrainz`
- `Metadata source: AcoustID + ID3/filename fallback (MusicBrainz unavailable)`
- `Metadata source: AcoustID low-confidence fallback`
- `Metadata source: fallback (filename)`
- `Metadata source: fallback (existing ID3)`

At the end of each run, a summary is printed:

- Successful online (AcoustID + MusicBrainz)
- Using filename fallback
- Errors/skipped
- Total processed

## Privacy and Publishing Notes

- No personal email or API key is hardcoded.
- Users set their own API key directly in the script file.
- `.gitignore` excludes virtualenv, OS junk files, and local music folders.

## Disclaimer

Metadata providers can return imperfect matches for some files. Always run with `--dry-run` first when processing large libraries.
