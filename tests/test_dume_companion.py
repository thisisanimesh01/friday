"""Deterministic tests for the FRIDAY D.U.M.-E. companion adapter."""

from __future__ import annotations

import io
import socket
import struct
import threading
import wave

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
    compute_auth_mac,
    decode_frame,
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


def test_protocol_encode_decode_and_fail_closed():
    frame = ProtoFrame(msg_type=ProtoMsgType.HEARTBEAT, seq=7, session_id=42, payload=b"\x01\x02\x03\x04")
    wire = encode_frame(frame)
    decoded, consumed, err = decode_frame(wire)
    assert err == ProtoErrorCode.NONE
    assert consumed == len(wire)
    assert decoded == frame

    # Bad magic
    bad_magic = b"XX" + wire[2:]
    _, _, err = decode_frame(bad_magic)
    assert err == ProtoErrorCode.MALFORMED_FRAME

    # Unsupported version
    bad_ver = PROTO_MAGIC + bytes([99]) + wire[3:]
    _, _, err = decode_frame(bad_ver)
    assert err == ProtoErrorCode.UNSUPPORTED_VERSION

    # Oversized payload
    bad_len = struct.pack("<2sBBIIH", PROTO_MAGIC, PROTO_VERSION, int(ProtoMsgType.HEARTBEAT), 1, 1, PROTO_MAX_PAYLOAD_BYTES + 1)
    _, _, err = decode_frame(bad_len)
    assert err == ProtoErrorCode.MALFORMED_FRAME


def test_auth_pairing_revocation_and_rate_limit():
    reg = DeviceRegistry(max_requests_per_minute=2)
    secret = b"test-secret-key-0123456789abcdef"
    reg.pair_device("dume-01", secret)
    assert reg.is_paired("dume-01")

    nonce = b"0123456789abcdef"
    mac = compute_auth_mac(secret, nonce, 100, "dume-01")
    assert reg.verify_auth("dume-01", nonce, 100, mac)
    assert not reg.verify_auth("dume-01", nonce, 100, b"\x00" * 32)
    assert not reg.verify_auth("unknown", nonce, 100, mac)

    assert reg.allow_request("dume-01", now_s=10.0)
    assert reg.allow_request("dume-01", now_s=11.0)
    assert not reg.allow_request("dume-01", now_s=12.0)
    assert reg.allow_request("dume-01", now_s=75.0)

    assert reg.revoke_device("dume-01")
    assert not reg.is_paired("dume-01")
    assert not reg.verify_auth("dume-01", nonce, 100, mac)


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
    wav = _make_wav_24k(480)  # 20 ms @ 24 kHz -> 320 samples @ 16 kHz -> 2 frames (256 + 64)
    frames = wav_bytes_to_dume_frames(wav)
    assert len(frames) == 2
    assert len(frames[0]) == 256 * 2
    assert len(frames[1]) == 64 * 2


def test_disabled_by_default_and_end_to_end_authenticated_session():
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

            def send(mt: ProtoMsgType, payload: bytes = b"", sid: int = 0) -> None:
                nonlocal seq
                sock.sendall(encode_frame(ProtoFrame(mt, seq, sid, payload)))
                seq += 1

            def recv_one() -> ProtoFrame:
                while True:
                    f, consumed, err = decode_frame(rx)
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
            mac = compute_auth_mac(secret, chal.payload, sid, "dume-sim-01")
            send(ProtoMsgType.AUTH_RESPONSE, bytes([len(dev)]) + dev + mac, sid=sid)
            ok = recv_one()
            assert ok.msg_type == ProtoMsgType.AUTH_OK

            # Send utterance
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
    finally:
        srv.stop()
        worker.join(timeout=2.0)
