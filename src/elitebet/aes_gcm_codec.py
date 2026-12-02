"""AES-256-GCM request/response codec for Elitebet's /api/sports/* endpoints.

Reverse-engineered from Elitebet's Next.js frontend bundle
(_app-abdd7e4eef0a9f55.js, modules 75040 and 75274):
  - Key: SHA-256 digest of the client secret string "gbB5kWCkg29w=Ega3fsV"
  - Request envelope: {"payload": b64(ct), "iv": b64(12B iv), "tag": b64(16B tag), "tm": epoch_ms}
  - Required request header: x-api-key = <iv>
  - Response envelope: {"resp": b64(ct), "iv": b64(12B iv), "tag": b64(16B tag)}
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from typing import Any, Dict

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_KEY_MATERIAL = b"gbB5kWCkg29w=Ega3fsV"
_AES_KEY = hashlib.sha256(_KEY_MATERIAL).digest()
_GCM_IV_BYTES = 12
_GCM_TAG_BYTES = 16


class ElitebetCodecError(ValueError):
    """Raised when an encrypted request or response envelope is invalid."""


def encrypt_request_payload(
    data: Dict[str, Any],
    *,
    iv_bytes: bytes | None = None,
    timestamp_ms: int | None = None,
) -> Dict[str, Any]:
    """Encrypt a JSON-serializable request dictionary into Elitebet's AES-256-GCM envelope."""
    iv = iv_bytes if iv_bytes is not None else os.urandom(_GCM_IV_BYTES)
    if len(iv) != _GCM_IV_BYTES:
        raise ElitebetCodecError(f"AES-GCM IV must be {_GCM_IV_BYTES} bytes, got {len(iv)}")

    plaintext = json.dumps(data, separators=(",", ":")).encode("utf-8")
    ciphertext_with_tag = AESGCM(_AES_KEY).encrypt(iv, plaintext, None)
    ciphertext = ciphertext_with_tag[:-_GCM_TAG_BYTES]
    tag = ciphertext_with_tag[-_GCM_TAG_BYTES:]

    return {
        "payload": base64.b64encode(ciphertext).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
        "tm": timestamp_ms if timestamp_ms is not None else int(time.time() * 1000),
    }


def decrypt_response_payload(envelope: Dict[str, Any]) -> Any:
    """Decrypt an Elitebet AES-256-GCM response envelope (or request envelope) into Python data."""
    if not isinstance(envelope, dict):
        raise ElitebetCodecError(f"Expected dict envelope, got {type(envelope).__name__}")

    ct_b64 = envelope.get("resp") if "resp" in envelope else envelope.get("payload")
    iv_b64 = envelope.get("iv")
    tag_b64 = envelope.get("tag")
    if not ct_b64 or not iv_b64 or not tag_b64:
        raise ElitebetCodecError("Envelope missing required fields ('resp'/'payload', 'iv', 'tag')")

    try:
        ciphertext = base64.b64decode(ct_b64)
        iv = base64.b64decode(iv_b64)
        tag = base64.b64decode(tag_b64)
        plaintext = AESGCM(_AES_KEY).decrypt(iv, ciphertext + tag, None)
        return json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise ElitebetCodecError(f"Failed to decrypt Elitebet payload: {exc}") from exc
