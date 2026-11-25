"""Extract the rate decision from a statement body and classify it.

Decision sentences follow a stable pattern across eras:
"decided to maintain/raise/lower the target range for the federal funds
rate at X to Y percent" (older statements name a single target rate).
"""

from __future__ import annotations

import re
from typing import Any

RANGE_RE = re.compile(
    r"decided(?:\s+today)?\s+to (maintain|raise|lower|keep) the target range for the "
    r"federal funds rate(?:\s+by\s+[\d/]+ percentage points?)?(?: at| to)?\s*([^%]*?)\s*percent",
    re.IGNORECASE,
)
# 2015-era hold: "reaffirmed its view that the current 0 to 1/4 percent target
# range ... remains appropriate".
REAFFIRM_RE = re.compile(
    r"reaffirmed its view that the current ([^%]*?)\s*percent target range",
    re.IGNORECASE,
)


def parse_decision(body: str) -> dict[str, Any]:
    m = RANGE_RE.search(body)
    if m:
        action = m.group(1).lower()
        return {
            "decision": {"maintain": "hold", "keep": "hold", "raise": "hike", "lower": "cut"}[action],
            "target_range_text": m.group(2).strip().lstrip(",").strip(),
        }
    m = REAFFIRM_RE.search(body)
    if m:
        return {"decision": "hold", "target_range_text": m.group(1).strip(),
                "phrasing": "reaffirmed-range (2015 era)"}
    return {"decision": "unknown"}
