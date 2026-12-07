from lantern.ai.prompts import PROMPTS


def test_daily_prompt_requires_cve_count_coverage():
    body = PROMPTS["daily"]["body"]
    assert "cve_count" in body
    assert "critical or high CVE that no report covers" not in body
    assert "cve_count is greater than 0" in body
    assert "exactly one point" in body
    assert "Do not split one product" in body


def test_same_product_cve_points_collapse_to_one():
    from lantern.services.daily import _merge_same_product_points

    members = []
    for offset, cve in enumerate(
        ("CVE-2026-132778", "CVE-2026-132779", "CVE-2026-132776"), start=8
    ):
        members.append(
            {
                "citation": str(offset),
                "evidence_id": f"ev{offset}",
                "kind": "cve",
                "cve_id": cve,
                "title": f"GPAC before 26.07.0 {cve}",
                "excerpt": f"GPAC before 26.07.0 contains {cve}.",
            }
        )
    points = [
        {
            "text": "GPAC before 26.07.0 contains uncontrolled recursion.",
            "evidence_ids": ["ev8"],
            "citation_ids": ["8"],
        },
        {
            "text": "GPAC before 26.07.0 contains use-after-free flaws.",
            "evidence_ids": ["ev9"],
            "citation_ids": ["9"],
        },
        {
            "text": "GPAC before 26.07.0 contains a NULL pointer dereference.",
            "evidence_ids": ["ev10"],
            "citation_ids": ["10"],
        },
    ]
    combined, spills, truncated = _merge_same_product_points(points, members)
    assert combined == 2
    assert spills == 0
    assert truncated is False
    assert len(points) == 1
    assert set(points[0]["evidence_ids"]) == {"ev8", "ev9", "ev10"}
    assert "uncontrolled recursion" in points[0]["text"]
    assert "NULL pointer" in points[0]["text"]


def test_same_product_merge_splits_citations_past_twenty():
    from lantern.services.daily import _merge_same_product_points

    members = []
    points = []
    for offset in range(1, 22):
        eid = f"ev{offset}"
        members.append(
            {
                "citation": str(offset),
                "evidence_id": eid,
                "kind": "cve",
                "cve_id": f"CVE-2026-{offset}",
                "title": f"GPAC before 26.07.0 CVE-{offset}",
                "excerpt": f"GPAC before 26.07.0 issue {offset}.",
            }
        )
        points.append(
            {
                "text": f"GPAC flaw {offset}.",
                "evidence_ids": [eid],
                "citation_ids": [str(offset)],
            }
        )
    combined, spills, truncated = _merge_same_product_points(points, members)
    assert combined == 20
    assert spills == 1
    assert truncated is False
    assert len(points) == 2
    cited = set(points[0]["evidence_ids"]) | set(points[1]["evidence_ids"])
    assert cited == {f"ev{i}" for i in range(1, 22)}
    assert len(points[0]["evidence_ids"]) == 20
    assert len(points[1]["evidence_ids"]) == 1


def test_same_product_merge_notes_truncated_prose():
    from lantern.services.daily import _ai_coverage, _merge_same_product_points

    members = [
        {
            "citation": "1",
            "evidence_id": "ev1",
            "kind": "cve",
            "cve_id": "CVE-2026-1",
            "title": "GPAC before 26.07.0 flaw",
            "excerpt": "GPAC before 26.07.0 flaw",
        },
        {
            "citation": "2",
            "evidence_id": "ev2",
            "kind": "cve",
            "cve_id": "CVE-2026-2",
            "title": "GPAC before 26.07.0 flaw",
            "excerpt": "GPAC before 26.07.0 flaw",
        },
    ]
    long = "word " * 1200
    points = [
        {"text": long, "evidence_ids": ["ev1"], "citation_ids": ["1"]},
        {"text": long, "evidence_ids": ["ev2"], "citation_ids": ["2"]},
    ]
    _, _, truncated = _merge_same_product_points(points, members)
    assert truncated is True
    coverage = _ai_coverage(
        "UTC",
        __import__("datetime").date.today(),
        False,
        0,
        2,
        False,
        False,
        merge_truncated=truncated,
    )
    assert "shortened" in coverage
    assert set(points[0]["evidence_ids"]) == {"ev1", "ev2"}


def test_omitted_cves_list_product_and_catalog_source():
    from lantern.services.daily import _cover_omitted_cves

    digest = [
        {
            "citation": "10",
            "evidence_id": "ev10",
            "kind": "cve",
            "cve_id": "CVE-2026-132773",
            "title": "GPAC before 26.07.0 buffer overflow",
            "excerpt": "GPAC before 26.07.0 allows overflow.",
            "severity": "high",
        },
        {
            "citation": "11",
            "evidence_id": "ev11",
            "kind": "cve",
            "cve_id": "CVE-VERIFY-0001",
            "title": "AcmeCorp before 9.0 flaw",
            "excerpt": "AcmeCorp before 9.0 is affected.",
            "severity": "medium",
        },
    ]
    points = [
        {
            "text": "A model-written report summary.",
            "evidence_ids": [],
            "source": "model",
        }
    ]
    added = _cover_omitted_cves(points, digest, digest)
    assert added == 2
    bullet = points[-1]["text"]
    assert "GPAC" in bullet
    assert "CVE-2026-132773" in bullet
    assert "AcmeCorp" in bullet
    assert points[-1]["source"] == "catalog"


def test_product_key_matches_opener_not_only_at_start():
    from lantern.services.daily import _product_key

    assert _product_key("", "NVD lists GPAC before 26.07.0 as affected.") == "gpac"


def test_split_unrelated_reports_keeps_cve_off_report_lines():
    from lantern.services.daily import _split_unrelated_merged_points

    reports = {
        "ev1": {"title": "Vendor A advisory", "excerpt": ""},
        "ev2": {"title": "Vendor B ransomware", "excerpt": ""},
    }
    members = [
        {
            "citation": "1",
            "evidence_id": "ev1",
            "kind": "report",
            "title": "Vendor A advisory",
        },
        {
            "citation": "2",
            "evidence_id": "ev2",
            "kind": "report",
            "title": "Vendor B ransomware",
        },
        {
            "citation": "3",
            "evidence_id": "ev3",
            "kind": "cve",
            "cve_id": "CVE-2026-0001",
            "title": "CVE-2026-0001",
        },
    ]
    points = [
        {
            "text": "Mixed unrelated coverage.",
            "evidence_ids": ["ev1", "ev2", "ev3"],
            "citation_ids": ["1", "2", "3"],
        }
    ]
    split = _split_unrelated_merged_points(points, reports, members)
    assert split == 2
    assert len(points) == 2
    for point in points:
        assert "ev3" not in (point.get("evidence_ids") or [])
