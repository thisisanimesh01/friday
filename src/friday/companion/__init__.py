"""Disabled-by-default authenticated companion adapter for D.U.M.-E. devices."""

from friday.companion.auth import DeviceCredential, DeviceRegistry
from friday.companion.policy import RemoteActionPolicy, RemoteRiskTier
from friday.companion.protocol import (
    PROTO_HEADER_BYTES,
    PROTO_MAX_FRAME_BYTES,
    PROTO_MAX_PAYLOAD_BYTES,
    PROTO_VERSION,
    ProtoErrorCode,
    ProtoFrame,
    ProtoMsgType,
    compute_mutual_auth_mac,
    decode_frame,
    derive_session_key,
    encode_frame,
)
from friday.companion.server import CompanionConfig, CompanionServer

__all__ = [
    "CompanionConfig",
    "CompanionServer",
    "DeviceCredential",
    "DeviceRegistry",
    "PROTO_HEADER_BYTES",
    "PROTO_MAX_FRAME_BYTES",
    "PROTO_MAX_PAYLOAD_BYTES",
    "PROTO_VERSION",
    "ProtoErrorCode",
    "ProtoFrame",
    "ProtoMsgType",
    "RemoteActionPolicy",
    "RemoteRiskTier",
    "compute_mutual_auth_mac",
    "decode_frame",
    "derive_session_key",
    "encode_frame",
]
