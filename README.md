# Elitebet Sports Betting Data Ingestion Challenge

Python data ingestion pipeline that extracts real upcoming NBA odds from `www.elitebet.com.au` into the required `Match` and `Odd` dataclasses.

- **Real Sample Data:** [samples/nba_odds.json](samples/nba_odds.json) and [samples/nba_odds.csv](samples/nba_odds.csv) (`8` upcoming NBA matches, `1,792` real non-SGM odds across `11` distinct market types).

## Requirements and Evaluation Checklist

- [x] **Language:** Python 3
- [x] **Real Data from Elitebet:** Extracted live from `www.elitebet.com.au/api/sports/*` (zero mocked or fabricated data)
- [x] **Active League & Match Coverage:** All `8` upcoming NBA matches extracted (exceeds the 5-match minimum)
- [x] **Distinct Market Types (`11` >= `10`):**
  - **7 Game Markets:** `moneyline`, `spread`, `total`, `winning_margin`, `ht_ft_double`, `first_quarter_winner`, `first_half_winner`
  - **4 Player Prop Categories:** `player_points`, `player_rebounds`, `player_assists`, `player_threes`
- [x] **Exact Data Models:** `Match` and `Odd` dataclasses in [src/elitebet/models.py](src/elitebet/models.py)
- [x] **Decimal to American Odds (`int`):** Converted and validated in [src/elitebet/odds_converter.py](src/elitebet/odds_converter.py)
- [x] **SGP / SGM Exclusion:** Zero SGP/SGM markets included (never calls `/sgm/getsgmmarkets`, passes `sgm=False`, filters `sgm=True`)
- [x] **Missing / Incomplete Data Handling:** Gracefully skips inactive `status: false` markets, non-open submarkets, and invalid/suspended prices (`<= 1.0`, `None`)
- [x] **Verification & Tests:** `15/15` unit tests passing and automated audit passing via `scripts/verify_extracted_output.py`

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run unit tests (offline, zero network requests)
python3 -m unittest discover -s tests -v

# Verify the exported real NBA sample against all evaluation criteria
python3 scripts/verify_extracted_output.py samples/nba_odds.json

# Run live NBA ingestion through an Australian SOCKS5/HTTP proxy (cached to data/raw_cache/)
python3 scripts/run_nba_ingestion.py --proxy socks5h://127.0.0.1:1080

# Re-parse and re-export from local disk cache with zero network requests (after a live run populates data/raw_cache/)
python3 scripts/run_nba_ingestion.py --offline-cache-only

# Reproduce offline HAR endpoint inspection & decryption (if a local HAR is saved in captures/)
python3 scripts/inspect_har_capture.py captures/www.elitebet.com.au.har
```
