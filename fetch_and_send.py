"""
KAIROX TRIGGER — Daily 9:00 AM IST Telegram Bot (₹0/month, 0 AI tokens)
Includes 3 features (each activates automatically when its GitHub Secret is set):
  1. Daily Top 8 Mainstream Gaming News + Freebies + Hinglish Reel Hooks
  2. YouTube New Comment Alerts (official YouTube Data API v3)
  3. Favorite Creators' Viral Reel Spike Alerts (official Meta Business Discovery API)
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
HEADERS = {"User-Agent": "Mozilla/5.0 (KairoxTriggerNewsBot/1.0)"}
SEEN_FILE = Path(__file__).parent / "seen_links.json"

MAINSTREAM_PATTERNS = [
    r"\bgta\b", r"grand theft auto", r"\brockstar\b", r"\brdr2\b", r"red dead",
    r"god of war", r"spider-?man", r"\bminecraft\b", r"\bvalorant\b",
    r"\bfortnite\b", r"\bbgmi\b", r"\bpubg\b", r"free fire", r"resident evil",
    r"\bwitcher\b", r"\bforza\b", r"\bcyberpunk\b", r"call of duty", r"\bwarzone\b",
    r"assassin'?s creed", r"\bea fc\b", r"\bfifa\b", r"\bplaystation\b", r"\bps5\b",
    r"\bxbox\b", r"epic games", r"free game", r"giveaway", r"game awards", r"\btga\b",
    r"last of us", r"elden ring", r"\bwolverine\b", r"\bsteam\b(?!.*new world of steam)",
]
MAINSTREAM_RE = [re.compile(p, re.I) for p in MAINSTREAM_PATTERNS]

OBSCURE_SKIP = [
    "wordle", "crossword", "connections", "strands", "ny times",
    "board game", "miniature", "tabletop", "new world of steam",
    "hints and answers", "answers today", "quiz",
]


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def to_ist_str(iso_str: str | None) -> str:
    if not iso_str:
        return "TBA"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(IST)
        return dt.strftime("%d %b, %I:%M %p IST")
    except Exception:
        return iso_str


def is_mainstream(title: str) -> bool:
    tl = title.lower()
    if any(b in tl for b in OBSCURE_SKIP):
        return False
    return any(rx.search(title) for rx in MAINSTREAM_RE)


def load_seen() -> set[str]:
    if not SEEN_FILE.exists():
        return set()
    try:
        return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))
    except Exception:
        return set()


def save_seen(seen: set[str]) -> None:
    SEEN_FILE.write_text(json.dumps(sorted(seen)[-500:], indent=2), encoding="utf-8")


# ---------------------------------------------------------
# 1. DAILY MAINSTREAM GAMING NEWS & FREEBIES
# ---------------------------------------------------------
def fetch_epic_free_games() -> list[dict]:
    url = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=IN&allowCountries=IN"
    data = json.loads(http_get(url))
    elements = data.get("data", {}).get("Catalog", {}).get("searchStore", {}).get("elements", [])
    items: list[dict] = []
    now = datetime.now(timezone.utc)
    for el in elements:
        title = (el.get("title") or "").strip()
        current = (el.get("promotions") or {}).get("promotionalOffers") or []
        if not current:
            continue
        offers = current[0].get("promotionalOffers") or []
        if not offers or offers[0].get("discountSetting", {}).get("discountPercentage", 100) != 0:
            continue
        end_s = offers[0].get("endDate")
        try:
            if end_s and datetime.fromisoformat(end_s.replace("Z", "+00:00")) < now:
                continue
        except Exception:
            pass
        slug = el.get("productSlug") or (el.get("catalogNs", {}).get("mappings") or [{}])[0].get("pageSlug") or ""
        link = f"https://store.epicgames.com/en-US/p/{slug}" if slug else "https://store.epicgames.com/en-US/free-games"
        items.append({
            "source": "Epic Games Store",
            "title": f"FREE on Epic: {title}",
            "detail": f"Claim deadline: {to_ist_str(end_s)}",
            "link": link,
            "hook": f"{title} abhi Epic Games par 100% FREE hai — {to_ist_str(end_s)} se pehle claim karo!",
        })
    return items[:2]


def fetch_steam_freebies() -> list[dict]:
    url = "https://store.steampowered.com/api/featuredcategories?cc=IN&l=english"
    data = json.loads(http_get(url))
    specials = data.get("specials", {}).get("items", [])
    found: list[dict] = []
    for s in specials:
        disc = int(s.get("discount_percent") or 0)
        name = (s.get("name") or "").strip()
        app_id = s.get("id")
        if disc == 100:
            found.append({
                "source": "Steam Freebie",
                "title": f"100% FREE on Steam: {name}",
                "detail": "Limited-time free-to-keep offer on Steam India",
                "link": f"https://store.steampowered.com/app/{app_id}/",
                "hook": f"Steam par {name} abhi 100% FREE hai — library mein add karke hamesha rakho!",
            })
        elif disc >= 85 and len(found) < 1:
            price = (s.get("final_price") or 0) / 100
            found.append({
                "source": "Steam Mega Sale",
                "title": f"{disc}% OFF on Steam: {name} (₹{price:.0f})",
                "detail": "Huge limited-time discount on Steam India",
                "link": f"https://store.steampowered.com/app/{app_id}/",
                "hook": f"{name} par {disc}% off — sirf ₹{price:.0f} mein Steam par!",
            })
    return found[:2]


def fetch_rss_mainstream(max_items: int = 8) -> list[dict]:
    feeds = [
        ("Google News India", "https://news.google.com/rss/search?q=(BGMI+OR+PUBG+OR+%22Free+Fire%22+OR+%22GTA+6%22+OR+RDR2+OR+%22God+of+War%22+OR+Valorant+OR+Minecraft+OR+%22Resident+Evil%22+OR+%22Witcher+4%22+OR+%22Epic+Games%22+free)+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("IGN", "https://feeds.ign.com/ign/games-all"),
        ("GamesRadar", "https://www.gamesradar.com/rss/"),
        ("r/IndianGaming", "https://www.reddit.com/r/IndianGaming/hot/.rss?limit=15"),
    ]
    seen_titles: set[str] = set()
    picked: list[dict] = []
    for label, url in feeds:
        try:
            root = ET.fromstring(http_get(url))
        except Exception:
            continue
        entries = root.findall(".//item") or root.findall("{http://www.w3.org/2005/Atom}entry")
        for item in entries[:25]:
            title = html.unescape(
                (item.findtext("title") or item.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
            )
            link_el = item.find("link")
            if link_el is None:
                link_el = item.find("{http://www.w3.org/2005/Atom}link")
            link = (link_el.text or link_el.attrib.get("href") or "").strip() if link_el is not None else ""
            tl = title.lower()
            if not title or tl in seen_titles or not is_mainstream(title):
                continue
            seen_titles.add(tl)
            picked.append({
                "source": label,
                "title": title,
                "detail": f"Source: {label}",
                "link": link,
                "hook": f"Trending gaming update: {title[:95]}",
            })
            if len(picked) >= max_items:
                return picked
    return picked


# ---------------------------------------------------------
# 2. YOUTUBE NEW COMMENT ALERTS (YouTube Data API v3)
# ---------------------------------------------------------
def fetch_youtube_new_comments(api_key: str, channel_id: str, seen: set[str]) -> list[str]:
    if not api_key or not channel_id:
        return []
    url = (
        "https://www.googleapis.com/youtube/v3/commentThreads"
        f"?part=snippet&allThreadsRelatedToChannelId={urllib.parse.quote(channel_id)}"
        f"&maxResults=10&order=time&key={urllib.parse.quote(api_key)}"
    )
    data = json.loads(http_get(url))
    alerts: list[str] = []
    for thread in data.get("items", []):
        cid = thread.get("id", "")
        key = f"yt_comment:{cid}"
        if not cid or key in seen:
            continue
        sn = thread.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
        author = html.escape((sn.get("authorDisplayName") or "Viewer").strip())
        text = html.escape((sn.get("textDisplay") or "").replace("<br>", " ").strip()[:180])
        vid = sn.get("videoId", "")
        link = f"https://youtu.be/{vid}" if vid else ""
        alerts.append(f"• <b>{author}</b>: {text}" + (f"\n  🔗 {link}" if link else ""))
        seen.add(key)
        if len(alerts) >= 5:
            break
    return alerts


# ---------------------------------------------------------
# 3. FAVORITE CREATORS' VIRAL REEL SPIKES (Meta Business Discovery)
# ---------------------------------------------------------
def fetch_ig_creator_spikes(
    ig_user_id: str,
    access_token: str,
    usernames_csv: str,
    seen: set[str],
    spike_multiplier: float = 2.0,
) -> list[str]:
    if not ig_user_id or not access_token or not usernames_csv:
        return []
    alerts: list[str] = []
    usernames = [u.strip().lstrip("@") for u in usernames_csv.split(",") if u.strip()]
    for uname in usernames[:10]:
        fields = f"business_discovery.username({uname}){{followers_count,media.limit(12){{id,caption,like_count,comments_count,media_type,permalink,timestamp}}}}"
        url = (
            f"https://graph.facebook.com/v21.0/{urllib.parse.quote(ig_user_id)}"
            f"?fields={urllib.parse.quote(fields)}&access_token={urllib.parse.quote(access_token)}"
        )
        try:
            data = json.loads(http_get(url))
        except Exception as e:
            print(f"WARN IG @{uname}: {e}")
            continue
        media = data.get("business_discovery", {}).get("media", {}).get("data", [])
        if len(media) < 4:
            continue
        eng_scores = [int(m.get("like_count") or 0) + int(m.get("comments_count") or 0) * 3 for m in media]
        avg_eng = sum(eng_scores) / max(1, len(eng_scores))
        for m, score in zip(media[:4], eng_scores[:4]):
            mid = m.get("id", "")
            key = f"ig_spike:{mid}"
            if not mid or key in seen or avg_eng <= 0:
                continue
            if score >= avg_eng * spike_multiplier and score >= 100:
                ratio = score / avg_eng
                cap = html.escape((m.get("caption") or "Reel").replace("\n", " ").strip()[:110])
                link = html.escape(m.get("permalink") or "")
                alerts.append(
                    f"• 🔥 <b>@{html.escape(uname)}</b> ki post <b>{ratio:.1f}x spike</b> kar rahi hai!\n"
                    f"  Likes: {m.get('like_count', 0)} | Comments: {m.get('comments_count', 0)}\n"
                    f"  Topic: {cap}\n"
                    f"  🎬 <i>Recommendation:</i> Is topic par apni Reel banao!\n"
                    f"  🔗 {link}"
                )
                seen.add(key)
    return alerts


def send_telegram(token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        res = json.loads(resp.read())
    if not res.get("ok"):
        raise RuntimeError(f"Telegram send failed: {res}")
    print("TELEGRAM_SENT_OK")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()

    seen = load_seen()
    today = datetime.now(IST).strftime("%d %b %Y • %I:%M %p IST")

    # 1. Daily Gaming News
    items: list[dict] = []
    for fn in (fetch_epic_free_games, fetch_steam_freebies):
        try:
            items.extend(fn())
        except Exception as e:
            print(f"WARN {fn.__name__}: {e}")
    items.extend(fetch_rss_mainstream(max_items=args.limit))
    items = items[: args.limit]

    lines = [
        "🎮 <b>KAIROX TRIGGER — DAILY BRIEFING</b>",
        f"<i>{today} | Mainstream Reels &amp; Shorts</i>",
        "",
        "<b>📰 TOP GAMING NEWS &amp; FREEBIES</b>",
    ]
    for i, it in enumerate(items, start=1):
        lines.append(f"<b>{i}. {html.escape(it['title'])}</b>")
        lines.append(f"• {html.escape(it['detail'])}")
        lines.append(f"• 🎬 <i>Hook:</i> {html.escape(it['hook'])}")
        if it["link"]:
            lines.append(f"• 🔗 {html.escape(it['link'])}")
        lines.append("")

    # 2. YouTube New Comments
    yt_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    yt_ch = os.environ.get("YOUTUBE_CHANNEL_ID", "").strip()
    yt_alerts: list[str] = []
    try:
        yt_alerts = fetch_youtube_new_comments(yt_key, yt_ch, seen)
    except Exception as e:
        print(f"WARN YouTube comments: {e}")
    if yt_alerts:
        lines.append("<b>💬 NEW YOUTUBE COMMENTS</b>")
        lines.extend(yt_alerts)
        lines.append("")

    # 3. Favorite Creators' Viral Reel Spikes
    ig_uid = os.environ.get("IG_USER_ID", "").strip()
    ig_tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    ig_watch = os.environ.get("WATCH_IG_USERNAMES", "").strip()
    ig_alerts: list[str] = []
    try:
        ig_alerts = fetch_ig_creator_spikes(ig_uid, ig_tok, ig_watch, seen)
    except Exception as e:
        print(f"WARN IG spikes: {e}")
    if ig_alerts:
        lines.append("<b>🚀 CREATOR VIRAL REEL SPIKES</b>")
        lines.extend(ig_alerts)
        lines.append("")

    lines.append("Reply 1–8 to pick today's Reel topic! 🔥")
    msg = "\n".join(lines)[:4000]  # Telegram 4096-char safe limit

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        send_telegram(token, chat_id, msg)
        save_seen(seen)
    else:
        print("DRY_RUN (set TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID to send):")
        print(msg)


if __name__ == "__main__":
    main()
