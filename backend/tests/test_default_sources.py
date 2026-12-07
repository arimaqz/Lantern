from lantern.domain.default_sources import CATALOG_VERSION, DEFAULT_SOURCES, SUGGESTED_SOURCES
from lantern.domain.social import normalize_source

_GAP_LIST_RSS_NAMES = {
    "JPCERT/CC English",
    "Canadian Centre for Cyber Security",
    "Red Hat Product Security",
    "Microsoft MSRC",
    "Debian Security Advisories",
    "Rapid7 Blog",
    "SentinelOne Blog",
    "Fortinet Threat Research",
    "The DFIR Report",
    "Huntress Blog",
    "Sekoia.io Blog",
    "Proofpoint Threat Insight",
}

_GAP_LIST_SUGGESTED_YOUTUBE = {
    "IppSec",
    "PwnFunction",
    "Black Hills Information Security",
}

_SOCIAL_GAP_NAMES = {
    "InfoSec NEWS Telegram",
    "Cyber Detective Telegram",
    "Blue Team Alerts Telegram",
    "PT SWARM Telegram",
    "Cyber Monitum Telegram",
    "Threat Hunting DFIR Telegram",
    "CISA Cyber on X",
    "Microsoft Security Intelligence on X",
    "The Hacker News on X",
    "MalwareHunterTeam on X",
    "BleepingComputer on X",
    "Rapid7 on X",
    "UK NCSC on X",
    "ENISA on X",
}


def test_default_catalog_version_bumped():
    assert CATALOG_VERSION == 11


def test_gap_list_rss_in_default_catalog():
    names = {entry["name"] for entry in DEFAULT_SOURCES}
    assert _GAP_LIST_RSS_NAMES <= names
    assert not any(entry["adapter_type"] == "youtube" for entry in DEFAULT_SOURCES)


def test_gap_list_youtube_in_suggestions():
    names = {entry["name"] for entry in SUGGESTED_SOURCES}
    assert _GAP_LIST_SUGGESTED_YOUTUBE <= names
    assert {"LiveOverflow", "John Hammond"} <= names


def test_social_gap_accounts_in_default_catalog():
    names = {entry["name"] for entry in DEFAULT_SOURCES}
    assert _SOCIAL_GAP_NAMES <= names


def test_default_catalog_normalizes():
    assert len(DEFAULT_SOURCES) >= 91
    urls: set[str] = set()
    for entry in DEFAULT_SOURCES:
        url = normalize_source(entry["adapter_type"], entry["url"])
        assert url not in urls
        urls.add(url)
