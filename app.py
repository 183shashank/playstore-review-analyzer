import math
import os
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from analyzer import analyze_topics, classify_sentiments, generate_executive_summary
from database import (
    get_history, get_reviews_df, init_db, save_analysis_run,
    update_sentiments, upsert_app, upsert_reviews,
)
from scraper import fetch_app_info, fetch_reviews_by_days, parse_app_id

load_dotenv()

st.set_page_config(
    page_title="Play Store Review Analyzer",
    page_icon="📱",
    layout="wide",
    initial_sidebar_state="expanded",
)

POSITIVE_COLOR = "#00C49F"
NEUTRAL_COLOR  = "#FBBF24"
NEGATIVE_COLOR = "#FF6B6B"
PRIMARY_COLOR  = "#6366F1"

st.markdown("""
<style>
[data-testid="metric-container"] {
    background: rgba(99,102,241,0.07);
    border: 1px solid rgba(99,102,241,0.2);
    border-radius: 10px;
    padding: 12px 16px;
}
[data-testid="stMetricValue"] { font-size: 1.4rem !important; }
.stTabs [data-baseweb="tab-list"] { gap: 8px; }
.stTabs [data-baseweb="tab"] {
    border-radius: 8px 8px 0 0;
    padding: 8px 20px;
}
</style>
""", unsafe_allow_html=True)


# ─── helpers ─────────────────────────────────────────────────────────────────

def _compute_stats(reviews: list) -> dict:
    df = pd.DataFrame(reviews)
    if df.empty:
        return {}
    total = len(df)
    sc = df["sentiment"].value_counts() if "sentiment" in df.columns else {}
    pos = sc.get("positive", 0)
    neu = sc.get("neutral",  0)
    neg = sc.get("negative", 0)
    return {
        "total":               total,
        "avg_rating":          df["rating"].mean() if "rating" in df else 0,
        "avg_sentiment_score": df["sentiment_score"].mean() if "sentiment_score" in df else 5.0,
        "pct_positive":        pos / total * 100,
        "pct_neutral":         neu / total * 100,
        "pct_negative":        neg / total * 100,
        "pct_5star":           (df["rating"] == 5).sum() / total * 100 if "rating" in df else 0,
        "pct_1star":           (df["rating"] == 1).sum() / total * 100 if "rating" in df else 0,
        "avg_review_length":   df["content"].str.len().mean() if "content" in df else 0,
        "reply_rate":          df["reply_content"].notna().sum() / total * 100 if "reply_content" in df else 0,
        "total_thumbs":        int(df["thumbs_up"].sum()) if "thumbs_up" in df else 0,
    }


# ─── analysis runner ──────────────────────────────────────────────────────────

def run_analysis(app_input: str, days: int, max_reviews: int = 500, quick_mode: bool = False):
    app_id = parse_app_id(app_input)

    with st.status("Running analysis…", expanded=True) as status:

        st.write("🔍 Fetching app info…")
        try:
            app_info = fetch_app_info(app_id)
            upsert_app(app_info)
            st.write(f"✅ Found **{app_info['title']}** by {app_info['developer']}")
        except Exception as exc:
            st.error(f"Could not find app `{app_id}`: {exc}")
            return

        max_reviews = 200 if quick_mode else max_reviews
        st.write(f"📥 Scraping up to {max_reviews:,} reviews from the last {days} days…")
        try:
            raw = fetch_reviews_by_days(app_id, days=days, max_count=max_reviews)
        except Exception as exc:
            st.error(f"Failed to fetch reviews: {exc}")
            return

        if not raw:
            st.warning("No reviews found for this period.")
            return

        st.write(f"✅ Scraped **{len(raw):,}** reviews")
        upsert_reviews(app_id, raw)

        st.write("🤖 Analyzing sentiment with Claude AI… (parallel batches)")
        bar = st.progress(0)

        def on_progress(current, total):
            bar.progress(current / total, text=f"Batch {current} / {total}")

        review_dicts = [
            {"review_id": r["reviewId"], "rating": r.get("score", 3), "content": r.get("content", "")}
            for r in raw
        ]
        sentiment_map = classify_sentiments(review_dicts, on_progress=on_progress)
        bar.progress(1.0, text="Sentiment analysis complete ✅")
        update_sentiments(sentiment_map)

        end   = datetime.now(tz=timezone.utc)
        start = end - timedelta(days=days)
        db_reviews = get_reviews_df(app_id, start, end)

        for r in db_reviews:
            sm = sentiment_map.get(r["review_id"], {})
            r.setdefault("sentiment",       sm.get("sentiment", "neutral"))
            r.setdefault("sentiment_score", sm.get("score",     5.0))

        st.write("🔎 Clustering topics…")
        topics = analyze_topics(db_reviews, app_info["title"])

        st.write("✍️ Generating executive summary…")
        stats   = _compute_stats(db_reviews)
        summary = generate_executive_summary(app_info["title"], stats, topics, db_reviews)

        save_analysis_run(app_id, days, stats, summary, topics)
        status.update(label="✅ Analysis complete!", state="complete")

    st.session_state.update(
        app_info=app_info, app_id=app_id, reviews=db_reviews,
        topics=topics, summary=summary, stats=stats, days=days,
    )
    st.rerun()


