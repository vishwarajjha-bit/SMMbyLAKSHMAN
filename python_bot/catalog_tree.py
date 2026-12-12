"""App-First 2-Level Service Classifier: Social App -> Sub-Service Type -> Synced SMMVault Packages."""

from __future__ import annotations

from typing import Any

# Ordered Social Apps with display label, emoji key, and keyword matchers
APP_CATALOG: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("telegram",  "Telegram",   "bolt",    ("telegram", "tg ", "[tg]", "tg-", "tele ")),
    ("instagram", "Instagram",  "fire",    ("instagram", "insta", "ig ", "[ig]", "ig-", "igtv", "reel")),
    ("youtube",   "YouTube",    "star",    ("youtube", "yt ", "[yt]", "yt-", "shorts", "you tube")),
    ("facebook",  "Facebook",   "cart",    ("facebook", "fb ", "[fb]", "fb-")),
    ("tiktok",    "TikTok",     "fire",    ("tiktok", "tik tok")),
    ("whatsapp",  "WhatsApp",   "support", ("whatsapp", "wa ", "[wa]")),
    ("twitter",   "Twitter / X","bolt",    ("twitter", "tweet", "x.com", "(x)", "[x]", " x ")),
    ("snapchat",  "Snapchat",   "star",    ("snapchat", "snap")),
    ("threads",   "Threads",    "bolt",    ("threads",)),
    ("spotify",   "Spotify",    "star",    ("spotify",)),
    ("discord",   "Discord",    "support", ("discord",)),
    ("linkedin",  "LinkedIn",   "cart",    ("linkedin",)),
    ("other",     "More Apps",  "crown",   ()),
]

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


def classify_service(category: str, name: str) -> tuple[str, str]:
    """Return (app_key, sub_key) for any SMMVault service."""
    blob = f"{category} {name}".lower()
    app_key = "other"
    for key, _label, _icon, keywords in APP_CATALOG:
        if key == "other":
            continue
        if any(kw in blob for kw in keywords):
            app_key = key
            break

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
