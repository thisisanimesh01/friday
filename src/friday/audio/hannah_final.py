"""One-shot Hannah acceptance and confined offline WAV inspection."""

import argparse
import json
import os
import stat
import struct
from pathlib import Path
from uuid import uuid4

from friday.audio import hannah
from friday.audio.engines.groq_orpheus import MAX_RESPONSE_BYTES
from friday.audio.hannah_wav import decode_wav, normalize_groq_streaming_wav
from friday.security.privacy_guard import PrivacyViolationError

DIRECTORY = "acceptance-final"
REPORT = "diagnostics.json"
WAV = "acceptance.wav"
QUARANTINE = "rejected-response.bin"
KNOWN_CHUNKS = {b"fmt ", b"data", b"JUNK", b"LIST", b"fact", b"bext", b"cue ", b"PAD "}


def _probe(body: bytes) -> dict:
    """Inspect physically present headers without trusting the declared RIFF end."""
    result = dict(
        riff_declared_length=None, riff_length_is_all_ones=None,
        data_declared_length=None, data_length_is_all_ones=None,
        data_offset=None, available_pcm_bytes=None, format_tag=None, channels=None,
        sample_rate=None, sample_width=None, bits_per_sample=None, block_alignment=None,
        byte_rate=None, frame_aligned=None, chunks=[], chunk_scan_limited=False,
    )
    if len(body) < 12 or body[:4] != b"RIFF" or body[8:12] != b"WAVE":
        return result

    riff_size = struct.unpack_from("<I", body, 4)[0]
    result.update(riff_declared_length=riff_size, riff_length_is_all_ones=riff_size == 0xFFFFFFFF)
    pos = 12
    for _ in range(128):
        if pos + 8 > len(body):
            break
        kind, size = struct.unpack_from("<4sI", body, pos)
        start = pos + 8
        available = min(size, len(body) - start)
        result["chunks"].append({
            "kind": kind.decode("ascii") if kind in KNOWN_CHUNKS else "unknown",
            "offset": pos, "declared_length": size,
        })
        if kind == b"fmt " and available >= 16 and result["format_tag"] is None:
            tag, channels, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", body, start)
            result.update(
                format_tag=tag, channels=channels, sample_rate=rate, byte_rate=byte_rate,
                block_alignment=align, bits_per_sample=bits, sample_width=bits // 8,
            )
        if kind == b"data" and result["data_offset"] is None:
            result.update(
                data_declared_length=size, data_length_is_all_ones=size == 0xFFFFFFFF,
                data_offset=start, available_pcm_bytes=available,
            )
        pos = start + size + (size & 1)
    else:
        result["chunk_scan_limited"] = pos + 8 <= len(body)
    if result["block_alignment"] and result["available_pcm_bytes"] is not None:
        result["frame_aligned"] = result["available_pcm_bytes"] % result["block_alignment"] == 0
    return result


def _open_directory(*, create: bool) -> int:
    root = hannah.get_workspace_path(hannah.WORKSPACE_FOLDER)
    path = hannah.validate_workspace_path(DIRECTORY, hannah.WORKSPACE_FOLDER)
    if path != root / DIRECTORY:
        raise PrivacyViolationError("Unexpected Hannah final evidence directory")
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        os.close(fd)
        raise PrivacyViolationError("Hannah final evidence directory must be owner-only")
    if create:
        # Use the pinned directory descriptor for the pre-dispatch write check.
        name = f".write-check-{uuid4().hex}"
        try:
            _write(fd, name, b"")
            os.unlink(name, dir_fd=fd)
        except OSError:
            os.close(fd)
            raise
    return fd


