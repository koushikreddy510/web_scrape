"""
Enrich company data with financial ratios from Yahoo Finance.

Uses yfinance library to fetch P/E, P/B, ROE, and other ratios
for Indian stocks (NSE).

Usage:
    python enrich_ratios.py --input data/top_performers.csv --output data/enriched.csv
    python enrich_ratios.py --symbols TCS,INFY,RELIANCE --output data/ratios.csv
"""

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Dict, List, Optional

try:
    import yfinance as yf
except ImportError:
    print("Please install yfinance: pip install yfinance")
    exit(1)


def get_yahoo_symbol(symbol: str) -> str:
    """Convert screener symbol to Yahoo Finance format (add .NS suffix)."""
    # Skip if already has suffix
    if symbol.endswith('.NS') or symbol.endswith('.BO'):
        return symbol
    
    # Skip numeric IDs (these are screener internal IDs)
    if symbol.startswith('ID_') or symbol.isdigit():
        return None
    
    # Add .NS for NSE
    return f"{symbol}.NS"


def format_crores(value) -> Optional[str]:
    """Convert value to crores (Indian numbering)."""
    if value is None or str(value) == 'nan':
        return None
    try:
        # Convert to crores (1 crore = 10 million)
        crores = float(value) / 10000000
        if abs(crores) >= 1000:
            return f"{crores:,.0f}"
        elif abs(crores) >= 1:
            return f"{crores:,.2f}"
        else:
            return f"{crores:.4f}"
    except:
        return None


def fetch_ratios(symbol: str, include_financials: bool = True) -> Optional[Dict]:
    """Fetch financial ratios and income statement data from Yahoo Finance."""
    yahoo_symbol = get_yahoo_symbol(symbol)
    if not yahoo_symbol:
        return None
    
    try:
        ticker = yf.Ticker(yahoo_symbol)
        info = ticker.info
        
        # Check if we got valid data
        if not info or info.get('regularMarketPrice') is None:
            return None
        
        result = {
            # Basic Info
            'yahoo_symbol': yahoo_symbol,
            'name': info.get('longName') or info.get('shortName'),
            'sector': info.get('sector'),
            'industry': info.get('industry'),
            'current_price': info.get('currentPrice') or info.get('regularMarketPrice'),
            
            # Market Data
            'market_cap': info.get('marketCap'),
            'market_cap_cr': format_crores(info.get('marketCap')),
            'enterprise_value': info.get('enterpriseValue'),
            
            # Valuation Ratios
            'pe_trailing': info.get('trailingPE'),
            'pe_forward': info.get('forwardPE'),
            'pb_ratio': info.get('priceToBook'),
            'ps_ratio': info.get('priceToSalesTrailing12Months'),
            'peg_ratio': info.get('pegRatio'),
            'ev_to_ebitda': info.get('enterpriseToEbitda'),
            'ev_to_revenue': info.get('enterpriseToRevenue'),
            
            # Earnings
            'eps_trailing': info.get('trailingEps'),
            'eps_forward': info.get('forwardEps'),
            
            # Revenue & Profitability (TTM - Trailing Twelve Months)
            'total_revenue': info.get('totalRevenue'),
            'total_revenue_cr': format_crores(info.get('totalRevenue')),
            'revenue_growth': info.get('revenueGrowth'),
            'revenue_per_share': info.get('revenuePerShare'),
            'gross_profit': info.get('grossProfits'),
            'gross_profit_cr': format_crores(info.get('grossProfits')),
            'ebitda': info.get('ebitda'),
            'ebitda_cr': format_crores(info.get('ebitda')),
            'net_income': info.get('netIncomeToCommon'),
            'net_income_cr': format_crores(info.get('netIncomeToCommon')),
            'free_cashflow': info.get('freeCashflow'),
            'free_cashflow_cr': format_crores(info.get('freeCashflow')),
            'operating_cashflow': info.get('operatingCashflow'),
            'operating_cashflow_cr': format_crores(info.get('operatingCashflow')),
            
            # Margins
            'gross_margin': info.get('grossMargins'),
            'operating_margin': info.get('operatingMargins'),
            'ebitda_margin': info.get('ebitdaMargins'),
            'profit_margin': info.get('profitMargins'),
            
            # Returns
            'roe': info.get('returnOnEquity'),
            'roa': info.get('returnOnAssets'),
            
            # Financial Health
            'debt_to_equity': info.get('debtToEquity'),
            'current_ratio': info.get('currentRatio'),
            'quick_ratio': info.get('quickRatio'),
            'total_debt': info.get('totalDebt'),
            'total_debt_cr': format_crores(info.get('totalDebt')),
            'total_cash': info.get('totalCash'),
            'total_cash_cr': format_crores(info.get('totalCash')),
            
            # Dividends
            'dividend_yield': info.get('dividendYield'),
            'dividend_rate': info.get('dividendRate'),
            'payout_ratio': info.get('payoutRatio'),
            
            # Price & Trading
            'beta': info.get('beta'),
            '52w_high': info.get('fiftyTwoWeekHigh'),
            '52w_low': info.get('fiftyTwoWeekLow'),
            '52w_change': info.get('52WeekChange'),
            'avg_volume': info.get('averageVolume'),
            'book_value': info.get('bookValue'),
        }
        
        # Get quarterly income statement for latest quarter data
        if include_financials:
            try:
                quarterly = ticker.quarterly_income_stmt
                if quarterly is not None and not quarterly.empty and len(quarterly.columns) > 0:
                    latest = quarterly.iloc[:, 0]  # Most recent quarter
                    
                    def get_val(key):
                        val = latest.get(key)
                        if val is not None and str(val) != 'nan':
                            return val
                        return None
                    
                    result.update({
                        # Latest Quarter Data
                        'q_total_revenue': get_val('Total Revenue'),
                        'q_total_revenue_cr': format_crores(get_val('Total Revenue')),
                        'q_gross_profit': get_val('Gross Profit'),
                        'q_gross_profit_cr': format_crores(get_val('Gross Profit')),
                        'q_operating_income': get_val('Operating Income'),
                        'q_operating_income_cr': format_crores(get_val('Operating Income')),
                        'q_operating_expense': get_val('Operating Expense'),
                        'q_operating_expense_cr': format_crores(get_val('Operating Expense')),
                        'q_total_expenses': get_val('Total Expenses'),
                        'q_total_expenses_cr': format_crores(get_val('Total Expenses')),
                        'q_ebitda': get_val('EBITDA'),
                        'q_ebitda_cr': format_crores(get_val('EBITDA')),
                        'q_ebit': get_val('EBIT'),
                        'q_ebit_cr': format_crores(get_val('EBIT')),
                        'q_net_income': get_val('Net Income'),
                        'q_net_income_cr': format_crores(get_val('Net Income')),
                        'q_cost_of_revenue': get_val('Cost Of Revenue'),
                        'q_cost_of_revenue_cr': format_crores(get_val('Cost Of Revenue')),
                    })
            except Exception as e:
                pass  # Quarterly data not available for all stocks
        
        return result
    except Exception as e:
        print(f"  Error fetching {yahoo_symbol}: {e}")
        return None


