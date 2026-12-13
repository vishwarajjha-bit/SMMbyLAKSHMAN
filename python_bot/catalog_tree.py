"""App-First 2-Level Service Classifier: Strict Word-Boundary Platform Matcher -> Sub-Service -> Packages."""

from __future__ import annotations

import re
from typing import Any

# Ordered Social Apps with display label, emoji key, and strict word-boundary regexes
# Note: Never match substring "insta" inside "instant", and never let "reel" steal Facebook/TikTok services!
APP_CATALOG: list[tuple[str, str, str, str]] = [
    ("telegram",  "Telegram",   "rocket",  r"\btelegram\b|\btg\b"),
    ("instagram", "Instagram",  "fire",    r"\binstagram\b|\binsta\b|\big\b|\bigtv\b"),
    ("youtube",   "YouTube",    "star",    r"\byoutube\b|\byt\b|\byou\s*tube\b"),
    ("facebook",  "Facebook",   "cart",    r"\bfacebook\b|\bfb\b"),
    ("tiktok",    "TikTok",     "diamond", r"\btiktok\b|\btik\s*tok\b"),
    ("whatsapp",  "WhatsApp",   "support", r"\bwhatsapp\b|\bwhats\s*app\b|\bwa\b"),
    ("twitter",   "Twitter / X","bolt",    r"\btwitter\b|\btweet\b|\bx\.com\b|\(x\)|\[x\]|\bx\s+(?:followers|likes|views|retweets|comments|reposts)\b"),
    ("snapchat",  "Snapchat",   "welcome", r"\bsnapchat\b|\bsnap\b"),
    ("threads",   "Threads",    "link",    r"\bthreads\b"),
    ("spotify",   "Spotify",    "trophy",  r"\bspotify\b"),
    ("discord",   "Discord",    "shield",  r"\bdiscord\b"),
    ("linkedin",  "LinkedIn",   "chart",   r"\blinkedin\b"),
    ("other",     "More Apps",  "crown",   r""),
]

_COMPILED_APPS: list[tuple[str, re.Pattern[str]]] = [
    (key, re.compile(pattern, re.IGNORECASE))
    for key, _lbl, _icon, pattern in APP_CATALOG
    if key != "other" and pattern
]
_RE_REEL_FALLBACK = re.compile(r"\breels?\b", re.IGNORECASE)
_RE_SHORTS_FALLBACK = re.compile(r"\bshorts\b", re.IGNORECASE)

