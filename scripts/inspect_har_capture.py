#!/usr/bin/env python3
"""Offline HAR inspection and AES-256-GCM verification script used in Phase 2 discovery.

Reads a browser-exported HAR file (zero network requests), lists relevant
Elitebet API calls, decrypts captured /api/sports/GetRoundMatches and
/api/sports/GetEventMatch entries, and reports the plain-JSON /sgm/getsgmmarkets trap.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.aes_gcm_codec import ElitebetCodecError, decrypt_response_payload
from elitebet.market_parser import collect_non_sgm_submarkets, resolve_home_away_teams


def inspect_har(har_path: Path) -> None:
    har = json.loads(har_path.read_text(encoding="utf-8", errors="replace"))
    entries = har.get("log", {}).get("entries", [])
    print(f"HAR file: {har_path} ({len(entries)} total entries)\n")

    print("=== Relevant Elitebet API Calls ===")
    for idx, entry in enumerate(entries):
        req = entry.get("request", {})
        res = entry.get("response", {})
        url = req.get("url", "")
        parsed = urlparse(url)
        if "elitebet.com.au" not in parsed.netloc:
            continue
        if not any(seg in parsed.path for seg in ("/api/sports/", "/sgm/", "/sportutility")):
            continue
        method = req.get("method", "")
        if method == "OPTIONS":
            continue
        status = res.get("status", 0)
        size = res.get("content", {}).get("size", 0)
        print(f"  [{idx:03d}] {method} {status} size={size:>7} | {url}")

    print("\n=== Offline Decryption Verification ===")
    decrypted_round = False
    decrypted_event = False
    for idx, entry in enumerate(entries):
        url = entry.get("request", {}).get("url", "")
        req_text = entry.get("request", {}).get("postData", {}).get("text", "")
        res_text = entry.get("response", {}).get("content", {}).get("text", "")
        if not req_text or not res_text:
            continue

        if url.endswith("/api/sports/GetRoundMatches") and not decrypted_round:
            try:
                req_plain = decrypt_response_payload(json.loads(req_text))
                res_plain = decrypt_response_payload(json.loads(res_text))
            except (json.JSONDecodeError, ElitebetCodecError) as exc:
                print(f"  [entry {idx}] Failed to decrypt GetRoundMatches: {exc}")
                continue
            matches = (res_plain.get("data") or {}).get("roundMatch") or []
            print(f"\n[entry {idx}] GetRoundMatches request: {req_plain}")
            print(f"  Matches found: {len(matches)}")
            for m in matches:
                home, away = resolve_home_away_teams(m)
                print(
                    f"    eventid={m.get('eventid')} | isUS={m.get('isUS')} | "
                    f"away={away} @ home={home} | utc={m.get('outcometime')} | loc={m.get('location')}"
                )
            decrypted_round = True

        elif url.endswith("/api/sports/GetEventMatch") and not decrypted_event:
            try:
                req_plain = decrypt_response_payload(json.loads(req_text))
                res_plain = decrypt_response_payload(json.loads(res_text))
            except (json.JSONDecodeError, ElitebetCodecError) as exc:
                print(f"  [entry {idx}] Failed to decrypt GetEventMatch: {exc}")
                continue
            se = (res_plain.get("data") or {}).get("sportevent") or {}
            subs = collect_non_sgm_submarkets(se)
            print(f"\n[entry {idx}] GetEventMatch request: {req_plain}")
            print(f"  Non-SGM submarkets discovered: {len(subs)}")
            for sub in subs[:10]:
                print(f"    eventid={sub['eventid']} | group={sub['grouplabel']} | desc={sub['desc']}")
            if len(subs) > 10:
                print(f"    ... ({len(subs) - 10} more)")
            decrypted_event = True


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and decrypt an offline Elitebet HAR capture.")
    parser.add_argument(
        "har_path",
        nargs="?",
        default=str(REPO_ROOT / "captures" / "www.elitebet.com.au.har"),
        help="Path to the browser-exported HAR file.",
    )
    args = parser.parse_args()
    path = Path(args.har_path)
    if not path.exists():
        print(f"HAR file not found: {path}", file=sys.stderr)
        return 1
    inspect_har(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
