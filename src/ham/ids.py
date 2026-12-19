"""Time-sortable memory ids.

Ids follow the ULID layout using only the standard library: a 48-bit millisecond Unix
timestamp followed by 80 random bits, encoded as 26 characters of Crockford base32.
Because the timestamp comes first, sorting ids as strings sorts them by creation time.

Ids generated in the same millisecond by the same process stay ordered: the random
part of the previous id is incremented instead of drawing a new one.
"""

from __future__ import annotations

import secrets
import threading
import time

CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ID_LENGTH = 26

_TIMESTAMP_CHARS = 10
_RANDOM_CHARS = 16
_RANDOM_BITS = 80
_MAX_RANDOM = (1 << _RANDOM_BITS) - 1

_lock = threading.Lock()
_last_ms = -1
_last_random = 0


def _encode(value: int, length: int) -> str:
    """Encode a non-negative integer as fixed-width Crockford base32."""
    chars = []
    for _ in range(length):
        value, index = divmod(value, 32)
        chars.append(CROCKFORD_ALPHABET[index])
    return "".join(reversed(chars))


def _next_parts(now_ms: int) -> tuple[int, int]:
    """Return the (timestamp, random) pair for the next id, keeping ids monotonic."""
    global _last_ms, _last_random
    with _lock:
        if now_ms <= _last_ms:
            # Same millisecond (or the clock went backwards): stay on the last timestamp
            # and bump the random part so the new id still sorts after the previous one.
            now_ms = _last_ms
            if _last_random >= _MAX_RANDOM:
                now_ms += 1
                _last_random = secrets.randbits(_RANDOM_BITS)
            else:
                _last_random += 1
        else:
            _last_random = secrets.randbits(_RANDOM_BITS)
        _last_ms = now_ms
        return now_ms, _last_random


def new_id(now_ms: int | None = None) -> str:
    """Return a new 26-character, time-sortable id."""
    if now_ms is None:
        now_ms = time.time_ns() // 1_000_000
    timestamp, randomness = _next_parts(now_ms)
    return _encode(timestamp, _TIMESTAMP_CHARS) + _encode(randomness, _RANDOM_CHARS)


def is_valid_id(value: object) -> bool:
    """Return True if ``value`` looks like an id produced by :func:`new_id`."""
    return (
        isinstance(value, str)
        and len(value) == ID_LENGTH
        and all(char in CROCKFORD_ALPHABET for char in value)
    )
