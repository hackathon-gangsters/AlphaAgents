"""SEC EDGAR submissions feed for the filing detector.

EDGAR is the strongest of the four sources: official, free, keyless, and
near-real-time — an 8-K exists precisely because something happened.

The SEC requires a descriptive ``User-Agent`` on every request and blocks
traffic without one, so an unset ``SEC_USER_AGENT`` fails loudly here rather
than sending anonymous requests at sec.gov.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta

import httpx

from agent_runtime.detector.config import SEC_USER_AGENT

logger = logging.getLogger(__name__)

SOURCE = "SEC EDGAR"
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
_ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
_TIMEOUT_SECONDS = 20.0
# Filings older than this are ignored.  Detection is about what just changed,
# and the horizon keeps both the feed scan and the stored cursor bounded.
_DEFAULT_MAX_AGE_DAYS = 90

# The ticker->CIK map is a few hundred KB and changes rarely.  Cache it for the
# process lifetime, keyed by day so a long-lived container still refreshes.
_ticker_map_cache: tuple[date, dict[str, str]] | None = None


class MissingUserAgentError(RuntimeError):
    """Raised when SEC_USER_AGENT is not configured."""


def _headers() -> dict[str, str]:
    if not SEC_USER_AGENT:
        raise MissingUserAgentError(
            "SEC_USER_AGENT is not set. The SEC requires a descriptive "
            "User-Agent (e.g. 'AlphaAgents/0.1 you@example.com') and blocks "
            "requests without one."
        )
    return {"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}


@dataclass(frozen=True)
class Filing:
    """One filing from a company's submissions feed."""

    accession_number: str  # the stable identity EDGAR assigns
    form: str
    filing_date: date
    report_date: date | None
    acceptance_datetime: str | None
    primary_document: str
    items: tuple[str, ...]  # 8-K item numbers, e.g. ("2.02", "9.01")
    url: str


def _parse_date(value: object) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def resolve_cik(symbol: str) -> str | None:
    """Look up a symbol's zero-padded 10-digit CIK, or ``None`` if unknown."""
    global _ticker_map_cache
    today = date.today()
    if _ticker_map_cache is None or _ticker_map_cache[0] != today:
        try:
            response = httpx.get(
                _TICKER_MAP_URL, headers=_headers(), timeout=_TIMEOUT_SECONDS
            )
            response.raise_for_status()
            mapping = {
                str(row["ticker"]).upper(): str(row["cik_str"]).zfill(10)
                for row in response.json().values()
            }
            _ticker_map_cache = (today, mapping)
        except Exception as exc:  # noqa: BLE001 - fall back to a pinned cik
            logger.warning("SEC ticker map unavailable (%s)", exc)
            return None
    return _ticker_map_cache[1].get(symbol.strip().upper())


def fetch_filings(
    cik: str,
    *,
    forms: frozenset[str],
    limit: int = 40,
    max_age_days: int = _DEFAULT_MAX_AGE_DAYS,
) -> tuple[tuple[Filing, ...], str | None]:
    """Fetch a company's recent filings of the requested ``forms``.

    ``limit`` bounds *matching* filings, not feed entries scanned.  That
    distinction matters: a prolific filer like JPM puts thousands of structured-
    note prospectuses ahead of its most recent 8-K, so a window over raw feed
    entries would never reach one.  The whole feed is downloaded either way, so
    scanning all of it in memory costs nothing.

    Args:
        cik: Central Index Key; zero-padded internally.
        forms: form types to keep, e.g. ``{"8-K", "10-Q", "10-K"}``.
        limit: maximum matching filings to return.
        max_age_days: ignore filings older than this.  The feed is sorted
            newest-first, so this also bounds how much of it is scanned.

    Returns:
        ``(filings, error)`` — newest-first, or an empty tuple and a message.
    """
    padded = str(cik).strip().zfill(10)
    try:
        response = httpx.get(
            _SUBMISSIONS_URL.format(cik=padded),
            headers=_headers(),
            timeout=_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except MissingUserAgentError as exc:
        return (), str(exc)
    except Exception as exc:  # noqa: BLE001 - a provider outage is not a bug
        return (), f"EDGAR request failed: {type(exc).__name__}: {exc}"

    # `filings.recent` is column-oriented: parallel arrays sharing one index.
    recent = (payload.get("filings") or {}).get("recent") or {}
    accessions = recent.get("accessionNumber") or []
    if not accessions:
        return (), "EDGAR returned no recent filings"

    wanted = {form.upper() for form in forms}
    numeric_cik = str(int(padded))
    horizon = date.today() - timedelta(days=max_age_days)

    # Hoist the parallel columns once rather than per entry.
    def column(name: str) -> list:
        return recent.get(name) or []

    form_column = column("form")
    filing_date_column = column("filingDate")
    report_date_column = column("reportDate")
    acceptance_column = column("acceptanceDateTime")
    document_column = column("primaryDocument")
    items_column = column("items")

    def at(values: list, position: int) -> object:
        return values[position] if position < len(values) else None

    filings: list[Filing] = []
    for position in range(len(accessions)):
        if len(filings) >= limit:
            break
        filing_date = _parse_date(at(filing_date_column, position))
        if filing_date is None:
            continue
        if filing_date < horizon:
            break  # sorted newest-first, so everything after is older too
        form = str(at(form_column, position) or "").upper()
        if form not in wanted:
            continue

        accession = str(accessions[position])
        document = str(at(document_column, position) or "")
        raw_items = str(at(items_column, position) or "")
        acceptance = at(acceptance_column, position)
        filings.append(
            Filing(
                accession_number=accession,
                form=form,
                filing_date=filing_date,
                report_date=_parse_date(at(report_date_column, position)),
                acceptance_datetime=str(acceptance) if acceptance else None,
                primary_document=document,
                items=tuple(item.strip() for item in raw_items.split(",") if item.strip()),
                url=_ARCHIVE_URL.format(
                    cik=numeric_cik,
                    accession=accession.replace("-", ""),
                    document=document,
                ),
            )
        )
    return tuple(filings), None
