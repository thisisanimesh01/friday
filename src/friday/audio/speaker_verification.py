"""Optional local speaker verification with replaceable embedding backends.

Security & privacy contract:
- Local voice embeddings only. Voiceprints are NEVER transmitted to cloud APIs.
- Explicit owner-controlled enrollment only; no automatic recording/enrollment.
- Secure local storage (0o700 dir, 0o600 file, mathematical centroid only; no raw audio).
- Acoustic/speaker isolation ONLY: NEVER treated as authentication for sensitive actions.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from friday.audio.acoustic import TARGET_SAMPLE_RATE, pcm16_bytes_to_float32, resample_audio

DEFAULT_VOICEPRINT_PATH = Path.home() / ".friday" / "voiceprint.json"


class SpeakerEmbeddingBackend(Protocol):
    """Replaceable local speaker embedding backend interface."""

    name: str
    is_neural: bool
    default_threshold: float

    def extract_embedding(self, pcm16: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray | None:
        """Extract an L2-normalized speaker embedding, or None if insufficient speech."""


def _hz_to_mel(hz: np.ndarray) -> np.ndarray:
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _build_mel_filterbank(
    sample_rate: int, n_fft: int, n_mels: int = 40, fmin: float = 80.0, fmax: float = 7600.0
) -> np.ndarray:
    low_mel = _hz_to_mel(np.array([fmin]))[0]
    high_mel = _hz_to_mel(np.array([min(fmax, sample_rate * 0.48)]))[0]
    mel_points = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_points = _mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)

    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        f_left, f_center, f_right = bins[m - 1], bins[m], bins[m + 1]
        if f_center > f_left:
            for k in range(f_left, f_center):
                fb[m - 1, k] = (k - f_left) / (f_center - f_left)
        if f_right > f_center:
            for k in range(f_center, f_right):
                fb[m - 1, k] = (f_right - k) / (f_right - f_center)
    return fb


def _dct_ii_matrix(n_mfcc: int, n_mels: int) -> np.ndarray:
    k = np.arange(n_mfcc, dtype=np.float32)[:, None]
    n = np.arange(n_mels, dtype=np.float32)[None, :]
    mat = np.cos(np.pi * k * (n + 0.5) / n_mels)
    mat[0, :] *= np.sqrt(1.0 / n_mels)
    mat[1:, :] *= np.sqrt(2.0 / n_mels)
    return mat.astype(np.float32)


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-9 or not np.isfinite(norm):
        return np.zeros_like(vec, dtype=np.float32)
    return (vec / norm).astype(np.float32)


class AcousticMFCCSpeakerBackend:
    """Lightweight pure-NumPy MFCC + delta + F0 + spectral-profile speaker backend.

    Limitations: This is a classical DSP acoustic voiceprint (not a neural
    x-vector/ECAPA-TDNN model). It separates acoustically distinct speakers
    (pitch, timbre, formant balance) locally with ~0 MB RAM overhead, but has
    higher error rates for acoustically similar voices or heavy room noise.
    """

    name = "acoustic-mfcc-f0-v1"
    is_neural = False
    default_threshold = 0.72

    def __init__(self, sample_rate: int = TARGET_SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._n_fft = 512
        self._n_mels = 40
        self._n_mfcc = 20
        self._mel_fb = _build_mel_filterbank(sample_rate, self._n_fft, self._n_mels)
        self._dct = _dct_ii_matrix(self._n_mfcc, self._n_mels)
        self._freqs = np.fft.rfftfreq(self._n_fft, d=1.0 / sample_rate)

    def extract_embedding(self, pcm16: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray | None:
        samples = pcm16_bytes_to_float32(pcm16)
        if sample_rate != self.sample_rate and samples.size > 0:
            samples = resample_audio(samples, sample_rate, self.sample_rate)
        # Require at least 120 ms of audio.
        if samples.size < int(0.12 * self.sample_rate):
            return None

        # Pre-emphasis.
        emph = np.empty_like(samples)
        emph[0] = samples[0]
        emph[1:] = samples[1:] - 0.97 * samples[:-1]

        win_len = int(0.025 * self.sample_rate)  # 25 ms = 400
        hop_len = int(0.010 * self.sample_rate)  # 10 ms = 160
        if emph.size < win_len:
            return None

        n_frames = 1 + (emph.size - win_len) // hop_len
        window = np.hanning(win_len).astype(np.float32)

        frames = np.lib.stride_tricks.sliding_window_view(emph, win_len)[::hop_len][:n_frames]
        energies = np.sqrt(np.mean(frames * frames, axis=1))
        peak_e = float(np.max(energies)) if energies.size else 0.0
        if peak_e < 0.004:
            return None

        # Keep active frames only so silence does not dilute speaker characteristics.
        active_mask = energies >= max(0.003, peak_e * 0.20)
        active_frames = frames[active_mask]
        if active_frames.shape[0] < 4:
            return None

        windowed = active_frames * window[None, :]
        spec = np.fft.rfft(windowed, n=self._n_fft, axis=1)
        power = (np.abs(spec) ** 2).astype(np.float32)
        mel_e = np.maximum(power @ self._mel_fb.T, 1e-9)
        log_mel = np.log(mel_e)
        mfcc = log_mel @ self._dct.T  # (T, 20)

        # Drop C0 (overall volume) so volume changes don't break verification.
        mfcc_shape = mfcc[:, 1:]  # (T, 19)
        if mfcc_shape.shape[0] >= 3:
            delta = np.diff(mfcc_shape, axis=0, prepend=mfcc_shape[:1])
        else:
            delta = np.zeros_like(mfcc_shape)

        mfcc_mean = np.mean(mfcc_shape, axis=0)
        mfcc_std = np.std(mfcc_shape, axis=0)
        delta_mean = np.mean(delta, axis=0)
        delta_std = np.std(delta, axis=0)

        # Pitch / F0 estimation (70 - 350 Hz) via normalized autocorrelation on active frames.
        min_lag = int(self.sample_rate / 350.0)
        max_lag = int(self.sample_rate / 70.0)
        f0_vals: list[float] = []
        for fr in active_frames[:60]:
            f_c = fr - np.mean(fr)
            denom = float(f_c @ f_c)
            if denom < 1e-6:
                continue
            ac = np.correlate(f_c, f_c, mode="full")[win_len - 1:]
            seg = ac[min_lag:min(max_lag, ac.size)] / denom
            if seg.size > 0:
                best = int(np.argmax(seg))
                if seg[best] >= 0.45:
                    f0_vals.append(self.sample_rate / (min_lag + best))

        if f0_vals:
            f0_arr = np.asarray(f0_vals, dtype=np.float32)
            f0_med = float(np.median(f0_arr)) / 350.0
            f0_iqr = float(np.percentile(f0_arr, 75) - np.percentile(f0_arr, 25)) / 100.0
            voiced_ratio = float(len(f0_vals)) / min(60, active_frames.shape[0])
        else:
            f0_med, f0_iqr, voiced_ratio = 0.0, 0.0, 0.0

        # Formant-band energy distribution (4 bands: 100-500, 500-1500, 1500-3000, 3000-6000 Hz).
        mean_psd = np.mean(power, axis=0) + 1e-12
        total_p = float(np.sum(mean_psd)) + 1e-12
        bands = [
            float(np.sum(mean_psd[(self._freqs >= lo) & (self._freqs < hi)])) / total_p
            for lo, hi in ((100, 500), (500, 1500), (1500, 3000), (3000, 6000))
        ]
        centroid = float(np.sum(self._freqs * mean_psd) / total_p) / 4000.0

        prosody = np.array([f0_med, f0_iqr, voiced_ratio, centroid, *bands], dtype=np.float32)

        emb = np.concatenate([
            _l2_normalize(mfcc_mean) * 0.55,
            _l2_normalize(mfcc_std) * 0.20,
            _l2_normalize(delta_mean) * 0.10,
            _l2_normalize(delta_std) * 0.05,
            _l2_normalize(prosody) * 0.35,
        ])
        return _l2_normalize(emb)


class OnnxSpeakerBackend:
    """Optional local ONNX neural speaker embedding backend (e.g., ECAPA-TDNN/WeSpeaker)."""

    is_neural = True
    default_threshold = 0.65

    def __init__(self, model_path: str | Path, sample_rate: int = TARGET_SAMPLE_RATE) -> None:
        import onnxruntime as ort

        self.model_path = Path(model_path)
        self.name = f"onnx:{self.model_path.name}"
        self.sample_rate = sample_rate
        self._session = ort.InferenceSession(str(self.model_path), providers=["CPUExecutionProvider"])
        self._input_name = self._session.get_inputs()[0].name
        self._mel_fb = _build_mel_filterbank(sample_rate, 512, 80)

    def extract_embedding(self, pcm16: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray | None:
        samples = pcm16_bytes_to_float32(pcm16)
        if sample_rate != self.sample_rate and samples.size > 0:
            samples = resample_audio(samples, sample_rate, self.sample_rate)
        win_len = 400
        hop_len = 160
        if samples.size < win_len:
            return None
        frames = np.lib.stride_tricks.sliding_window_view(samples, win_len)[::hop_len]
        windowed = frames * np.hanning(win_len).astype(np.float32)[None, :]
        spec = np.fft.rfft(windowed, n=512, axis=1)
        log_mel = np.log(np.maximum((np.abs(spec) ** 2) @ self._mel_fb.T, 1e-9)).astype(np.float32)
        log_mel -= np.mean(log_mel, axis=0, keepdims=True)
        outputs = self._session.run(None, {self._input_name: log_mel[None, :, :]})
        emb = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        return _l2_normalize(emb)


def create_speaker_backend() -> SpeakerEmbeddingBackend:
    """Create the configured local speaker embedding backend."""
    model_path = os.getenv("FRIDAY_SPEAKER_MODEL_PATH", "").strip()
    if model_path and Path(model_path).is_file():
        try:
            return OnnxSpeakerBackend(model_path)
        except Exception:
            pass
    return AcousticMFCCSpeakerBackend()


@dataclass(frozen=True)
class VoiceprintRecord:
    """Stored local owner voiceprint (mathematical embedding only; no raw audio)."""

    version: int
    backend: str
    embedding: list[float]
    sample_count: int
    total_speech_s: float
    threshold: float
    created_at: str


class VoiceprintStore:
    """Secure local storage and deletion for the owner's voiceprint."""

    def __init__(self, path: str | Path | None = None) -> None:
        env_path = os.getenv("FRIDAY_VOICEPRINT_PATH", "").strip()
        self.path = Path(path) if path is not None else (Path(env_path) if env_path else DEFAULT_VOICEPRINT_PATH)

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> VoiceprintRecord | None:
        if self.path.is_symlink() or not self.path.is_file():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            emb = data.get("embedding")
            if not isinstance(emb, list) or not emb:
                return None
            return VoiceprintRecord(
                version=int(data.get("version", 1)),
                backend=str(data.get("backend", "unknown")),
                embedding=[float(x) for x in emb],
                sample_count=int(data.get("sample_count", 0)),
                total_speech_s=float(data.get("total_speech_s", 0.0)),
                threshold=float(data.get("threshold", 0.72)),
                created_at=str(data.get("created_at", "")),
            )
        except Exception:
            return None

    def save(self, record: VoiceprintRecord) -> Path:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        payload = {
            "version": record.version,
            "backend": record.backend,
            "embedding": record.embedding,
            "sample_count": record.sample_count,
            "total_speech_s": round(record.total_speech_s, 3),
            "threshold": record.threshold,
            "created_at": record.created_at,
        }
        # Exclusive, private creation before writing any biometric data.
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, encoding="utf-8", delete=False) as stream:
            tmp = Path(stream.name)
            try:
                json.dump(payload, stream)
                stream.close()
                tmp.replace(self.path)
            finally:
                tmp.unlink(missing_ok=True)
        return self.path

    def delete(self) -> bool:
        """Securely overwrite and remove the stored voiceprint."""
        if self.path.is_symlink() or not self.path.is_file():
            return False
        try:
            size = self.path.stat().st_size
            if size > 0:
                self.path.write_bytes(b"\x00" * size)
        except OSError:
            pass
        self.path.unlink(missing_ok=True)
        return True


