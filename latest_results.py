"""
Scrape the "Latest Results" page from screener.in to get companies
that have just announced quarterly results.

This fetches https://www.screener.in/screens/result/ (or similar) and extracts
the list of companies with their latest announced results, then optionally
pulls full details for each.

Usage:
    python latest_results.py --out data/latest.json --pretty
    python latest_results.py --full --out data/latest_full.jsonl --jsonl --delay 1.0
"""

import argparse
import json
import time
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

# Screener's latest results page URLs to try
# The official "Latest Results" page (requires login):
LATEST_RESULTS_URL_LOGIN = "https://www.screener.in/results/latest/"

# Public screens (no login required) as fallback:
LATEST_RESULTS_URLS_PUBLIC = [
    "https://www.screener.in/screens/2437615/all-latest-qtr-results-date-wise/",  # All Latest QTR Results [Date Wise]
    "https://www.screener.in/screens/50359/best-of-latest-quarter/",               # Best of latest quarter
    "https://www.screener.in/screens/1/the-bull-cartel/",                          # The Bull Cartel (tracks latest results)
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# Global session for cookie persistence
SESSION: Optional[requests.Session] = None


def get_session(cookies_file: Optional[str] = None, csrftoken: Optional[str] = None, sessionid: Optional[str] = None) -> requests.Session:
    """Create or return a requests session with optional authentication."""
    global SESSION
    if SESSION is not None:
        return SESSION
    
    SESSION = requests.Session()
    SESSION.headers.update(HEADERS)
    
    # Load cookies from file if provided
    if cookies_file:
        cookies_path = Path(cookies_file)
        if cookies_path.exists():
            try:
                # Try JSON format first
                cookies_data = json.loads(cookies_path.read_text())
                for cookie in cookies_data:
                    if isinstance(cookie, dict):
                        SESSION.cookies.set(
                            cookie.get("name", ""),
                            cookie.get("value", ""),
                            domain=cookie.get("domain", ".screener.in")
                        )
                    else:
                        # Simple key=value format
                        pass
                print(f"Loaded cookies from {cookies_file}")
            except json.JSONDecodeError:
                # Try Netscape format
                with open(cookies_path) as f:
                    for line in f:
                        if line.startswith("#") or not line.strip():
                            continue
                        parts = line.strip().split("\t")
                        if len(parts) >= 7:
                            SESSION.cookies.set(parts[5], parts[6], domain=parts[0])
                print(f"Loaded cookies from {cookies_file} (Netscape format)")
    
    # Or use direct cookie values
    if csrftoken:
        SESSION.cookies.set("csrftoken", csrftoken, domain=".screener.in")
    if sessionid:
        SESSION.cookies.set("sessionid", sessionid, domain=".screener.in")
    
    return SESSION


@dataclass
class LatestResultEntry:
    """A single company entry from the latest results listing."""
    symbol: str
    name: Optional[str] = None
    result_date: Optional[str] = None
    # Quick metrics visible on the listing page (varies by screener layout)
    sales: Optional[str] = None
    net_profit: Optional[str] = None
    yoy_sales_growth: Optional[str] = None
    yoy_profit_growth: Optional[str] = None
    # Extra columns parsed from the table
    extra: Dict[str, str] = field(default_factory=dict)


def fetch_latest_page(page: int = 1, custom_url: Optional[str] = None, use_login_url: bool = False) -> BeautifulSoup:
    """Fetch the latest results listing page (supports pagination)."""
    session = get_session()
    params = {}
    if page > 1:
        params["page"] = page
    
    # Determine which URLs to try
    if custom_url:
        urls_to_try = [custom_url]
    elif use_login_url:
        # Prefer the official login-required URL, fall back to public screens
        urls_to_try = [LATEST_RESULTS_URL_LOGIN] + LATEST_RESULTS_URLS_PUBLIC
    else:
        urls_to_try = LATEST_RESULTS_URLS_PUBLIC
    
    last_error = None
    for url in urls_to_try:
        try:
            resp = session.get(url, params=params, timeout=20)
            
            # Check if we got redirected to login page
            if "login" in resp.url.lower() or "register" in resp.url.lower():
                print(f"  URL {url} requires login, trying next...")
                continue
            
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except requests.exceptions.HTTPError as e:
            last_error = e
            print(f"  URL {url} returned {e.response.status_code}, trying next...")
            continue
    
    # If all URLs failed, raise the last error
    raise last_error or Exception("No valid URL found. Try providing --sessionid cookie.")


def extract_text(node) -> Optional[str]:
    if not node:
        return None
    text = node.get_text(strip=True)
    return text or None


def parse_latest_results(soup: BeautifulSoup) -> List[LatestResultEntry]:
    """
    Parse the latest results from the page.
    
    Handles two layouts:
    1. Official /results/latest/ page (card-based with individual tables per company)
    2. Public screen pages (single table with all companies)
    """
    entries: List[LatestResultEntry] = []

    # === Layout 1: Official /results/latest/ page (card-based) ===
    # Each company has its own card with a flex-row header and data-table
    mark_visited = soup.select_one("div.mark-visited")
    if mark_visited:
        # Find all company header rows (they contain the company link)
        company_headers = mark_visited.select("div.flex-row.flex-space-between")
        
        for header in company_headers:
            # Find company link
            link = header.select_one("a[href*='/company/']")
            if not link:
                continue
            
            href = link.get("href", "")
            # Extract symbol from URL like /company/TCS/#quarters or /company/id/1285826/#quarters
            parts = [p for p in href.split("/") if p and p not in ("company", "consolidated", "#quarters")]
            symbol = parts[0].upper() if parts else None
            
            # Handle /company/id/NUMBER/ format
            if symbol == "ID" and len(parts) > 1:
                symbol = f"ID_{parts[1]}"  # Use ID_NUMBER as identifier
            
            if not symbol:
                continue
            
            # Extract company name
            name_span = link.select_one("span.hover-link, span.ink-900")
            name = extract_text(name_span) or extract_text(link)
            
            # Extract Market Cap and P/E from header
            mcap = None
            pe = None
            mcap_span = header.select_one("span[data-mcap]")
            if mcap_span:
                mcap_text = extract_text(mcap_span)
                if mcap_text:
                    # Parse "M.Cap ₹ 161 Cr" -> "161 Cr"
                    import re
                    match = re.search(r'₹\s*([\d,\.]+)\s*Cr', mcap_text)
                    if match:
                        mcap = match.group(1) + " Cr"
            
            pe_spans = header.select("span.sub")
            for span in pe_spans:
                text = extract_text(span)
                if text and "PE" in text:
                    strong = span.select_one("span.strong")
                    if strong:
                        pe = extract_text(strong)
            
            # Find the associated data-table (next sibling with table)
            table_container = header.find_next_sibling("div", class_="bg-base")
            if not table_container:
                # Try parent's next sibling
                parent = header.parent
                if parent:
                    table_container = parent.select_one("div.bg-base")
            
            sales = None
            net_profit = None
            yoy_sales = None
            yoy_profit = None
            result_quarter = None
            ebidt = None
            
            if table_container:
                table = table_container.select_one("table.data-table")
                if table:
                    # Get quarter from header (e.g., "Sep 2025")
                    headers_row = table.select_one("thead tr")
                    if headers_row:
                        ths = headers_row.find_all("th")
                        for th in ths:
                            text = extract_text(th)
                            if text and any(m in text for m in ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]):
                                result_quarter = text
                                break
                    
                    # Parse rows
                    for tr in table.select("tbody tr"):
                        row_type = tr.get("data-sales") is not None or "Sales" in (extract_text(tr.select_one("td.text")) or "")
                        row_text = extract_text(tr.select_one("td.text"))
                        
                        if tr.get("data-sales") is not None or row_text == "Sales":
                            sales_td = tr.select_one("td[data-sales-latest-quarter]")
                            sales = extract_text(sales_td) if sales_td else None
                            if not sales:
                                tds = tr.find_all("td")
                                if len(tds) >= 3:
                                    sales = extract_text(tds[2])
                            # YoY
                            change = tr.select_one("span.change")
                            if change:
                                yoy_sales = extract_text(change)
                        
                        elif tr.get("data-net-profit") is not None or row_text == "Net profit":
                            np_td = tr.select_one("td[data-np-latest-quarter]")
                            net_profit = extract_text(np_td) if np_td else None
                            if not net_profit:
                                tds = tr.find_all("td")
                                if len(tds) >= 3:
                                    net_profit = extract_text(tds[2])
                            # YoY
                            change = tr.select_one("span.change")
                            if change:
                                yoy_profit = extract_text(change)
                        
                        elif tr.get("data-ebidt") is not None or row_text == "EBIDT":
                            tds = tr.find_all("td")
                            if len(tds) >= 3:
                                ebidt = extract_text(tds[2])
            
            entry = LatestResultEntry(
                symbol=symbol,
                name=name,
                result_date=result_quarter,
                sales=sales,
                net_profit=net_profit,
                yoy_sales_growth=yoy_sales,
                yoy_profit_growth=yoy_profit,
                extra={
                    k: v for k, v in {
                        "market_cap": mcap,
                        "pe": pe,
                        "ebidt": ebidt,
                    }.items() if v
                },
            )
            entries.append(entry)
        
        if entries:
            return entries

    # === Layout 2: Public screens (single table) ===
    table = soup.select_one("table.data-table, table#results, section.results table, .card table")
    
    if table:
        # Parse table headers to map column indices
        header_row = table.select_one("thead tr, tr:first-child")
        headers = []
        if header_row:
            headers = [extract_text(th) or f"col{i}" for i, th in enumerate(header_row.find_all(["th", "td"]))]
        
        # Parse each body row
        for tr in table.select("tbody tr, tr"):
            # Skip header row if tbody wasn't used
            if tr.find("th"):
                continue
            
            cells = tr.find_all("td")
            if not cells:
                continue
            
            # Find the company link to extract symbol
            link = tr.select_one("a[href*='/company/']")
            if not link:
                continue
            
            href = link.get("href", "")
            # Extract symbol from URL like /company/TCS/ or /company/TCS/consolidated/
            parts = [p for p in href.split("/") if p and p not in ("company", "consolidated")]
            symbol = parts[0].upper() if parts else None
            if not symbol:
                continue
            
            name = extract_text(link)
            
            # Map cells to headers
            row_data = {}
            for idx, cell in enumerate(cells):
                col_name = headers[idx] if idx < len(headers) else f"col{idx}"
                row_data[col_name] = extract_text(cell)
            
            # Map screener.in column names to our fields
            entry = LatestResultEntry(
                symbol=symbol,
                name=name,
                result_date=row_data.get("Qtr Date") or row_data.get("Date") or row_data.get("Result Date"),
                sales=row_data.get("Sales QtrRs.Cr.") or row_data.get("Sales") or row_data.get("Revenue"),
                net_profit=row_data.get("NP QtrRs.Cr.") or row_data.get("PAT QtrRs.Cr.") or row_data.get("Net Profit"),
                yoy_sales_growth=row_data.get("Qtr Sales Var%") or row_data.get("Sales Growth"),
                yoy_profit_growth=row_data.get("Qtr Profit Var%") or row_data.get("Profit Growth"),
                extra={k: v for k, v in row_data.items() if v and k not in {
                    "Date", "Result Date", "Sales", "Revenue", "Net Profit", "Profit",
                    "Sales Growth", "Sales YoY", "Profit Growth", "Profit YoY", "Name", "Company",
                    "Qtr Date", "Sales QtrRs.Cr.", "NP QtrRs.Cr.", "PAT QtrRs.Cr.", 
                    "Qtr Sales Var%", "Qtr Profit Var%", "S.No."
                }},
            )
            entries.append(entry)
    
    return entries


