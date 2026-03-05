import os
import json
import hashlib
import requests
import threading
from datetime import date
from flask import Flask, jsonify, request, render_template, session
from functools import lru_cache
import base64
from io import BytesIO
from PIL import Image, ImageFilter
import random

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "jazzle-dev-secret-2024")

DISCOGS_TOKEN = os.environ.get("DISCOGS_TOKEN", "")
DISCOGS_HEADERS = {
    "Authorization": f"Discogs token={DISCOGS_TOKEN}",
    "User-Agent": "JazzleGame/1.0"
}

# Load album list
with open(os.path.join(os.path.dirname(__file__), "data/albums.json")) as f:
    ALBUMS = json.load(f)

# Remove duplicates by discogs_id
seen = set()
UNIQUE_ALBUMS = []
for a in ALBUMS:
    if a["discogs_id"] not in seen:
        seen.add(a["discogs_id"])
        UNIQUE_ALBUMS.append(a)

# Path to cycle state file — persists across restarts
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
CYCLE_PATH = os.path.join(DATA_DIR, "cycle_state.json")
SCORES_PATH = os.path.join(DATA_DIR, "scores.json")

# Thread lock so concurrent requests don't corrupt the state file
_cycle_lock = threading.Lock()
_scores_lock = threading.Lock()


def load_cycle_state():
    """Load the current cycle state from disk."""
    if os.path.exists(CYCLE_PATH):
        try:
            with open(CYCLE_PATH) as f:
                return json.load(f)
        except Exception:
            pass
    return {"used_ids": [], "cycle": 1}


