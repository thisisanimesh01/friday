"""Disabled-by-default authenticated TLS/loopback companion server for D.U.M.-E."""

from __future__ import annotations

import os
import socket
import ssl
import struct
import threading
from dataclasses import dataclass
from typing import Callable

from friday.companion.audio_bridge import (
    DUME_SAMPLE_RATE,
    synthesize_hannah_wav,
    wav_bytes_to_dume_frames,
)
from friday.companion.auth import DeviceRegistry
from friday.companion.policy import RemoteActionPolicy
from friday.companion.protocol import (
    PROTO_MAX_FRAME_BYTES,
    ProtoErrorCode,
    ProtoFrame,
    ProtoMsgType,
    decode_frame,
    encode_frame,
)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


@dataclass
class CompanionConfig:
    enabled: bool = False  # Disabled by default
    host: str = "127.0.0.1"  # Loopback-only by default
    port: int = 0
    max_utterance_frames: int = 313  # ~5.0s @ 16ms/frame
    socket_timeout_s: float = 5.0
    tls_enabled: bool = False
    tls_cert_path: str | None = None
    tls_key_path: str | None = None
    tls_ca_path: str | None = None  # Optional client CA for mTLS
    allow_plaintext_loopback: bool = True


class CompanionServer:
    """Authenticated TLS/loopback server bridging D.U.M.-E. to FRIDAY STT/Chat/Hannah."""

    def __init__(
        self,
        config: CompanionConfig,
        registry: DeviceRegistry,
        *,
        stt_fn: Callable[[bytes, int], str] | None = None,
        chat_fn: Callable[[str], tuple[str, int]] | None = None,
        tts_fn: Callable[[str, str], bytes] | None = None,
        policy: RemoteActionPolicy | None = None,
    ) -> None:
        self._cfg = config
        self._registry = registry
        self._stt_fn = stt_fn
        self._chat_fn = chat_fn
        self._tts_fn = tts_fn
        self._policy = policy or RemoteActionPolicy()

        self._sock: socket.socket | None = None
        self._ssl_ctx: ssl.SSLContext | None = None
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._bound_port = 0
        self._next_session_id = 100

    @property
    def port(self) -> int:
        return self._bound_port

    def _build_ssl_context(self) -> ssl.SSLContext:
        if not self._cfg.tls_cert_path or not self._cfg.tls_key_path:
            raise ValueError("tls_cert_path and tls_key_path are required when tls_enabled=True")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=self._cfg.tls_cert_path, keyfile=self._cfg.tls_key_path)
        if self._cfg.tls_ca_path:
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_verify_locations(cafile=self._cfg.tls_ca_path)
        return ctx

    def start(self) -> bool:
        if not self._cfg.enabled:
            return False
        is_loopback = self._cfg.host in _LOOPBACK_HOSTS
        if not self._cfg.tls_enabled:
            if not is_loopback or not self._cfg.allow_plaintext_loopback:
                return False
            self._ssl_ctx = None
        else:
            self._ssl_ctx = self._build_ssl_context()

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self._cfg.host, self._cfg.port))
        srv.listen(4)
        srv.settimeout(0.2)
        self._sock = srv
        self._bound_port = srv.getsockname()[1]
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_evt.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _accept_loop(self) -> None:
        while not self._stop_evt.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            t.start()

    def _handle_client(self, raw_conn: socket.socket) -> None:
        conn: socket.socket = raw_conn
        if self._ssl_ctx is not None:
            try:
                raw_conn.settimeout(self._cfg.socket_timeout_s)
                conn = self._ssl_ctx.wrap_socket(raw_conn, server_side=True)
            except (ssl.SSLError, OSError):
                try:
                    raw_conn.close()
                except OSError:
                    pass
                return

        conn.settimeout(self._cfg.socket_timeout_s)
        rx_buf = bytearray()
        tx_seq = 1
        rx_last_seq = 0
        has_rx_seq = False
        authenticated = False
        session_key: bytes | None = None
        device_id = ""
        session_id = self._next_session_id
        self._next_session_id += 1
        server_nonce = os.urandom(16)
        audio_chunks: list[bytes] = []
        cancelled = False

        def send(msg_type: ProtoMsgType, payload: bytes = b"") -> None:
            nonlocal tx_seq
            frame = ProtoFrame(msg_type=msg_type, seq=tx_seq, session_id=session_id, payload=payload)
            tx_seq += 1
            conn.sendall(encode_frame(frame, session_key=session_key if authenticated else None))

        try:
            while not self._stop_evt.is_set():
                try:
                    data = conn.recv(2048)
                except TimeoutError:
                    continue
                if not data:
                    break
                if len(rx_buf) + len(data) > PROTO_MAX_FRAME_BYTES * 8:
                    send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.MALFORMED_FRAME, 0]))
                    break
                rx_buf.extend(data)

                while True:
                    frame, consumed, err = decode_frame(
                        rx_buf,
                        session_key=session_key if authenticated else None,
                    )
                    if err != ProtoErrorCode.NONE:
                        send(ProtoMsgType.ERROR, bytes([int(err), 0]))
                        return
                    if frame is None:
                        break
                    del rx_buf[:consumed]

                    if has_rx_seq and frame.seq <= rx_last_seq:
                        send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.REPLAY_DETECTED, 0]))
                        return
                    has_rx_seq = True
                    rx_last_seq = frame.seq

                    if not authenticated:
                        if frame.msg_type == ProtoMsgType.HELLO:
                            if len(frame.payload) < 2:
                                send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.MALFORMED_FRAME, 0]))
                                return
                            id_len = frame.payload[0]
                            if id_len == 0 or id_len > 32 or len(frame.payload) < 1 + id_len:
                                send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.MALFORMED_FRAME, 0]))
                                return
                            device_id = frame.payload[1 : 1 + id_len].decode("utf-8", errors="replace")
                            send(ProtoMsgType.AUTH_CHALLENGE, server_nonce)
                        elif frame.msg_type == ProtoMsgType.AUTH_RESPONSE:
                            # Payload: idLen(1) + deviceId(idLen) + clientNonce(16) + clientMac(32)
                            if len(frame.payload) < 50:
                                send(ProtoMsgType.AUTH_FAIL)
                                return
                            id_len = frame.payload[0]
                            if id_len == 0 or id_len > 32 or len(frame.payload) != 1 + id_len + 16 + 32:
                                send(ProtoMsgType.AUTH_FAIL)
                                return
                            resp_id = frame.payload[1 : 1 + id_len].decode("utf-8", errors="replace")
                            client_nonce = frame.payload[1 + id_len : 1 + id_len + 16]
                            client_mac = frame.payload[1 + id_len + 16 :]
                            if resp_id != device_id:
                                send(ProtoMsgType.AUTH_FAIL)
                                return
                            auth_res = self._registry.verify_and_derive_session(
                                device_id, server_nonce, client_nonce, session_id, client_mac
                            )
                            if auth_res is None:
                                send(ProtoMsgType.AUTH_FAIL)
                                return
                            server_mac, session_key = auth_res
                            # Send AUTH_OK with server_mac before switching tx to authenticated
                            ok_frame = ProtoFrame(
                                msg_type=ProtoMsgType.AUTH_OK,
                                seq=tx_seq,
                                session_id=session_id,
                                payload=server_mac,
                            )
                            tx_seq += 1
                            conn.sendall(encode_frame(ok_frame, session_key=None))
                            authenticated = True
                        else:
                            send(ProtoMsgType.AUTH_FAIL)
                            return
                        continue

                    # Mid-session revocation check
                    if not self._registry.is_paired(device_id):
                        send(ProtoMsgType.AUTH_FAIL)
                        return

                    # Authenticated messages
                    if frame.msg_type == ProtoMsgType.HEARTBEAT:
                        send(ProtoMsgType.HEARTBEAT, frame.payload)
                    elif frame.msg_type == ProtoMsgType.CANCEL:
                        cancelled = True
                        audio_chunks.clear()
                    elif frame.msg_type == ProtoMsgType.AUDIO_START:
                        if not self._registry.allow_request(device_id):
                            send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.RATE_LIMITED, 1]))
                            continue
                        audio_chunks.clear()
                        cancelled = False
                    elif frame.msg_type == ProtoMsgType.AUDIO_FRAME:
                        if len(audio_chunks) >= self._cfg.max_utterance_frames:
                            audio_chunks.clear()
                            send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.UTTERANCE_TOO_LONG, 1]))
                            continue
                        audio_chunks.append(frame.payload)
                    elif frame.msg_type == ProtoMsgType.AUDIO_END:
                        if cancelled:
                            continue
                        pcm = b"".join(audio_chunks)
                        audio_chunks.clear()
                        self._process_utterance(pcm, send)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _process_utterance(
        self,
        pcm_bytes: bytes,
        send: Callable[[ProtoMsgType, bytes], None],
    ) -> None:
        send(ProtoMsgType.THINKING, b"\x01")
        if self._stt_fn is None or self._chat_fn is None:
            send(ProtoMsgType.THINKING, b"\x00")
            send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.PROVIDER_UNAVAILABLE, 1]))
            return

        transcript = (self._stt_fn(pcm_bytes, DUME_SAMPLE_RATE) or "").strip()
        if not transcript:
            send(ProtoMsgType.STT_STATUS, b"\x01")  # Silence / empty
            send(ProtoMsgType.THINKING, b"\x00")
            send(ProtoMsgType.TTS_END, struct.pack("<H", 0))
            return

        decision = self._policy.evaluate(transcript)
        if not decision.allowed:
            send(ProtoMsgType.THINKING, b"\x00")
            send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.ACTION_DENIED, 0]))
            return

        reply_text, expr_id = self._chat_fn(transcript)
        send(ProtoMsgType.RESPONSE_META, struct.pack("<BH", expr_id & 0xFF, min(65535, len(reply_text))))

        try:
            wav_bytes = synthesize_hannah_wav(reply_text, tts_fn=self._tts_fn)
            tts_frames = wav_bytes_to_dume_frames(wav_bytes)
        except Exception:
            send(ProtoMsgType.THINKING, b"\x00")
            send(ProtoMsgType.ERROR, bytes([ProtoErrorCode.PROVIDER_UNAVAILABLE, 1]))
            return

        send(ProtoMsgType.THINKING, b"\x00")
        for f_bytes in tts_frames:
            send(ProtoMsgType.TTS_FRAME, f_bytes)
        send(ProtoMsgType.TTS_END, struct.pack("<H", len(tts_frames)))