def get_all_latest_results(max_pages: int = 1, custom_url: Optional[str] = None, use_login_url: bool = False, delay: float = 0.5) -> List[LatestResultEntry]:
    """Fetch latest results, optionally across multiple pages."""
    all_entries: List[LatestResultEntry] = []
    
    for page in range(1, max_pages + 1):
        print(f"Fetching page {page}...")
        
        # Build paginated URL
        page_url = custom_url
        if page > 1 and custom_url:
            # Add page parameter to custom URL
            if "?" in custom_url:
                page_url = f"{custom_url}&p={page}"
            else:
                page_url = f"{custom_url}?p={page}"
        
        soup = fetch_latest_page(page, custom_url=page_url, use_login_url=use_login_url)
        entries = parse_latest_results(soup)
        
        if not entries:
            print(f"No entries found on page {page}, stopping.")
            break
        
        all_entries.extend(entries)
        print(f"  Found {len(entries)} entries on page {page} (total: {len(all_entries)})")
        
        # Check if there's a next page by looking for pagination
        paginator = soup.select_one("p.paginator")
        if paginator:
            # Look for next page link
            current_page_text = paginator.select_one("span.this-page")
            if current_page_text:
                try:
                    current = int(current_page_text.get_text(strip=True))
                    # Check if there are more pages
                    next_page_link = paginator.select_one(f'a[href*="p={current + 1}"]')
                    if not next_page_link and page >= max_pages:
                        print("  Reached last page.")
                        break
                except ValueError:
                    pass
        
        if page < max_pages:
            time.sleep(delay)  # Be polite between pages
    
    return all_entries


