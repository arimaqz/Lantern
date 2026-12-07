"""Default intelligence sources (ThreatWatch-native RSS + vx social baseline)."""

from typing import Literal, TypedDict


class DefaultSource(TypedDict):
    name: str
    adapter_type: Literal["rss", "telegram", "x", "youtube"]
    url: str


# Native RSS verified against Lantern fetch/parse (ThreatWatch feeds_native.yaml, 2026-11-03).
# Telegram/X from vx ThreatIntelligenceDiscordBot baseline.
DEFAULT_SOURCES: tuple[DefaultSource, ...] = (
    {
        "name": "NCSC Netherlands Advisories",
        "adapter_type": "rss",
        "url": "https://advisories.ncsc.nl/rss/advisories",
    },
    {
        "name": "AWS Security Blog",
        "adapter_type": "rss",
        "url": "https://aws.amazon.com/blogs/security/feed/",
    },
    {
        "name": "AWS Security Bulletins",
        "adapter_type": "rss",
        "url": "https://aws.amazon.com/security/security-bulletins/rss/feed/",
    },
    {
        "name": "Cloudflare Security Blog",
        "adapter_type": "rss",
        "url": "https://blog.cloudflare.com/tag/security/rss/",
    },
    {"name": "Qualys Blog", "adapter_type": "rss", "url": "https://blog.qualys.com/feed"},
    {"name": "Sucuri Blog", "adapter_type": "rss", "url": "https://blog.sucuri.net/feed/"},
    {
        "name": "Talos Intelligence",
        "adapter_type": "rss",
        "url": "https://blog.talosintelligence.com/rss/",
    },
    {
        "name": "VirusTotal Blog",
        "adapter_type": "rss",
        "url": "https://blog.virustotal.com/feeds/posts/default",
    },
    {
        "name": "CERT-EU Advisories",
        "adapter_type": "rss",
        "url": "https://cert.europa.eu/publications/security-advisories-rss",
    },
    {
        "name": "CERT-EU Threat Intelligence",
        "adapter_type": "rss",
        "url": "https://cert.europa.eu/publications/threat-intelligence-rss",
    },
    {"name": "CERT-UA", "adapter_type": "rss", "url": "https://cert.gov.ua/api/articles/rss"},
    {"name": "Citizen Lab", "adapter_type": "rss", "url": "https://citizenlab.ca/feed/"},
    {
        "name": "Google Threat Intelligence",
        "adapter_type": "rss",
        "url": "https://cloudblog.withgoogle.com/topics/threat-intelligence/rss/",
    },
    {"name": "CyberScoop", "adapter_type": "rss", "url": "https://cyberscoop.com/feed/"},
    {"name": "Cyble Blog", "adapter_type": "rss", "url": "https://cyble.com/blog/feed/"},
    {"name": "Dark Web Informer", "adapter_type": "rss", "url": "https://darkwebinformer.com/rss/"},
    {"name": "DataBreaches.net", "adapter_type": "rss", "url": "https://databreaches.net/feed/"},
    {
        "name": "Trend Micro Research",
        "adapter_type": "rss",
        "url": "https://feeds.feedburner.com/TrendMicroResearch",
    },
    {
        "name": "The Hacker News",
        "adapter_type": "rss",
        "url": "https://feeds.feedburner.com/TheHackersNews",
    },
    {"name": "Flashpoint Blog", "adapter_type": "rss", "url": "https://flashpoint.io/blog/feed/"},
    {
        "name": "GitHub Security Blog",
        "adapter_type": "rss",
        "url": "https://github.blog/tag/security/feed/",
    },
    {"name": "SANS ISC", "adapter_type": "rss", "url": "https://isc.sans.edu/rssfeed.xml"},
    {
        "name": "Krebs on Security",
        "adapter_type": "rss",
        "url": "https://krebsonsecurity.com/feed/",
    },
    {
        "name": "Orca Security Blog",
        "adapter_type": "rss",
        "url": "https://orca.security/resources/blog/feed/",
    },
    {
        "name": "Google Project Zero",
        "adapter_type": "rss",
        "url": "https://projectzero.google/feed.xml",
    },
    {
        "name": "Check Point Research",
        "adapter_type": "rss",
        "url": "https://research.checkpoint.com/feed/",
    },
    {
        "name": "Cisco PSIRT Advisories",
        "adapter_type": "rss",
        "url": "https://sec.cloudapps.cisco.com/security/center/psirtrss20/CiscoSecurityAdvisory.xml",
    },
    {"name": "Securelist", "adapter_type": "rss", "url": "https://securelist.com/feed/"},
    {"name": "Security Affairs", "adapter_type": "rss", "url": "https://securityaffairs.com/feed"},
    {"name": "SOCRadar Blog", "adapter_type": "rss", "url": "https://socradar.io/feed/"},
    {"name": "The Record", "adapter_type": "rss", "url": "https://therecord.media/feed"},
    {"name": "Unit 42", "adapter_type": "rss", "url": "https://unit42.paloaltonetworks.com/feed/"},
    {
        "name": "BleepingComputer",
        "adapter_type": "rss",
        "url": "https://www.bleepingcomputer.com/feed/",
    },
    {"name": "CERT Polska", "adapter_type": "rss", "url": "https://www.cert.pl/en/feed"},
    {"name": "CERT-SE", "adapter_type": "rss", "url": "https://www.cert.se/feed/rss.xml"},
    {"name": "CERT-FR (ANSSI)", "adapter_type": "rss", "url": "https://www.cert.ssi.gouv.fr/feed/"},
    {
        "name": "CrowdStrike Blog",
        "adapter_type": "rss",
        "url": "https://www.crowdstrike.com/blog/feed/",
    },
    {"name": "Dark Reading", "adapter_type": "rss", "url": "https://www.darkreading.com/rss.xml"},
    {
        "name": "GreyNoise Blog",
        "adapter_type": "rss",
        "url": "https://www.greynoise.io/blog/rss.xml",
    },
    {"name": "Intel 471 Blog", "adapter_type": "rss", "url": "https://www.intel471.com/blog/feed"},
    {
        "name": "Infosecurity Magazine",
        "adapter_type": "rss",
        "url": "https://www.infosecurity-magazine.com/rss/news/",
    },
    {
        "name": "Ivanti Security Blog",
        "adapter_type": "rss",
        "url": "https://www.ivanti.com/blog/topics/security/rss",
    },
    {
        "name": "Malwarebytes Blog",
        "adapter_type": "rss",
        "url": "https://www.malwarebytes.com/blog/feed",
    },
    {
        "name": "Microsoft Security Blog",
        "adapter_type": "rss",
        "url": "https://www.microsoft.com/en-us/security/blog/feed/",
    },
    {
        "name": "UK NCSC (all feeds)",
        "adapter_type": "rss",
        "url": "https://www.ncsc.gov.uk/api/1/services/v1/all-rss-feed.xml",
    },
    {"name": "Netskope Blog", "adapter_type": "rss", "url": "https://www.netskope.com/feed"},
    {
        "name": "Recorded Future",
        "adapter_type": "rss",
        "url": "https://www.recordedfuture.com/feed",
    },
    {
        "name": "ReversingLabs Blog",
        "adapter_type": "rss",
        "url": "https://www.reversinglabs.com/blog/rss.xml",
    },
    {"name": "Tenable Blog", "adapter_type": "rss", "url": "https://www.tenable.com/blog/feed"},
    {"name": "Varonis Blog", "adapter_type": "rss", "url": "https://www.varonis.com/blog/rss.xml"},
    {"name": "Volexity Blog", "adapter_type": "rss", "url": "https://www.volexity.com/feed/"},
    {
        "name": "We Live Security",
        "adapter_type": "rss",
        "url": "https://www.welivesecurity.com/en/rss/feed/",
    },
    {
        "name": "Wordfence Blog",
        "adapter_type": "rss",
        "url": "https://www.wordfence.com/blog/feed/",
    },
    {
        "name": "JPCERT/CC English",
        "adapter_type": "rss",
        "url": "https://www.jpcert.or.jp/english/rss/jpcert-en.rdf",
    },
    {
        "name": "Canadian Centre for Cyber Security",
        "adapter_type": "rss",
        "url": "https://www.cyber.gc.ca/api/cccs/rss/v1/get?feed=alerts_advisories&lang=en",
    },
    {
        "name": "Red Hat Product Security",
        "adapter_type": "rss",
        "url": "https://www.redhat.com/en/rss/blog/channel/security",
    },
    {
        "name": "Microsoft MSRC",
        "adapter_type": "rss",
        "url": "https://api.msrc.microsoft.com/update-guide/rss",
    },
    {
        "name": "Debian Security Advisories",
        "adapter_type": "rss",
        "url": "https://www.debian.org/security/dsa?format=rss",
    },
    {
        "name": "Rapid7 Blog",
        "adapter_type": "rss",
        "url": "https://www.rapid7.com/blog/rss/",
    },
    {
        "name": "SentinelOne Blog",
        "adapter_type": "rss",
        "url": "https://www.sentinelone.com/feed/",
    },
    {
        "name": "Fortinet Threat Research",
        "adapter_type": "rss",
        "url": "https://feeds.fortinet.com/fortinet/blog/threat-research",
    },
    {
        "name": "The DFIR Report",
        "adapter_type": "rss",
        "url": "https://thedfirreport.com/feed/",
    },
    {
        "name": "Huntress Blog",
        "adapter_type": "rss",
        "url": "https://www.huntress.com/blog/rss.xml",
    },
    {
        "name": "Sekoia.io Blog",
        "adapter_type": "rss",
        "url": "https://blog.sekoia.io/feed/",
    },
    {
        "name": "Proofpoint Threat Insight",
        "adapter_type": "rss",
        "url": "https://www.proofpoint.com/us/rss.xml",
    },
    {"name": "vx-underground on X", "adapter_type": "x", "url": "@vxunderground"},
    {"name": "CISA Cyber on X", "adapter_type": "x", "url": "@CISACyber"},
    {
        "name": "Microsoft Security Intelligence on X",
        "adapter_type": "x",
        "url": "@MsftSecIntel",
    },
    {"name": "The Hacker News on X", "adapter_type": "x", "url": "@TheHackersNews"},
    {"name": "MalwareHunterTeam on X", "adapter_type": "x", "url": "@malwrhunterteam"},
    {"name": "BleepingComputer on X", "adapter_type": "x", "url": "@campuscodi"},
    {"name": "Rapid7 on X", "adapter_type": "x", "url": "@Rapid7"},
    {"name": "UK NCSC on X", "adapter_type": "x", "url": "@NCSC"},
    {"name": "ENISA on X", "adapter_type": "x", "url": "@ENISA_EU"},
    {"name": "vx-underground Telegram", "adapter_type": "telegram", "url": "@vxunderground"},
    {"name": "InfoSec NEWS Telegram", "adapter_type": "telegram", "url": "@defcon_news"},
    {"name": "Cyber Detective Telegram", "adapter_type": "telegram", "url": "@cybdetective"},
    {
        "name": "Blue Team Alerts Telegram",
        "adapter_type": "telegram",
        "url": "@blueteamalerts",
    },
    {"name": "PT SWARM Telegram", "adapter_type": "telegram", "url": "@ptswarm"},
    {"name": "Cyber Monitum Telegram", "adapter_type": "telegram", "url": "@CyberMonitum"},
    {
        "name": "Threat Hunting DFIR Telegram",
        "adapter_type": "telegram",
        "url": "@DFIRHunting",
    },
    {"name": "Malpedia Telegram", "adapter_type": "telegram", "url": "@malpedia"},
    {"name": "Breached Forums Telegram", "adapter_type": "telegram", "url": "@breached_co"},
    {"name": "Sharp Boys Telegram", "adapter_type": "telegram", "url": "@sharpboys_3"},
    {"name": "Tommy Flounder Telegram", "adapter_type": "telegram", "url": "@floundertech"},
    {"name": "ZeroDayToday Telegram", "adapter_type": "telegram", "url": "@LearnExploit"},
    {"name": "CPartisan Telegram", "adapter_type": "telegram", "url": "@cpartisans"},
    {"name": "Snatch Team Telegram", "adapter_type": "telegram", "url": "@snatch_news"},
    {"name": "Ralf Hacker Telegram", "adapter_type": "telegram", "url": "@RalfHackerChannel"},
    {"name": "RuHeight Telegram", "adapter_type": "telegram", "url": "@ruheight"},
    {"name": "R0 Crew Telegram", "adapter_type": "telegram", "url": "@R0_Crew"},
)

SUGGESTED_SOURCES: tuple[DefaultSource, ...] = (
    {
        "name": "LiveOverflow",
        "adapter_type": "youtube",
        "url": "https://www.youtube.com/channel/UClcE-kVhqyiHCcjYwcpfj9w",
    },
    {
        "name": "John Hammond",
        "adapter_type": "youtube",
        "url": "https://www.youtube.com/channel/UCVeW9qkBjo3zosnqUbG7CFw",
    },
    {
        "name": "IppSec",
        "adapter_type": "youtube",
        "url": "https://www.youtube.com/channel/UCa6eh7gCkpPo5XXUDfygQQA",
    },
    {
        "name": "PwnFunction",
        "adapter_type": "youtube",
        "url": "https://www.youtube.com/channel/UCW6MNdOsqv2E9AjQkv9we7A",
    },
    {
        "name": "Black Hills Information Security",
        "adapter_type": "youtube",
        "url": "https://www.youtube.com/channel/UCJ2U9Dq9NckqHMbcUupgF0A",
    },
)

CATALOG_VERSION = 11
