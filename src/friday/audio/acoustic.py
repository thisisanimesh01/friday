"""Lightweight acoustic echo cancellation, noise suppression, and speech-band VAD.

Designed for real-time 16 kHz mono PCM16 (20 ms / 320-sample frames) on Apple M1
with zero external DSP dependencies beyond NumPy.

Pipeline per frame:
1. Anti-aliased playback-reference resampling (e.g., 24 kHz Kokoro -> 16 kHz).
2. Wide-window delay estimation (-80 ms .. +450 ms) to track CoreAudio buffer
   latency and acoustic propagation delay.
3. Vectorized Block-NLMS adaptive echo canceller with Geigel-style double-talk
   detection (DTD) so human barge-in freezes filter adaptation instead of
   cancelling the user's voice.
4. Spectral residual echo suppression (RES) + minimum-statistics spectral noise
   suppression (NS) with 85 Hz high-pass filtering.
5. Speech-band (300-3400 Hz) energy, spectral flatness, and SNR VAD.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

TARGET_SAMPLE_RATE = 16000
FRAME_SAMPLES = 320  # 20 ms at 16 kHz
FFT_SIZE = 512


def pcm16_bytes_to_float32(pcm16: bytes) -> np.ndarray:
    """Convert little-endian PCM16 bytes to float32 in [-1.0, 1.0]."""
    if not pcm16:
        return np.zeros(0, dtype=np.float32)
    usable = len(pcm16) - (len(pcm16) % 2)
    if usable <= 0:
        return np.zeros(0, dtype=np.float32)
    return (np.frombuffer(pcm16[:usable], dtype=np.int16).astype(np.float32) / 32768.0)


def float32_to_pcm16_bytes(samples: np.ndarray) -> bytes:
    """Convert float32 samples in [-1.0, 1.0] back to PCM16 bytes."""
    if samples.size == 0:
        return b""
    clipped = np.clip(samples, -1.0, 1.0)
    int16 = np.rint(clipped * 32767.0).astype(np.int16)
    return int16.tobytes()


def resample_audio(samples: np.ndarray, src_rate: int, dst_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Anti-aliased resampling using a windowed-sinc FIR low-pass filter."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0 or src_rate <= 0 or dst_rate <= 0 or src_rate == dst_rate:
        return arr

    # Low-pass filter before downsampling to prevent aliasing above dst_rate / 2.
    if dst_rate < src_rate:
        cutoff_norm = 0.45 * (dst_rate / src_rate)
        taps = 31
        n = np.arange(taps, dtype=np.float32) - (taps - 1) / 2.0
        h = np.sinc(2.0 * cutoff_norm * n) * np.hamming(taps).astype(np.float32)
        h /= np.sum(h) + 1e-9
        arr = np.convolve(arr, h, mode="same").astype(np.float32)

    out_len = max(1, int(round(arr.size * (dst_rate / src_rate))))
    src_idx = np.linspace(0.0, max(0, arr.size - 1), num=out_len, dtype=np.float64)
    return np.interp(src_idx, np.arange(arr.size, dtype=np.float64), arr).astype(np.float32)


@dataclass(frozen=True)
class AcousticFrameResult:
    """Processed 20 ms frame with cleaned PCM16 and acoustic telemetry."""

    cleaned_pcm16: bytes
    speech_rms: float
    full_rms: float
    is_speech: bool
    is_echo: bool
    double_talk: bool
    erle_db: float
    snr_db: float
    speech_ratio: float
    spectral_flatness: float


class AcousticEchoCanceller:
    """Delay-compensated Block-NLMS adaptive echo canceller + residual suppressor."""

    def __init__(
        self,
        sample_rate: int = TARGET_SAMPLE_RATE,
        filter_taps: int = 400,
        step_size: float = 0.35,
        reg: float = 1e-4,
    ) -> None:
        self.sample_rate = sample_rate
        self.filter_taps = filter_taps
        self.step_size = step_size
        self.reg = reg

        self._reference = np.zeros(0, dtype=np.float32)
        self._playback_start: float = 0.0
        self._weights = np.zeros(filter_taps, dtype=np.float32)
        self._delay_samples: int = 0
        self._delay_locked: bool = False

    def reset(self) -> None:
        self._reference = np.zeros(0, dtype=np.float32)
        self._playback_start = 0.0
        self._weights.fill(0.0)
        self._delay_samples = 0
        self._delay_locked = False

    def set_reference(self, samples: np.ndarray, sample_rate: int, playback_start: float) -> None:
        """Resample and store a playback reference waveform."""
        ref_16k = resample_audio(samples, sample_rate, self.sample_rate)
        # Normalize reference scale internally? Keep original scale so NLMS
        # adapts directly to the room + speaker-volume gain!
        self._reference = ref_16k
        self._playback_start = playback_start
        self._weights.fill(0.0)
        self._delay_samples = 0
        self._delay_locked = False

    def clear_reference(self) -> None:
        self._reference = np.zeros(0, dtype=np.float32)
        self._weights.fill(0.0)
        self._delay_locked = False

    def _estimate_delay(self, mic: np.ndarray, timestamp: float) -> int:
        """Find alignment offset in 16 kHz reference around expected playback pos."""
        if self._reference.size < mic.size:
            return 0
        # Subtraction of two large stream times can land just below an
        # integral sample, changing the phase of the decimated delay search.
        nominal = round((timestamp - self._playback_start) * self.sample_rate)
        if self._delay_locked:
            # Once locked, track within +/- 20 ms to prevent pitch-period jumps.
            center = nominal + self._delay_samples
            win_start = max(0, center - int(0.02 * self.sample_rate))
            win_end = min(self._reference.size, center + mic.size + int(0.02 * self.sample_rate))
        else:
            # Search -450 ms .. +120 ms around nominal to cover CoreAudio + room delay.
            win_start = max(0, nominal - int(0.45 * self.sample_rate))
            win_end = min(self._reference.size, nominal + mic.size + int(0.12 * self.sample_rate))
        if win_end - win_start < mic.size:
            return max(0, min(nominal, self._reference.size - mic.size))

        # 4x decimated search (already band-limited enough for coarse alignment).
        step = 4
        mic_d = mic[::step] - np.mean(mic[::step])
        mic_pow = float(mic_d @ mic_d)
        if mic_pow < 1e-8:
            return max(0, min(nominal, self._reference.size - mic.size))

        ref_win = self._reference[win_start:win_end:step]
        if ref_win.size < mic_d.size:
            return max(0, min(nominal, self._reference.size - mic.size))

        # Normalized cross-correlation via sliding_window_view (zero-copy).
        windows = sliding_window_view(ref_win, mic_d.size)
        win_means = np.mean(windows, axis=1, keepdims=True)
        centered = windows - win_means
        energies = np.sum(centered * centered, axis=1) + 1e-9
        corr = centered @ mic_d
        ncc = corr / np.sqrt(energies * mic_pow)
        best_idx = int(np.argmax(np.abs(ncc)))
        best_score = float(np.abs(ncc[best_idx]))

        estimated = win_start + best_idx * step
        if best_score >= 0.45 and (mic_pow / max(1, mic_d.size)) >= 2e-4:
            if not self._delay_locked:
                self._delay_samples = estimated - nominal
                self._delay_locked = True
            elif abs((estimated - nominal) - self._delay_samples) <= 16:
                self._delay_samples = int(0.85 * self._delay_samples + 0.15 * (estimated - nominal))
            return estimated
        if self._delay_locked:
            return max(0, min(nominal + self._delay_samples, self._reference.size - mic.size))
        return max(0, min(nominal, self._reference.size - mic.size))

    def process(self, mic: np.ndarray, timestamp: float) -> tuple[np.ndarray, np.ndarray, bool, bool, float]:
        """Cancel echo from a 16 kHz float32 mic frame.

        Returns (cleaned, echo_estimate, echo_detected, double_talk, erle_db).
        """
        n = mic.size
        if n == 0 or self._reference.size < n:
            return mic, np.zeros_like(mic), False, False, 0.0

        mic_power = float(mic @ mic)
        if mic_power < 1e-10:
            return mic, np.zeros_like(mic), False, False, 0.0

        aligned_start = self._estimate_delay(mic, timestamp)
        if not self._delay_locked:
            # Without an observed echo path the adaptive filter would fit
            # independent near-end speech to the nominal playback position.
            return mic, np.zeros_like(mic), False, False, 0.0
        ref_end = aligned_start + n
        if ref_end > self._reference.size:
            return mic, np.zeros_like(mic), False, False, 0.0

        # Build causal history buffer of length (filter_taps - 1 + n) ending at ref_end.
        hist_needed = self.filter_taps - 1 + n
        hist_start = ref_end - hist_needed
        if hist_start >= 0:
            ref_hist = self._reference[hist_start:ref_end]
        else:
            pad = np.zeros(-hist_start, dtype=np.float32)
            ref_hist = np.concatenate((pad, self._reference[:ref_end]))

        # Matrix X of shape (n, filter_taps), newest sample at col 0.
        X = sliding_window_view(ref_hist, self.filter_taps)[:, ::-1]
        ref_frame = self._reference[aligned_start:ref_end]
        ref_power = float(ref_frame @ ref_frame)

        if ref_power < 1e-9:
            return mic, np.zeros_like(mic), False, False, 0.0

        # Linear echo prediction.
        y_hat = X @ self._weights
        err = mic - y_hat
        err_power = float(err @ err)

        # Correlation between mic and aligned reference frame (scale-invariant).
        mic_c = mic - np.mean(mic)
        ref_c = ref_frame - np.mean(ref_frame)
        denom = float(np.sqrt((mic_c @ mic_c) * (ref_c @ ref_c)) + 1e-9)
        corr_score = abs(float(mic_c @ ref_c)) / denom

        # Double-talk detection: only freeze adaptation if filter is already
        # locked and residual/mic energy exceeds expected echo + margin.
        erle_linear = mic_power / max(err_power, 1e-9)
        erle_db = float(10.0 * np.log10(max(erle_linear, 1.0)))

        w_norm = float(np.sum(self._weights * self._weights))
        double_talk = bool(
            self._delay_locked
            and w_norm > 0.01
            and err_power > mic_power * 0.65
            and corr_score < 0.25
            and mic_power > 5e-4
        )

        if not double_talk:
            # Sub-block NLMS (40-sample sub-blocks -> 8 updates per 20 ms frame)
            # for fast convergence on reverberant room impulse responses.
            sub_len = 40
            for start in range(0, n, sub_len):
                end = min(n, start + sub_len)
                X_sub = X[start:end]
                d_sub = mic[start:end]
                e_sub = d_sub - (X_sub @ self._weights)
                norm = float(np.sum(X_sub * X_sub)) / max(1, end - start) + self.reg
                grad = (X_sub.T @ e_sub) / max(1, end - start)
                self._weights = np.clip(self._weights + (0.85 / norm) * grad, -4.0, 4.0)
            y_hat = X @ self._weights
            err = mic - y_hat
            err_power = float(err @ err)
            erle_db = float(10.0 * np.log10(max(mic_power / max(err_power, 1e-9), 1.0)))

        # Safety guard: AEC must never inject phantom echo energy when the echo
        # path changes or disappears (e.g., err_power > mic_power).
        if err_power > mic_power * 1.02:
            err = mic.copy()
            err_power = mic_power
            self._weights *= 0.5
            if not double_talk:
                self._delay_locked = False
            erle_db = 0.0

        # Residual Echo Suppression (RES) in frequency domain when echo is active.
        echo_detected = bool((corr_score >= 0.30 or erle_db >= 3.0) and err_power <= mic_power)
        if echo_detected and not double_talk:
            spec_e = np.fft.rfft(err, n=FFT_SIZE)
            spec_y = np.fft.rfft(y_hat, n=FFT_SIZE)
            p_e = np.abs(spec_e) ** 2
            p_y = np.abs(spec_y) ** 2
            gain = np.maximum(0.05, 1.0 - 1.25 * (p_y / (p_e + 1e-9)))
            err = np.fft.irfft(spec_e * gain, n=FFT_SIZE)[:n].astype(np.float32)
            err_power = float(err @ err)
            erle_db = float(10.0 * np.log10(max(mic_power / max(err_power, 1e-9), 1.0)))

        return err.astype(np.float32), y_hat.astype(np.float32), echo_detected, double_talk, erle_db


class SpectralNoiseSuppressor:
    """Lightweight spectral Wiener noise suppressor with 85 Hz high-pass."""

    def __init__(self, sample_rate: int = TARGET_SAMPLE_RATE, min_gain: float = 0.15) -> None:
        self.sample_rate = sample_rate
        self.min_gain = min_gain
        self._freqs = np.fft.rfftfreq(FFT_SIZE, d=1.0 / sample_rate)
        self._hp_mask = (self._freqs >= 85.0).astype(np.float32)
        self._speech_mask = (self._freqs >= 180.0) & (self._freqs <= 3600.0)
        self._noise_psd = np.full(self._freqs.size, 1e-7, dtype=np.float32)
        self._prev_gain = np.ones(self._freqs.size, dtype=np.float32)
        self._initialized = False

    def reset(self) -> None:
        self._noise_psd.fill(1e-7)
        self._prev_gain.fill(1.0)
        self._initialized = False

    def process(self, frame: np.ndarray, *, update_noise: bool = True) -> tuple[np.ndarray, float, float, float]:
        """Suppress stationary noise and return (cleaned, speech_rms, speech_ratio, flatness)."""
        n = frame.size
        if n == 0:
            return frame, 0.0, 0.0, 1.0

        centered = frame - np.mean(frame)
        spec = np.fft.rfft(centered, n=FFT_SIZE)
        spec *= self._hp_mask
        psd = (np.abs(spec) ** 2).astype(np.float32)

        if not self._initialized and update_noise:
            self._noise_psd = np.maximum(psd * 0.5, 1e-8)
            self._initialized = True
        elif update_noise:
            # Fast downward tracking, slow upward tracking (minimum-statistics style).
            alpha = np.where(psd < self._noise_psd, 0.25, 0.02).astype(np.float32)
            self._noise_psd = (1.0 - alpha) * self._noise_psd + alpha * psd

        # Smooth spectral Wiener gain.
        gain = np.maximum(self.min_gain, 1.0 - 1.3 * (self._noise_psd / (psd + 1e-9)))
        gain = 0.65 * gain + 0.35 * self._prev_gain
        self._prev_gain = gain

        cleaned_spec = spec * gain
        cleaned = np.fft.irfft(cleaned_spec, n=FFT_SIZE)[:n].astype(np.float32)

        # Compute speech-band metrics on the cleaned spectrum.
        clean_psd = (np.abs(cleaned_spec) ** 2).astype(np.float32)
        total_energy = float(np.sum(clean_psd)) + 1e-12
        speech_psd = clean_psd[self._speech_mask]
        speech_energy = float(np.sum(speech_psd))
        speech_ratio = speech_energy / total_energy

        # Speech-band RMS bounded by full time-domain RMS.
        full_rms_est = float(np.sqrt(np.mean(cleaned * cleaned))) if n else 0.0
        speech_rms = full_rms_est * float(np.sqrt(max(0.0, min(1.0, speech_ratio))))

        # Spectral flatness in speech band (0 = tonal/harmonic, 1 = white noise).
        s_pos = np.maximum(speech_psd, 1e-12)
        geo_mean = float(np.exp(np.mean(np.log(s_pos))))
        arith_mean = float(np.mean(s_pos)) + 1e-12
        flatness = min(1.0, geo_mean / arith_mean)

        return cleaned, speech_rms, speech_ratio, flatness


class AcousticProcessor:
    """Unified 16 kHz AEC + Noise Suppression + Speech-Band VAD pipeline."""

    def __init__(self, sample_rate: int = TARGET_SAMPLE_RATE, sensitivity: float = 0.5) -> None:
        self.sample_rate = sample_rate
        self.sensitivity = max(0.0, min(1.0, float(sensitivity)))
        self.aec = AcousticEchoCanceller(sample_rate=sample_rate)
        self.ns = SpectralNoiseSuppressor(sample_rate=sample_rate)
        self._noise_rms = 0.004

    def reset(self) -> None:
        self.aec.reset()
        self.ns.reset()
        self._noise_rms = 0.004

    def set_playback_reference(self, samples: np.ndarray, sample_rate: int, playback_start: float) -> None:
        self.aec.set_reference(samples, sample_rate, playback_start)

    def clear_playback_reference(self) -> None:
        self.aec.clear_reference()

    def process_frame(
        self,
        timestamp: float,
        pcm16_chunk: bytes,
        *,
        playback_active: bool = False,
    ) -> AcousticFrameResult:
        """Process one 16 kHz PCM16 frame through AEC, NS, and speech-band VAD."""
        mic = pcm16_bytes_to_float32(pcm16_chunk)
        if mic.size == 0:
            return AcousticFrameResult(
                cleaned_pcm16=b"",
                speech_rms=0.0,
                full_rms=0.0,
                is_speech=False,
                is_echo=False,
                double_talk=False,
                erle_db=0.0,
                snr_db=0.0,
                speech_ratio=0.0,
                spectral_flatness=1.0,
            )

        echo_detected = False
        double_talk = False
        erle_db = 0.0
        post_aec = mic

        if playback_active or self.aec._reference.size > 0:
            post_aec, _, echo_detected, double_talk, erle_db = self.aec.process(mic, timestamp)

        # Avoid updating noise PSD when active speech or double-talk is likely.
        prelim_rms = float(np.sqrt(np.mean(post_aec * post_aec)))
        update_noise = not playback_active and not double_talk and prelim_rms < max(0.025, self._noise_rms * 2.5)
        cleaned, speech_rms, speech_ratio, flatness = self.ns.process(
            post_aec, update_noise=update_noise
        )
        full_rms = float(np.sqrt(np.mean(cleaned * cleaned))) if cleaned.size else 0.0

        # Speech-band VAD decision:
        # - Requires speech-band energy above sensitivity-scaled floor
        # - Requires energy concentrated in speech band (rejects low rumble / hiss)
        # - Rejects pure broadband noise (high flatness) unless SNR is very high
        sens_scale = 1.5 - self.sensitivity
        base_thresh = 0.010 * sens_scale
        adaptive_thresh = max(base_thresh, self._noise_rms * 2.3)
        snr_db = float(20.0 * np.log10(max(speech_rms, 1e-6) / max(self._noise_rms, 1e-6)))

        is_tonal_or_voiced = flatness < 0.55 or snr_db >= 16.0
        is_speech = bool(
            speech_rms >= adaptive_thresh
            and speech_ratio >= 0.35
            and is_tonal_or_voiced
            and not (echo_detected and not double_talk and speech_rms < adaptive_thresh * 4.5)
        )

        if not is_speech and not playback_active and full_rms > 0.0:
            self._noise_rms = max(0.001, min(0.04, self._noise_rms + 0.05 * (speech_rms - self._noise_rms)))

        return AcousticFrameResult(
            cleaned_pcm16=float32_to_pcm16_bytes(cleaned),
            speech_rms=speech_rms,
            full_rms=full_rms,
            is_speech=is_speech,
            is_echo=echo_detected,
            double_talk=double_talk,
            erle_db=erle_db,
            snr_db=snr_db,
            speech_ratio=speech_ratio,
            spectral_flatness=flatness,
        )
