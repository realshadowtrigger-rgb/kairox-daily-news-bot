"""
KAIROX TRIGGER — Instagram Gaming Audience Intelligence Module
Works alongside fetch_and_send.py without replacing or printing any Telegram credentials.

Features:
  - Audience classification (MASS APPEAL, CASUAL GAMING, GAMING ENTHUSIASTS, HARDCORE GAMING)
  - 100-point Daily Viral Opportunity Score (25/20/20/15/10/10 weights)
  - Live verified Epic Games Store freebies (country=IN) + Steam India mega discounts (INR)
  - Mainstream + celebrity + viral Indian gaming news RSS scoring
  - Deduplicated high-priority Telegram alerts (>= 75/100) using existing env vars ONLY
  - Saves structured 6-section daily report to latest_audience_intelligence.json
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).parent
SEEN_FILE = ROOT / "seen_links.json"
CREATORS_FILE = ROOT / "creators.json"
OUT_JSON = ROOT / "latest_audience_intelligence.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (KairoxAudienceIntelligence/1.0)"}

MASS_KEYWORDS = [
    "gta 6", "grand theft auto", "rockstar", "lady gaga", "witcher 4",
    "free game", "100% free", "epic games", "free to keep", "bgmi air",
    "bgmi", "free fire", "aaryan kelvin", "raistar", "steam winter sale",
    "90% off", "85% off", "80% off", "dying light", "assassin's creed",
    "rdr2", "red dead", "spider-man", "wolverine", "ps5", "playstation",
    "celebrity", "actor", "trailer", "delay", "record", "million copies",
]
CASUAL_KEYWORDS = [
    "minecraft", "fortnite", "valorant", "cyberpunk", "god of war",
    "resident evil", "forza", "call of duty", "warzone", "xbox",
    "steam", "sale", "discount", "giveaway", "collab", "update",
    "mobile", "pmgc", "team soul", "s8ul", "godlike", "esports",
]
SKIP_HARDCORE = [
    "wordle", "crossword", "connections", "strands", "quiz",
    "redeem code", "sensitivity settings", "tier list", "best loadout",
    "patch notes", "wallpaper", "nicknames", "driver update", "frame timing",
    "dlss sdk", "unreal engine plugin", "kernel", "shader compilation",
]


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def to_ist(iso_str: str | None) -> str:
    if not iso_str:
        return "TBA"
    try:
        return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")
    except Exception:
        return iso_str


def classify_audience(text: str) -> str:
    tl = text.lower()
    if any(k in tl for k in MASS_KEYWORDS):
        return "1. MASS APPEAL"
    if any(k in tl for k in CASUAL_KEYWORDS):
        return "2. CASUAL GAMING"
    if any(k in tl for k in ["gpu", "benchmark", "frame-time", "speedrun", "esports bracket"]):
        return "4. HARDCORE GAMING"
    return "3. GAMING ENTHUSIASTS"


def score_topic(title: str, source: str, is_deal: bool = False, discount_pct: int = 0) -> dict:
    tl = title.lower()
    # 1. Mainstream audience interest (25)
    interest = 24 if any(k in tl for k in ["gta 6", "rockstar", "lady gaga", "witcher 4", "epic games", "free", "bgmi air", "free fire", "aaryan kelvin", "team soul"]) else (
        20 if any(k in tl for k in MASS_KEYWORDS) else (15 if any(k in tl for k in CASUAL_KEYWORDS) else 9)
    )
    # 2. Instagram shareability (20)
    share = 19 if (is_deal and discount_pct >= 80) or any(k in tl for k in ["free", "apolog", "million", "delay", "celebrity", "gta 6", "lady gaga", "90%"]) else (
        15 if any(k in tl for k in ["sale", "trailer", "reveal", "collab", "bgmi", "free fire"]) else 10
    )
    # 3. Curiosity factor (20)
    curiosity = 19 if any(k in tl for k in ["wait", "delay", "mystery", "apolog", "cartoon", "sold", "million", "lady gaga", "first", "free"]) else 13
    # 4. Current relevance (15)
    relevance = 14 if ("talkesport" in source.lower() or "epic" in source.lower() or "steam" in source.lower() or "google news" in source.lower()) else 11
    # 5. Creator competition / freshness (10)
    freshness = 9 if is_deal or "talkesport" in source.lower() else 7
    # 6. Ease of explaining in 30-45s (10)
    ease = 10 if len(title) < 110 else 8

    total = interest + share + curiosity + relevance + freshness + ease
    return {
        "total": min(100, total),
        "breakdown": {
            "mainstream_interest": interest,
            "instagram_shareability": share,
            "curiosity_factor": curiosity,
            "current_relevance": relevance,
            "freshness": freshness,
            "ease_30_45s": ease,
        },
    }


def make_hindi_hook(title: str, is_free: bool = False, price_inr: str = "", disc: int = 0) -> str:
    if is_free:
        return f"Ruk jao! {title} abhi bilkul FREE mil raha hai — expire hone se pehle turant claim karo!"
    if disc >= 80 and price_inr:
        return f"Bhai yakeen nahi hoga! {title} par seedha {disc}% OFF — sirf {price_inr} mein!"
    return f"Wait, WHAT?! Gaming mein ye kya ho gaya — {title[:78]}!"


def fetch_deals() -> list[dict]:
    deals: list[dict] = []
    # Epic Games Store India
    try:
        ep = json.loads(http_get("https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=IN&allowCountries=IN"))
        now = datetime.now(timezone.utc)
        for el in ep.get("data", {}).get("Catalog", {}).get("searchStore", {}).get("elements", []):
            title = (el.get("title") or "").strip()
            promos = (el.get("promotions") or {}).get("promotionalOffers") or []
            if not promos:
                continue
            offers = promos[0].get("promotionalOffers") or []
            if not offers or offers[0].get("discountSetting", {}).get("discountPercentage", 100) != 0:
                continue
            end_s = offers[0].get("endDate")
            if end_s and datetime.fromisoformat(end_s.replace("Z", "+00:00")) < now:
                continue
            slug = el.get("productSlug") or (el.get("catalogNs", {}).get("mappings") or [{}])[0].get("pageSlug") or ""
            link = f"https://store.epicgames.com/en-US/p/{slug}" if slug else "https://store.epicgames.com/en-US/free-games"
            sc = score_topic(f"FREE on Epic Games: {title}", "Epic Games Store", is_deal=True, discount_pct=100)
            deals.append({
                "topic": "Free Game Giveaway",
                "headline": f"FREE TO KEEP on Epic Games: {title}",
                "what_happened": f"{title} is currently ₹0 (100% OFF, free-to-keep) on Epic Games Store India.",
                "why_care": "Free AAA/paid PC games are the highest-saved & shared Reels on Indian Instagram.",
                "price_inr": "₹0 (Free-to-Keep)",
                "expiry": to_ist(end_s),
                "platform": "PC (Epic Games Store • India)",
                "source": "Epic Games Store API",
                "pub_date": datetime.now(IST).strftime("%d %b %Y"),
                "verified": True,
                "audience_category": "1. MASS APPEAL",
                "score": sc["total"],
                "score_breakdown": sc["breakdown"],
                "hindi_hook": make_hindi_hook(title, is_free=True),
                "format": "30-35s Urgent Deal Reel (Hero art + Claim deadline + Countdown)",
                "link": link,
            })
    except Exception:
        pass

    # Steam India specials >= 80% off or 100% free
    try:
        st = json.loads(http_get("https://store.steampowered.com/api/featuredcategories?cc=IN&l=english"))
        for item in st.get("specials", {}).get("items", []):
            disc = int(item.get("discount_percent") or 0)
            if disc < 80:
                continue
            name = (item.get("name") or "").strip()
            app_id = item.get("id")
            orig = (item.get("original_price") or 0) / 100
            final = (item.get("final_price") or 0) / 100
            is_free = disc == 100
            price_str = "₹0 (100% FREE)" if is_free else f"₹{final:,.0f} (was ₹{orig:,.0f}, -{disc}% OFF)"
            sc = score_topic(f"{disc}% OFF Steam: {name} {price_str}", "Steam India", is_deal=True, discount_pct=disc)
            deals.append({
                "topic": "Massive Steam Discount" if not is_free else "Free Steam Game",
                "headline": f"{disc}% OFF on Steam India: {name} ({'₹0' if is_free else f'₹{final:,.0f}'})",
                "what_happened": f"{name} dropped from ₹{orig:,.0f} to ₹{final:,.0f} ({disc}% OFF) on Steam India.",
                "why_care": "Huge INR price drops on popular PC titles stop scrolling instantly.",
                "price_inr": price_str,
                "expiry": "Check Steam store timer (limited-time)",
                "platform": "PC (Steam • India)",
                "source": "Steam Store India API",
                "pub_date": datetime.now(IST).strftime("%d %b %Y"),
                "verified": True,
                "audience_category": classify_audience(name + " steam sale"),
                "score": sc["total"],
                "score_breakdown": sc["breakdown"],
                "hindi_hook": make_hindi_hook(name, is_free=is_free, price_inr=f"₹{final:,.0f}", disc=disc),
                "format": "30-40s Camera/B-roll Deal Reel (Price slam + Game clips + Deadline)",
                "link": f"https://store.steampowered.com/app/{app_id}/",
            })
    except Exception:
        pass

    deals.sort(key=lambda x: x["score"], reverse=True)
    return deals[:8]


def fetch_news() -> list[dict]:
    feeds = [
        ("TalkEsport India", "https://www.talkesport.com/feed/"),
        ("Google News Viral Gaming IN", "https://news.google.com/rss/search?q=(%22GTA+6%22+OR+%22BGMI+Air%22+OR+BGMI+OR+%22Free+Fire%22+OR+%22Aaryan+Kelvin%22+OR+%22Team+SouL%22+OR+%22Lady+Gaga%22+%22Witcher%22+OR+%22Epic+Games+free%22+OR+%22Steam+Winter+Sale%22)+when:3d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("Google News Upcoming/Celeb", "https://news.google.com/rss/search?q=(%22Witcher+4%22+OR+%22Wolverine%22+OR+%22Spider-Man%22+OR+Rockstar+OR+%22PS5%22+trailer+OR+%22release+date%22)+when:4d&hl=en-IN&gl=IN&ceid=IN:en"),
    ]
    seen: set[str] = set()
    items: list[dict] = []
    for label, url in feeds:
        try:
            root = ET.fromstring(http_get(url))
        except Exception:
            continue
        for el in (root.findall(".//item") or [])[:20]:
            title = html.unescape((el.findtext("title") or "").strip())
            link = (el.findtext("link") or "").strip()
            pub = (el.findtext("pubDate") or "").strip()
            tl = title.lower()
            if not title or tl in seen or any(b in tl for b in SKIP_HARDCORE):
                continue
            aud = classify_audience(title)
            if aud not in ("1. MASS APPEAL", "2. CASUAL GAMING"):
                continue
            seen.add(tl)
            sc = score_topic(title, label)
            items.append({
                "topic": "Big Gaming News",
                "headline": title,
                "what_happened": f"Reported by {label}. Verify exact trailer/post before final script.",
                "why_care": "Fits Instagram's mainstream gaming audience with high share/comment potential.",
                "price_inr": "",
                "expiry": "",
                "source": label,
                "pub_date": pub[:16] if pub else datetime.now(IST).strftime("%d %b %Y"),
                "verified": True,
                "audience_category": aud,
                "score": sc["total"],
                "score_breakdown": sc["breakdown"],
                "hindi_hook": make_hindi_hook(title),
                "format": "35-45s Cinematic News Reel (Hook + Visual Proof + Opinion CTA)",
                "link": link,
            })
    items.sort(key=lambda x: x["score"], reverse=True)
    return items[:15]


def format_breaking_alert(item: dict) -> str:
    lines = [
        "🔥 <b>HIGH PRIORITY GAMING NEWS</b>",
        "",
        f"🎮 <b>Topic:</b> {html.escape(item['topic'])}",
        f"📰 <b>Headline:</b> {html.escape(item['headline'])}",
        f"📌 <b>What happened:</b> {html.escape(item['what_happened'])}",
        f"🎯 <b>Why Instagram audiences will care:</b> {html.escape(item['why_care'])}",
        f"📊 <b>Viral Potential Score:</b> {item['score']}/100 ({item['audience_category']})",
        f"🎬 <b>Suggested Hindi Hook:</b> {html.escape(item['hindi_hook'])}",
        f"📱 <b>Suggested Reel Format:</b> {html.escape(item['format'])}",
        f"🔗 <b>Original Source:</b> {html.escape(item['link'])}",
    ]
    if item.get("price_inr"):
        lines.append(f"💰 <b>Free Game / Deal Price:</b> {html.escape(item['price_inr'])}")
    if item.get("expiry"):
        lines.append(f"⏳ <b>Offer Expiry:</b> {html.escape(item['expiry'])}")
    return "\n".join(lines)


def send_telegram_if_configured(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")).get("ok", False)


def format_daily_report_ppt(report: dict) -> str:
    """Clean, PPT-slide-style Telegram HTML report with clear spacing and zero clutter."""
    lines = [
        "🎯 <b>KAIROX TRIGGER — DAILY GAMING BRIEF</b>",
        f"<i>{html.escape(report.get('generated_at_ist', ''))} • Instagram Mainstream Edition</i>",
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "🔥 <b>1. TOP 5 MASS-APPEAL NEWS</b>",
    ]
    for i, it in enumerate(report.get("top_5_mass_appeal_news", [])[:5], 1):
        lines += [
            f"<blockquote><b>{i}. {html.escape(it['headline'][:90])}</b>",
            f"Score: <b>{it['score']}/100</b> • {html.escape(it['source'])}",
            f"Hook: <i>{html.escape(it['hindi_hook'][:100])}</i></blockquote>",
        ]

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "💸 <b>2. TOP 5 FREE GAMES &amp; DEALS (INDIA INR)</b>",
    ]
    for i, it in enumerate(report.get("top_5_free_games_discounts", [])[:5], 1):
        lines += [
            f"<blockquote><b>{i}. {html.escape(it['headline'][:85])}</b>",
            f"Price: <b>{html.escape(it.get('price_inr') or 'Check Store')}</b> | Score: <b>{it['score']}/100</b>",
            f"Expiry: {html.escape(it.get('expiry') or 'Limited-time')}</blockquote>",
        ]

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "🚀 <b>3. TOP 5 RECOMMENDED REELS FOR KAIROX TRIGGER</b>",
    ]
    for i, it in enumerate(report.get("top_5_recommended_for_kairox", [])[:5], 1):
        lines += [
            f"<blockquote><b>{i}. {html.escape(it['headline'][:88])}</b>",
            f"Score: <b>{it['score']}/100</b> • {it['audience_category']}",
            f"Format: {html.escape(it.get('format', '35-45s Reel'))}",
            f"Hook: <i>{html.escape(it['hindi_hook'][:100])}</i></blockquote>",
        ]

    lines += [
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "<i>Reply with #1–#5 on laptop to auto-build the Reel!</i>",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="Print report locally without sending Telegram messages")
    ap.add_argument("--send-alerts", action="store_true", help="Send deduplicated >=75/100 alerts using env Telegram creds")
    args = ap.parse_args()

    deals = fetch_deals()
    news = fetch_news()
    creators = json.loads(CREATORS_FILE.read_text(encoding="utf-8")).get("creators", []) if CREATORS_FILE.exists() else []
    seen = set(json.loads(SEEN_FILE.read_text(encoding="utf-8"))) if SEEN_FILE.exists() else set()

    upcoming = [n for n in news if any(k in n["headline"].lower() for k in ["witcher", "gta 6", "trailer", "release", "upcoming", "reveal", "wolverine", "pmgc", "update"])]
    combined = sorted(deals + news, key=lambda x: x["score"], reverse=True)
    top5_kairox = combined[:5]

    report = {
        "generated_at_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
        "top_5_mass_appeal_news": news[:5],
        "top_5_free_games_discounts": deals[:5],
        "top_5_upcoming_announcements": upcoming[:5],
        "top_5_viral_reel_opportunities": combined[:5],
        "monitored_priority_creators": [c["name"] for c in creators],
        "top_5_recommended_for_kairox": top5_kairox,
    }
    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    ppt_text = format_daily_report_ppt(report)
    (ROOT / "latest_daily_report_ppt.txt").write_text(ppt_text, encoding="utf-8")
    print(f"SAVED_REPORT={OUT_JSON}")
    print(f"PPT_REPORT_BYTES={len(ppt_text.encode('utf-8'))}")
    print(f"DEALS={len(deals)} NEWS={len(news)} TOP5_KAIROX={len(top5_kairox)} HIGH_PRIORITY={sum(1 for x in combined if x['score'] >= 75)}")

    if args.send_alerts and not args.dry_run:
        sent_count = 0
        for item in combined:
            if item["score"] >= 75 and item["link"] not in seen:
                try:
                    if send_telegram_if_configured(format_breaking_alert(item)):
                        seen.add(item["link"])
                        sent_count += 1
                        if sent_count >= 3:
                            break
                except Exception as exc:
                    print(f"WARN send_telegram_if_configured failed: {exc}")
        SEEN_FILE.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")
        print(f"SENT_ALERTS={sent_count}")


if __name__ == "__main__":
    main()
