"""Single-threaded, disk-cached HTTP client for Elitebet's encrypted /api/sports/* endpoints."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from curl_cffi import requests as cffi_requests

from elitebet.aes_gcm_codec import (
    ElitebetCodecError,
    decrypt_response_payload,
    encrypt_request_payload,
)
from elitebet.waf_reputation_guard import WafCooldownError, WafReputationGuard

logger = logging.getLogger(__name__)

BASE_URL = "https://www.elitebet.com.au"
DEFAULT_REFERER = "https://www.elitebet.com.au/sports/Basketball/NBA/BASK"


class ElitebetApiError(RuntimeError):
    """Raised when an Elitebet API call fails or returns an application-level error."""


def _sanitize_cache_key(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_")


class ElitebetApiClient:
    """Client for Elitebet's encrypted non-SGM sports endpoints.

    Features:
      - AES-256-GCM request encryption + x-api-key header + response decryption.
      - Write-once local disk caching (so parsing and verification run offline).
      - Single-threaded jittered pacing and fail-fast WAF cooldown guard.
      - Proxy support via ELITEBET_PROXY (e.g. socks5h://127.0.0.1:1080).
    """

    def __init__(
        self,
        *,
        cache_dir: Path,
        cooldown_state_path: Path,
        proxy_url: Optional[str] = None,
        offline_only: bool = False,
        use_cache: bool = True,
        min_delay_seconds: float = 1.5,
        max_jitter_seconds: float = 1.5,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.proxy_url = (proxy_url if proxy_url is not None else os.environ.get("ELITEBET_PROXY", "")).strip() or None
        self.offline_only = offline_only
        self.use_cache = use_cache
        self.timeout_seconds = timeout_seconds
        self.guard = WafReputationGuard(
            cooldown_state_path=cooldown_state_path,
            min_interval_seconds=min_delay_seconds,
            max_jitter_seconds=max_jitter_seconds,
        )
        self._session: Optional[cffi_requests.Session] = None
        self.live_requests_made = 0
        self.cache_hits = 0

    def _get_session(self) -> cffi_requests.Session:
        if self._session is None:
            proxies = {"http": self.proxy_url, "https": self.proxy_url} if self.proxy_url else None
            self._session = cffi_requests.Session(impersonate="chrome120", proxies=proxies)
        return self._session

    def close(self) -> None:
        if self._session is not None:
            self._session.close()
            self._session = None

    def __enter__(self) -> "ElitebetApiClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _cache_path(self, endpoint_name: str, cache_key: str) -> Path:
        safe_name = _sanitize_cache_key(f"{endpoint_name}__{cache_key}")
        return self.cache_dir / f"{safe_name}.json"

    def _post_encrypted(
        self,
        endpoint_path: str,
        payload: Dict[str, Any],
        *,
        cache_key: str,
        referer: str = DEFAULT_REFERER,
    ) -> Dict[str, Any]:
        endpoint_name = endpoint_path.rstrip("/").split("/")[-1]
        cache_file = self._cache_path(endpoint_name, cache_key)

        if self.use_cache and cache_file.exists():
            self.cache_hits += 1
            return json.loads(cache_file.read_text(encoding="utf-8"))

        if self.offline_only:
            raise ElitebetApiError(
                f"Offline mode enabled and cache miss for {endpoint_path} ({cache_file})"
            )

        url = f"{BASE_URL}{endpoint_path}"
        self.guard.assert_not_in_cooldown(url)
        self.guard.enforce_pacing(url)

        encrypted_body = encrypt_request_payload(payload)
        headers = {
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": referer,
            "x-api-key": encrypted_body["iv"],
        }

        try:
            response = self._get_session().post(
                url,
                json=encrypted_body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
            self.live_requests_made += 1
        except Exception as exc:
            raise ElitebetApiError(f"Network error calling {url}: {exc}") from exc

        resp_headers = {str(k): str(v) for k, v in response.headers.items()}
        body_text = response.text or ""
        self.guard.check_response_or_trip(url, response.status_code, resp_headers, body_text)

        if response.status_code != 200:
            raise ElitebetApiError(f"Unexpected HTTP {response.status_code} from {url}")

        try:
            raw_json = response.json()
        except Exception as exc:
            raise ElitebetApiError(f"Non-JSON response from {url}: {exc}") from exc

        try:
            decrypted = decrypt_response_payload(raw_json)
        except ElitebetCodecError as exc:
            raise ElitebetApiError(f"Decryption failed for {url}: {exc}") from exc

        if not isinstance(decrypted, dict):
            raise ElitebetApiError(f"Expected dict decrypted payload from {url}, got {type(decrypted).__name__}")
        if decrypted.get("error") is True:
            raise ElitebetApiError(f"API error from {url}: {decrypted.get('desc') or decrypted}")

        if self.use_cache:
            cache_file.write_text(
                json.dumps(decrypted, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        return decrypted

    def get_round_matches(self, sportcode: str = "Basketball", sportgroup: str = "NBA") -> Dict[str, Any]:
        """Fetch all upcoming matches for a sport and league."""
        payload = {"sportcode": sportcode, "sportgroup": sportgroup, "clientid": ""}
        return self._post_encrypted(
            "/api/sports/GetRoundMatches",
            payload,
            cache_key=f"{sportcode}_{sportgroup}",
        )

    def get_event_match(self, eventid: str | int) -> Dict[str, Any]:
        """Fetch main productmenu and non-SGM submarket index for a single match."""
        event_id_str = str(eventid)
        payload = {
            "eventid": event_id_str,
            "submarketgroup": True,
            "sgm": False,
            "clientid": "",
            "promo": 0,
        }
        return self._post_encrypted(
            "/api/sports/GetEventMatch",
            payload,
            cache_key=event_id_str,
            referer=f"{BASE_URL}/sports/Basketball/NBA/{event_id_str}/BASK",
        )

    def get_event_comp(self, submarket_eventid: str | int, parent_eventid: str | int = "") -> Dict[str, Any]:
        """Fetch competitors and prices for a single non-SGM submarket."""
        sub_id = int(submarket_eventid)
        payload = {"eventid": sub_id, "clientid": ""}
        referer = (
            f"{BASE_URL}/sports/Basketball/NBA/{parent_eventid}/BASK"
            if parent_eventid
            else DEFAULT_REFERER
        )
        return self._post_encrypted(
            "/api/sports/GetEventComp",
            payload,
            cache_key=str(sub_id),
            referer=referer,
        )
