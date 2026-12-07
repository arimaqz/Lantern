"""Extra intelligence feeds for CVE “in the news” (merged into the source catalog)."""

from lantern.domain.default_sources import DefaultSource

CVE_NEWS_CATALOG_VERSION = 4

# High-signal advisory and vuln telemetry feeds (URLs unique vs DEFAULT_SOURCES).
CVE_NEWS_SOURCES: tuple[DefaultSource, ...] = (
    {
        "name": "CISA Cybersecurity Advisories",
        "adapter_type": "rss",
        "url": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
    },
    {
        "name": "CISA ICS Advisories",
        "adapter_type": "rss",
        "url": "https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml",
    },
    {
        "name": "Ubuntu Security Notices",
        "adapter_type": "rss",
        "url": "https://ubuntu.com/security/notices/rss.xml",
    },
    {
        "name": "Google Threat Intelligence",
        "adapter_type": "rss",
        "url": "https://cloudblog.withgoogle.com/topics/threat-intelligence/rss/",
    },
    {
        "name": "Google Chrome Releases (security)",
        "adapter_type": "rss",
        "url": "https://chromereleases.googleblog.com/feeds/posts/default/-/security",
    },
    {
        "name": "Zero Day Initiative",
        "adapter_type": "rss",
        "url": "https://www.zerodayinitiative.com/blog/rss",
    },
)
