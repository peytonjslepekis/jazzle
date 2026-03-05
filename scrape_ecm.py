"""
scrape_ecm.py

Fetches ECM Records + ECM New Series releases from Discogs API (1970-1995),
filters to jazz/original albums, and merges into albums.json.

Usage:
    DISCOGS_TOKEN=your_token python scrape_ecm.py

Outputs:
    data/albums.json  (updated with ECM entries, deduplicated)
    data/ecm_raw.json (raw scrape for inspection)
"""

import os
import json
import time
import requests
from pathlib import Path

DISCOGS_TOKEN = os.environ.get("DISCOGS_TOKEN", "")
HEADERS = {
    "Authorization": f"Discogs token={DISCOGS_TOKEN}",
    "User-Agent": "JazzleGame/1.0"
}

# ECM Records = 6785, ECM New Series = 89074
LABEL_IDS = {
    "ECM Records": 6785,
    "ECM New Series": 89074,
}

YEAR_START = 1970
YEAR_END = 1995

# Skip compilations, samplers, box sets, reissues of non-ECM material
SKIP_FORMATS = {"compilation", "sampler", "box set", "promo", "repress"}

# Only keep jazz genre (ECM New Series is mostly classical — we'll filter those)
KEEP_GENRES = {"jazz", "folk, world, & country", "electronic"}  # ECM ambient/world counts

DATA_DIR = Path(__file__).parent / "data"
OUTPUT_PATH = DATA_DIR / "albums.json"
RAW_PATH = DATA_DIR / "ecm_raw.json"


def fetch_label_releases(label_id, label_name):
    """Page through all releases for a Discogs label ID."""
    releases = []
    page = 1
    per_page = 100

    print(f"\nFetching {label_name} (label {label_id})...")

    while True:
        url = f"https://api.discogs.com/labels/{label_id}/releases"
        params = {"page": page, "per_page": per_page, "sort": "year", "sort_order": "asc"}

        resp = requests.get(url, headers=HEADERS, params=params, timeout=15)

        if resp.status_code == 429:
            print("  Rate limited — waiting 60s...")
            time.sleep(60)
            continue

        if resp.status_code != 200:
            print(f"  Error {resp.status_code} on page {page}")
            break

        data = resp.json()
        items = data.get("releases", [])
        pagination = data.get("pagination", {})

        releases.extend(items)
        print(f"  Page {page}/{pagination.get('pages', '?')} — {len(items)} releases")

        if page >= pagination.get("pages", 1):
            break

        page += 1
        time.sleep(1.2)  # Discogs rate limit: 60 req/min

    return releases


def is_valid_release(r):
    """Filter to original jazz albums in the target year range."""
    year = r.get("year", 0)
    if not year or year < YEAR_START or year > YEAR_END:
        return False

    # Skip non-album formats
    formats = [f.get("name", "").lower() for f in r.get("formats", [])]
    format_descs = []
    for f in r.get("formats", []):
        format_descs.extend([d.lower() for d in f.get("descriptions", [])])

    combined = set(formats + format_descs)
    if combined & SKIP_FORMATS:
        return False

    # Must be an LP or CD album
    if not ({"lp", "vinyl", "cd", "album"} & combined):
        # Some releases have no format info — keep them if year is valid
        pass

    return True


def fetch_release_detail(release_id):
    """Get full release detail for genre/artist info."""
    url = f"https://api.discogs.com/releases/{release_id}"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    if resp.status_code == 200:
        return resp.json()
    time.sleep(1)
    return None


def build_album_entry(release, label_name):
    """Convert a Discogs release into our album format."""
    artists = release.get("artists", [])
    if artists:
        artist = artists[0].get("name", "Unknown").rstrip(" (2)(3)")
    else:
        artist = release.get("artist", "Unknown")

    # Clean up Discogs artist suffixes like "Miles Davis (2)"
    import re
    artist = re.sub(r'\s*\(\d+\)$', '', artist).strip()

    return {
        "title": release.get("title", ""),
        "artist": artist,
        "year": release.get("year", 0),
        "discogs_id": str(release.get("id", "")),
        "label": label_name
    }


def main():
    if not DISCOGS_TOKEN:
        print("ERROR: Set DISCOGS_TOKEN environment variable before running.")
        return

    all_raw = []

    for label_name, label_id in LABEL_IDS.items():
        releases = fetch_label_releases(label_id, label_name)
        all_raw.extend([(r, label_name) for r in releases])

    print(f"\nTotal raw releases: {len(all_raw)}")

    # Save raw for inspection
    raw_data = [{"release": r, "label": ln} for r, ln in all_raw]
    with open(RAW_PATH, "w") as f:
        json.dump(raw_data, f, indent=2)
    print(f"Raw data saved to {RAW_PATH}")

    # Filter
    filtered = [(r, ln) for r, ln in all_raw if is_valid_release(r)]
    print(f"After year/format filter: {len(filtered)}")

    # For ECM New Series, we need to check genre — many are classical
    # We'll fetch detail for NS releases to check genre
    ecm_albums = []
    seen_ids = set()

    print("\nProcessing releases (fetching detail for ECM New Series to filter classical)...")

    for i, (r, label_name) in enumerate(filtered):
        release_id = r.get("id")
        if release_id in seen_ids:
            continue
        seen_ids.add(release_id)

        if label_name == "ECM New Series":
            # Fetch detail to check genres
            detail = fetch_release_detail(release_id)
            time.sleep(1.2)
            if detail:
                genres = [g.lower() for g in detail.get("genres", [])]
                styles = [s.lower() for s in detail.get("styles", [])]
                combined = set(genres + styles)
                # ECM New Series: keep if jazz/improv/world, skip pure classical
                jazz_markers = {"jazz", "free improvisation", "contemporary jazz",
                                "post bop", "avantgarde", "world music", "ambient",
                                "experimental", "folk, world, & country"}
                classical_markers = {"classical", "modern classical", "contemporary classical",
                                     "baroque", "renaissance", "romantic", "opera", "choral"}
                if combined & classical_markers and not combined & jazz_markers:
                    print(f"  Skipping classical: {r.get('title', '')} ({r.get('year', '')})")
                    continue

                entry = build_album_entry(detail, label_name)
            else:
                entry = build_album_entry(r, label_name)
        else:
            entry = build_album_entry(r, label_name)

        if entry["title"] and entry["discogs_id"]:
            ecm_albums.append(entry)

        if (i + 1) % 20 == 0:
            print(f"  Processed {i+1}/{len(filtered)}...")

    print(f"\nECM jazz albums collected: {len(ecm_albums)}")

    # Load existing albums.json and merge
    with open(OUTPUT_PATH) as f:
        existing = json.load(f)

    existing_ids = {a["discogs_id"] for a in existing}
    new_entries = [a for a in ecm_albums if a["discogs_id"] not in existing_ids]

    print(f"New ECM entries not in existing list: {len(new_entries)}")

    merged = existing + new_entries
    merged.sort(key=lambda x: x.get("year", 0))

    with open(OUTPUT_PATH, "w") as f:
        json.dump(merged, f, indent=2)

    print(f"\nDone! albums.json now has {len(merged)} total albums.")
    print(f"  Original: {len(existing)}")
    print(f"  Added ECM: {len(new_entries)}")

    # Print a sample of what was added
    print("\nSample ECM additions:")
    for a in new_entries[:20]:
        print(f"  {a['year']} — {a['artist']}: {a['title']} [{a['label']}]")


if __name__ == "__main__":
    main()
