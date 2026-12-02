"""WAF / edge reputation guard for polite, fail-fast HTTP requests.

Protects IP reputation by:
  1. Enforcing single-threaded per-host pacing with random jitter.
  2. Inspecting HTTP status codes, headers, and body snippets for Cloudflare,
     DataDome, Akamai, PerimeterX, Sucuri, Imperva, and HTTP 429/403 blocks.
  3. Tripping a persistent per-host 24-hour cooldown lockfile on the first
     confirmed WAF block or rate limit (never retrying into a block).
"""

from __future__ import annotations

import datetime
import json
import logging
import random
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

DEFAULT_COOLDOWN_HOURS = 24.0

WAF_BODY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "Cloudflare",
        re.compile(
            r"(Sorry, you have been blocked|Attention Required! \| Cloudflare|"
            r"Just a moment\.\.\.|cf-browser-verification|cdn-cgi/challenge-platform|"
            r"__cf_chl_|Ray ID:\s*<strong|Checking if the site connection is secure)",
            re.IGNORECASE,
        ),
    ),
    (
        "DataDome",
        re.compile(
            r"(datadome\.co/captcha|geo\.captcha-delivery\.com|dd\.js|DataDome CAPTCHA)",
            re.IGNORECASE,
        ),
    ),
    (
        "Akamai Bot Manager",
        re.compile(
            r"(Access Denied.*Reference #18\.|edgesuite\.net.*Access Denied|_abck)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "PerimeterX",
        re.compile(
            r"(px-captcha|perimeterx\.net|Human Verification.*Press & Hold)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "Sucuri Cloudproxy",
        re.compile(
            r"(Access Denied - Sucuri Website Firewall|sucuri\.net/privacy-policy)",
            re.IGNORECASE,
        ),
    ),
    (
        "Imperva Incapsula",
        re.compile(
            r"(_Incapsula_Resource|Incapsula incident ID)",
            re.IGNORECASE,
        ),
    ),
]


class WafCooldownError(RuntimeError):
    """Raised when a WAF/rate-limit block or active cooldown halts outbound requests."""

    def __init__(self, message: str, state: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.state = state or {}


def inspect_response_for_waf_block(
    status_code: int,
    headers: Dict[str, str],
    body_sample: str,
) -> Optional[Tuple[str, str]]:
    """Inspect status code, headers, and body snippet for WAF or rate-limit blocks."""
    lower_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}

    if status_code == 429:
        retry_after = lower_headers.get("retry-after", "unspecified")
        return ("HTTP 429 Rate Limit", f"HTTP 429 Too Many Requests (Retry-After: {retry_after})")

    if lower_headers.get("cf-mitigated", "").lower() == "challenge":
        return ("Cloudflare", "Header cf-mitigated: challenge")

    if "x-datadome" in lower_headers or "x-datadome-cid" in lower_headers:
        if status_code in (401, 403, 429):
            return ("DataDome", f"HTTP {status_code} with DataDome header")

    server_hdr = lower_headers.get("server", "").lower()
    if status_code in (403, 503):
        if "cloudflare" in server_hdr:
            return ("Cloudflare", f"HTTP {status_code} from server={server_hdr}")
        if "akamai" in server_hdr:
            return ("Akamai Bot Manager", f"HTTP {status_code} from server={server_hdr}")

    snippet = (body_sample or "")[:4096]
    for vendor, pattern in WAF_BODY_PATTERNS:
        if pattern.search(snippet):
            return (vendor, f"HTTP {status_code} matched {vendor} challenge/block signature")

    if status_code == 403:
        return ("HTTP 403 Forbidden", "HTTP 403 Forbidden response")

    return None


class WafReputationGuard:
    """Per-host pacing and persistent fail-fast cooldown guard."""

    def __init__(
        self,
        cooldown_state_path: Path,
        *,
        min_interval_seconds: float = 1.5,
        max_jitter_seconds: float = 1.5,
        cooldown_hours: float = DEFAULT_COOLDOWN_HOURS,
    ) -> None:
        self.cooldown_state_path = cooldown_state_path
        self.min_interval_seconds = min_interval_seconds
        self.max_jitter_seconds = max_jitter_seconds
        self.cooldown_hours = cooldown_hours
        self._last_host_request_ts: Dict[str, float] = {}

    def _load_state(self) -> Dict[str, Any]:
        if not self.cooldown_state_path.exists():
            return {"domain_cooldowns": {}}
        try:
            data = json.loads(self.cooldown_state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("domain_cooldowns", {})
                return data
        except Exception:
            logger.warning("Could not parse cooldown state at %s; starting fresh", self.cooldown_state_path)
        return {"domain_cooldowns": {}}

    def _save_state(self, state: Dict[str, Any]) -> None:
        self.cooldown_state_path.parent.mkdir(parents=True, exist_ok=True)
        self.cooldown_state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _extract_host(url: str) -> str:
        return (urlparse(url).hostname or "").lower()

    def assert_not_in_cooldown(self, url: str) -> None:
        """Raise WafCooldownError if the target hostname has an active cooldown lock."""
        host = self._extract_host(url)
        if not host:
            return
        state = self._load_state()
        entry = state.get("domain_cooldowns", {}).get(host)
        if not entry:
            return
        expires_at_str = entry.get("expires_at_utc")
        if not expires_at_str:
            return
        expires_at = datetime.datetime.fromisoformat(expires_at_str)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        if now_utc < expires_at:
            raise WafCooldownError(
                f"Active WAF cooldown for {host} until {expires_at_str} ({entry.get('vendor')}: {entry.get('reason')})",
                state=entry,
            )

    def trip_cooldown(self, url: str, vendor: str, reason: str, status_code: int) -> Dict[str, Any]:
        """Record a persistent cooldown lock for the target hostname."""
        host = self._extract_host(url)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        expires_at = now_utc + datetime.timedelta(hours=self.cooldown_hours)
        entry = {
            "host": host,
            "url": url,
            "vendor": vendor,
            "reason": reason,
            "status_code": status_code,
            "tripped_at_utc": now_utc.isoformat(),
            "expires_at_utc": expires_at.isoformat(),
        }
        state = self._load_state()
        state.setdefault("domain_cooldowns", {})[host] = entry
        self._save_state(state)
        logger.error("WAF cooldown tripped for %s: %s (%s)", host, vendor, reason)
        return entry

    def enforce_pacing(self, url: str) -> None:
        """Sleep as needed to enforce single-threaded per-host pacing with random jitter."""
        host = self._extract_host(url)
        if not host:
            return
        now_ts = time.monotonic()
        last_ts = self._last_host_request_ts.get(host)
        if last_ts is not None:
            delay = self.min_interval_seconds + random.uniform(0.0, self.max_jitter_seconds)
            elapsed = now_ts - last_ts
            if elapsed < delay:
                time.sleep(delay - elapsed)
        self._last_host_request_ts[host] = time.monotonic()

    def check_response_or_trip(
        self,
        url: str,
        status_code: int,
        headers: Dict[str, str],
        body_sample: str,
    ) -> None:
        """Inspect a live response and immediately trip cooldown + raise on any WAF/rate-limit block."""
        detected = inspect_response_for_waf_block(status_code, headers, body_sample)
        if detected is not None:
            vendor, reason = detected
            entry = self.trip_cooldown(url, vendor=vendor, reason=reason, status_code=status_code)
            raise WafCooldownError(f"Blocked by {vendor} on {url}: {reason}", state=entry)
