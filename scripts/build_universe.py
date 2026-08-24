#!/usr/bin/env python3
"""
Build Universe Script - Extract S&P 500 companies from Wikipedia.

Output:
    metadata/symbols.csv with columns: symbol, name, sector, industry
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

import requests
from bs4 import BeautifulSoup

WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
OUTPUT_PATH = Path("metadata/symbols.csv")
EXPECTED_HEADERS = {"symbol", "name", "sector", "industry"}


def fetch_html(url: str) -> str:
    """Fetch page HTML with explicit timeout so we never hang indefinitely."""
    print(f"Fetching S&P 500 companies from: {url}")
    headers = {"User-Agent": "kquant-data-pipeline/1.0 (python-requests)"}
    response = requests.get(url, headers=headers, timeout=(10, 25))
    response.raise_for_status()
    return response.text


def parse_companies(html: str) -> list[dict[str, str]]:
    """Parse the first sortable wikitable with S&P 500 components."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.wikitable.sortable")
    if table is None:
        raise ValueError("Could not find S&P 500 table on Wikipedia page")

    rows = table.select("tr")
    if len(rows) <= 1:
        raise ValueError("S&P 500 table exists but has no data rows")

    companies: list[dict[str, str]] = []
    for row in rows[1:]:
        cells = row.find_all("td")
        if len(cells) < 4:
            continue

        symbol = cells[0].get_text(strip=True)
        name = cells[1].get_text(strip=True)
        sector = cells[2].get_text(strip=True)
        industry = cells[3].get_text(strip=True)

        if not symbol:
            continue

        companies.append(
            {
                "symbol": symbol,
                "name": name,
                "sector": sector if sector else "Unknown",
                "industry": industry,
            }
        )

    if not companies:
        raise ValueError("Parsed table but found zero company rows")
    return companies


def validate_companies(companies: list[dict[str, str]]) -> None:
    """Validate data shape and print useful summary."""
    print("\nValidating data...")
    total = len(companies)
    if total < 450 or total > 550:
        print(f"Warning: unexpected row count {total} (expected around 500-503)")
    else:
        print(f"OK: row count = {total}")

    missing_symbol = sum(1 for row in companies if not row["symbol"])
    missing_sector = sum(1 for row in companies if not row["sector"])
    if missing_symbol:
        raise ValueError(f"Found {missing_symbol} rows missing symbol")
    print("OK: no missing symbols")
    if missing_sector:
        print(f"Warning: {missing_sector} rows missing sector")
    else:
        print("OK: no missing sectors")

    symbols = [row["symbol"] for row in companies]
    duplicates = [s for s, c in Counter(symbols).items() if c > 1]
    if duplicates:
        print(f"Warning: duplicate symbols found: {duplicates}")
    else:
        print("OK: no duplicate symbols")

    sector_counts = Counter(row["sector"] for row in companies)
    print("\nSector distribution:")
    for sector, count in sector_counts.most_common():
        print(f"  {sector}: {count}")


def write_csv(companies: list[dict[str, str]], output_path: Path) -> None:
    """Write companies to CSV using deterministic headers."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["symbol", "name", "sector", "industry"])
        writer.writeheader()
        writer.writerows(companies)
    print(f"\nWrote {len(companies)} rows to: {output_path}")


def main() -> int:
    try:
        html = fetch_html(WIKI_URL)
        companies = parse_companies(html)
        validate_companies(companies)
        write_csv(companies, OUTPUT_PATH)

        print("\nFirst 5 rows:")
        for row in companies[:5]:
            print(row)
        return 0
    except Exception as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
