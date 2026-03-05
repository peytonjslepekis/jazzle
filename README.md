# 🎷 Jazzle

A daily jazz album guessing game. Identify albums from the RYM Top 100 Jazz list using session personnel credits pulled from Discogs.

## How to Play

Each day you get **5 rounds**. Each round you must identify a jazz album:

- You get **4 guesses** per round
- Each round starts at **1,000 points**
- Each wrong guess deducts **200 points**
- After guess 1: **Track titles** are revealed
- After guess 2: **Band leader** is revealed  
- After guess 3: A **blurry album cover** is revealed

**Max score: 5,000 points per day**

---

## Setup & Deployment

### 1. Get a Discogs API Token

1. Create a free account at [discogs.com](https://www.discogs.com)
2. Go to **Settings → Developers**
3. Click **Generate new token**
4. Copy your token

### 2. Run Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Set your Discogs token
export DISCOGS_TOKEN=your_token_here
export SECRET_KEY=any_random_string

# Run the app
python app.py
```

Visit `http://localhost:5000`

### 3. Deploy to Render (Free Tier)

1. Push this folder to a GitHub repository
2. Go to [render.com](https://render.com) and sign up (free)
3. Click **New → Web Service**
4. Connect your GitHub repo
5. Render will auto-detect `render.yaml` and configure everything
6. In **Environment Variables**, add:
   - `DISCOGS_TOKEN` = your Discogs token
7. Click **Deploy**

Your game will be live at `https://jazzle.onrender.com` (or similar)

---

## Project Structure

```
jazzle/
├── app.py              # Flask backend + Discogs API integration
├── requirements.txt    # Python dependencies
├── render.yaml         # Render deployment config
├── data/
│   └── albums.json     # RYM Top 100 Jazz albums dataset
└── templates/
    └── index.html      # Full game frontend
```

## Customizing the Album List

Edit `data/albums.json` to add/remove albums. Each entry needs:
```json
{
  "title": "Kind of Blue",
  "artist": "Miles Davis", 
  "year": 1959,
  "discogs_id": "3084792"
}
```

To find a Discogs ID: search for the album on discogs.com and grab the number from the URL (e.g., `discogs.com/release/3084792`).

---

## Notes

- The daily album selection uses today's date as a seed, so all players worldwide see the same 5 albums each day
- Discogs API has a rate limit of 60 requests/minute on the free tier — the app caches responses to minimize API calls
- The blurred cover uses Gaussian blur with radius 20 (adjustable in `app.py`)
