"""Review references remain local until a separately governed review surface is configured."""
from __future__ import annotations
import re

# Store IDs are UUID based (normally job-<uuid>); safe slugs exclude dots and percent encoding.
_SAFE_JOB_ID = re.compile(r"^(?:job-)?[A-Za-z0-9](?:[A-Za-z0-9_-]{1,126})$")

def review_reference(job_id: object) -> str | None:
    """Return a local relative reference only for a non-path, non-dot safe identifier."""
    value = str(job_id)
    if not _SAFE_JOB_ID.fullmatch(value) or "." in value or "%" in value:
        return None
    return "reviews/jobs/" + value
