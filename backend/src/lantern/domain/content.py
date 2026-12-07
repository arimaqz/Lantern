import hashlib
import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit


class PolicyError(ValueError):
    pass


_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")
_SITE_LOCAL = ipaddress.IPv6Network("fec0::/10")
_IPV6_SITE_3FFE = ipaddress.IPv6Network("3ffe::/16")


def is_public_target(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if addr.is_multicast or getattr(addr, "ipv4_mapped", None):
        return False
    if not addr.is_global:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        if addr in _NAT64 or addr in _SITE_LOCAL or addr in _IPV6_SITE_3FFE:
            return False
    return True


def public_url(value: str) -> str:
    if (
        len(value) > 2048
        or any(ord(c) < 33 for c in value)
        or "\\" in value
        or "%" in urlsplit(value).netloc
    ):
        raise PolicyError("unsafe_url")
    try:
        p = urlsplit(value)
        host = p.hostname or ""
        if p.scheme not in {"http", "https"} or not host or p.username or p.password:
            raise PolicyError("unsafe_url")
        if p.port not in {None, 80 if p.scheme == "http" else 443}:
            raise PolicyError("unsafe_port")
        host = host.encode("idna").decode("ascii").lower()
        if (
            host.endswith(".")
            or host == "localhost"
            or host.endswith((".localhost", ".local", ".internal"))
        ):
            raise PolicyError("unsafe_host")
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            # inet_aton-style numeric addresses and single-label service names are forbidden.
            if "." not in host or re.fullmatch(r"[0-9a-fx.]+", host, re.I):
                raise PolicyError("unsafe_host") from None
        else:
            if not is_public_target(addr):
                raise PolicyError("unsafe_address")
        if any(c in f"{p.path}{p.query}" for c in "<>\"'"):
            raise PolicyError("unsafe_url")
        netloc = f"[{host}]" if ":" in host else host
        return urlunsplit((p.scheme, netloc, p.path or "/", p.query, ""))
    except (ValueError, UnicodeError) as exc:
        if isinstance(exc, PolicyError):
            raise
        raise PolicyError("unsafe_url") from None


class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "object"}:
            self.hidden += 1
        if tag in {"p", "br", "div", "li", "h1", "h2"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "iframe", "object"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean_text(value: str, limit: int = 50000) -> str:
    parser = TextOnly()
    parser.feed(value[:200000])
    return re.sub(r"[ \t]+", " ", "".join(parser.parts)).strip()[:limit]


def fingerprint(title: str, text: str) -> str:
    return hashlib.sha256((title + "\n" + text).encode()).hexdigest()


@dataclass(frozen=True)
class Entry:
    key: str
    url: str
    title: str
    text: str
    published: datetime | None