# ─── KPI cards ───────────────────────────────────────────────────────────────

def render_kpi_cards(stats: dict, days: int):
    rows = [st.columns(4), st.columns(4), st.columns(4)]
    kpis = [
        ("📝 Total Reviews",       f"{stats['total']:,}",                        None, f"Last {days} days"),
        ("⭐ Avg Star Rating",      f"{stats['avg_rating']:.2f} / 5",             None, ""),
        ("🤖 AI Sentiment Score",   f"{stats['avg_sentiment_score']:.1f} / 10",   None, "Claude-derived score"),
        ("📅 Analysis Period",      f"{days} days",                               None, ""),

        ("🟢 Positive Reviews",     f"{stats['pct_positive']:.1f}%",              None,
         f"{round(stats['total'] * stats['pct_positive'] / 100):,} reviews"),
        ("🟡 Neutral Reviews",      f"{stats['pct_neutral']:.1f}%",               None,
         f"{round(stats['total'] * stats['pct_neutral'] / 100):,} reviews"),
        ("🔴 Negative Reviews",     f"{stats['pct_negative']:.1f}%",              None,
         f"{round(stats['total'] * stats['pct_negative'] / 100):,} reviews"),
        ("💬 Developer Reply Rate", f"{stats['reply_rate']:.1f}%",                None, "% reviews with response"),

        ("🌟 5-Star Share",         f"{stats['pct_5star']:.1f}%",                 None, ""),
        ("💀 1-Star Share",         f"{stats['pct_1star']:.1f}%",                 None, ""),
        ("📏 Avg Review Length",    f"{stats['avg_review_length']:.0f} chars",    None, ""),
        ("👍 Total Thumbs Up",      f"{stats['total_thumbs']:,}",                 None, ""),
    ]
    for col, (label, value, delta, help_text) in zip(
        [c for row in rows for c in row], kpis
    ):
        col.metric(label, value, delta, help=help_text or None)


# ─── charts ──────────────────────────────────────────────────────────────────