def enrich_with_full_details(entries: List[LatestResultEntry], delay: float = 1.0) -> List[dict]:
    """
    For each entry, fetch the full company page and merge the data.
    Returns a list of dicts combining LatestResultEntry + CompanySnapshot fields.
    """
    from scraper import scrape_company, CompanySnapshot
    from dataclasses import asdict
    
    enriched = []
    total = len(entries)
    
    for idx, entry in enumerate(entries, 1):
        print(f"[{idx}/{total}] Fetching full details for {entry.symbol}...")
        try:
            snapshot = scrape_company(entry.symbol)
            merged = {
                **asdict(entry),
                "full_details": asdict(snapshot),
            }
            enriched.append(merged)
        except Exception as e:
            print(f"  ERROR: {e}")
            enriched.append({
                **asdict(entry),
                "full_details": None,
                "error": str(e),
            })
        
        if idx < total:
            time.sleep(delay)
    
    return enriched


def parse_mcap(mcap_str: Optional[str]) -> float:
    """Parse market cap string like '1,133 Cr' to float."""
    if not mcap_str:
        return 0
    import re
    clean = mcap_str.replace(',', '').replace('Cr', '').strip()
    try:
        return float(clean)
    except ValueError:
        return 0


def parse_yoy(yoy_str: Optional[str]) -> Optional[float]:
    """Parse YoY string like '⇡ 48%' or '⇣ 25%' to float."""
    if not yoy_str:
        return None
    import re
    match = re.search(r'([\d\.]+)%', yoy_str)
    if not match:
        return None
    value = float(match.group(1))
    if '⇣' in yoy_str:
        return -value
    return value


