# 📱 Play Store Review Analyzer

AI-powered Google Play Store review intelligence for product and customer experience teams.

## What it does

- Scrapes recent reviews from any Google Play Store app (by URL or app ID)
- Classifies each review's sentiment using **Claude AI** (positive / neutral / negative)
- Clusters reviews into actionable topics (UI/UX, Performance, Delivery, Support, etc.)
- Generates an **executive summary** with product recommendations and CX action items
- Persists data in SQLite for **trend tracking** across multiple runs
- Interactive **Streamlit dashboard** with 12 KPIs, 6 charts, and a filterable review explorer

## Dashboard

| Section | What's inside |
|---------|--------------|
| **KPI Cards** | Total reviews, avg rating, AI sentiment score, % positive/neutral/negative, reply rate, 5-star & 1-star share, thumbs up, avg review length |
| **Sentiment Trend** | Daily average AI sentiment score across the selected period |
| **Rating Distribution** | 1–5 star breakdown |
| **Topic Breakdown** | Top themes ranked by volume, colour-coded by dominant sentiment |
| **Sentiment Donut** | Positive / neutral / negative split |
| **Review Volume** | Daily stacked bar by sentiment |
| **AI Executive Summary** | Claude-generated report with strengths, pain points, product recommendations, and CX action items |
| **Review Explorer** | Filterable table by sentiment, rating, and keyword search |

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/183shashank/playstore-review-analyzer.git
cd playstore-review-analyzer
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Add your Anthropic API key

Create a `.env` file in the project root:

```
ANTHROPIC_API_KEY=your_key_here
```

Get your key at [console.anthropic.com](https://console.anthropic.com).

### 4. Run

```bash
streamlit run app.py
```

Opens at **http://localhost:8501**

## Usage

1. Paste a Play Store URL or app ID in the sidebar  
   e.g. `https://play.google.com/store/apps/details?id=com.application.zomato`
2. Choose your time period (7–90 days) and review count (100–1000)
3. Enable **⚡ Quick Mode** for a fast ~20-second demo run (caps at 200 reviews)
4. Click **Analyze Now**

## Tech stack

| Layer | Tool |
|-------|------|
| Scraping | `google-play-scraper` |
| AI analysis | Anthropic Claude API (`claude-sonnet-4-6`) |
| Storage | SQLite via `database.py` |
| Frontend | Streamlit + Plotly |
| Language | Python 3.10+ |

## Project structure

```
playstore-review-analyzer/
├── app.py          # Streamlit dashboard
├── scraper.py      # Google Play review fetcher
├── analyzer.py     # Claude AI sentiment + topic + summary
├── database.py     # SQLite persistence
├── requirements.txt
└── .env            # Your API key (never committed)
```

## Notes

- No Google Play API key needed — scraping is handled by the `google-play-scraper` library
- Sentiment batches run in parallel (4 workers) for speed
- Each analysis run is stored in SQLite, enabling trend comparison over time

---

Built with [Claude Code](https://claude.ai/code)
