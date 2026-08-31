"""Company filing published.

Fires on any accession number the previous scan had not seen.  EDGAR assigns
accession numbers, so they are a stable identity that needs no interpretation —
which makes "new filing" an exact set difference rather than a date heuristic.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from agent_runtime.detector.detectors.base import DetectionOutcome
from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.providers.edgar import SOURCE, Filing

DETECTOR_NAME = EventKind.FILING_PUBLISHED.value
# Accession numbers retained per company.  Comfortably more than one feed page,
# so a filing cannot age out of the cursor and be re-detected as new.
_MAX_REMEMBERED_ACCESSIONS = 200

# An 8-K exists *because* something happened, which makes it the most
# informative of the three; periodic reports are scheduled and less surprising.
_FORM_SEVERITY: dict[str, float] = {"8-K": 0.7, "10-K": 0.6, "10-Q": 0.5}
_DEFAULT_FORM_SEVERITY = 0.3


def detect_filing_published(
    symbol: str,
    filings: Sequence[Filing],
    cursor: dict | None,
    observed_at: datetime,
) -> DetectionOutcome:
    """Fire once per filing not present in the previous cursor."""
    accessions = [filing.accession_number for filing in filings]

    if cursor is None:
        return DetectionOutcome(
            cursor={"seen": accessions[:_MAX_REMEMBERED_ACCESSIONS]},
            cold_start=True,
        )

    seen = set(cursor.get("seen") or ())
    new_filings = [f for f in filings if f.accession_number not in seen]

    # Keep this scan's page first, then whatever older entries still fit.
    retained = accessions + [a for a in (cursor.get("seen") or ()) if a not in set(accessions)]
    new_cursor = {"seen": retained[:_MAX_REMEMBERED_ACCESSIONS]}
    if not new_filings:
        return DetectionOutcome(cursor=new_cursor)

    events = tuple(
        DetectedEvent(
            event_id=f"{DETECTOR_NAME}:{symbol}:{filing.accession_number}",
            kind=EventKind.FILING_PUBLISHED,
            symbol=symbol,
            observed_at=observed_at,
            event_date=filing.filing_date,
            severity=_FORM_SEVERITY.get(filing.form, _DEFAULT_FORM_SEVERITY),
            headline=(
                f"{symbol} filed a {filing.form} on "
                f"{filing.filing_date.isoformat()}"
                + (f" (items {', '.join(filing.items)})" if filing.items else "")
                + "."
            ),
            data={
                "form": filing.form,
                "accession_number": filing.accession_number,
                "filing_date": filing.filing_date.isoformat(),
                "report_date": (
                    filing.report_date.isoformat() if filing.report_date else None
                ),
                "acceptance_datetime": filing.acceptance_datetime,
                "items": list(filing.items),
                "primary_document_url": filing.url,
            },
            source=SOURCE,
        )
        for filing in new_filings
    )
    return DetectionOutcome(events=events, cursor=new_cursor)