def parse_number(num_str: Optional[str]) -> Optional[float]:
    """Parse number string like '1,618' to float."""
    if not num_str:
        return None
    clean = num_str.replace(',', '').strip()
    try:
        return float(clean)
    except ValueError:
        return None


def filter_and_sort(data: List[dict], min_mcap: float = 0, sort_by: Optional[str] = None) -> List[dict]:
    """Filter by market cap and sort by specified field."""
    filtered = []
    
    for entry in data:
        extra = entry.get('extra', {})
        mcap = parse_mcap(extra.get('market_cap'))
        
        if mcap >= min_mcap:
            # Add parsed numeric values for sorting
            entry['_mcap'] = mcap
            entry['_profit_yoy'] = parse_yoy(entry.get('yoy_profit_growth'))
            entry['_sales_yoy'] = parse_yoy(entry.get('yoy_sales_growth'))
            entry['_net_profit'] = parse_number(entry.get('net_profit'))
            filtered.append(entry)
    
    # Sort if requested
    if sort_by and filtered:
        sort_key_map = {
            'profit_yoy': '_profit_yoy',
            'sales_yoy': '_sales_yoy',
            'mcap': '_mcap',
            'net_profit': '_net_profit',
        }
        key = sort_key_map.get(sort_by)
        if key:
            # Sort descending, None values go to end
            filtered.sort(key=lambda x: (x.get(key) is None, -(x.get(key) or 0)))
    
    # Remove temporary keys
    for entry in filtered:
        for k in ['_mcap', '_profit_yoy', '_sales_yoy', '_net_profit']:
            entry.pop(k, None)
    
    return filtered