def enrich_from_csv(input_path: Path, output_path: Path, delay: float = 1.0):
    """Read CSV, enrich with Yahoo Finance data, and save."""
    
    # Read input CSV
    with open(input_path, 'r') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    
    print(f"Loaded {len(rows)} companies from {input_path}")
    
    # Enrich each row
    enriched = []
    for idx, row in enumerate(rows, 1):
        symbol = row.get('Symbol', '')
        print(f"[{idx}/{len(rows)}] Fetching ratios for {symbol}...", end=' ')
        
        ratios = fetch_ratios(symbol)
        
        if ratios:
            print(f"✓ P/E: {ratios.get('pe_trailing')}, P/B: {ratios.get('pb_ratio')}")
            # Merge ratios into row
            enriched_row = {**row, **{f'yf_{k}': v for k, v in ratios.items()}}
        else:
            print("✗ No data (skipped or not found)")
            enriched_row = row
        
        enriched.append(enriched_row)
        
        if idx < len(rows):
            time.sleep(delay)
    
    # Get all unique keys for CSV header
    all_keys = set()
    for row in enriched:
        all_keys.update(row.keys())
    
    # Sort keys: original columns first, then yf_ columns
    original_keys = list(rows[0].keys()) if rows else []
    yf_keys = sorted([k for k in all_keys if k.startswith('yf_')])
    fieldnames = original_keys + yf_keys
    
    # Write output CSV
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(enriched)
    
    print(f"\nSaved enriched data to {output_path}")
    return enriched


def fetch_symbols(symbols: List[str], output_path: Path, delay: float = 1.0):
    """Fetch ratios for a list of symbols and save to CSV."""
    
    results = []
    for idx, symbol in enumerate(symbols, 1):
        print(f"[{idx}/{len(symbols)}] Fetching {symbol}...", end=' ')
        
        ratios = fetch_ratios(symbol)
        
        if ratios:
            print(f"✓ P/E: {ratios.get('pe_trailing')}, P/B: {ratios.get('pb_ratio')}")
            ratios['symbol'] = symbol
            results.append(ratios)
        else:
            print("✗ No data")
        
        if idx < len(symbols):
            time.sleep(delay)
    
    if not results:
        print("No data fetched.")
        return
    
    # Write to CSV
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ['symbol'] + [k for k in results[0].keys() if k != 'symbol']
    
    with open(output_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    
    print(f"\nSaved {len(results)} records to {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Enrich company data with financial ratios from Yahoo Finance"
    )
    parser.add_argument(
        "--input",
        type=Path,
        help="Input CSV file with Symbol column",
    )
    parser.add_argument(
        "--symbols",
        type=str,
        help="Comma-separated list of symbols (e.g., TCS,INFY,RELIANCE)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output CSV file path",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Delay between requests in seconds (default: 1.0)",
    )
    args = parser.parse_args()
    
    if args.input:
        enrich_from_csv(args.input, args.output, args.delay)
    elif args.symbols:
        symbols = [s.strip() for s in args.symbols.split(',')]
        fetch_symbols(symbols, args.output, args.delay)
    else:
        print("Error: Provide either --input CSV file or --symbols list")
        exit(1)


if __name__ == "__main__":
    main()

