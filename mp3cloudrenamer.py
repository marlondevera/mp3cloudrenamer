import os
import shutil
import time  # Required for rate limiting
import argparse
import re
import socket
import acoustid
import musicbrainzngs
import musicbrainzngs.musicbrainz as musicbrainz_internal
from mutagen.easyid3 import EasyID3
from mutagen.mp3 import MP3
from mutagen.id3 import delete as id3_delete

# CONFIGURATION
APP_NAME = "mp3cloudrenamer"
APP_VERSION = "1.0"
CONTACT_EMAIL = os.getenv("MUSICBRAINZ_CONTACT_EMAIL", "maintainer@example.com")

# Set ACOUSTID_API_KEY as an environment variable before running.
API_KEY = os.getenv("ACOUSTID_API_KEY")
SOURCE_DIR = './unsorted_music'
TARGET_DIR = './organized_music'
ORGANIZE_BY_FOLDER = True  # True: Artist/Album/Title.mp3 | False: flat with 'Title - Artist.mp3'
MIN_ACOUSTID_SCORE = 0.80
AMBIGUITY_DELTA = 0.03
NETWORK_TIMEOUT_SECONDS = 12
MB_INTERNAL_MAX_RETRIES = 3
MB_INTERNAL_RETRY_DELAY_SECONDS = 0.75

CATEGORY_ONLINE = "online"
CATEGORY_FILENAME = "filename"
CATEGORY_ID3 = "id3"
CATEGORY_OTHER = "other"
CATEGORY_ERROR = "error"

ACRONYMS = {
    "opm", "ost", "dj", "rnb", "edm", "ph", "usa", "uk", "iv"
}

# Initialize MusicBrainz (Required for free access)
musicbrainzngs.set_useragent(APP_NAME, APP_VERSION, CONTACT_EMAIL)


def configure_network_behavior():
    # Prevent network operations from blocking indefinitely.
    socket.setdefaulttimeout(NETWORK_TIMEOUT_SECONDS)

    original_safe_read = musicbrainz_internal._safe_read

    def tuned_safe_read(opener, req, body=None, max_retries=8, retry_delay_delta=2.0):
        return original_safe_read(
            opener,
            req,
            body=body,
            max_retries=MB_INTERNAL_MAX_RETRIES,
            retry_delay_delta=MB_INTERNAL_RETRY_DELAY_SECONDS,
        )

    musicbrainz_internal._safe_read = tuned_safe_read


configure_network_behavior()


def normalize_caps(text):
    if not text:
        return None
    words = text.strip().split()
    normalized = []
    for word in words:
        clean = re.sub(r"[^A-Za-z0-9]", "", word).lower()
        if clean in ACRONYMS:
            normalized.append(word.upper())
        else:
            normalized.append(word.capitalize())
    return " ".join(normalized) if normalized else None


