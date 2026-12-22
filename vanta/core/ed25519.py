"""A small Ed25519 sign and verify in pure Python (RFC 8032).

VANTA uses it to check its update manifest against the public key built
into the app. It has no dependency and no network. It uses the 32-byte seed
key form: no prehash and no context.
"""
from __future__ import annotations

import hashlib

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = (-121665 * pow(121666, P - 2, P)) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)


def _inv(value: int) -> int:
    return pow(value % P, P - 2, P)


def _x_from_y(y: int, sign: int):
    y2 = y * y % P
    x2 = (y2 - 1) * _inv(D * y2 + 1) % P
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P != 0:
        x = x * SQRT_M1 % P
    if (x * x - x2) % P != 0:
        return None
    if x == 0 and sign:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


def _base_point():
    y = 4 * _inv(5) % P
    x = _x_from_y(y, 0)
    return (x, y, 1, x * y % P)


BASE = _base_point()


def _add(p1, p2):
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = (y1 - x1) * (y2 - x2) % P
    b = (y1 + x1) * (y2 + x2) % P
    c = t1 * 2 * D * t2 % P
    d = z1 * 2 * z2 % P
    e = (b - a) % P
    f = (d - c) % P
    g = (d + c) % P
    h = (b + a) % P
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _double(point):
    x, y, z, _t = point
    a = x * x % P
    b = y * y % P
    c = 2 * z * z % P
    h = (a + b) % P
    e = (h - (x + y) * (x + y)) % P
    g = (a - b) % P
    f = (c + g) % P
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _scalarmult(point, scalar: int):
    result = (0, 1, 1, 0)
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _add(result, addend)
        addend = _double(addend)
        scalar >>= 1
    return result


def _compress(point) -> bytes:
    x, y, z, _t = point
    zinv = _inv(z)
    x = x * zinv % P
    y = y * zinv % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(data: bytes):
    if not isinstance(data, (bytes, bytearray)) or len(data) != 32:
        return None
    raw = bytes(data)
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    if y >= P:
        return None
    x = _x_from_y(y, raw[31] >> 7)
    if x is None:
        return None
    return (x, y, 1, x * y % P)


def _equal(p1, p2) -> bool:
    x1, y1, z1, _t1 = p1
    x2, y2, z2, _t2 = p2
    return (x1 * z2 - x2 * z1) % P == 0 and (y1 * z2 - y2 * z1) % P == 0


def _secret_scalar(digest: bytes) -> int:
    scalar = int.from_bytes(digest[:32], "little")
    scalar &= (1 << 254) - 8
    scalar |= 1 << 254
    return scalar


def public_key(seed: bytes) -> bytes:
    """The 32-byte public key for a 32-byte seed."""
    seed = bytes(seed)
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    digest = hashlib.sha512(seed).digest()
    return _compress(_scalarmult(BASE, _secret_scalar(digest)))


def sign(seed: bytes, message: bytes) -> bytes:
    """The 64-byte signature for a message under a 32-byte seed."""
    seed = bytes(seed)
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    digest = hashlib.sha512(seed).digest()
    scalar = _secret_scalar(digest)
    prefix = digest[32:]
    nonce = int.from_bytes(
        hashlib.sha512(prefix + bytes(message)).digest(), "little"
    ) % L
    r_bytes = _compress(_scalarmult(BASE, nonce))
    key = _compress(_scalarmult(BASE, scalar))
    challenge = int.from_bytes(
        hashlib.sha512(r_bytes + key + bytes(message)).digest(), "little"
    ) % L
    s = (nonce + challenge * scalar) % L
    return r_bytes + s.to_bytes(32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """True only for one valid signature under one valid 32-byte key."""
    try:
        public = bytes(public)
        signature = bytes(signature)
        message = bytes(message)
    except TypeError:
        return False
    if len(public) != 32 or len(signature) != 64:
        return False
    key_point = _decompress(public)
    r_bytes = signature[:32]
    r_point = _decompress(r_bytes)
    if key_point is None or r_point is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= L:
        return False
    challenge = int.from_bytes(
        hashlib.sha512(r_bytes + public + message).digest(), "little"
    ) % L
    return _equal(_scalarmult(BASE, s), _add(r_point, _scalarmult(key_point, challenge)))


def public_from_hex(text: str) -> bytes | None:
    try:
        data = bytes.fromhex(str(text).strip())
    except (ValueError, TypeError):
        return None
    return data if len(data) == 32 else None


def signature_from_text(text: str) -> bytes | None:
    """Read a 64-byte signature written as hex or base64."""
    import base64

    raw = str(text or "").strip()
    if not raw:
        return None
    compact = "".join(raw.split())
    if len(compact) == 128:
        try:
            data = bytes.fromhex(compact)
        except ValueError:
            data = b""
        if len(data) == 64:
            return data
    try:
        data = base64.b64decode(compact, validate=True)
    except (ValueError, TypeError):
        return None
    return data if len(data) == 64 else None


def verify_hex(public_hex: str, message: bytes, signature_text: str) -> bool:
    key = public_from_hex(public_hex)
    signature = signature_from_text(signature_text)
    if key is None or signature is None:
        return False
    return verify(key, message, signature)


__all__ = [
    "L",
    "P",
    "public_from_hex",
    "public_key",
    "sign",
    "signature_from_text",
    "verify",
    "verify_hex",
]
