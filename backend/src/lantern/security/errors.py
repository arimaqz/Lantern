"""Safe API error codes for policy and unexpected failures."""

import re

_POLICY_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def policy_code(exc: BaseException) -> str:
    raw = str(exc).strip()
    if _POLICY_CODE.fullmatch(raw):
        return raw
    return "unsafe_input"
