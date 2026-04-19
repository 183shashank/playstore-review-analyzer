import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "reviews.db"


def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    with _conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS apps (
            app_id        TEXT PRIMARY KEY,
            name          TEXT,
            developer     TEXT,
            icon_url      TEXT,
            category      TEXT,
            avg_rating    REAL,
            total_ratings INTEGER,
            last_scraped  TEXT
        );
        CREATE TABLE IF NOT EXISTS reviews (
            review_id       TEXT PRIMARY KEY,
            app_id          TEXT,
            author          TEXT,
            rating          INTEGER,
            content         TEXT,
            thumbs_up       INTEGER DEFAULT 0,
            reply_content   TEXT,
            review_date     TEXT,
            scraped_at      TEXT,
            sentiment       TEXT,
            sentiment_score REAL,
            FOREIGN KEY (app_id) REFERENCES apps(app_id)
        );
        CREATE TABLE IF NOT EXISTS analysis_runs (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            app_id              TEXT,
            run_date            TEXT,
            period_days         INTEGER,
            total_reviews       INTEGER,
            avg_sentiment_score REAL,
            avg_rating          REAL,
            pct_positive        REAL,
            pct_neutral         REAL,
            pct_negative        REAL,
            executive_summary   TEXT,
            topic_analysis      TEXT
        );
        """)


def _conn():
    return sqlite3.connect(DB_PATH)


def upsert_app(info: dict):
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO apps VALUES (?,?,?,?,?,?,?,?)",
            (
                info['appId'], info.get('title'), info.get('developer'),
                info.get('icon'), info.get('genre'), info.get('score'),
                info.get('ratings'), datetime.now().isoformat(),
            ),
        )


def upsert_reviews(app_id: str, raw_reviews: list):
    with _conn() as conn:
        conn.executemany(
            """INSERT OR IGNORE INTO reviews
               (review_id, app_id, author, rating, content, thumbs_up,
                reply_content, review_date, scraped_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r['reviewId'], app_id, r.get('userName'), r.get('score'),
                    r.get('content'), r.get('thumbsUpCount', 0),
                    r.get('replyContent'), r['at'].isoformat(),
                    datetime.now().isoformat(),
                )
                for r in raw_reviews
            ],
        )


def update_sentiments(sentiment_map: dict):
    with _conn() as conn:
        conn.executemany(
            "UPDATE reviews SET sentiment=?, sentiment_score=? WHERE review_id=?",
            [(v['sentiment'], v['score'], k) for k, v in sentiment_map.items()],
        )


def get_reviews_df(app_id: str, start: datetime, end: datetime) -> list:
    with _conn() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """SELECT * FROM reviews
               WHERE app_id=? AND review_date >= ? AND review_date <= ?
               ORDER BY review_date DESC""",
            (app_id, start.isoformat(), end.isoformat()),
        ).fetchall()
    return [dict(r) for r in rows]


def save_analysis_run(app_id: str, period_days: int, stats: dict, summary: str, topics: dict):
    with _conn() as conn:
        conn.execute(
            """INSERT INTO analysis_runs
               (app_id, run_date, period_days, total_reviews, avg_sentiment_score,
                avg_rating, pct_positive, pct_neutral, pct_negative,
                executive_summary, topic_analysis)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                app_id, datetime.now().isoformat(), period_days,
                stats['total'], stats['avg_sentiment_score'], stats['avg_rating'],
                stats['pct_positive'], stats['pct_neutral'], stats['pct_negative'],
                summary, json.dumps(topics),
            ),
        )


def get_history(app_id: str) -> list:
    with _conn() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM analysis_runs WHERE app_id=? ORDER BY run_date DESC",
            (app_id,),
        ).fetchall()
    return [dict(r) for r in rows]
