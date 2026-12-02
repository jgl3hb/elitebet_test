# Elitebet Sports Betting Data Ingestion Challenge

Python data ingestion pipeline that extracts real upcoming NBA odds from `www.elitebet.com.au` into the required `Match` and `Odd` dataclasses.

- **Real Sample Data:** [scraped_lines/nba_odds.json](scraped_lines/nba_odds.json) and [scraped_lines/nba_odds.csv](scraped_lines/nba_odds.csv) (`8` upcoming NBA matches, `1,792` real non-SGM odds across `11` distinct market types).

## Sample Output

Excerpt from `scraped_lines/nba_odds.json` showing one match (`4314950`, Indiana Pacers @ Cleveland Cavaliers) with representative game markets and player props (9 of 232 lines for this match):

```json
{
  "id": "4314950",
  "home_team": "Cleveland Cavaliers",
  "away_team": "Indiana Pacers",
  "start_time": "2026-12-02T00:05:00+00:00",
  "sport": "Basketball",
  "league": "NBA",
  "odds": [
    {"id": "4314950:h2h:AWin", "market": "moneyline", "bet_name": "Indiana Pacers", "american_odds": 102},
    {"id": "4314950:h2h:BWin", "market": "moneyline", "bet_name": "Cleveland Cavaliers", "american_odds": -127},
    {"id": "4314950:line:ALine", "market": "spread", "bet_name": "Indiana Pacers +2", "american_odds": -109},
    {"id": "4314950:total:TotalOver", "market": "total", "bet_name": "Over 236.5", "american_odds": -106},
    {"id": "4316397:35248157", "market": "winning_margin", "bet_name": "Cleveland Cavaliers by 1-10 Points", "american_odds": 215},
    {"id": "4316401:35248189", "market": "player_points", "bet_name": "Pascal Siakam 10+ Points", "american_odds": -5000},
    {"id": "4316363:35246904", "market": "player_rebounds", "bet_name": "Jarrett Allen 10+ Rebounds", "american_odds": -110},
    {"id": "4316364:35246949", "market": "player_assists", "bet_name": "Pascal Siakam 2+ Assists", "american_odds": -625},
    {"id": "4316368:35247097", "market": "player_threes", "bet_name": "Donovan Mitchell 1+ Threes", "american_odds": -2500}
  ]
}
```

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
python3 scripts/verify_extracted_output.py scraped_lines/nba_odds.json

# Run live NBA ingestion through an Australian SOCKS5/HTTP proxy (cached to data/raw_cache/)
python3 scripts/run_nba_ingestion.py --proxy socks5h://127.0.0.1:1080

# Re-parse and re-export from local disk cache with zero network requests (after a live run populates data/raw_cache/)
python3 scripts/run_nba_ingestion.py --offline-cache-only

# Reproduce offline HAR endpoint inspection & decryption (if a local HAR is saved in captures/)
python3 scripts/inspect_har_capture.py captures/www.elitebet.com.au.har
```