def render_charts(reviews: list, topics: dict):
    df = pd.DataFrame(reviews)
    df["review_date"] = pd.to_datetime(df["review_date"])
    df["date"] = df["review_date"].dt.date

    # Row 1
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("📈 Sentiment Score Trend")
        st.caption("Daily average AI sentiment score (0 = very negative, 10 = very positive) across the selected period.")
        daily = (
            df.groupby("date")
            .agg(avg_score=("sentiment_score", "mean"), count=("review_id", "count"))
            .reset_index()
        )
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=daily["date"], y=daily["avg_score"],
            mode="lines+markers", name="Sentiment Score",
            line=dict(color=PRIMARY_COLOR, width=2.5),
            fill="tozeroy", fillcolor="rgba(99,102,241,0.1)",
        ))
        fig.update_layout(
            yaxis=dict(range=[0, 10], title="Score (0–10)"),
            height=320, margin=dict(l=10, r=10, t=10, b=30),
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.subheader("⭐ Rating Distribution")
        rc = df["rating"].value_counts().sort_index()
        fig = px.bar(
            x=rc.index, y=rc.values,
            color=rc.index.astype(str),
            color_discrete_map={"1": NEGATIVE_COLOR, "2": NEGATIVE_COLOR,
                                 "3": NEUTRAL_COLOR,  "4": POSITIVE_COLOR, "5": POSITIVE_COLOR},
            labels={"x": "Stars", "y": "Reviews", "color": ""},
        )
        fig.update_layout(
            height=320, margin=dict(l=10, r=10, t=10, b=30),
            showlegend=False,
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, use_container_width=True)

    # Row 2
    col3, col4 = st.columns(2)

    with col3:
        st.subheader("🗂️ Top Topics by Volume")
        topic_list = topics.get("topics", [])
        if topic_list:
            tdf = pd.DataFrame(topic_list).sort_values("count", ascending=True)
            tdf["color"] = tdf["sentiment"].map(
                {"positive": POSITIVE_COLOR, "negative": NEGATIVE_COLOR, "neutral": NEUTRAL_COLOR}
            ).fillna(NEUTRAL_COLOR)
            fig = go.Figure(go.Bar(
                y=tdf["topic"], x=tdf["count"],
                orientation="h",
                marker_color=tdf["color"].tolist(),
                text=tdf["count"], textposition="outside",
            ))
            fig.update_layout(
                height=360, margin=dict(l=10, r=60, t=10, b=10),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Topic data not available.")

    with col4:
        st.subheader("🥧 Sentiment Breakdown")
        sc = df["sentiment"].value_counts()
        fig = go.Figure(go.Pie(
            labels=sc.index, values=sc.values, hole=0.55,
            marker_colors=[
                POSITIVE_COLOR if l == "positive" else
                NEGATIVE_COLOR if l == "negative" else NEUTRAL_COLOR
                for l in sc.index
            ],
            textinfo="label+percent",
        ))
        fig.update_layout(
            height=360, margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", y=-0.1),
        )
        st.plotly_chart(fig, use_container_width=True)

    # Row 3 — full-width volume chart
    st.subheader("📅 Review Volume Over Time")
    # fillna before groupby — pandas drops NaN keys silently, making the chart blank
    df["sentiment"] = df["sentiment"].fillna("neutral")
    vol = df.groupby(["date", "sentiment"]).size().reset_index(name="count")
    fig = px.bar(
        vol, x="date", y="count", color="sentiment",
        barmode="stack",
        color_discrete_map={
            "positive": POSITIVE_COLOR, "neutral": NEUTRAL_COLOR, "negative": NEGATIVE_COLOR,
        },
        labels={"date": "Date", "count": "Reviews", "sentiment": "Sentiment"},
    )
    fig.update_layout(
        height=260, margin=dict(l=10, r=10, t=10, b=30),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.1),
    )
    st.plotly_chart(fig, use_container_width=True)


# ─── review explorer ─────────────────────────────────────────────────────────

def render_review_explorer(reviews: list):
    df = pd.DataFrame(reviews)
    df["review_date"] = pd.to_datetime(df["review_date"]).dt.date

    st.subheader("🔍 Filter & Explore Reviews")
    f1, f2, f3 = st.columns(3)
    with f1:
        sent_filter = st.multiselect(
            "Sentiment", ["positive", "neutral", "negative"],
            default=["positive", "neutral", "negative"],
        )
    with f2:
        rating_filter = st.multiselect("Star Rating", [1, 2, 3, 4, 5], default=[1, 2, 3, 4, 5])
    with f3:
        search = st.text_input("Keyword search", placeholder="delivery, crash, slow…")

    mask = df["sentiment"].isin(sent_filter) & df["rating"].isin(rating_filter)
    filtered = df[mask]
    if search:
        filtered = filtered[filtered["content"].str.contains(search, case=False, na=False)]

    st.caption(f"Showing **{len(filtered):,}** of **{len(df):,}** reviews")

    cols = ["review_date", "author", "rating", "sentiment", "sentiment_score", "content"]
    avail = [c for c in cols if c in filtered.columns]
    st.dataframe(
        filtered[avail].rename(columns={
            "review_date":     "Date",
            "author":          "Author",
            "rating":          "⭐",
            "sentiment":       "Sentiment",
            "sentiment_score": "Score",
            "content":         "Review",
        }),
        use_container_width=True,
        height=520,
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=10, format="%.1f"),
            "⭐":    st.column_config.NumberColumn("⭐", min_value=1, max_value=5),
        },
    )


# ─── AI summary tab ──────────────────────────────────────────────────────────

def render_summary_tab(summary: str, topics: dict):
    st.subheader("🤖 AI Executive Summary")
    st.info("Generated by Claude AI · Based on review sentiment, volume, and topics", icon="ℹ️")
    st.markdown(summary)

    topic_list = topics.get("topics", [])
    if not topic_list:
        return

    st.divider()
    st.subheader("📌 Topic Deep Dive")
    for t in sorted(topic_list, key=lambda x: x.get("count", 0), reverse=True):
        sent = t.get("sentiment", "neutral")
        icon = "🟢" if sent == "positive" else "🔴" if sent == "negative" else "🟡"
        with st.expander(f"{icon} **{t['topic']}** — {t.get('count', 0):,} mentions"):
            c1, c2, c3 = st.columns(3)
            pos_pct = t.get("positive_pct", 0)
            neg_pct = t.get("negative_pct", 0)
            neu_pct = max(0, 100 - pos_pct - neg_pct)
            c1.metric("🟢 Positive", f"{pos_pct:.0f}%")
            c2.metric("🔴 Negative", f"{neg_pct:.0f}%")
            c3.metric("🟡 Neutral",  f"{neu_pct:.0f}%")
            if t.get("key_insight"):
                st.markdown(f"> {t['key_insight']}")


