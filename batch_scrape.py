"""
Batch scraper for multiple NSE symbols using the single-company scraper.

Reads newline-separated symbols from a file and writes JSONL (one JSON object
per line) or a single JSON array, depending on flags.
"""

import argparse
import json
import time
from pathlib import Path
from typing import Iterable, List

from scraper import scrape_company


def load_symbols(path: Path, limit: int | None) -> List[str]:
    raw = path.read_text().splitlines()
    symbols = [line.strip().upper() for line in raw if line.strip() and not line.startswith("#")]
    if limit is not None:
        symbols = symbols[:limit]
    return symbols


def write_jsonl(out_path: Path, items: Iterable[dict]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item))
            f.write("\n")


def write_array(out_path: Path, items: List[dict]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(items, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch scrape screener.in for multiple NSE symbols.")
    parser.add_argument("--symbols", type=Path, required=True, help="Path to newline-separated symbols (e.g., NIFTY500 list).")
    parser.add_argument("--out", type=Path, required=True, help="Output file path.")
    parser.add_argument("--jsonl", action="store_true", help="Write JSONL (one JSON per line). Default is a JSON array.")
    parser.add_argument("--limit", type=int, help="Optionally limit number of symbols (for quick tests).")
    parser.add_argument("--delay", type=float, default=1.0, help="Seconds to sleep between requests (be polite).")
    args = parser.parse_args()

    symbols = load_symbols(args.symbols, args.limit)
    snapshots = []

    for idx, symbol in enumerate(symbols, start=1):
        print(f"[{idx}/{len(symbols)}] Fetching {symbol} ...", flush=True)
        snapshot = scrape_company(symbol)
        payload = json.loads(json.dumps(snapshot, default=lambda o: o.__dict__))
        if args.jsonl:
            write_jsonl(args.out, [payload])
        else:
            snapshots.append(payload)
        time.sleep(args.delay)

    if not args.jsonl:
        write_array(args.out, snapshots)
    print(f"Done. Wrote {len(symbols)} records to {args.out}")


if __name__ == "__main__":
    main()

