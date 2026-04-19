import re
from datetime import datetime, timedelta, timezone

from google_play_scraper import Sort, app as gplay_app, reviews


def parse_app_id(input_str: str) -> str:
    input_str = input_str.strip()
    match = re.search(r'[?&]id=([a-zA-Z0-9_.]+)', input_str)
    if match:
        return match.group(1)
    return input_str


def fetch_app_info(app_id: str) -> dict:
    return gplay_app(app_id, lang='en', country='in')


def fetch_reviews_by_days(app_id: str, days: int = 30, max_count: int = 800) -> list:
    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=days)
    collected = []
    token = None

    while len(collected) < max_count:
        batch, token = reviews(
            app_id,
            lang='en',
            country='in',
            sort=Sort.NEWEST,
            count=200,
            continuation_token=token,
        )
        if not batch:
            break

        for r in batch:
            rev_date = r['at']
            if rev_date.tzinfo is None:
                rev_date = rev_date.replace(tzinfo=timezone.utc)
            if rev_date < cutoff:
                return collected
            collected.append(r)

        if not token:
            break

    return collected[:max_count]
