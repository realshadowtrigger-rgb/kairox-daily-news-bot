"""
KAIROX TRIGGER — Daily 9:00 AM IST Telegram Bot (₹0/month, 0 AI tokens)
Includes:
  1. Daily Top 8 Mainstream Gaming News + Epic/Steam Freebies + Reel Hooks
  2. Daily YouTube Stats (Subs, Total Views, +24h Delta, Latest 3 Uploads/Shorts)
  3. YouTube New Comment Alerts (deduplicated via seen_links.json)
  4. Optional Favorite Creators' Viral Reel Spikes (Meta Business Discovery API)
  5. Saves latest_news.json (no secrets) so Antigravity on laptop can read today's news.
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
ROOT = Path(__file__).parent
SEEN_FILE = ROOT / "seen_links.json"
STATS_FILE = ROOT / "yt_stats.json"
LATEST_NEWS_FILE = ROOT / "latest_news.json"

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
    "hints and answers", "answers today", "quiz", "redeem code",
    "redeem codes", "sensitivity settings", "best sensitivity",
    "how to download", "tier list", "best loadout", "patch notes",
    "wallpaper", "nicknames", "stylish name", "diamond hack",
    "opening hours", "exhibition", "last admission", "archive store",
    "beyondthestrand", "closing early", "after six tickets", "time slots",
    "merch store", "pop-up shop", "sold out",
]

HIGH_IMPACT_RE = re.compile(
    r"(free|giveaway|free-to-play|free to play|holiday sale|mega sale|announce|announced|announcement|"
    r"trailer|teaser|release date|launch|reveal|revealed|leak|leaked|mystery game|"
    r"gta\s*6|gta\s*vi|grand theft auto|death stranding|witcher\s*4|cyberpunk|resident evil|"
    r"god of war|spider-?man|wolverine|red dead|rdr2|elden ring|fortnite|"
    r"world premiere|gameplay|delayed|cancelled|no longer coming|removed|shutdown|layoff|acquisition|"
    r"epic games|steam|ps5|playstation|xbox|breaking|confirmed|record|viral|biggest|massive|huge)",
    re.I,
)

HYPE_TERMS = [
    ("free", 5), ("giveaway", 5), ("mystery game", 6), ("leak", 5), ("leaked", 5),
    ("gta 6", 6), ("gta vi", 6), ("rockstar", 4), ("epic games", 4),
    ("trailer", 4), ("reveal", 4), ("release date", 4), ("announced", 4),
    ("breaking", 5), ("no longer coming", 5), ("cancelled", 5), ("delayed", 4),
    ("free to play", 5), ("free-to-play", 5), ("steam", 3), ("ps5", 3), ("xbox", 3),
    ("witcher 4", 5), ("resident evil", 4), ("death stranding", 4), ("fortnite", 3),
    ("duggalsahab", 6), ("sc0utop", 5), ("bgmi", 3), ("techno gamerz", 4),
]

def hype_score(title: str) -> int:
    tl = title.lower()
    return sum(pts for term, pts in HYPE_TERMS if term in tl)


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


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_title(title: str) -> str:
    # Strip trailing " - Source Name" from Google News headlines & normalize punctuation
    base = re.sub(r"\s+-\s+[^-]{2,40}$", "", title.strip().lower())
    base = re.sub(r"[^a-z0-9]+", " ", base).strip()
    return base[:90]


def is_news_seen(item: dict, seen: set[str]) -> bool:
    link = (item.get("link") or "").strip().lower().rstrip("/")
    tk = normalize_title(item.get("title") or "")
    if link and f"news_url:{link}" in seen:
        return True
    if tk and f"news_title:{tk}" in seen:
        return True
    return False


def mark_news_seen(item: dict, seen: set[str]) -> None:
    link = (item.get("link") or "").strip().lower().rstrip("/")
    tk = normalize_title(item.get("title") or "")
    if link:
        seen.add(f"news_url:{link}")
    if tk:
        seen.add(f"news_title:{tk}")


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


def fetch_twitter_gaming_news(seen: set[str], max_items: int = 3) -> list[dict]:
    """FREE (₹0/month) high-impact X/Twitter gaming radar (no exhibition/event noise, max 1 Kojima tweet)."""
    feeds = [
        ("X/Twitter Breaking", "https://news.google.com/rss/search?q=site:x.com+(%22GTA+6%22+OR+%22Epic+Games%22+OR+%22free+game%22+OR+Rockstar+OR+Ubisoft+OR+Steam+OR+PlayStation+OR+Xbox+OR+Capcom+OR+CDPR)+(announcement+OR+trailer+OR+leak+OR+free+OR+sale+OR+release+OR+breaking)+when:1d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("X/Twitter News Portals", "https://news.google.com/rss/search?q=site:x.com+(Wario64+OR+IGN+OR+Dexerto+OR+PCGamer+OR+Eurogamer+OR+GameSpot+OR+InsiderGaming+OR+jasonschreier+OR+%22Death+Stranding%22+OR+%22Epic+Games+free%22)+when:1d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("X/Twitter Indian Creators", "https://news.google.com/rss/search?q=(DuggalSahab007+OR+duggalsaab007+OR+sc0utOP+OR+BGMI+OR+%22Lazy+Assassin%22+OR+S8UL+OR+GodLike)+site:x.com+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
    ]
    extra = os.environ.get("X_RSS_URLS", "").strip()
    if extra:
        for idx, u in enumerate([x.strip() for x in extra.split(",") if x.strip()][:10], start=1):
            feeds.insert(0, (f"X Feed {idx}", u))

    picked: list[dict] = []
    batch_titles: set[str] = set()
    kojima_count = 0
    for label, url in feeds:
        try:
            root = ET.fromstring(http_get(url))
        except Exception as e:
            print(f"WARN {label}: {e}")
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
            if not title:
                continue
            tl = title.lower()
            # Strict noise filter (no exhibition hours, merch, ticket sales, promos, low-hype chatter)
            if any(b in tl for b in OBSCURE_SKIP):
                continue
            # Require strong hype/impact signal; cap Hideo Kojima to max 1 bombshell post per day
            is_kojima = ("kojima" in tl or "hideo" in tl or "beyondthestrand" in tl)
            if is_kojima and (kojima_count >= 1 or not HIGH_IMPACT_RE.search(title)):
                continue
            if not label.startswith("X Feed") and hype_score(title) < 5:
                continue
            cand = {
                "source": label,
                "title": f"𝕏 {title}",
                "detail": f"Source: {label} • Hype {hype_score(title)}",
                "link": link,
                "hook": f"Twitter/X pe HIGH-HYPE update: {title[:90]}",
                "_score": hype_score(title),
            }
            nt = normalize_title(cand["title"])
            if nt in batch_titles or is_news_seen(cand, seen):
                continue
            batch_titles.add(nt)
            if is_kojima:
                kojima_count += 1
            picked.append(cand)
    # Sort strictly by highest hype score first so only the BIGGEST updates make the cut
    picked.sort(key=lambda x: x.get("_score", 0), reverse=True)
    for p in picked:
        p.pop("_score", None)
    return picked[:max_items]


def fetch_rss_mainstream(seen: set[str], max_items: int = 8) -> list[dict]:
    feeds = [
        ("TalkEsport India", "https://www.talkesport.com/feed/"),
        ("Google News India Creators/Drama", "https://news.google.com/rss/search?q=(BGMI+OR+%22BGMI+Air%22+OR+%22Free+Fire%22+OR+Raistar+OR+%22Aaryan+Kelvin%22+OR+S8UL+OR+GodLike+OR+Techno+Gamerz)+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("Google News Viral Gaming", "https://news.google.com/rss/search?q=(%22GTA+6%22+OR+%22Steam+sale%22+OR+%22Epic+Games+free%22+OR+%22Assassin%27s+Creed%22+OR+%22Dying+Light%22+OR+RDR2+OR+%22Witcher+4%22)+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
        ("IGN", "https://feeds.ign.com/ign/games-all"),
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
            tl = normalize_title(title)
            cand = {
                "source": label,
                "title": title,
                "detail": f"Source: {label}",
                "link": link,
                "hook": f"Trending gaming update: {title[:95]}",
            }
            if not title or tl in seen_titles or not is_mainstream(title) or is_news_seen(cand, seen):
                continue
            seen_titles.add(tl)
            picked.append(cand)
            if len(picked) >= max_items:
                return picked
    return picked


# ---------------------------------------------------------
# 2. YOUTUBE STATS + DELTA + LATEST 3 UPLOADS
# ---------------------------------------------------------
def fetch_youtube_stats(api_key: str, channel_id: str) -> tuple[list[str], dict | None]:
    if not api_key or not channel_id:
        return [], None
    u = (
        "https://www.googleapis.com/youtube/v3/channels"
        f"?part=snippet,statistics,contentDetails&id={urllib.parse.quote(channel_id)}"
        f"&key={urllib.parse.quote(api_key)}"
    )
    data = json.loads(http_get(u))
    items = data.get("items", [])
    if not items:
        return [], None
    ch = items[0]
    st = ch.get("statistics", {})
    subs = int(st.get("subscriberCount") or 0)
    views = int(st.get("viewCount") or 0)
    vids = int(st.get("videoCount") or 0)
    uploads_pl = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")

    prev = load_json(STATS_FILE, {})
    d_subs = subs - int(prev["subs"]) if "subs" in prev else None
    d_views = views - int(prev["views"]) if "views" in prev else None

    subs_delta = f" ({d_subs:+d})" if d_subs is not None else ""
    views_delta = f" ({d_views:+,d})" if d_views is not None else ""

    lines = [
        f"• <b>Subs:</b> {subs:,}{subs_delta} | <b>Total Views:</b> {views:,}{views_delta} | <b>Videos:</b> {vids}",
    ]

    # Latest 3 uploads performance
    latest_list: list[dict] = []
    if uploads_pl:
        u_pl = (
            "https://www.googleapis.com/youtube/v3/playlistItems"
            f"?part=contentDetails&playlistId={urllib.parse.quote(uploads_pl)}"
            f"&maxResults=3&key={urllib.parse.quote(api_key)}"
        )
        pl_data = json.loads(http_get(u_pl))
        vid_ids = [i["contentDetails"]["videoId"] for i in pl_data.get("items", []) if "contentDetails" in i]
        if vid_ids:
            u_v = (
                "https://www.googleapis.com/youtube/v3/videos"
                f"?part=snippet,statistics&id={','.join(vid_ids)}"
                f"&key={urllib.parse.quote(api_key)}"
            )
            v_data = json.loads(http_get(u_v))
            lines.append("• <b>Latest 3 Uploads:</b>")
            for v in v_data.get("items", []):
                vt = html.escape((v["snippet"].get("title") or "").strip()[:52])
                vs = v.get("statistics", {})
                vw = int(vs.get("viewCount") or 0)
                lk = int(vs.get("likeCount") or 0)
                cm = int(vs.get("commentCount") or 0)
                lines.append(f"  ↳ <i>{vt}</i> — {vw:,} views • {lk}👍 • {cm}💬")
                latest_list.append({"id": v["id"], "title": v["snippet"].get("title"), "views": vw, "likes": lk, "comments": cm})

    snapshot = {
        "updated_at_ist": datetime.now(IST).isoformat(),
        "channel_title": ch.get("snippet", {}).get("title"),
        "subs": subs,
        "views": views,
        "videos": vids,
        "latest_uploads": latest_list,
    }
    return lines, snapshot


# ---------------------------------------------------------
# 3. YOUTUBE NEW COMMENT ALERTS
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
        text = html.escape((sn.get("textDisplay") or "").replace("<br>", " ").strip()[:160])
        vid = sn.get("videoId", "")
        link = f"https://youtu.be/{vid}" if vid else ""
        alerts.append(f"• <b>{author}</b>: {text}" + (f" ({link})" if link else ""))
        seen.add(key)
        if len(alerts) >= 4:
            break
    return alerts


# ---------------------------------------------------------
# 4. OPTIONAL IG CREATOR VIRAL SPIKES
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
    for uname in [u.strip().lstrip("@") for u in usernames_csv.split(",") if u.strip()][:10]:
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
        scores = [int(m.get("like_count") or 0) + int(m.get("comments_count") or 0) * 3 for m in media]
        avg = sum(scores) / max(1, len(scores))
        for m, sc in zip(media[:4], scores[:4]):
            mid = m.get("id", "")
            key = f"ig_spike:{mid}"
            if not mid or key in seen or avg <= 0:
                continue
            if sc >= avg * spike_multiplier and sc >= 100:
                cap = html.escape((m.get("caption") or "Reel").replace("\n", " ").strip()[:100])
                link = html.escape(m.get("permalink") or "")
                alerts.append(f"• 🔥 <b>@{html.escape(uname)}</b> ({sc/avg:.1f}x spike): {cap}\n  🔗 {link}")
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
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_args()

    seen = set(load_json(SEEN_FILE, []))
    today = datetime.now(IST).strftime("%d %b %Y • %I:%M %p IST")

    # 1. Daily Gaming News (deduplicated persistently via seen_links.json!)
    items: list[dict] = []
    for fn in (fetch_epic_free_games, fetch_steam_freebies):
        try:
            for cand in fn():
                if not is_news_seen(cand, seen):
                    items.append(cand)
        except Exception as e:
            print(f"WARN {fn.__name__}: {e}")
    try:
        items.extend(fetch_twitter_gaming_news(seen, max_items=3))
    except Exception as e:
        print(f"WARN fetch_twitter_gaming_news: {e}")
    items.extend(fetch_rss_mainstream(seen, max_items=max(args.limit, 8)))
    # Final cross-source dedup by normalized title
    deduped: list[dict] = []
    run_titles: set[str] = set()
    for it in items:
        nt = normalize_title(it.get("title") or "")
        if nt and nt in run_titles:
            continue
        run_titles.add(nt)
        deduped.append(it)
        if len(deduped) >= args.limit:
            break
    items = deduped

    lines = [
        "🎮 <b>KAIROX TRIGGER — DAILY BRIEFING</b>",
        f"<i>{today}</i>",
        "",
    ]

    # 2. YouTube Stats & Latest 3 Uploads
    yt_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    yt_ch = os.environ.get("YOUTUBE_CHANNEL_ID", "").strip()
    yt_snapshot = None
    try:
        stat_lines, yt_snapshot = fetch_youtube_stats(yt_key, yt_ch)
        if stat_lines:
            lines.append("<b>📊 YOUTUBE CHANNEL STATS (@kairoxtriggerr)</b>")
            lines.extend(stat_lines)
            lines.append("")
    except Exception as e:
        print(f"WARN YouTube stats: {e}")

    # 3. Top Gaming News & Freebies
    lines.append("<b>📰 TOP GAMING NEWS &amp; FREEBIES</b>")
    for i, it in enumerate(items, start=1):
        lines.append(f"<b>{i}. {html.escape(it['title'])}</b>")
        lines.append(f"• {html.escape(it['detail'])}")
        lines.append(f"• 🎬 <i>Hook:</i> {html.escape(it['hook'])}")
        if it["link"]:
            lines.append(f"• 🔗 {html.escape(it['link'])}")
        lines.append("")

    # 4. YouTube New Comments
    try:
        yt_alerts = fetch_youtube_new_comments(yt_key, yt_ch, seen)
        if yt_alerts:
            lines.append("<b>💬 NEW YOUTUBE COMMENTS</b>")
            lines.extend(yt_alerts)
            lines.append("")
    except Exception as e:
        print(f"WARN YouTube comments: {e}")

    # 5. Optional IG Creator Spikes
    try:
        ig_alerts = fetch_ig_creator_spikes(
            os.environ.get("IG_USER_ID", "").strip(),
            os.environ.get("IG_ACCESS_TOKEN", "").strip(),
            os.environ.get("WATCH_IG_USERNAMES", "").strip(),
            seen,
        )
        if ig_alerts:
            lines.append("<b>🚀 CREATOR VIRAL REEL SPIKES</b>")
            lines.extend(ig_alerts)
            lines.append("")
    except Exception as e:
        print(f"WARN IG spikes: {e}")

    lines.append("Laptop par number (1–6) batao — us topic par Reel banayenge! 🔥")
    msg = "\n".join(lines)[:4000]

    # Save latest_news.json for Antigravity (no secrets!)
    save_json(LATEST_NEWS_FILE, {"generated_at_ist": today, "news": items, "youtube": yt_snapshot})

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        for it in items:
            mark_news_seen(it, seen)
        send_telegram(token, chat_id, msg)
        save_json(SEEN_FILE, sorted(seen)[-1200:])
        if yt_snapshot:
            save_json(STATS_FILE, yt_snapshot)
    else:
        print("DRY_RUN:")
        print(msg)


if __name__ == "__main__":
    main()