def first_or_none(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def read_existing_id3(file_path):
    try:
        tags = EasyID3(file_path)
        title = normalize_caps(first_or_none(tags.get('title')))
        artist = normalize_caps(first_or_none(tags.get('artist')))
        album = normalize_caps(first_or_none(tags.get('album')))
        return title, artist, album
    except Exception:
        return None, None, None


def parse_filename_fallback(file_path):
    # Expected format: "01. title - artist.mp3" (artist part optional)
    basename = os.path.splitext(os.path.basename(file_path))[0]
    match = re.match(r"^(\d+)\s*[.\-]?\s*(.*)$", basename)
    track_number = int(match.group(1)) if match else None
    if match:
        basename = match.group(2).strip()
    basename = basename.lstrip('0123456789').lstrip('. ').strip()
    if ' - ' in basename:
        fn_title, fn_artist = [p.strip() for p in basename.split(' - ', 1)]
    else:
        fn_title, fn_artist = basename, None

    fallback_title = normalize_caps(fn_title) or "Unknown Title"
    fallback_artist = normalize_caps(fn_artist) or "Unknown Artist"
    return fallback_title, fallback_artist, track_number


def fetch_track_number_from_release(release_id, recording_id):
    if not release_id:
        return None

    for attempt in range(3):
        try:
            release_data = musicbrainzngs.get_release_by_id(release_id, includes=["recordings"])
            mediums = release_data.get('release', {}).get('medium-list', [])
            for medium in mediums:
                tracks = medium.get('track-list', [])
                for track in tracks:
                    track_recording_id = track.get('recording', {}).get('id')
                    if track_recording_id == recording_id:
                        position = track.get('position')
                        try:
                            return int(position)
                        except (TypeError, ValueError):
                            return None
            return None
        except Exception as e:
            print(f"  MusicBrainz release attempt {attempt + 1} failed: {e}")
            time.sleep(2)
    return None


def write_tags_and_move(
    file_path,
    official_title,
    official_artist,
    official_album,
    organize_by_folder,
    track_number=None,
    dry_run=False,
    metadata_source="unknown",
):
    def clean(text):
        return "".join(x for x in text if x.isalnum() or x in " -_").strip()

    if organize_by_folder:
        new_folder = os.path.join(TARGET_DIR, clean(official_artist), clean(official_album))
        if not dry_run:
            os.makedirs(new_folder, exist_ok=True)
        if track_number is not None:
            filename = f"{track_number:02d} - {clean(official_title)}.mp3"
        else:
            filename = f"{clean(official_title)}.mp3"
        new_path = os.path.join(new_folder, filename)
    else:
        if not dry_run:
            os.makedirs(TARGET_DIR, exist_ok=True)
        new_path = os.path.join(TARGET_DIR, f"{clean(official_title)} - {clean(official_artist)}.mp3")
    if dry_run:
        print(f"  Metadata source: {metadata_source}")
        print(f"  [DRY RUN] Metadata: artist='{official_artist}', title='{official_title}', album='{official_album}'")
        print(f"  [DRY RUN] Would move: {file_path} -> {new_path}")
        return

    # Write fresh tags each time after any raw tag cleanup.
    audio = MP3(file_path)
    if audio.tags is None:
        audio.add_tags()
    audio = MP3(file_path, ID3=EasyID3)
    audio['artist'] = official_artist
    audio['title'] = official_title
    audio['album'] = official_album
    audio.save()

    if organize_by_folder:
        print(f"  Metadata source: {metadata_source}")
        print(f"  Organized: {official_artist} - {official_album} - {official_title}")
    else:
        print(f"  Metadata source: {metadata_source}")
        print(f"  Saved: {official_title} - {official_artist}")

    shutil.move(file_path, new_path)

def identify_and_organize(file_path, organize_by_folder=ORGANIZE_BY_FOLDER, dry_run=False):
    try:
        print(f"Analyzing: {file_path}")
        fn_title, fn_artist, fn_track = parse_filename_fallback(file_path)
        id3_title, id3_artist, id3_album = read_existing_id3(file_path)

        # 0. Pre-strip corrupt tags so acoustid/mutagen can read the file cleanly
        # Skip destructive cleanup during dry-run.
        if not dry_run:
            try:
                id3_delete(file_path, delete_v1=True, delete_v2=True)
            except Exception:
                pass

        # 1. Fingerprint the file to get the MusicBrainz ID (MBID)
        results = None
        for attempt in range(3):
            try:
                results = list(acoustid.match(API_KEY, file_path))
                break
            except Exception as e:
                print(f"  AcoustID attempt {attempt + 1} failed: {e}")
                time.sleep(3)
        if not results:
            fallback_title = id3_title or fn_title or "Unknown Title"
            fallback_artist = id3_artist or fn_artist or "Unknown Artist"
            fallback_album = id3_album or "Unknown Album"
            source = "existing ID3" if (id3_title or id3_artist) else "filename"
            print(f"  AcoustID unavailable for {file_path}; using {source} fallback metadata")
            write_tags_and_move(
                file_path=file_path,
                official_title=fallback_title,
                official_artist=fallback_artist,
                official_album=fallback_album,
                organize_by_folder=organize_by_folder,
                track_number=fn_track,
                dry_run=dry_run,
                metadata_source=f"fallback ({source})",
            )
            if source == "filename":
                return CATEGORY_FILENAME
            elif source == "existing ID3":
                return CATEGORY_ID3
            return CATEGORY_OTHER

        ranked = sorted(results, key=lambda r: r[0], reverse=True)
        best_score, recording_id, ac_title, ac_artist = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else None
        is_ambiguous = second_score is not None and (best_score - second_score) < AMBIGUITY_DELTA

        if best_score < MIN_ACOUSTID_SCORE or is_ambiguous:
            fallback_title = normalize_caps(ac_title) or id3_title or fn_title or "Unknown Title"
            fallback_artist = normalize_caps(ac_artist) or id3_artist or fn_artist or "Unknown Artist"
            fallback_album = id3_album or "Unknown Album"
            print(
                f"  Low-confidence AcoustID match (score={best_score:.2f}); using safe fallback metadata"
            )
            write_tags_and_move(
                file_path=file_path,
                official_title=fallback_title,
                official_artist=fallback_artist,
                official_album=fallback_album,
                organize_by_folder=organize_by_folder,
                track_number=fn_track,
                dry_run=dry_run,
                metadata_source="AcoustID low-confidence fallback",
            )
            return CATEGORY_OTHER

        # 2. Query MusicBrainz for rich metadata using the best MBID (retry up to 3 times)
        mb_data = None
        for attempt in range(3):
            try:
                mb_data = musicbrainzngs.get_recording_by_id(recording_id, includes=["releases"])
                break
            except Exception as e:
                print(f"  MusicBrainz attempt {attempt + 1} failed: {e}")
                time.sleep(3)

        if mb_data is None:
            fallback_title = normalize_caps(ac_title) or id3_title or fn_title or "Unknown Title"
            fallback_artist = normalize_caps(ac_artist) or id3_artist or fn_artist or "Unknown Artist"
            fallback_album = id3_album or "Unknown Album"
            print(f"  MusicBrainz unavailable for {file_path}; using AcoustID/ID3/filename fallback")
            write_tags_and_move(
                file_path=file_path,
                official_title=fallback_title,
                official_artist=fallback_artist,
                official_album=fallback_album,
                organize_by_folder=organize_by_folder,
                track_number=fn_track,
                dry_run=dry_run,
                metadata_source="AcoustID + ID3/filename fallback (MusicBrainz unavailable)",
            )
            return CATEGORY_OTHER

        release_list = mb_data.get('recording', {}).get('release-list', [])
        primary_release = release_list[0] if release_list else {}
        primary_release_id = primary_release.get('id')

        if fn_track is None:
            fn_track = fetch_track_number_from_release(primary_release_id, recording_id)

        official_title = normalize_caps(mb_data['recording'].get('title')) or normalize_caps(ac_title) or id3_title or fn_title or "Unknown Title"
        artist_credit = mb_data['recording'].get('artist-credit', [{}])[0].get('artist', {}).get('name')
        official_artist = normalize_caps(artist_credit) or normalize_caps(ac_artist) or id3_artist or fn_artist or "Unknown Artist"
        official_album = normalize_caps(primary_release.get('title')) or id3_album or "Unknown Album"

        # 3/4. Write tags and move to destination path
        write_tags_and_move(
            file_path=file_path,
            official_title=official_title,
            official_artist=official_artist,
            official_album=official_album,
            organize_by_folder=organize_by_folder,
            track_number=fn_track,
            dry_run=dry_run,
            metadata_source="AcoustID + MusicBrainz",
        )
        return CATEGORY_ONLINE

    except Exception as e:
        import traceback
        print(f"  Error processing {file_path}: {e}")
        traceback.print_exc()
        return CATEGORY_ERROR

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--flat', action='store_true', help='Use flat folder structure (Title - Artist.mp3)')
    parser.add_argument('--dry-run', action='store_true', help='Preview metadata and destination paths without writing tags or moving files')
    parser.add_argument('--limit', type=int, default=None, help='Process only the first N MP3 files (useful for testing)')
    args = parser.parse_args()

    organize = not args.flat
    dry_run = args.dry_run
    limit = args.limit

    if limit is not None and limit < 1:
        print("Error: --limit must be a positive integer.")
        raise SystemExit(1)

    if not API_KEY or API_KEY == "YOUR_ACOUSTID_API_KEY":
        print("Error: AcoustID API key is not set in this file.")
        print("Open mp3cloudrenamer.py and update API_KEY.")
        raise SystemExit(1)

    if not os.path.exists(TARGET_DIR): os.makedirs(TARGET_DIR)

    mp3_files = [
        f
        for f in sorted(os.listdir(SOURCE_DIR))
        if f.lower().endswith(".mp3") and os.path.isfile(os.path.join(SOURCE_DIR, f))
    ]
    if limit is not None:
        mp3_files = mp3_files[:limit]

    total_processed = 0
    online_success_count = 0
    filename_fallback_count = 0
    id3_fallback_count = 0
    error_count = 0

    for file in mp3_files:
        result_category = identify_and_organize(
            os.path.join(SOURCE_DIR, file),
            organize_by_folder=organize,
            dry_run=dry_run,
        )
        total_processed += 1
        if result_category == CATEGORY_ONLINE:
            online_success_count += 1
        if result_category == CATEGORY_FILENAME:
            filename_fallback_count += 1
        if result_category == CATEGORY_ID3:
            id3_fallback_count += 1
        if result_category == CATEGORY_ERROR:
            error_count += 1

        # --- RATE LIMITING ---
        time.sleep(1)

    print("\nRun summary:")
    print(f"  Successful online (AcoustID + MusicBrainz): {online_success_count}")
    print(f"  Using existing ID3 fallback: {id3_fallback_count}")
    print(f"  Using filename fallback: {filename_fallback_count}")
    print(f"  Errors/skipped: {error_count}")
    print(f"  Total processed: {total_processed}")