# ─── main ────────────────────────────────────────────────────────────────────

def main():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets.get("ANTHROPIC_API_KEY")
        except Exception:
            pass
    if not api_key:
        st.error(
            "**ANTHROPIC_API_KEY is not set.**\n\n"
            "- **Streamlit Cloud:** go to your app settings → Secrets, add `ANTHROPIC_API_KEY = \"sk-ant-...\"`\n"
            "- **Local:** add `ANTHROPIC_API_KEY=sk-ant-...` to your `.env` file"
        )
        st.stop()

    # Ensure background threads (ThreadPoolExecutor in analyzer.py) can read the key
    # via os.getenv — st.secrets is not accessible outside the main Streamlit thread.
    os.environ["ANTHROPIC_API_KEY"] = api_key

    init_db()

    with st.sidebar:
        st.markdown("## 📱 Play Store Analyzer")
        st.divider()
        app_input = st.text_input(
            "App ID or Play Store URL",
            placeholder="com.application.zomato",
        )
        days = st.slider("📅 Time period (days)", 7, 90, 30, step=7)
        max_reviews = st.slider(
            "📋 Max reviews to analyze",
            min_value=100, max_value=1000, value=500, step=100,
            help="Higher = richer insights but longer analysis time.",
        )
        est_sec = math.ceil(max_reviews / 100 / 4) * 8 + 25
        est_label = f"~{est_sec}s" if est_sec < 60 else f"~{est_sec // 60}m {est_sec % 60}s"
        st.caption(f"⏱ Est. time: **{est_label}**  ·  Use Quick Mode below for demos")
        quick_mode = st.toggle(
            "⚡ Quick Mode",
            value=False,
            help="Overrides the slider above and caps at 200 reviews (~20 sec). Great for live demos.",
        )
        analyze_btn = st.button("🚀 Analyze Now", type="primary", use_container_width=True)

        if "app_info" in st.session_state:
            st.divider()
            info = st.session_state.app_info
            st.caption(f"Last analyzed:")
            st.markdown(f"**{info.get('title', '')}**")
            st.caption(f"{info.get('developer', '')} · {st.session_state.get('days', 30)}d window")

            # History
            history = get_history(st.session_state.app_id)
            if len(history) > 1:
                st.divider()
                st.caption(f"📜 {len(history)} analysis runs stored")

    if analyze_btn and app_input:
        run_analysis(app_input, days, max_reviews=max_reviews, quick_mode=quick_mode)

    if "app_info" not in st.session_state:
        st.markdown("# 📱 Play Store Review Analyzer")
        st.markdown(
            "AI-powered review intelligence for **product** and **CX** teams.\n\n"
            "**What this does:**\n"
            "- Scrapes up to 800 recent reviews from Google Play\n"
            "- Classifies each review's sentiment with Claude AI\n"
            "- Clusters reviews into actionable topics\n"
            "- Tracks sentiment trends over time in SQLite\n"
            "- Generates an executive summary with product & CX recommendations\n\n"
            "**Get started:** paste a Play Store URL or app ID in the sidebar."
        )
        return

    # App header
    info = st.session_state.app_info
    hcol1, hcol2 = st.columns([1, 9])
    with hcol1:
        try:
            if info.get("icon"):
                st.image(info["icon"], width=72)
        except Exception:
            pass
    with hcol2:
        st.markdown(f"# {info.get('title', 'App Analysis')}")
        st.caption(
            f"by **{info.get('developer', '')}** · {info.get('genre', '')} · "
            f"Global avg: {info.get('score', 0):.1f}★ ({info.get('ratings', 0):,} ratings)"
        )

    st.divider()

    tab1, tab2, tab3 = st.tabs(["📊 Dashboard", "🔍 Review Explorer", "📝 AI Summary"])

    with tab1:
        render_kpi_cards(st.session_state.stats, st.session_state.days)
        st.divider()
        render_charts(st.session_state.reviews, st.session_state.topics)

    with tab2:
        render_review_explorer(st.session_state.reviews)

    with tab3:
        render_summary_tab(st.session_state.summary, st.session_state.topics)


if __name__ == "__main__":
    main()
