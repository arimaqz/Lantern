from urllib.parse import urlsplit


def source_type(adapter: str, original_url: str) -> str:
    host = (urlsplit(original_url).hostname or "").lower().removeprefix("www.")
    if adapter == "youtube" or host in {"youtube.com", "m.youtube.com", "music.youtube.com"}:
        return "youtube"
    if host in {"t.me", "telegram.me", "telegram.org"}:
        return "telegram"
    if host in {"x.com", "twitter.com", "mobile.twitter.com"}:
        return "x"
    return adapter if adapter in {"rss", "telegram", "x", "youtube"} else "other"
