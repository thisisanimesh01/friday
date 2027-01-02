"""Deterministic tests for the FRIDAY D.U.M.-E. companion adapter (Phase 6 hardened)."""

from __future__ import annotations

import io
import os
import socket
import struct
import threading
import wave

import pytest

from friday.companion.audio_bridge import DUME_SAMPLE_RATE, wav_bytes_to_dume_frames
from friday.companion.auth import DeviceRegistry
from friday.companion.policy import RemoteActionPolicy, RemoteRiskTier
from friday.companion.protocol import (
    PROTO_MAGIC,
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


def _make_wav_24k(num_samples: int = 480) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        samples = [1200 if (i % 2 == 0) else -1200 for i in range(num_samples)]
        wf.writeframes(struct.pack(f"<{num_samples}h", *samples))
    return buf.getvalue()


def test_protocol_encode_decode_per_frame_hmac_and_fail_closed():
    session_key = b"k" * 32
    frame = ProtoFrame(msg_type=ProtoMsgType.HEARTBEAT, seq=7, session_id=42, payload=b"\x01\x02\x03\x04")
    wire = encode_frame(frame, session_key=session_key)
    decoded, consumed, err = decode_frame(wire, session_key=session_key)
    assert err == ProtoErrorCode.NONE
    assert consumed == len(wire)
    assert decoded == frame

    # Tampered payload or tag must fail closed with AUTH_FAILED
    tampered = bytearray(wire)
    tampered[-1] ^= 0xFF
    _, _, err = decode_frame(tampered, session_key=session_key)
    assert err == ProtoErrorCode.AUTH_FAILED

    # Post-auth frame without session key must fail closed
    _, _, err = decode_frame(wire, session_key=None)
    assert err == ProtoErrorCode.AUTH_FAILED

    # Bad magic
    bad_magic = b"XX" + wire[2:]
    _, _, err = decode_frame(bad_magic, session_key=session_key)
    assert err == ProtoErrorCode.MALFORMED_FRAME

    # Unsupported version (including v1 downgrade attempt)
    bad_ver = PROTO_MAGIC + bytes([1]) + wire[3:]
    _, _, err = decode_frame(bad_ver, session_key=session_key)
    assert err == ProtoErrorCode.UNSUPPORTED_VERSION

    # Oversized payload
    bad_len = struct.pack("<2sBBIIH", PROTO_MAGIC, PROTO_VERSION, int(ProtoMsgType.HEARTBEAT), 1, 1, PROTO_MAX_PAYLOAD_BYTES + 1)
    _, _, err = decode_frame(bad_len, session_key=session_key)
    assert err == ProtoErrorCode.MALFORMED_FRAME


def test_auth_pairing_mutual_mac_rotation_revocation_and_rate_limit():
    reg = DeviceRegistry(max_requests_per_minute=2)
    secret = b"test-secret-key-0123456789abcdef"
    reg.pair_device("dume-01", secret)
    assert reg.is_paired("dume-01")

    s_nonce = b"0123456789abcdef"
    c_nonce = b"fedcba9876543210"
    c_mac = compute_mutual_auth_mac(secret, b"C2S", s_nonce, c_nonce, 100, "dume-01")
    res = reg.verify_and_derive_session("dume-01", s_nonce, c_nonce, 100, c_mac)
    assert res is not None
    s_mac, skey = res
    assert s_mac == compute_mutual_auth_mac(secret, b"S2C", s_nonce, c_nonce, 100, "dume-01")
    assert skey == derive_session_key(secret, s_nonce, c_nonce, 100)

    assert reg.verify_and_derive_session("dume-01", s_nonce, c_nonce, 100, b"\x00" * 32) is None
    assert reg.verify_and_derive_session("unknown", s_nonce, c_nonce, 100, c_mac) is None

    # Key rotation invalidates old secret
    new_secret = b"rotated-secret-0123456789abcdef0"
    assert reg.rotate_device_secret("dume-01", new_secret) == 2
    assert reg.verify_and_derive_session("dume-01", s_nonce, c_nonce, 100, c_mac) is None
    c_mac2 = compute_mutual_auth_mac(new_secret, b"C2S", s_nonce, c_nonce, 100, "dume-01")
    assert reg.verify_and_derive_session("dume-01", s_nonce, c_nonce, 100, c_mac2) is not None

    assert reg.allow_request("dume-01", now_s=10.0)
    assert reg.allow_request("dume-01", now_s=11.0)
    assert not reg.allow_request("dume-01", now_s=12.0)
    assert reg.allow_request("dume-01", now_s=75.0)

    assert reg.revoke_device("dume-01")
    assert not reg.is_paired("dume-01")
    assert reg.rotate_device_secret("dume-01", b"another-secret-0123456789abcdef") is None
    assert reg.verify_and_derive_session("dume-01", s_nonce, c_nonce, 100, c_mac2) is None


def test_non_loopback_plaintext_refused_and_tls_requires_certs():
    reg = DeviceRegistry()
    # Non-loopback without TLS must fail closed
    lan_plaintext = CompanionServer(
        CompanionConfig(enabled=True, host="0.0.0.0", port=0, tls_enabled=False),
        reg,
    )
    assert not lan_plaintext.start()

    # TLS without cert/key must raise ValueError
    tls_missing = CompanionServer(
        CompanionConfig(enabled=True, host="0.0.0.0", port=0, tls_enabled=True),
        reg,
    )
    with pytest.raises(ValueError):
        tls_missing.start()


def test_remote_policy_denies_protected_paths_and_privileged_actions():
    policy = RemoteActionPolicy()

    ok = policy.evaluate("What is the weather today?")
    assert ok.allowed
    assert ok.tier == RemoteRiskTier.READ_ONLY_QUERY

    denied_protected = policy.evaluate("Open ~/Desktop/me and she/photo.jpg")
    assert not denied_protected.allowed
    assert denied_protected.reason == "protected_path_denied"

    denied_shell = policy.evaluate("Run terminal command ls")
    assert not denied_shell.allowed
    assert denied_shell.reason == "remote_privilege_denied"

    denied_danger = policy.evaluate("Please delete all files now")
    assert not denied_danger.allowed
    assert denied_danger.reason == "dangerous_command_denied"


def test_wav_24k_to_16k_dume_pcm_frames():
    wav = _make_wav_24k(480)
    frames = wav_bytes_to_dume_frames(wav)
    assert len(frames) == 2
    assert len(frames[0]) == 256 * 2
    assert len(frames[1]) == 64 * 2


def test_disabled_by_default_and_end_to_end_mutual_auth_session():
    reg = DeviceRegistry()
    secret = b"synthetic-device-secret-01234567"
    reg.pair_device("dume-sim-01", secret)

    disabled_srv = CompanionServer(CompanionConfig(enabled=False), reg)
    assert not disabled_srv.start()

    seen_voices: list[str] = []

    def fake_stt(pcm: bytes, rate: int) -> str:
        assert rate == DUME_SAMPLE_RATE
        assert len(pcm) > 0
        return "Hello Friday, tell me a quick joke."

    def fake_chat(text: str) -> tuple[str, int]:
        assert "joke" in text
        return "Why did the robot smile? Because it was well grounded.", 1

    def fake_tts(text: str, voice: str) -> bytes:
        seen_voices.append(voice)
        assert voice == "hannah"
        return _make_wav_24k(480)

    srv = CompanionServer(
        CompanionConfig(enabled=True, host="127.0.0.1", port=0),
        reg,
        stt_fn=fake_stt,
        chat_fn=fake_chat,
        tts_fn=fake_tts,
    )
    server_sock, client_sock = socket.socketpair()
    worker = threading.Thread(target=srv._handle_client, args=(server_sock,), daemon=True)
    worker.start()
    try:
        with client_sock as sock:
            sock.settimeout(3.0)
            rx = bytearray()
            seq = 1
            skey: bytes | None = None

            def send(mt: ProtoMsgType, payload: bytes = b"", sid: int = 0) -> None:
                nonlocal seq
                sock.sendall(encode_frame(ProtoFrame(mt, seq, sid, payload), session_key=skey))
                seq += 1

            def recv_one() -> ProtoFrame:
                while True:
                    f, consumed, err = decode_frame(rx, session_key=skey)
                    assert err == ProtoErrorCode.NONE
                    if f is not None:
                        del rx[:consumed]
                        return f
                    chunk = sock.recv(2048)
                    assert chunk
                    rx.extend(chunk)

            dev = b"dume-sim-01"
            send(ProtoMsgType.HELLO, bytes([len(dev)]) + dev + b"\x01")
            chal = recv_one()
            assert chal.msg_type == ProtoMsgType.AUTH_CHALLENGE
            sid = chal.session_id
            c_nonce = os.urandom(16)
            c_mac = compute_mutual_auth_mac(secret, b"C2S", chal.payload, c_nonce, sid, "dume-sim-01")
            send(ProtoMsgType.AUTH_RESPONSE, bytes([len(dev)]) + dev + c_nonce + c_mac, sid=sid)
            ok = recv_one()
            assert ok.msg_type == ProtoMsgType.AUTH_OK
            expected_s_mac = compute_mutual_auth_mac(secret, b"S2C", chal.payload, c_nonce, sid, "dume-sim-01")
            assert ok.payload == expected_s_mac
            skey = derive_session_key(secret, chal.payload, c_nonce, sid)

            # Send utterance with per-frame HMAC
            send(ProtoMsgType.AUDIO_START, struct.pack("<HBBI", 16000, 1, 16, 1), sid=sid)
            send(ProtoMsgType.AUDIO_FRAME, b"\x10\x00" * 64, sid=sid)
            send(ProtoMsgType.AUDIO_END, struct.pack("<IH", 1, 1), sid=sid)

            received_types: list[ProtoMsgType] = []
            while True:
                msg = recv_one()
                received_types.append(msg.msg_type)
                if msg.msg_type == ProtoMsgType.TTS_END:
                    break

            assert ProtoMsgType.THINKING in received_types
            assert ProtoMsgType.RESPONSE_META in received_types
            assert ProtoMsgType.TTS_FRAME in received_types
            assert seen_voices == ["hannah"]

            # Mid-session revocation must reject subsequent requests
            reg.revoke_device("dume-sim-01")
            send(ProtoMsgType.HEARTBEAT, b"\x01\x02", sid=sid)
            revoked_msg = recv_one()
            assert revoked_msg.msg_type == ProtoMsgType.AUTH_FAIL
    finally:
        srv.stop()
        worker.join(timeout=2.0)
