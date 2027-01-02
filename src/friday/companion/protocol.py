"""DUME-PROTO/2 binary framing, mutual HMAC-SHA256 auth, and per-frame integrity."""

from __future__ import annotations

import hashlib
import hmac
import struct
from dataclasses import dataclass
from enum import IntEnum

PROTO_MAGIC = b"DU"
PROTO_VERSION = 0x02
PROTO_HEADER_BYTES = 14
PROTO_MAX_PAYLOAD_BYTES = 520
PROTO_FRAME_TAG_BYTES = 16
PROTO_MAX_FRAME_BYTES = PROTO_HEADER_BYTES + PROTO_MAX_PAYLOAD_BYTES + PROTO_FRAME_TAG_BYTES
_HEADER_STRUCT = struct.Struct("<2sBBIIH")


class ProtoMsgType(IntEnum):
    HELLO = 0x01
    AUTH_CHALLENGE = 0x02
    AUTH_RESPONSE = 0x03
    AUTH_OK = 0x04
    AUTH_FAIL = 0x05

    ACTIVATION = 0x10
    AUDIO_START = 0x11
    AUDIO_FRAME = 0x12
    AUDIO_END = 0x13

    STT_STATUS = 0x20
    THINKING = 0x21
    RESPONSE_META = 0x22
    TTS_FRAME = 0x23
    TTS_END = 0x24

    CANCEL = 0x30
    MUTE = 0x31
    HEARTBEAT = 0x32
    ERROR = 0x3F


class ProtoErrorCode(IntEnum):
    NONE = 0
    MALFORMED_FRAME = 1
    UNSUPPORTED_VERSION = 2
    AUTH_FAILED = 3
    REPLAY_DETECTED = 4
    RATE_LIMITED = 5
    UTTERANCE_TOO_LONG = 6
    PROVIDER_UNAVAILABLE = 7
    ACTION_DENIED = 8
    TIMEOUT = 9


_VALID_TYPES = frozenset(int(t) for t in ProtoMsgType)
_PRE_AUTH_TYPES = frozenset(
    int(t)
    for t in (
        ProtoMsgType.HELLO,
        ProtoMsgType.AUTH_CHALLENGE,
        ProtoMsgType.AUTH_RESPONSE,
        ProtoMsgType.AUTH_OK,
        ProtoMsgType.AUTH_FAIL,
    )
)


def is_post_auth_type(msg_type: ProtoMsgType | int) -> bool:
    return int(msg_type) not in _PRE_AUTH_TYPES


@dataclass(frozen=True)
class ProtoFrame:
    msg_type: ProtoMsgType
    seq: int
    session_id: int
    payload: bytes = b""
    version: int = PROTO_VERSION


def compute_frame_tag(session_key: bytes, header_and_payload: bytes) -> bytes:
    """Compute 16-byte truncated HMAC-SHA256 tag over header || payload."""
    return hmac.new(session_key, header_and_payload, hashlib.sha256).digest()[:PROTO_FRAME_TAG_BYTES]


def encode_frame(frame: ProtoFrame, session_key: bytes | None = None) -> bytes:
    if len(frame.payload) > PROTO_MAX_PAYLOAD_BYTES:
        raise ValueError("Payload exceeds PROTO_MAX_PAYLOAD_BYTES")
    header = _HEADER_STRUCT.pack(
        PROTO_MAGIC,
        frame.version & 0xFF,
        int(frame.msg_type),
        frame.seq & 0xFFFFFFFF,
        frame.session_id & 0xFFFFFFFF,
        len(frame.payload),
    )
    body = header + frame.payload
    if session_key is not None and is_post_auth_type(frame.msg_type):
        return body + compute_frame_tag(session_key, body)
    return body


def decode_frame(
    buf: bytes | bytearray | memoryview,
    session_key: bytes | None = None,
) -> tuple[ProtoFrame | None, int, ProtoErrorCode]:
    """Decode one complete frame. Returns (frame, consumed_bytes, error_code)."""
    if len(buf) < PROTO_HEADER_BYTES:
        return None, 0, ProtoErrorCode.NONE

    magic, version, raw_type, seq, session_id, plen = _HEADER_STRUCT.unpack_from(buf, 0)
    if magic != PROTO_MAGIC:
        return None, 0, ProtoErrorCode.MALFORMED_FRAME
    if version != PROTO_VERSION:
        return None, 0, ProtoErrorCode.UNSUPPORTED_VERSION
    if raw_type not in _VALID_TYPES:
        return None, 0, ProtoErrorCode.MALFORMED_FRAME
    if plen > PROTO_MAX_PAYLOAD_BYTES:
        return None, 0, ProtoErrorCode.MALFORMED_FRAME

    needs_tag = is_post_auth_type(raw_type) and session_key is not None
    tag_len = PROTO_FRAME_TAG_BYTES if needs_tag else 0
    total = PROTO_HEADER_BYTES + plen + tag_len
    if len(buf) < total:
        return None, 0, ProtoErrorCode.NONE

    if is_post_auth_type(raw_type):
        if session_key is None:
            return None, 0, ProtoErrorCode.AUTH_FAILED
        body = bytes(buf[: PROTO_HEADER_BYTES + plen])
        tag = bytes(buf[PROTO_HEADER_BYTES + plen : total])
        expected_tag = compute_frame_tag(session_key, body)
        if not hmac.compare_digest(expected_tag, tag):
            return None, 0, ProtoErrorCode.AUTH_FAILED

    payload = bytes(buf[PROTO_HEADER_BYTES : PROTO_HEADER_BYTES + plen])
    return (
        ProtoFrame(
            msg_type=ProtoMsgType(raw_type),
            seq=seq,
            session_id=session_id,
            payload=payload,
            version=version,
        ),
        total,
        ProtoErrorCode.NONE,
    )


def compute_mutual_auth_mac(
    secret: bytes,
    domain: bytes,
    server_nonce: bytes,
    client_nonce: bytes,
    session_id: int,
    device_id: str,
) -> bytes:
    dev_bytes = device_id.encode("utf-8")[:32]
    msg = (
        domain
        + server_nonce
        + client_nonce
        + struct.pack("<IB", session_id & 0xFFFFFFFF, len(dev_bytes))
        + dev_bytes
    )
    return hmac.new(secret, msg, hashlib.sha256).digest()


def derive_session_key(
    secret: bytes,
    server_nonce: bytes,
    client_nonce: bytes,
    session_id: int,
) -> bytes:
    msg = b"SESSION" + server_nonce + client_nonce + struct.pack("<I", session_id & 0xFFFFFFFF)
    return hmac.new(secret, msg, hashlib.sha256).digest()
