"""Watchlist rule normalization and deterministic matching (no I/O)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, cast

from lantern.domain.content import PolicyError
from lantern.domain.cve import normalize_cve_id

RuleType = Literal["cve_id", "vendor", "product", "keyword"]

_RULE_TYPES = frozenset({"cve_id", "vendor", "product", "keyword"})
_KEYWORD_MAX = 200


@dataclass(frozen=True)
class NormalizedRule:
    rule_type: RuleType
    value: str


def normalize_rule(rule_type: str, value: str) -> NormalizedRule:
    if rule_type not in _RULE_TYPES:
        raise PolicyError("invalid_watchlist_rule_type")
    cleaned = " ".join(str(value).split()).strip()
    if not cleaned:
        raise PolicyError("invalid_watchlist_rule_value")
    if rule_type == "cve_id":
        return NormalizedRule("cve_id", normalize_cve_id(cleaned))
    if rule_type in {"vendor", "product"}:
        folded = cleaned.casefold()
        if len(folded) > 500:
            raise PolicyError("invalid_watchlist_rule_value")
        return NormalizedRule(cast(RuleType, rule_type), folded)
    if len(cleaned) > _KEYWORD_MAX:
        raise PolicyError("invalid_watchlist_rule_value")
    return NormalizedRule("keyword", cleaned.casefold())


def rule_dedupe_key(rule: NormalizedRule) -> str:
    return f"{rule.rule_type}:{rule.value}"


def match_keyword(haystack: str, keyword: str) -> bool:
    if not haystack or not keyword:
        return False
    return keyword in haystack.casefold()


def inbox_dedupe_key_cve(cve_id: str) -> str:
    return f"cve:{normalize_cve_id(cve_id)}"


def inbox_dedupe_key_item(item_id: str) -> str:
    return f"item:{item_id}"


_CVE_IN_TEXT = re.compile(r"CVE-\d{4}-\d{4,}", re.I)
