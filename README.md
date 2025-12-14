# NSE Screener Scraper (Prototype)

Small proof-of-concept CLI that scrapes public pages on [screener.in](https://www.screener.in/) for quarterly results and headline metrics of NSE-listed companies.

## Quick start
1. Install deps (preferably in a virtualenv):
   ```bash
   pip install -r requirements.txt
   ```
2. Fetch data for a symbol (e.g., TCS):
   ```bash
   python scraper.py TCS --pretty
   ```

To save results to disk:
```bash
python scraper.py TCS --pretty --out data/tcs.json          # overwrite
python scraper.py INFY --out data/snapshots.json --append   # append to list
```

Batch run for many symbols (e.g., NIFTY500):
```bash
# Prepare a newline-separated file of symbols, e.g., data/nifty500.txt
python batch_scrape.py --symbols data/nifty500.txt --out data/nifty500.jsonl --jsonl --delay 1.0
```

## Latest Results (New Announcements)

Instead of manually tracking when companies announce results, use `latest_results.py` to scrape the "Latest Results" page which lists companies that have just published quarterly results.

### Without Login (uses public screens)
```bash
# Quick listing of latest announced results
python latest_results.py --pretty

# Save to file
python latest_results.py --out data/latest.json --pretty
```

### With Login (uses official https://www.screener.in/results/latest/)

The official "Latest Results" page requires a free screener.in account. To use it:

1. **Log in** to screener.in in your browser
2. **Get your session cookie**:
   - Open browser DevTools (F12) → Application → Cookies → screener.in
   - Copy the `sessionid` value (and optionally `csrftoken`)
3. **Run with your session**:
```bash
python latest_results.py --sessionid "YOUR_SESSION_ID" --pretty
python latest_results.py --sessionid "YOUR_SESSION_ID" --out data/latest.json
```

Or export cookies to a JSON file and use:
```bash
python latest_results.py --cookies cookies.json --pretty
```

### Additional options
```bash
# Fetch multiple pages of results
python latest_results.py --pages 3 --out data/latest.json

# Get full company details for each (slower, but more data)
python latest_results.py --full --out data/latest_full.jsonl --jsonl --delay 1.0
```

The `--full` flag fetches the complete company page for each entry, giving you all the metrics (P/E, P/B, Market Cap, etc.) plus quarterly tables.

## Output
The CLI prints JSON with:
- `name`, `symbol`, `sector`
- `market_cap`, `pe`, `pb`, `roa/roce`, `roe`
- `other_metrics`: any additional key/value pairs found
- `quarterly_results`: parsed rows from the quarterly results table

## Notes and limitations
- This is a basic scraper for experimentation. Screener's layout can change; selectors may need tweaks.
- Respect the site's terms of service and robots.txt. Use moderate request rates; add caching if you scale this up.
- The prototype does not authenticate; only public pages are used.