def _write(fd: int, name: str, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    temporary = f".pending-{uuid4().hex}"
    out = os.open(temporary, flags, 0o600, dir_fd=fd)
    try:
        with os.fdopen(out, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        # Link only a complete file, and refuse to replace an existing artifact.
        os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(temporary, dir_fd=fd)
    os.fsync(fd)


def _print_report(report: dict) -> None:
    print("Hannah final: " + json.dumps(report, sort_keys=True))


def verify_final(*, approved: bool, retain_invalid: bool) -> int:
    """Consume the dedicated budget and save evidence without playing audio."""
    if not approved:
        _print_report({"category": "final_approval_required", "request_reserved": False})
        return 1
    try:
        fd = _open_directory(create=True)
    except (OSError, PrivacyViolationError):
        _print_report({"category": "workspace_unavailable", "request_reserved": False})
        return 1
    try:
        for name in (REPORT, WAV, QUARANTINE):
            try:
                os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            _print_report({"category": "evidence_already_exists", "request_reserved": False})
            return 1
        engine = hannah.production_engine(final=True)
        if engine is None:
            _print_report({"category": "verification_unavailable", "request_reserved": False})
            return 1
        captured = b""

        def capture(body: bytes) -> None:
            nonlocal captured
            captured = body

        wav = engine.synthesize(hannah.ACCEPTANCE_TEXT, capture_response=capture)
        attempt = engine.last_cancellation
        report = {
            "category": attempt.note,
            "latency_ms": round(attempt.latency_ms, 2) if attempt.latency_ms is not None else None,
            "request_reserved": attempt.counted,
            "http_status": None,
            "content_type": None,
            "content_length": None,
            "response_bytes": 0,
            "transport_complete": False,
            "validation_stage": "transport" if attempt.counted else "pre_dispatch",
            "validation_reason": attempt.note,
            **engine.response_metadata,
        }
        report["wav_header"] = _probe(wav if wav is not None else captured)
        if not attempt.counted:
            _print_report(report)
            return 1
        samples = None
        if wav is not None:
            wav = normalize_groq_streaming_wav(wav, report)
            category, samples = decode_wav(wav, report)
            report["category"] = category
        report.update(artifact=None, artifact_write_failed=False)
        try:
            if samples is not None and wav is not None:
                _write(fd, WAV, wav)
                report["artifact"] = WAV
            elif retain_invalid and captured and not attempt.response_discarded:
                _write(fd, QUARANTINE, captured)
                report["artifact"] = QUARANTINE
                report["quarantine_transport_complete"] = report.get("transport_complete", False)
        except OSError:
            report["artifact_write_failed"] = True
        try:
            _write(fd, REPORT, (json.dumps(report, sort_keys=True) + "\n").encode())
        except OSError:
            report["diagnostic_write_failed"] = True
        _print_report(report)
        return int(samples is None or report["artifact_write_failed"] or "diagnostic_write_failed" in report)
    except (OSError, PrivacyViolationError):
        _print_report({"category": "workspace_unavailable", "request_reserved": False})
        return 1
    finally:
        os.close(fd)


def inspect_final() -> int:
    """Revalidate quarantined bytes locally without synthesizing or playing."""
    try:
        fd = _open_directory(create=False)
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(QUARANTINE, flags, dir_fd=fd), "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                    raise PrivacyViolationError("Unexpected Hannah quarantine file")
                body = stream.read(MAX_RESPONSE_BYTES + 1)
        finally:
            os.close(fd)
    except (OSError, PrivacyViolationError):
        _print_report({"category": "quarantine_unavailable"})
        return 1
    if len(body) > MAX_RESPONSE_BYTES:
        _print_report({"category": "response_too_large"})
        return 1
    report = {"response_bytes": len(body), "wav_header": _probe(body), "offline_revalidation": True}
    category, _ = decode_wav(body, report)
    report["category"] = category
    _print_report(report)
    return int(category != "ok")

RECOVERED_WAV = "acceptance-recovered.wav"


def _read_evidence(fd: int, name: str, limit: int) -> bytes:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise PrivacyViolationError("Unexpected Hannah evidence permissions or file type")
        content = stream.read(limit + 1)
        if len(content) > limit:
            raise ValueError("Hannah evidence exceeds its size limit")
        return content


def recover_final() -> int:
    """Recover a verified WAV from the fixed one-shot evidence directory."""
    path = Path.home() / "Desktop" / "friday_workspace" / hannah.WORKSPACE_FOLDER / DIRECTORY
    try:
        if path.resolve(strict=True) != path:
            raise PrivacyViolationError("Unexpected Hannah evidence path")
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PrivacyViolationError("Unexpected Hannah evidence directory permissions")
            metadata = json.loads(_read_evidence(fd, REPORT, 65536))
            body = _read_evidence(fd, QUARANTINE, MAX_RESPONSE_BYTES)
            if (
                not isinstance(metadata, dict)
                or metadata.get("request_reserved") is not True
                or metadata.get("quarantine_transport_complete") is not True
                or metadata.get("artifact_write_failed") is not False
                or metadata.get("artifact") != QUARANTINE
                or metadata.get("validation_stage") != "wav"
                or metadata.get("validation_reason") != "riff_exceeds_response"
                or metadata.get("wav_header") != _probe(body)
            ):
                raise ValueError("Hannah diagnostics do not match the retained response")
            validation = {}
            corrected = normalize_groq_streaming_wav(body, metadata)
            if corrected is body or decode_wav(corrected, validation)[0] != "ok":
                raise ValueError("Hannah streaming WAV could not be verified")
            _write(fd, RECOVERED_WAV, corrected)
        finally:
            os.close(fd)
    except (OSError, ValueError, PrivacyViolationError):
        _print_report({"category": "offline_recovery_failed"})
        return 1
    _print_report({"category": "ok", "artifact": RECOVERED_WAV, **validation})
    return 0


if __name__ == "__main__":  # pragma: no cover
    parser = argparse.ArgumentParser(description="Recover Hannah's retained final WAV offline.")
    parser.add_argument("--recover-final", action="store_true", required=True)
    parser.parse_args()
    raise SystemExit(recover_final())
