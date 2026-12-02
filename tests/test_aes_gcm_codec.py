"""Unit tests for Elitebet's AES-256-GCM request/response codec."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.aes_gcm_codec import (
    ElitebetCodecError,
    decrypt_response_payload,
    encrypt_request_payload,
)


class TestAesGcmCodec(unittest.TestCase):
    def test_round_trip_request_and_response(self) -> None:
        original = {"sportcode": "Basketball", "sportgroup": "NBA", "clientid": ""}
        envelope = encrypt_request_payload(original, timestamp_ms=1796164337942)
        self.assertEqual(set(envelope.keys()), {"payload", "iv", "tag", "tm"})
        self.assertEqual(envelope["tm"], 1796164337942)

        # Decrypt request envelope directly
        self.assertEqual(decrypt_response_payload(envelope), original)

        # Decrypt response-style envelope ("resp" key)
        resp_envelope = {
            "resp": envelope["payload"],
            "iv": envelope["iv"],
            "tag": envelope["tag"],
        }
        self.assertEqual(decrypt_response_payload(resp_envelope), original)

    def test_tampered_tag_raises(self) -> None:
        envelope = encrypt_request_payload({"eventid": "4314950"})
        envelope["tag"] = "AAAAAAAAAAAAAAAAAAAAAA=="
        with self.assertRaises(ElitebetCodecError):
            decrypt_response_payload(envelope)

    def test_missing_fields_raises(self) -> None:
        with self.assertRaises(ElitebetCodecError):
            decrypt_response_payload({"resp": "abc"})

    def test_offline_har_decryption_if_present(self) -> None:
        har_path = REPO_ROOT / "captures" / "www.elitebet.com.au.har"
        if not har_path.exists():
            self.skipTest("Local HAR capture not present")
        har = json.loads(har_path.read_text(encoding="utf-8", errors="replace"))
        found_round = False
        for entry in har.get("log", {}).get("entries", []):
            url = entry.get("request", {}).get("url", "")
            if url.endswith("/api/sports/GetRoundMatches"):
                res_text = entry.get("response", {}).get("content", {}).get("text", "")
                decrypted = decrypt_response_payload(json.loads(res_text))
                self.assertFalse(decrypted.get("error"))
                self.assertGreaterEqual(len(decrypted["data"]["roundMatch"]), 5)
                found_round = True
                break
        self.assertTrue(found_round)


if __name__ == "__main__":
    unittest.main()