def save_results(data: list, out_path: Path, jsonl: bool, pretty: bool) -> None:
    """Save results to disk."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    if jsonl:
        with out_path.open("w") as f:
            for item in data:
                f.write(json.dumps(item) + "\n")
    else:
        indent = 2 if pretty else None
        out_path.write_text(json.dumps(data, indent=indent))
    
    print(f"Saved {len(data)} entries to {out_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Scrape latest quarterly results from screener.in"
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=1,
        help="Number of pages to fetch from the latest results listing (default: 1)",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Fetch full company details for each entry (slower, more data)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay in seconds between requests when using --full (default: 1.0)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output file path (creates directories if needed)",
    )
    parser.add_argument(
        "--jsonl",
        action="store_true",
        help="Write output as JSON Lines (one JSON object per line)",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output",
    )
    parser.add_argument(
        "--url",
        type=str,
        help="Custom URL for the latest results page (if default doesn't work)",
    )
    parser.add_argument(
        "--month",
        type=int,
        choices=range(1, 13),
        metavar="1-12",
        help="Filter by month (1=Jan, 12=Dec). Uses current year by default.",
    )
    parser.add_argument(
        "--year",
        type=int,
        help="Filter by year (default: current year). Use with --month.",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        help="Also save as CSV file (in addition to JSON output)",
    )
    parser.add_argument(
        "--min-mcap",
        type=float,
        default=0,
        help="Filter: minimum market cap in Cr (e.g., 500 for >= 500 Cr)",
    )
    parser.add_argument(
        "--sort-by",
        choices=["profit_yoy", "sales_yoy", "mcap", "net_profit"],
        help="Sort results by this field (descending)",
    )
    parser.add_argument(
        "--cookies",
        type=str,
        help="Path to cookies file (JSON or Netscape format) for authenticated access",
    )
    parser.add_argument(
        "--sessionid",
        type=str,
        help="Screener session ID cookie value (get from browser dev tools)",
    )
    parser.add_argument(
        "--csrftoken",
        type=str,
        help="Screener CSRF token cookie value (get from browser dev tools)",
    )
    args = parser.parse_args()

    # Initialize session with authentication if provided
    use_login_url = False
    if args.cookies or args.sessionid:
        get_session(cookies_file=args.cookies, csrftoken=args.csrftoken, sessionid=args.sessionid)
        use_login_url = True
        print("Using authenticated session for https://www.screener.in/results/latest/")
    
    # Build URL with month/year filter if specified
    custom_url = args.url
    if args.month and not custom_url:
        from datetime import datetime as dt
        year = args.year or dt.now().year
        # Use "all" parameter to get all results for the month
        custom_url = f"https://www.screener.in/results/latest/?all=&result_update_date__month={args.month}&result_update_date__year={year}"
        print(f"Fetching all results for {args.month}/{year}...")
    
    # Fetch latest results listing
    entries = get_all_latest_results(max_pages=args.pages, custom_url=custom_url, use_login_url=use_login_url, delay=args.delay)
    print(f"\nTotal entries found: {len(entries)}")
    
    if not entries:
        print("No entries found. The page structure may have changed.")
        return
    
    # Optionally enrich with full details
    if args.full:
        print("\nFetching full details for each company...")
        data = enrich_with_full_details(entries, delay=args.delay)
    else:
        data = [asdict(e) for e in entries]
    
    # Apply filtering and sorting
    if args.min_mcap > 0 or args.sort_by:
        original_count = len(data)
        data = filter_and_sort(data, min_mcap=args.min_mcap, sort_by=args.sort_by)
        if args.min_mcap > 0:
            print(f"Filtered to {len(data)} companies with Market Cap >= {args.min_mcap} Cr (from {original_count})")
        if args.sort_by:
            print(f"Sorted by {args.sort_by} (descending)")
    
    # Output
    if args.out:
        save_results(data, args.out, args.jsonl, args.pretty)
    else:
        # Print to stdout
        if args.jsonl:
            for item in data:
                print(json.dumps(item))
        else:
            indent = 2 if args.pretty else None
            print(json.dumps(data, indent=indent))
    
    # Save CSV if requested
    if args.csv:
        import csv
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with open(args.csv, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([
                'Symbol', 'Name', 'Result Quarter', 'Sales (Cr)', 'Net Profit (Cr)', 
                'YoY Sales Growth', 'YoY Profit Growth', 'Market Cap (Cr)', 'P/E', 'EBIDT (Cr)'
            ])
            for entry in data:
                extra = entry.get('extra', {})
                writer.writerow([
                    entry.get('symbol', ''),
                    entry.get('name', ''),
                    entry.get('result_date', ''),
                    entry.get('sales', ''),
                    entry.get('net_profit', ''),
                    entry.get('yoy_sales_growth', ''),
                    entry.get('yoy_profit_growth', ''),
                    extra.get('market_cap', ''),
                    extra.get('pe', ''),
                    extra.get('ebidt', '')
                ])
        print(f"Saved CSV to {args.csv}")


if __name__ == "__main__":
    main()

