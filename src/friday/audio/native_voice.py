"""Native macOS Voice Processing I/O bridge for the retained audio infrastructure.

Manages a compiled Swift helper (``native/voice_io.swift``) that runs CoreAudio
``kAudioUnitSubType_VoiceProcessingIO`` directly for full-duplex,
hardware-synchronized capture and render inside one audio unit.

Because capture (bus 1) and render (bus 0) share the same CoreAudio Voice
Processing I/O unit, the helper receives the exact hardware render reference and
delivers echo-cancelled, noise-suppressed 16 kHz mono Int16 frames over a framed
binary pipe.

This module is part of the *retained native audio infrastructure* (AEC, noise
suppression, native macOS audio sessions). It does not synthesize speech and is
not a legacy voice engine.

No hardware is ever opened during import or when ``FRIDAY_TEST_MODE=1``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger(__name__)

BACKEND_NAME = "voice_processing_io"
SUPPORTED_BACKENDS = frozenset({BACKEND_NAME, "avaudioengine_vp"})
SWIFT_SOURCE = Path(__file__).parent / "native" / "voice_io.swift"

# Helper -> Python tags
TAG_READY = 0x01
TAG_MIC_FRAME = 0x02
TAG_PLAY_STARTED = 0x03
TAG_PLAY_FINISHED = 0x04
TAG_ERROR = 0x05
TAG_STOPPED = 0x06

# Python -> Helper tags
TAG_PLAY = 0x10
TAG_CANCEL = 0x11
TAG_QUIT = 0x12

_READY_HDR = struct.Struct("<I")
_MIC_HDR = struct.Struct("<ddI")
_STARTED_HDR = struct.Struct("<Qd")
_FINISHED_HDR = struct.Struct("<QB")
_PLAY_HDR = struct.Struct("<BQII")
_CANCEL_HDR = struct.Struct("<BQ")
_QUIT_HDR = struct.Struct("<BI")


def _default_cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "friday" / "voice-io"


def is_native_voice_supported() -> tuple[bool, str]:
    """Return ``(supported, reason)`` without touching audio hardware."""
    if os.environ.get("FRIDAY_TEST_MODE") == "1":
        return False, "disabled in FRIDAY_TEST_MODE=1"
    backend = os.environ.get("FRIDAY_AUDIO_BACKEND", "").strip().lower()
    if backend in ("sounddevice", "fallback", "legacy"):
        return False, f"disabled by FRIDAY_AUDIO_BACKEND={backend}"
    if os.environ.get("FRIDAY_DISABLE_NATIVE_AEC") == "1":
        return False, "disabled by FRIDAY_DISABLE_NATIVE_AEC=1"
    if sys.platform != "darwin":
        return False, f"unsupported platform: {sys.platform}"
    if not SWIFT_SOURCE.is_file():
        return False, "missing Swift source"
    prebuilt = os.environ.get("FRIDAY_NATIVE_VOICE_HELPER")
    if prebuilt and Path(prebuilt).is_file() and os.access(prebuilt, os.X_OK):
        return True, "prebuilt helper available"
    if shutil.which("swiftc") is None:
        return False, "swiftc compiler not found"
    return True, "macOS CoreAudio Voice Processing I/O available"


def build_native_helper(
    source_path: Path = SWIFT_SOURCE,
    cache_dir: Optional[Path] = None,
    timeout_s: float = 60.0,
) -> Path:
    """Compile ``voice_io.swift`` into a content-addressed cache binary."""
    prebuilt = os.environ.get("FRIDAY_NATIVE_VOICE_HELPER")
    if prebuilt:
        candidate = Path(prebuilt)
        if candidate.is_file() and os.access(prebuilt, os.X_OK):
            return candidate
        raise RuntimeError(f"FRIDAY_NATIVE_VOICE_HELPER is not executable: {prebuilt}")

    if not source_path.is_file():
        raise RuntimeError(f"Native voice helper source not found: {source_path}")

    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise RuntimeError("swiftc compiler not found")

    info = plistlib.dumps({
        "CFBundleIdentifier": "org.friday.voice-io",
        "CFBundleName": "FRIDAY Voice",
        "CFBundleExecutable": "friday-voice-io",
        "NSMicrophoneUsageDescription": "Use the microphone during a requested FRIDAY voice session or diagnostic.",
    })
    digest = hashlib.sha256(source_path.read_bytes() + info).hexdigest()[:16]
    target_dir = (cache_dir or _default_cache_dir()) / digest
    target_bin = target_dir / "friday-voice-io"
    if target_bin.is_file() and os.access(target_bin, os.X_OK):
        return target_bin

    target_dir.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(prefix=".friday-voice-io-", dir=str(target_dir))
    os.close(fd)
    tmp_path = Path(tmp_name)
    plist = tmp_path.with_suffix(".plist")
    try:
        plist.write_bytes(info)
        proc = subprocess.run(
            [
                swiftc,
                "-O",
                "-framework",
                "AVFoundation",
                "-framework",
                "AudioToolbox",
                "-framework",
                "CoreAudio",
                "-framework",
                "Foundation",
                "-Xlinker", "-sectcreate", "-Xlinker", "__TEXT",
                "-Xlinker", "__info_plist", "-Xlinker", str(plist),
                str(source_path),
                "-o",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            summary = detail[-1] if detail else f"exit code {proc.returncode}"
            raise RuntimeError(f"swiftc build failed: {summary}")
        os.chmod(tmp_path, 0o700)
        os.replace(tmp_path, target_bin)
        return target_bin
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        plist.unlink(missing_ok=True)


def _read_exact(stream, count: int) -> Optional[bytes]:
    """Read exactly ``count`` bytes from a binary stream, or None on EOF."""
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        data = stream.read(remaining)
        if not data:
            return None
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


def encode_play_command(playback_id: int, sample_rate: int, pcm_bytes: bytes) -> bytes:
    """Encode a ``PLAY`` command frame for the native helper."""
    return _PLAY_HDR.pack(TAG_PLAY, playback_id, sample_rate, len(pcm_bytes)) + pcm_bytes


def encode_cancel_command(playback_id: int) -> bytes:
    """Encode a ``CANCEL`` command frame for the native helper."""
    return _CANCEL_HDR.pack(TAG_CANCEL, playback_id)


def encode_quit_command() -> bytes:
    """Encode a ``QUIT`` command frame for the native helper."""
    return _QUIT_HDR.pack(TAG_QUIT, 0)


class _ActivePlayback:
    __slots__ = ("playback_id", "started", "finished", "cancelled", "on_audio_start")

    def __init__(self, playback_id: int, on_audio_start: Optional[Callable[[], None]]):
        self.playback_id = playback_id
        self.started = threading.Event()
        self.finished = threading.Event()
        self.cancelled = False
        self.on_audio_start = on_audio_start


class NativeVoiceSession:
    """Full-duplex session backed by the native CoreAudio Voice Processing I/O helper."""

    backend_name: str = BACKEND_NAME

    def __init__(
        self,
        *,
        on_mic_frame: Optional[Callable[[bytes, float, float], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        transport: Optional[object] = None,
        helper_path: Optional[Path] = None,
        ready_timeout_s: float = 40.0,
    ):
        self._on_mic_frame = on_mic_frame
        self._on_error = on_error
        self._transport = transport
        self._helper_path = helper_path
        self._ready_timeout_s = ready_timeout_s

        self._stdin = None
        self._stdout = None
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._write_lock = threading.Lock()
        self._close_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._reader: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._closed = threading.Event()

        self._next_playback_id = 1
        self._playbacks: dict[int, _ActivePlayback] = {}
        self._last_error: Optional[str] = None
        self.metadata: dict[str, object] = {}
        self.voice_processing_active: bool = False
        self.render_started_at: float | None = None
        self._capture_clock_offset: float | None = None

    def set_mic_callback(self, callback: Optional[Callable[[bytes, float, float], None]]) -> None:
        self._on_mic_frame = callback

    @property
    def active(self) -> bool:
        if self._closed.is_set():
            return False
        if self._proc is not None and self._proc.poll() is not None:
            return False
        return self._ready.is_set() and self.voice_processing_active and self._reader is not None and self._reader.is_alive()

    def start(self) -> dict[str, object]:
        """Start the helper process (or injected transport) and wait for READY."""
        if self._closed.is_set():
            raise RuntimeError("Native session closed")
        if self._reader is not None:
            return dict(self.metadata)

        if self._transport is not None:
            self._stdin = self._transport.stdin
            self._stdout = self._transport.stdout
        else:
            if os.getenv("FRIDAY_TEST_MODE") == "1":
                raise RuntimeError("disabled in FRIDAY_TEST_MODE=1")
            helper = self._helper_path or build_native_helper()
            self._proc = subprocess.Popen(
                [str(helper)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            self._stdin = self._proc.stdin
            self._stdout = self._proc.stdout

        self._reader = threading.Thread(
            target=self._read_loop,
            name="FridayNativeVoiceIO",
            daemon=True,
        )
        self._reader.start()

        if not self._ready.wait(timeout=self._ready_timeout_s):
            err = self._last_error or "Timed out waiting for native voice helper READY"
            self.close()
            raise RuntimeError(err)

        if self._last_error:
            err = self._last_error
            self.close()
            raise RuntimeError(err)

        if not self.voice_processing_active:
            self.close()
            raise RuntimeError("Native voice processing did not activate")

        return dict(self.metadata)

    def _send(self, payload: bytes, *, cancelled: threading.Event | None = None, final: bool = False) -> bool:
        with self._write_lock:
            if self._closed.is_set() or (cancelled is not None and cancelled.is_set()):
                return False
            if final:
                self._closed.set()
            if self._stdin is None:
                return False
            try:
                pending = memoryview(payload)
                while pending:
                    written = self._stdin.write(pending)
                    if not written:
                        return False
                    pending = pending[written:]
                self._stdin.flush()
                return True
            except (BrokenPipeError, OSError, ValueError):
                return False

    def _read_loop(self) -> None:
        stdout = self._stdout
        if stdout is None:
            return
        try:
            while not self._closed.is_set():
                tag_bytes = _read_exact(stdout, 1)
                if tag_bytes is None:
                    break
                tag = tag_bytes[0]
                if tag == TAG_READY:
                    hdr = _read_exact(stdout, _READY_HDR.size)
                    if hdr is None:
                        break
                    (length,) = _READY_HDR.unpack(hdr)
                    if length > 4096:
                        self._last_error = "Invalid native message"
                        break
                    raw = _read_exact(stdout, length)
                    if raw is None:
                        break
                    try:
                        meta = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        self._last_error = f"Invalid READY payload: {exc}"
                        self._ready.set()
                        break
                    if (not isinstance(meta, dict) or meta.get("backend") not in SUPPORTED_BACKENDS
                            or not all(type(meta.get(key)) in (int, float) and 0 < meta[key] <= 768000
                                       for key in ("input_sample_rate", "output_sample_rate", "input_channels"))):
                        self._last_error = "Invalid native audio format"
                        break
                    self.metadata = meta
                    self.voice_processing_active = meta.get("voice_processing") is True
                    self._ready.set()
                elif tag == TAG_MIC_FRAME:
                    hdr = _read_exact(stdout, _MIC_HDR.size)
                    if hdr is None:
                        break
                    capture_age_s, adc_time_s, pcm_len = _MIC_HDR.unpack(hdr)
                    if pcm_len != 640:
                        self._last_error = "Invalid native frame"
                        break
                    pcm = _read_exact(stdout, pcm_len)
                    if pcm is None:
                        break
                    if math.isfinite(adc_time_s) and 0 <= capture_age_s <= 0.25:
                        self._capture_clock_offset = time.monotonic() - capture_age_s - adc_time_s
                    cb = self._on_mic_frame
                    if cb is not None:
                        cb(pcm, adc_time_s, capture_age_s)
                elif tag == TAG_PLAY_STARTED:
                    hdr = _read_exact(stdout, _STARTED_HDR.size)
                    if hdr is None:
                        break
                    playback_id, render_time = _STARTED_HDR.unpack(hdr)
                    self.render_started_at = None
                    if self._capture_clock_offset is not None and math.isfinite(render_time):
                        started_at = render_time + self._capture_clock_offset
                        if -0.05 <= time.monotonic() - started_at <= 0.25:
                            self.render_started_at = started_at
                    with self._state_lock:
                        pb = self._playbacks.get(playback_id)
                    if pb is not None:
                        pb.started.set()
                        if pb.on_audio_start is not None:
                            try:
                                pb.on_audio_start()
                            except Exception:  # noqa: BLE001
                                logger.debug("Native on_audio_start callback raised", exc_info=True)
                elif tag == TAG_PLAY_FINISHED:
                    hdr = _read_exact(stdout, _FINISHED_HDR.size)
                    if hdr is None:
                        break
                    playback_id, cancelled_flag = _FINISHED_HDR.unpack(hdr)
                    with self._state_lock:
                        pb = self._playbacks.pop(playback_id, None)
                    if pb is not None:
                        pb.cancelled = bool(cancelled_flag)
                        pb.started.set()
                        pb.finished.set()
                elif tag == TAG_ERROR:
                    hdr = _read_exact(stdout, _READY_HDR.size)
                    if hdr is None:
                        break
                    (length,) = _READY_HDR.unpack(hdr)
                    if length > 4096:
                        self._last_error = "Invalid native message"
                        break
                    raw = _read_exact(stdout, length)
                    if raw is None:
                        break
                    message = safe_failure(raw.decode("utf-8", errors="replace"))
                    self._last_error = message
                    if not self._ready.is_set():
                        self._ready.set()
                    if self._on_error is not None:
                        self._on_error(message)
                    if message == "Audio device configuration changed":
                        break
                elif tag == TAG_STOPPED:
                    hdr = _read_exact(stdout, _READY_HDR.size)
                    if hdr is not None:
                        (length,) = _READY_HDR.unpack(hdr)
                        if length:
                            _read_exact(stdout, length)
                    break
                else:
                    self._last_error = f"Unknown native voice protocol tag: {tag:#x}"
                    break
        finally:
            self.voice_processing_active = False
            self._ready.set()
            with self._state_lock:
                pending = list(self._playbacks.values())
                self._playbacks.clear()
            for pb in pending:
                pb.cancelled = True
                pb.started.set()
                pb.finished.set()

    def play_samples(
        self,
        samples: np.ndarray,
        sample_rate: int,
        *,
        cancelled: Optional[threading.Event] = None,
        on_audio_start: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Render mono PCM through the native Voice Processing I/O unit."""
        if not self.active:
            return False
        if cancelled is not None and cancelled.is_set():
            return False

        waveform = np.asarray(samples).reshape(-1)
        if waveform.size == 0:
            return True
        if np.issubdtype(waveform.dtype, np.integer):
            waveform = waveform.astype(np.float32) / 32768.0
        else:
            waveform = waveform.astype(np.float32, copy=False)
        pcm_bytes = np.ascontiguousarray(waveform, dtype="<f4").tobytes()

        with self._state_lock:
            playback_id = self._next_playback_id
            self._next_playback_id += 1
            pb = _ActivePlayback(playback_id, on_audio_start)
            self._playbacks[playback_id] = pb

        if not self._send(encode_play_command(playback_id, int(sample_rate), pcm_bytes), cancelled=cancelled):
            with self._state_lock:
                self._playbacks.pop(playback_id, None)
            return False

        while not pb.finished.is_set():
            if self._closed.is_set():
                return False
            if cancelled is not None and cancelled.is_set():
                self.cancel(playback_id)
                if not pb.finished.wait(timeout=0.5):
                    self.close()
                return False
            pb.finished.wait(timeout=0.01)

        return not pb.cancelled and not (cancelled is not None and cancelled.is_set())

    def cancel(self, playback_id: int = 0) -> None:
        """Immediately stop scheduled playback while keeping AEC locked."""
        self._send(encode_cancel_command(playback_id))

    def close(self) -> None:
        """Shut down the helper cleanly and release all audio resources."""
        with self._close_lock:
            if self._closed.is_set():
                return
            self._send(encode_quit_command(), final=True)
            self._release_transport()

    def _release_transport(self):
        if self._proc is not None:
            try:
                self._proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=1.0)
        else:
            for stream in (self._stdin, self._stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        if self._reader is not None and threading.current_thread() is not self._reader:
            self._reader.join(timeout=2.0)
        for stream in (self._stdin, self._stdout):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        if self._proc is not None and self._proc.stderr is not None:
            try:
                self._proc.stderr.close()
            except OSError:
                pass

_SAFE_STAGES = (
    r"ready|permission|hardware|enable_vp|vp_formats|connect_player|converter|"
    r"install_taps|prepare|engine_start|first_input|"
    r"direct_init|direct_enable_io|direct_bypass|direct_formats|"
    r"direct_converter|direct_callbacks|direct_start|direct_input"
)


def safe_failure(message: str) -> str:
    """Never print helper stderr, device identifiers or arbitrary exceptions."""
    if message in {"No microphone device", "Audio device configuration changed",
                   "Invalid native audio format", "Native voice processing did not activate",
                   "Native AVAudioEngine voice processing did not activate",
                   "Timed out waiting for native voice helper READY"}:
        return message
    if re.fullmatch(rf"stage=({_SAFE_STAGES}) code=-?[0-9]{{1,10}}", message):
        return message
    if message.startswith("swiftc build failed"):
        return "stage=compile"
    return "stage=helper"


def _run_probe(mode: str) -> tuple[int, bytes]:
    if os.environ.get("FRIDAY_TEST_MODE") == "1":
        raise RuntimeError("disabled in test mode")
    result = subprocess.run(
        [str(build_native_helper()), "--probe-" + mode],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=40, check=False,
    )
    return result.returncode, result.stdout


def _probe(mode: str) -> bool:
    try:
        status, raw = _run_probe(mode)
        report = raw.decode("ascii").strip()
    except Exception as exc:
        print(f"probe={mode}", safe_failure(str(exc)))
        return False
    if not re.fullmatch(
        rf"stage=({_SAFE_STAGES}) code=-?[0-9]{{1,10}}"
        r"(?: mic=[0-9]{1,6}x[0-9]{1,3} tap=[0-9]{1,6}x[0-9]{1,3}"
        r" mixer=[0-9]{1,6}x[0-9]{1,3} out=[0-9]{1,6}x[0-9]{1,3}"
        r" same=(-1|0|1) in_hog=(-1|0|1) out_hog=(-1|0|1))?", report,
    ):
        print(f"probe={mode} stage=helper")
        return False
    print(f"probe={mode}", report)
    return status == 0 and report.startswith("stage=ready code=0 mic=")


def diagnose_native() -> int:
    """Owner-operated, native only. No transcription, network or scheduled sound."""
    if not is_native_voice_supported()[0]:
        print("Native audio unavailable or disabled. Check macOS, swiftc and test mode.")
        return 2
    if not _probe("basic"):
        return 1
    if not _probe("vp"):
        if not _probe("direct"):
            return 1
    print("probe=full")
    received = threading.Event()
    session = NativeVoiceSession()
    session.set_mic_callback(lambda *_: received.set())
    try:
        meta = session.start()
        if not received.wait(timeout=2.0):
            print("Native startup failed: stage=first_input")
            return 1
        if not session.active or not session.voice_processing_active:
            print("Native audio inactive")
            return 1
        backend = meta.get("backend", BACKEND_NAME)
        print(f"backend={backend} voice_processing=true "
              f"input_hz={meta['input_sample_rate']} output_hz={meta['output_sample_rate']} "
              f"channels={meta['input_channels']}")
        return 0
    except Exception as exc:
        print("Native startup failed:", safe_failure(str(exc)))
        return 1
    finally:
        session.close()
