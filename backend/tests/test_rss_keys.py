from lantern.ingestion.rss import entry_key


def test_entry_key_relative_guid_unchanged():
    assert entry_key("report-1", "https://example.org/report-1") == "report-1"


def test_entry_key_id_reuse_attack_still_uses_guid():
    assert entry_key("report-1", "https://example.org/other-report") == "report-1"


def test_entry_key_prefers_link_when_publisher_reuses_absolute_guid():
    guid = "https://projectzero.google/2026/02/windows-administrator-protection"
    url = "https://projectzero.google/2026/02/gphfh-deep-dive.html"
    assert entry_key(guid, url) == url


def test_entry_key_expands_abbreviated_permalink():
    guid = "https://projectzero.google/2026/02/windows-administrator-protection"
    url = "https://projectzero.google/2026/02/windows-administrator-protection.html"
    assert entry_key(guid, url) == url
