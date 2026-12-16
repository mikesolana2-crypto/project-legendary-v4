"""Strict validation for externally supplied fixture records.

This checks record completeness and provenance metadata; it does not prove
that a source is truthful. A human/provider-specific verifier must establish
that the source is authoritative before setting verification_status=verified.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse


REQUIRED = (
    "id", "competition", "home_team", "away_team", "kickoff_utc",
    "source_name", "source_url", "retrieved_at_utc",
)


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def verify_fixture_record(record: dict) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for field in REQUIRED:
        if not str(record.get(field, "")).strip():
            errors.append(f"missing_{field}")

    if errors:
        return False, errors

    if record["home_team"].strip().casefold() == record["away_team"].strip().casefold():
        errors.append("same_home_and_away_team")

    for field in ("kickoff_utc", "retrieved_at_utc"):
        try:
            parse_utc(record[field])
        except (TypeError, ValueError):
            errors.append(f"invalid_{field}")

    parsed_url = urlparse(record["source_url"])
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        errors.append("source_url_must_be_https")

    if record.get("verification_status") != "verified":
        errors.append("fixture_not_marked_verified")

    return not errors, errors