# Sub-service types per App (ordered cleanly so buttons appear in logical order)
SUBSERVICE_RULES: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {
    "telegram": [
        ("members",    "Members & Subscribers", ("member", "subscriber", "channel", "group", "sub")),
        ("views",      "Post Views",            ("view", "impression", "auto view")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji", "like", "premium react")),
        ("story",      "Story Views & Likes",   ("story",)),
        ("bot_start",  "Bot Start & Activity",  ("bot", "start", "referral", "mini app", "tap")),
        ("comments",   "Comments & Poll Votes", ("comment", "vote", "poll")),
        ("shares",     "Shares & Boosts",       ("share", "boost", "forward")),
    ],
    "instagram": [
        ("followers",  "Followers",             ("follower", "follow")),
        ("likes",      "Likes",                 ("like",)),
        ("reel_views", "Reel & Video Views",    ("reel", "view", "igtv", "impression", "reach")),
        ("story",      "Story Views & Poll",    ("story",)),
        ("comments",   "Comments",              ("comment",)),
        ("shares",     "Shares, Saves & Repost",("share", "save", "repost", "channel")),
    ],
    "youtube": [
        ("subscribers","Subscribers",           ("subscriber", "sub")),
        ("views",      "Video & Shorts Views",  ("view", "short", "pmv")),
        ("likes",      "Likes",                 ("like",)),
        ("watchtime",  "Watchtime Hours",       ("watch", "hour", "monetiz")),
        ("live",       "Live Stream Views",     ("live", "concurrent")),
        ("comments",   "Comments & Shares",     ("comment", "share")),
    ],
    "facebook": [
        ("followers",  "Profile & Page Followers", ("follower", "follow")),
        ("page_likes", "Page & Post Likes",     ("like",)),
        ("views",      "Video & Reel Views",    ("view", "watch", "live", "reel")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji")),
        ("groups",     "Group Members",         ("group", "member")),
        ("shares",     "Shares & Comments",     ("share", "comment")),
    ],
    "tiktok": [
        ("views",      "Video Views",           ("view", "monetiz")),
        ("likes",      "Likes",                 ("like",)),
        ("followers",  "Followers",             ("follower", "follow")),
        ("live",       "Live Views & Likes",    ("live",)),
        ("engagement", "Comments, Saves & Share", ("comment", "save", "share")),
    ],
    "whatsapp": [
        ("members",    "Channel Members",       ("member", "follower", "subscriber")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji")),
    ],
    "twitter": [
        ("followers",  "Followers",             ("follower",)),
        ("views",      "Tweet Views & Reach",   ("view", "impression")),
        ("likes",      "Likes & Retweets",      ("like", "retweet", "repost", "comment")),
    ],
    "snapchat": [
        ("followers",  "Followers & Spotlight", ("follower", "sub", "spotlight")),
        ("views",      "Story Views & Likes",   ("view", "story", "like")),
    ],
    "threads": [
        ("followers",  "Followers",             ("follower", "follow")),
        ("engagement", "Likes, Reposts & Views",("like", "repost", "view", "comment")),
    ],
    "spotify": [
        ("plays",      "Plays & Streams",       ("play", "stream", "listener")),
        ("followers",  "Followers & Saves",     ("follower", "save", "playlist")),
    ],
    "discord": [
        ("members",    "Server Members",        ("member", "online", "offline", "boost")),
        ("activity",   "Reactions & Requests",  ("reaction", "friend", "request")),
    ],
    "linkedin": [
        ("followers",  "Followers & Connections", ("follower", "connection")),
        ("engagement", "Likes, Shares & Views", ("like", "share", "view", "comment")),
    ],
}


def _detect_app_strict(text: str) -> str | None:
    if not text:
        return None
    best_key: str | None = None
    best_pos: int = 10**9
    for key, pat in _COMPILED_APPS:
        m = pat.search(text)
        if m and m.start() < best_pos:
            best_pos = m.start()
            best_key = key
    return best_key


def classify_service(category: str, name: str) -> tuple[str, str]:
    """Return (app_key, sub_key) for any SMMVault service without cross-app leaks."""
    cat_str = (category or "").strip()
    name_str = (name or "").strip()
    # Pass 1: Platform in category wins (e.g. 'TikTok Followers | Instant' -> tiktok, 'Facebook Reels' -> facebook)
    app_key = _detect_app_strict(cat_str)
    # Pass 2: Fallback to service name if category had no platform keyword
    if not app_key:
        app_key = _detect_app_strict(name_str)
    # Pass 3: Safe format fallbacks only if no explicit platform matched anywhere
    blob = f"{cat_str} {name_str}".lower()
    if not app_key:
        if _RE_REEL_FALLBACK.search(blob):
            app_key = "instagram"
        elif _RE_SHORTS_FALLBACK.search(blob):
            app_key = "youtube"
        else:
            app_key = "other"

    rules = SUBSERVICE_RULES.get(app_key, [])
    for sub_key, _sub_label, sub_kws in rules:
        if any(kw in blob for kw in sub_kws):
            return app_key, sub_key

    return app_key, "general"


def get_app_meta(app_key: str) -> tuple[str, str]:
    for k, label, icon, _ in APP_CATALOG:
        if k == app_key:
            return label, icon
    return "More Apps", "crown"


def get_subservice_label(app_key: str, sub_key: str) -> str:
    if sub_key == "general":
        return "Other Services"
    for k, label, _ in SUBSERVICE_RULES.get(app_key, []):
        if k == sub_key:
            return label
    return sub_key.replace("_", " ").title()


def ordered_app_keys() -> list[str]:
    return [k for k, _, _, _ in APP_CATALOG]


def ordered_sub_keys(app_key: str) -> list[str]:
    return [k for k, _, _ in SUBSERVICE_RULES.get(app_key, [])] + ["general"]
