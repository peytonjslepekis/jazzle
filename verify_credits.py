"""
verify_credits.py

Checks every album in albums.json against the Discogs API and removes
entries that are missing considerable personnel/credit data.

Usage:
    DISCOGS_TOKEN=your_token python verify_credits.py

Options:
    --dry-run       Print what would be removed without actually removing
    --min-credits N Minimum number of credits required (default: 3)

Output:
    data/albums.json        Updated file with sparse entries removed
    data/verify_report.txt  Full report of every album checked
"""

import os
import json
import time
import argparse
import requests
from pathlib import Path

DISCOGS_TOKEN = os.environ.get("DISCOGS_TOKEN", "")
HEADERS = {
    "Authorization": f"Discogs token={DISCOGS_TOKEN}",
    "User-Agent": "JazzleGame/1.0"
}

DATA_DIR = Path(__file__).parent / "data"
ALBUMS_PATH = DATA_DIR / "albums.json"
REPORT_PATH = DATA_DIR / "verify_report.txt"

# Minimum combined credits to keep an album.
# Credits = album-level personnel + track-level credits across all tracks.
DEFAULT_MIN_CREDITS = 3


def fetch_release(discogs_id):
    url = f"https://api.discogs.com/releases/{discogs_id}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        if resp.status_code == 429:
            print("  Rate limited — waiting 60s...")
            time.sleep(60)
            return fetch_release(discogs_id)
        if resp.status_code == 200:
            return resp.json()
        print(f"  HTTP {resp.status_code}")
    except Exception as e:
        print(f"  Error: {e}")
    return None


def count_credits(data):
    """Count total meaningful credits across album and track level."""
    if not data:
        return 0, [], []

    # Album-level personnel
    album_credits = data.get("extraartists", [])

    # Track-level credits
    track_credits = []
    for track in data.get("tracklist", []):
        track_credits.extend(track.get("extraartists", []))

    total = len(album_credits) + len(track_credits)
    return total, album_credits, track_credits


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Report only, don't modify albums.json")
    parser.add_argument("--min-credits", type=int, default=DEFAULT_MIN_CREDITS)
    args = parser.parse_args()

    if not DISCOGS_TOKEN:
        print("ERROR: Set DISCOGS_TOKEN environment variable first.")
        return

    with open(ALBUMS_PATH) as f:
        albums = json.load(f)

    print(f"Checking {len(albums)} albums against Discogs...")
    print(f"Minimum credits threshold: {args.min_credits}")
    print(f"Dry run: {args.dry_run}\n")

    keep = []
    remove = []
    report_lines = []

    for i, album in enumerate(albums):
        discogs_id = album.get("discogs_id", "")
        label = f"{album['year']} — {album['artist']}: {album['title']}"
        print(f"[{i+1}/{len(albums)}] {label}")

        data = fetch_release(discogs_id)

        if data is None:
            # Can't reach Discogs — keep it, flag in report
            status = "KEEP (API error — could not verify)"
            keep.append(album)
        else:
            total, album_credits, track_credits = count_credits(data)

            # Break down what we found
            roles = [c.get("role", "") for c in album_credits]
            track_roles = [c.get("role", "") for c in track_credits]

            # Check for meaningful credits (not just label/publisher noise)
            meaningful_roles = {
                "trumpet", "saxophone", "piano", "bass", "drums", "guitar",
                "percussion", "violin", "cello", "flute", "clarinet", "trombone",
                "vibraphone", "organ", "synthesizer", "vocals", "voice",
                "tenor saxophone", "alto saxophone", "soprano saxophone",
                "recorded by", "producer", "engineer", "mixed by",
                "keyboards", "electric bass", "double bass", "acoustic guitar",
                "electric guitar", "french horn", "oboe", "viola"
            }

            def is_meaningful(role):
                r = role.lower()
                return any(m in r for m in meaningful_roles)

            meaningful_count = sum(1 for c in (album_credits + track_credits) if is_meaningful(c.get("role", "")))

            if meaningful_count >= args.min_credits:
                status = f"KEEP ({meaningful_count} meaningful credits, {total} total)"
                keep.append(album)
            else:
                status = f"REMOVE ({meaningful_count} meaningful credits, {total} total — below threshold)"
                remove.append(album)

            print(f"  → {status}")

        report_lines.append(f"{label}\n  Discogs ID: {discogs_id}\n  Status: {status}\n")
        time.sleep(1.1)  # Stay under 60 req/min rate limit

    # Write report
    with open(REPORT_PATH, "w") as f:
        f.write(f"Jazzle Credit Verification Report\n")
        f.write(f"Min credits threshold: {args.min_credits}\n")
        f.write(f"{'DRY RUN — no changes made' if args.dry_run else 'Changes applied to albums.json'}\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"KEPT: {len(keep)} albums\n")
        f.write(f"REMOVED: {len(remove)} albums\n\n")
        f.write("=" * 60 + "\n\nDETAIL:\n\n")
        f.writelines(line + "\n" for line in report_lines)
        if remove:
            f.write("\n" + "=" * 60 + "\nREMOVED ALBUMS:\n\n")
            for a in remove:
                f.write(f"  {a['year']} — {a['artist']}: {a['title']}\n")

    print(f"\n{'=' * 50}")
    print(f"Results: {len(keep)} kept, {len(remove)} removed")

    if remove:
        print("\nRemoved:")
        for a in remove:
            print(f"  {a['year']} — {a['artist']}: {a['title']}")

    if not args.dry_run:
        with open(ALBUMS_PATH, "w") as f:
            json.dump(keep, f, indent=2)
        print(f"\nalbums.json updated — {len(keep)} albums remaining")
    else:
        print("\nDry run complete — albums.json unchanged")

    print(f"Full report saved to {REPORT_PATH}")


if __name__ == "__main__":
    main()