def save_cycle_state(state):
    """Persist cycle state to disk."""
    with open(CYCLE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def get_daily_albums():
    """
    Pick 5 albums for today using a cycle system:
    - Albums are drawn from an unused pool.
    - Once the pool is exhausted it resets and a new cycle begins.
    - The same date always returns the same 5 albums (deterministic within a cycle).
    - No album repeats until every album in the pool has appeared.
    """
    today = date.today().isoformat()

    with _cycle_lock:
        state = load_cycle_state()

        # Return cached selection if we already picked today's albums
        if state.get("date") == today:
            ids = state["today_ids"]
            album_map = {a["discogs_id"]: a for a in UNIQUE_ALBUMS}
            return [album_map[i] for i in ids if i in album_map]

        # Build the unused pool
        used_ids = set(state.get("used_ids", []))
        all_ids = [a["discogs_id"] for a in UNIQUE_ALBUMS]
        unused = [i for i in all_ids if i not in used_ids]

        # If pool is tapped out, start a fresh cycle
        if len(unused) < 5:
            cycle = state.get("cycle", 1) + 1
            print(f"Album pool exhausted — starting cycle {cycle}")
            used_ids = set()
            unused = list(all_ids)
            state["cycle"] = cycle
            state["used_ids"] = []

        # Seed RNG with date + cycle number for determinism
        seed_str = f"{today}-cycle{state.get('cycle', 1)}"
        seed = int(hashlib.md5(seed_str.encode()).hexdigest(), 16)
        rng = random.Random(seed)

        today_ids = rng.sample(unused, 5)

        # Mark as used and cache today's picks
        state["used_ids"] = list(used_ids | set(today_ids))
        state["date"] = today
        state["today_ids"] = today_ids

        save_cycle_state(state)

    album_map = {a["discogs_id"]: a for a in UNIQUE_ALBUMS}
    return [album_map[i] for i in today_ids if i in album_map]

@lru_cache(maxsize=200)
def fetch_discogs_release(discogs_id):
    """Fetch release data from Discogs API."""
    url = f"https://api.discogs.com/releases/{discogs_id}"
    try:
        resp = requests.get(url, headers=DISCOGS_HEADERS, timeout=10)
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        print(f"Discogs error for {discogs_id}: {e}")
    return None

def get_track_credits(discogs_id):
    """Extract track-by-track credits from Discogs."""
    data = fetch_discogs_release(discogs_id)
    if not data:
        return [], [], None

    # Track listing with credits
    tracks = []
    for track in data.get("tracklist", []):
        track_info = {
            "position": track.get("position", ""),
            "title": track.get("title", ""),
            "duration": track.get("duration", ""),
            "credits": []
        }
        for artist in track.get("extraartists", []):
            track_info["credits"].append({
                "name": artist.get("name", ""),
                "role": artist.get("role", "")
            })
        tracks.append(track_info)

    # Album-level personnel
    personnel = []
    for artist in data.get("extraartists", []):
        personnel.append({
            "name": artist.get("name", ""),
            "role": artist.get("role", "")
        })

    # Cover image
    cover_url = None
    images = data.get("images", [])
    if images:
        cover_url = images[0].get("uri", None)

    return tracks, personnel, cover_url

def blur_image_from_url(image_url, radius=20):
    """Fetch image and return blurred base64 version."""
    try:
        resp = requests.get(image_url, headers=DISCOGS_HEADERS, timeout=10)
        if resp.status_code == 200:
            img = Image.open(BytesIO(resp.content)).convert("RGB")
            img = img.resize((300, 300))
            blurred = img.filter(ImageFilter.GaussianBlur(radius=radius))
            buffer = BytesIO()
            blurred.save(buffer, format="JPEG", quality=85)
            return base64.b64encode(buffer.getvalue()).decode("utf-8")
    except Exception as e:
        print(f"Image blur error: {e}")
    return None

def clear_image_from_url(image_url):
    """Fetch image and return base64 version."""
    try:
        resp = requests.get(image_url, headers=DISCOGS_HEADERS, timeout=10)
        if resp.status_code == 200:
            img = Image.open(BytesIO(resp.content)).convert("RGB")
            img = img.resize((300, 300))
            buffer = BytesIO()
            img.save(buffer, format="JPEG", quality=85)
            return base64.b64encode(buffer.getvalue()).decode("utf-8")
    except Exception as e:
        print(f"Image error: {e}")
    return None

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/daily-albums")
def daily_albums():
    """Return today's album titles for autocomplete (no spoilers)."""
    all_titles = [{"title": a["title"], "artist": a["artist"]} for a in UNIQUE_ALBUMS]
    return jsonify({"albums": all_titles})

@app.route("/api/round/<int:round_num>")
def get_round(round_num):
    """Get clue data for a specific round (0-indexed)."""
    if round_num < 0 or round_num > 4:
        return jsonify({"error": "Invalid round"}), 400

    albums = get_daily_albums()
    album = albums[round_num]
    discogs_id = album["discogs_id"]

    tracks, personnel, cover_url = get_track_credits(discogs_id)

    # Build personnel string (anonymized — no bandleader name yet)
    credits_display = []
    for t in tracks:
        entry = {"position": t["position"], "title": "?", "duration": t["duration"], "credits": t["credits"]}
        credits_display.append(entry)

    return jsonify({
        "round": round_num + 1,
        "personnel": personnel,
        "tracks": credits_display,
        "has_cover": cover_url is not None,
        "album_id": discogs_id
    })

@app.route("/api/clue")
def get_clue():
    """Progressive clue endpoint: 1=track titles, 2=bandleader, 3=blurry cover."""
    album_idx = int(request.args.get("album_idx", 0))
    clue_level = int(request.args.get("clue_level", 1))

    albums = get_daily_albums()
    if album_idx < 0 or album_idx >= len(albums):
        return jsonify({"error": "Invalid album index"}), 400

    album = albums[album_idx]
    discogs_id = album["discogs_id"]
    tracks, personnel, cover_url = get_track_credits(discogs_id)

    response = {}

    if clue_level >= 1:
        # Reveal track titles
        response["track_titles"] = [{"position": t["position"], "title": t["title"], "duration": t["duration"], "credits": t["credits"]} for t in tracks]

    if clue_level >= 2:
        # Reveal bandleader/artist
        response["bandleader"] = album["artist"]
        response["year"] = album["year"]

    if clue_level >= 3 and cover_url:
        # Blurry cover
        blurred = blur_image_from_url(cover_url)
        if blurred:
            response["blurry_cover"] = blurred

    return jsonify(response)

@app.route("/api/answer")
def get_answer():
    """Return the answer for a round (called when round ends)."""
    album_idx = int(request.args.get("album_idx", 0))
    albums = get_daily_albums()
    if album_idx < 0 or album_idx >= len(albums):
        return jsonify({"error": "Invalid"}), 400

    album = albums[album_idx]
    discogs_id = album["discogs_id"]
    tracks, personnel, cover_url = get_track_credits(discogs_id)

    clear_img = None
    if cover_url:
        clear_img = clear_image_from_url(cover_url)

    return jsonify({
        "title": album["title"],
        "artist": album["artist"],
        "year": album["year"],
        "cover": clear_img
    })

@app.route("/api/guess", methods=["POST"])
def check_guess():
    """Check a player's guess."""
    data = request.json
    album_idx = data.get("album_idx", 0)
    guess = data.get("guess", "").strip().lower()

    albums = get_daily_albums()
    if album_idx < 0 or album_idx >= len(albums):
        return jsonify({"error": "Invalid"}), 400

    album = albums[album_idx]
    correct_title = album["title"].lower()

    # Flexible matching
    is_correct = (guess == correct_title) or (guess in correct_title) or (correct_title in guess)

    return jsonify({"correct": is_correct})


@app.route("/api/submit-score", methods=["POST"])
def submit_score():
    """Record a player's final score for today."""
    data = request.json
    score = data.get("score", 0)
    today = date.today().isoformat()

    # Validate score is a plausible value (multiple of 200, 0-5000)
    if not isinstance(score, int) or score < 0 or score > 5000 or score % 200 != 0:
        return jsonify({"error": "Invalid score"}), 400

    with _scores_lock:
        scores_data = load_scores()

        # Reset if it's a new day
        if scores_data.get("date") != today:
            scores_data = {"date": today, "scores": []}

        scores_data["scores"].append(score)
        save_scores(scores_data)

    return jsonify({"ok": True, "total": len(scores_data["scores"])})


@app.route("/api/score-stats")
def score_stats():
    """Return today's score distribution stats."""
    today = date.today().isoformat()

    with _scores_lock:
        scores_data = load_scores()

    if scores_data.get("date") != today or not scores_data.get("scores"):
        return jsonify({
            "date": today,
            "total_players": 0,
            "average": 0,
            "distribution": {},
            "percentiles": {}
        })

    scores = scores_data["scores"]
    total = len(scores)
    average = round(sum(scores) / total)

    # Build distribution across all possible score brackets (multiples of 200, 0-5000)
    brackets = list(range(0, 5001, 200))
    distribution = {str(b): 0 for b in brackets}
    for s in scores:
        key = str(round(s / 200) * 200)
        if key in distribution:
            distribution[key] += 1

    # Precompute percentile thresholds for common scores
    sorted_scores = sorted(scores)
    percentiles = {}
    for bracket in brackets:
        count_below = sum(1 for s in sorted_scores if s < bracket)
        pct = round((count_below / total) * 100)
        percentiles[str(bracket)] = pct

    return jsonify({
        "date": today,
        "total_players": total,
        "average": average,
        "distribution": distribution,
        "percentiles": percentiles
    })


def load_scores():
    """Load today's scores from disk."""
    if os.path.exists(SCORES_PATH):
        try:
            with open(SCORES_PATH) as f:
                return json.load(f)
        except Exception:
            pass
    return {"date": date.today().isoformat(), "scores": []}


def save_scores(data):
    """Persist scores to disk."""
    with open(SCORES_PATH, "w") as f:
        json.dump(data, f)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