@dataclass(frozen=True)
class SpeakerVerificationResult:
    """Result of local speaker verification against the enrolled owner voiceprint."""

    accepted: bool
    score: float | None
    threshold: float
    backend: str
    reason: str
    owner_mode_active: bool
    is_auth_for_sensitive_actions: bool = False  # Always False; acoustic isolation only.


class SpeakerVerifier:
    """Optional local owner-only speaker verifier (never used for sensitive-action auth)."""

    is_auth_for_sensitive_actions: bool = False

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        store: VoiceprintStore | None = None,
        backend: SpeakerEmbeddingBackend | None = None,
        threshold: float | None = None,
    ) -> None:
        if enabled is None:
            env_val = os.getenv("FRIDAY_OWNER_VOICE", "").strip().casefold()
            enabled = env_val in {"1", "true", "yes", "on"}
        self.enabled = bool(enabled)
        self.store = store or VoiceprintStore()
        self.backend = backend or create_speaker_backend()
        self._override_threshold = threshold
        self._cached_record: VoiceprintRecord | None = None
        self._cached_vec: np.ndarray | None = None
        self._load_cached()

    def _load_cached(self) -> None:
        record = self.store.load()
        self._cached_record = record
        if record is not None:
            self._cached_vec = _l2_normalize(np.asarray(record.embedding, dtype=np.float32))
        else:
            self._cached_vec = None

    @property
    def is_enrolled(self) -> bool:
        return self._cached_vec is not None and self._cached_vec.size > 0

    @property
    def threshold(self) -> float:
        if self._override_threshold is not None:
            return float(self._override_threshold)
        if self._cached_record is not None:
            return float(self._cached_record.threshold)
        return float(self.backend.default_threshold)

    def enroll_samples(
        self,
        samples_pcm16: Sequence[bytes],
        sample_rate: int = TARGET_SAMPLE_RATE,
        *,
        min_total_speech_s: float = 1.5,
    ) -> VoiceprintRecord:
        """Explicitly enroll owner voiceprint from user-provided PCM16 samples."""
        embeddings: list[np.ndarray] = []
        total_s = 0.0
        for chunk in samples_pcm16:
            if not chunk:
                continue
            total_s += (len(chunk) // 2) / max(1, sample_rate)
            emb = self.backend.extract_embedding(chunk, sample_rate=sample_rate)
            if emb is not None and float(np.linalg.norm(emb)) > 0:
                embeddings.append(emb)

        if total_s < min_total_speech_s or not embeddings:
            raise ValueError(
                f"Insufficient speech for enrollment ({total_s:.2f}s provided, need >= {min_total_speech_s:.2f}s of clear voice)."
            )

        centroid = _l2_normalize(np.mean(np.stack(embeddings, axis=0), axis=0))
        record = VoiceprintRecord(
            version=1,
            backend=self.backend.name,
            embedding=[round(float(x), 6) for x in centroid],
            sample_count=len(embeddings),
            total_speech_s=total_s,
            threshold=float(self._override_threshold or self.backend.default_threshold),
            created_at=datetime.fromtimestamp(time.time(), tz=timezone.utc).isoformat(),
        )
        self.store.save(record)
        self._load_cached()
        return record

    def delete_voiceprint(self) -> bool:
        deleted = self.store.delete()
        self._cached_record = None
        self._cached_vec = None
        return deleted

    def verify(self, pcm16: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> SpeakerVerificationResult:
        """Verify whether pcm16 matches the enrolled owner voiceprint."""
        thresh = self.threshold
        if not self.enabled:
            return SpeakerVerificationResult(
                accepted=True,
                score=None,
                threshold=thresh,
                backend=self.backend.name,
                reason="owner_mode_disabled",
                owner_mode_active=False,
            )
        if not self.is_enrolled or self._cached_vec is None:
            return SpeakerVerificationResult(
                accepted=False,
                score=None,
                threshold=thresh,
                backend=self.backend.name,
                reason="no_voiceprint_enrolled",
                owner_mode_active=False,
            )
        if self._cached_record is not None and self._cached_record.backend != self.backend.name:
            return SpeakerVerificationResult(
                accepted=False,
                score=0.0,
                threshold=thresh,
                backend=self.backend.name,
                reason="backend_mismatch_reenroll_required",
                owner_mode_active=True,
            )

        emb = self.backend.extract_embedding(pcm16, sample_rate=sample_rate)
        if emb is None or emb.size != self._cached_vec.size:
            return SpeakerVerificationResult(
                accepted=False,
                score=0.0,
                threshold=thresh,
                backend=self.backend.name,
                reason="insufficient_speech_for_verification",
                owner_mode_active=True,
            )

        score = float(np.dot(emb, self._cached_vec))
        accepted = score >= thresh
        return SpeakerVerificationResult(
            accepted=accepted,
            score=round(score, 4),
            threshold=thresh,
            backend=self.backend.name,
            reason="owner_verified" if accepted else "low_confidence_speaker_rejected",
            owner_mode_active=True,
        )
