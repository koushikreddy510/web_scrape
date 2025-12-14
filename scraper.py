import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.screener.in/company/{symbol}/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass
class CompanySnapshot:
    name: Optional[str]
    symbol: str
    sector: Optional[str]
    market_cap: Optional[str]
    pe: Optional[str]
    pb: Optional[str]
    roa: Optional[str]
    roe: Optional[str]
    other_metrics: Dict[str, str]
    quarterly_results: List[Dict[str, str]]


def fetch_html(symbol: str) -> BeautifulSoup:
    url = BASE_URL.format(symbol=symbol.upper())
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def extract_text(node) -> Optional[str]:
    if not node:
        return None
    text = node.get_text(strip=True)
    return text or None


def parse_company_header(soup: BeautifulSoup) -> Dict[str, Optional[str]]:
    name = extract_text(soup.select_one("h1"))
    # Screener usually shows the sector in a paragraph under the name.
    sector = None
    for node in soup.select("div.company-details p, div.company-header p"):
        txt = node.get_text(" ", strip=True)
        if "Sector" in txt:
            sector = txt.split(":", 1)[-1].strip()
            break
    return {"name": name, "sector": sector}


def parse_metrics(soup: BeautifulSoup) -> Dict[str, str]:
    metrics: Dict[str, str] = {}

    # Many useful key/value pairs live inside list items with .name and .number classes.
    for li in soup.select("li:has(.name, .number)"):
        label = extract_text(li.select_one(".name"))
        value = extract_text(li.select_one(".number"))
        if label and value:
            metrics[label] = value

    # Also look at any generic key/value pairs in data-table like structures.
    for row in soup.select("table.data-table tr"):
        cells = [extract_text(td) for td in row.find_all(["th", "td"])]
        if len(cells) == 2 and cells[0] and cells[1]:
            metrics.setdefault(cells[0], cells[1])

    return metrics


def parse_quarterly_results(soup: BeautifulSoup) -> List[Dict[str, str]]:
    table = soup.select_one("table#quarters, section#quarters table, #quarters table")
    if not table:
        return []

    headers = [extract_text(th) or "" for th in table.select("thead th")]
    body_rows = []
    for tr in table.select("tbody tr"):
        cells = [extract_text(td) or "" for td in tr.find_all("td")]
        if not any(cells):
            continue
        row = {headers[idx]: cell for idx, cell in enumerate(cells) if idx < len(headers)}
        body_rows.append(row)
    return body_rows


def scrape_company(symbol: str) -> CompanySnapshot:
    soup = fetch_html(symbol)
    header = parse_company_header(soup)
    metrics = parse_metrics(soup)
    quarterly = parse_quarterly_results(soup)

    return CompanySnapshot(
        name=header.get("name"),
        symbol=symbol.upper(),
        sector=header.get("sector"),
        market_cap=metrics.get("Market Cap"),
        pe=metrics.get("P/E"),
        pb=metrics.get("P/B"),
        roa=metrics.get("ROCE") or metrics.get("ROA"),
        roe=metrics.get("ROE"),
        other_metrics={k: v for k, v in metrics.items() if k not in {"Market Cap", "P/E", "P/B", "ROA", "ROE", "ROCE"}},
        quarterly_results=quarterly,
    )


def persist_snapshot(snapshot: CompanySnapshot, out_path: Path, append: bool) -> None:
    """
    Save the snapshot to disk.
    If append is True, maintain a JSON list; otherwise overwrite with a single object.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if append and out_path.exists():
        try:
            existing = json.loads(out_path.read_text() or "[]")
            if not isinstance(existing, list):
                existing = [existing]
        except json.JSONDecodeError:
            existing = []
        existing.append(asdict(snapshot))
        out_path.write_text(json.dumps(existing, indent=2))
    else:
        out_path.write_text(json.dumps(asdict(snapshot), indent=2))


def main():
    parser = argparse.ArgumentParser(description="Scrape screener.in for NSE company financials.")
    parser.add_argument("symbol", help="NSE symbol, e.g., TCS, INFY, RELIANCE.")
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Optional path to save the JSON payload. Creates directories if needed.",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="If --out is provided, append snapshots to a JSON list instead of overwriting.",
    )
    args = parser.parse_args()

    snapshot = scrape_company(args.symbol)
    payload = asdict(snapshot)
    if args.pretty:
        print(json.dumps(payload, indent=2))
    else:
        print(json.dumps(payload))

    if args.out:
        persist_snapshot(snapshot, args.out, args.append)


if __name__ == "__main__":
    main()

