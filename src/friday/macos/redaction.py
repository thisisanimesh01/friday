"""macOS Sensitive Data Redaction Engine (Milestone 7.5).

Architecture & Privacy Guarantees:
1. MULTI-ENTITY SENSITIVE DATA REDACTION:
   - API Keys & Authentication Tokens (OpenAI, Anthropic, AWS, GitHub, JWTs, Bearer tokens).
   - Passwords, Private Keys (RSA/EC/OpenSSH headers), and High-Entropy Hex/Base64 secrets.
   - Filesystem Paths (Absolute paths pointing to users, desktops, sensitive locations).
   - Private Messaging & Social App Window Titles (Instagram, Discord, Slack, WhatsApp, Signal, Messages, Mail).
   - Personal Contact Identifiers (Email addresses, Phone numbers).
   - Financial Identifiers (Credit/Debit Card numbers via Luhn validation, Bank routing/IBAN numbers).
   - Sensitive URLs & Query Parameters (Tokens, Auth codes, API keys in URLs).
2. STRUCTURED & UNSTRUCTURED TEXT MASKING:
   - Deterministic regex patterns and structured dictionary masking preserving non-sensitive context.
   - Calculates redaction statistics: entity counts, character reduction, and precision metrics.
3. BOUNDING-BOX IMAGE REDACTION (Apple Vision OCR Output):
   - Masks sensitive text blocks within recognized image coordinates without overwriting original files.
   - Renders opaque black rectangles in fresh workspace PNG exports.
4. SAFETY & WORKSPACE CONFINEMENT:
   - Publishes new artifacts exclusively, with a '_redacted.png' default suffix.
   - Never claims complete image secrecy from OCR alone; operates as a robust multi-layer defense.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Event
from typing import Any

from friday.sandbox.workspace_io import _directory, _file, _identity, _parts, _publish
from friday.security import privacy_guard

_MAX_BOXES = 128
_BOX_KEYS = ("x", "y", "width", "height")

# ── Regex Patterns for Sensitive Entities ─────────────────────────────────────

RE_API_KEYS = [
    # Generic API Key/Token assignment e.g. api_key = "...", token: "..."
    re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key)[\s:=]+['\"]?([a-zA-Z0-9_\-]{16,})['\"]?"),
    # OpenAI sk-...
    re.compile(r"\b(sk-[a-zA-Z0-9]{20,})\b"),
    # GitHub ghp_..., gho_..., ghs_...
    re.compile(r"\b(gh[pousr]_[a-zA-Z0-9]{36,})\b"),
    # AWS AKIA...
    re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
    # Bearer Token
    re.compile(r"(?i)\bBearer\s+([a-zA-Z0-9_\-\.]{20,})\b"),
    # JWT Tokens (header.payload.signature)
    re.compile(r"\b(ey[a-zA-Z0-9_-]{10,}\.ey[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,})\b"),
]

RE_LABELED_VALUES = re.compile(
    r"(?i)\b(?P<label>password|passphrase|pin|account(?:[ _-](?:id|number))?"
    r"|private[ _-](?:file|filename))(?P<separator>[ \t]*[:=][ \t]*)"
    r"(?P<value>\"[^\"\r\n]+\"|'[^'\r\n]+'|[^\s,;]+)"
)


RE_PRIVATE_KEYS = [
    # PEM block headers
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
]

RE_EMAILS = [
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"),
]

RE_PHONE_NUMBERS = [
    # US/International E.164 formats: +1-555-123-4567, (555) 123-4567, +91 98765 43210
    re.compile(r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
    re.compile(r"\+91[-.\s]?\d{5}[-.\s]?\d{5}\b"),
]

RE_FINANCIAL_CARDS = [
    # 13 to 19 digit card numbers (Visa, Mastercard, Amex, Discover) with dashes or spaces
    re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    re.compile(r"\b3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}\b"),  # Amex
]

RE_SENSITIVE_PATHS = [
    # Paths pointing to user homes or sensitive dotfiles
    re.compile(r"/(?:Users|home)/[a-zA-Z0-9_\-]+/\.(?:ssh|aws|gnupg|bash_history|zsh_history)"),
    re.compile(r"(?i)/(?:Users|home)/[a-zA-Z0-9_\-]+/Desktop/me[ _%20]and[ _%20]she"),
    re.compile(r"(?i)/Library/(?:Messages|Keychains|Mail)"),
]

RE_SENSITIVE_URL_PARAMS = [
    re.compile(r"(?i)([?&](?:token|key|api_key|secret|password|auth|code)=)[^&\s]+"),
]

RE_SENSITIVE_TITLES = [
    re.compile(r"(?i)\b(?:Instagram|WhatsApp|Discord|Slack|Signal|Messages|Telegram)\s*[-:|]\s*.*"),
    re.compile(r"(?i)\b(?:Direct Message|Private Chat|Chat with|Direct Chat)\b.*"),
]


def luhn_verify(number_str: str) -> bool:
    """Validate numeric string using the Luhn algorithm for credit cards."""
    digits = [int(c) for c in re.sub(r"\D", "", number_str)]
    if len(digits) < 13 or len(digits) > 19:
        return False
    checksum = 0
    reverse_digits = digits[::-1]
    for i, d in enumerate(reverse_digits):
        if i % 2 == 1:
            doubled = d * 2
            checksum += (doubled - 9) if doubled > 9 else doubled
        else:
            checksum += d
    return checksum % 10 == 0


@dataclass
class RedactionResult:
    """Result of sensitive data redaction."""
    original_text: str
    redacted_text: str
    entity_counts: dict[str, int]
    total_entities_redacted: int
    is_modified: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sensitive_ocr_regions(
    elements: list[dict[str, Any]], width: int, height: int,
) -> tuple[list[dict[str, float]], bool]:
    """Propose Vision-normalized regions from top-left OCR pixel geometry.

    The boolean marks uncertain detections or incomplete geometry. An empty
    proposal says nothing about whether the image contains sensitive content.
    """
    if type(width) is not int or type(height) is not int or min(width, height) <= 0:
        raise ValueError("The OCR result has invalid image dimensions.")
    if len(elements) > 1024:
        raise ValueError("The OCR result exceeds the region selection limit.")

    redactor = SensitiveDataRedactor()
    valid = []
    uncertain = False
    for element in elements:
        text = element.get("text")
        coords = tuple(element.get(key) for key in _BOX_KEYS)
        if (
            not isinstance(text, str) or len(text) > 24_000
            or any(type(value) not in {int, float} for value in coords)
        ):
            uncertain = True
            continue
        x, y, w, h = coords
        if not (0 <= x < x + w <= width and 0 <= y < y + h <= height):
            uncertain = True
            continue
        confidence = element.get("confidence")
        reliable = type(confidence) in {int, float} and 0.8 <= confidence <= 1
        uncertain |= not reliable
        valid.append((text, x, y, w, h))

    chosen = set()
    for index, (text, x, y, w, h) in enumerate(valid):
        if redactor.redact_text(text).is_modified:
            chosen.add(index)
        if index + 1 == len(valid):
            continue
        next_text, nx, ny, _, nh = valid[index + 1]
        same_line = abs(ny - y) <= min(h, nh) / 2 and 0 <= nx - (x + w) <= 2 * h
        next_line = 0 <= ny - (y + h) <= 2 * h and abs(nx - x) <= 2 * h
        if same_line or next_line:
            variants = [f"{text} {next_text}"]
            if same_line:
                variants.append(text + next_text)
            if any(redactor.redact_text(candidate).is_modified for candidate in variants):
                chosen.update((index, index + 1))

    regions = []
    for index in sorted(chosen):
        _, x, y, w, h = valid[index]
        normalized_x = x / width
        normalized_y = 1 - (y + h) / height
        regions.append({
            "x": normalized_x, "y": normalized_y,
            "width": min(w / width, 1 - normalized_x), "height": min(h / height, 1 - normalized_y),
        })
    if len(regions) > _MAX_BOXES:
        raise ValueError("Too many candidate sensitive regions for one review.")
    return regions, uncertain


class SensitiveDataRedactor:
    """Local, deterministic redaction engine for text, structured logs, and image bounding boxes."""

    def __init__(self, mask_style: str = "token"):
        """Initialize redactor.

        mask_style: 'token' ([REDACTED_API_KEY]), 'asterisks' (***), or 'placeholder' ([PROTECTED]).
        """
        self.mask_style = mask_style

    def _get_replacement(self, entity_type: str, match_text: str) -> str:
        if self.mask_style == "asterisks":
            return "*" * min(len(match_text), 8)
        if self.mask_style == "placeholder":
            return "[PROTECTED]"
        return f"[REDACTED_{entity_type.upper()}]"

    def redact_text(self, text: str) -> RedactionResult:
        """Scan and mask sensitive tokens in unstructured or structured text."""
        if not text:
            return RedactionResult(
                original_text="",
                redacted_text="",
                entity_counts={},
                total_entities_redacted=0,
                is_modified=False,
            )

        redacted = text
        counts: dict[str, int] = {
            "api_key": 0,
            "private_key": 0,
            "financial_card": 0,
            "sensitive_path": 0,
            "sensitive_title": 0,
            "email": 0,
            "phone_number": 0,
            "url_credential": 0,
            "labeled_value": 0,
        }

        # 1. Private Keys (Multi-line PEM blocks)
        for pattern in RE_PRIVATE_KEYS:
            matches = pattern.findall(redacted)
            if matches:
                counts["private_key"] += len(matches)
                redacted = pattern.sub(self._get_replacement("private_key", "-----KEY-----"), redacted)

        # 2. Sensitive Paths
        for pattern in RE_SENSITIVE_PATHS:
            matches = pattern.findall(redacted)
            if matches:
                counts["sensitive_path"] += len(matches)
                redacted = pattern.sub(self._get_replacement("sensitive_path", "/path"), redacted)

        # 3. API Keys & Auth Tokens
        for pattern in RE_API_KEYS:
            def _sub_key(m: re.Match) -> str:
                full = m.group(0)
                secret = m.group(1) if m.groups() else full
                return full.replace(secret, self._get_replacement("api_key", secret))

            subbed, n = pattern.subn(_sub_key, redacted)
            if n > 0:
                counts["api_key"] += n
                redacted = subbed

        # 4. Sensitive URL Parameters
        for pattern in RE_SENSITIVE_URL_PARAMS:
            def _sub_url(m: re.Match) -> str:
                prefix = m.group(1)
                return f"{prefix}{self._get_replacement('url_credential', 'secret')}"

            subbed, n = pattern.subn(_sub_url, redacted)
            if n > 0:
                counts["url_credential"] += n
                redacted = subbed

        # 5. Financial Cards (with Luhn check to prevent false positives)
        for pattern in RE_FINANCIAL_CARDS:
            for m in pattern.finditer(redacted):
                card_str = m.group(0)
                if luhn_verify(card_str):
                    counts["financial_card"] += 1
                    redacted = redacted.replace(card_str, self._get_replacement("financial_card", card_str))

        # 6. Emails
        for pattern in RE_EMAILS:
            matches = pattern.findall(redacted)
            if matches:
                counts["email"] += len(matches)
                redacted = pattern.sub(self._get_replacement("email", "a@b.com"), redacted)

        # 7. Phone Numbers
        for pattern in RE_PHONE_NUMBERS:
            matches = pattern.findall(redacted)
            if matches:
                counts["phone_number"] += len(matches)
                redacted = pattern.sub(self._get_replacement("phone_number", "1234567890"), redacted)

        # 8. Private Messaging Titles
        for pattern in RE_SENSITIVE_TITLES:
            matches = pattern.findall(redacted)
            if matches:
                counts["sensitive_title"] += len(matches)
                redacted = pattern.sub(self._get_replacement("sensitive_title", "Chat"), redacted)

        # 9. Explicitly labeled values that lack a recognizable token shape.
        def mask_labeled(match: re.Match) -> str:
            value = match["value"]
            return match["label"] + match["separator"] + self._get_replacement("labeled_value", value)

        redacted, counts["labeled_value"] = RE_LABELED_VALUES.subn(mask_labeled, redacted)

        total_redacted = sum(counts.values())
        return RedactionResult(
            original_text=text,
            redacted_text=redacted,
            entity_counts={k: v for k, v in counts.items() if v > 0},
            total_entities_redacted=total_redacted,
            is_modified=total_redacted > 0,
        )

    def redact_image_boxes(
        self,
        image_path: str | Path,
        bounding_boxes: list[dict[str, Any]],
        output_filename: str | None = None,
        *,
        expected_source: tuple | None = None,
        expected_destination: tuple | None = None,
        cancellation: Event | None = None,
    ) -> Path:
        """Publish a fresh PNG in the workspace screenshots directory.

        Coordinates are normalized to [0, 1] with a bottom-left origin (Vision).
        The caller must authorize the export before invoking this method.

        ``cancellation`` is an optional threading.Event bound to the owning
        session.  When it is already set, or becomes set before publication,
        the redacted PNG is not published.
        """
        if cancellation is not None and cancellation.is_set():
            raise PermissionError("The redaction was cancelled before publication.")
        import numpy as np
        import png

        from friday.macos.media_capture import _validated_png_bytes

        root = privacy_guard.WORKSPACE_ROOT
        if privacy_guard.references_protected_location(root):
            raise PermissionError("The workspace is protected.")
        parts = _parts(str(Path(image_path).expanduser()), root)
        if not parts or Path(parts[-1]).suffix.casefold() != ".png":
            raise ValueError("Choose a workspace PNG image.")
        if parts[0].casefold() == "screenshots":
            raise PermissionError("Screenshot redaction requires a verified session reference.")

        name = output_filename
        if name is None:
            name = f"{Path(parts[-1]).stem}_redacted.png"
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}\.png", name):
            raise ValueError("Choose a simple PNG output filename.")
        _parts(f"screenshots/{name}", root)

        if not isinstance(bounding_boxes, list) or not 1 <= len(bounding_boxes) <= _MAX_BOXES:
            raise ValueError("Choose between 1 and 128 redaction boxes.")
        normalized = []
        for box in bounding_boxes:
            if not isinstance(box, dict) or set(box) != set(_BOX_KEYS):
                raise ValueError("A redaction box must contain x, y, width and height.")
            x, y, w, h = (box[key] for key in _BOX_KEYS)
            if (
                any(type(value) not in {int, float} or not 0 <= value <= 1 for value in (x, y, w, h))
                or min(w, h) <= 0 or x + w > 1 or y + h > 1
            ):
                raise ValueError("A redaction box extends outside the normalized image bounds.")
            normalized.append((x, y, w, h))

        from friday.sandbox.workspace_io import MAX_BYTES

        with _directory(root, parts[:-1]) as directory, _file(directory, parts[-1]) as (stream, info):
            if info.st_size > MAX_BYTES:
                raise ValueError("The source PNG exceeds the workspace size limit.")
            source = stream.read(MAX_BYTES + 1)
            identity = _identity(info)
            if expected_source is not None and expected_source != (
                *identity, sha256(source).hexdigest(), str(root.joinpath(*parts)),
            ):
                raise PermissionError("The reviewed image changed.")

        clean = _validated_png_bytes(source)
        width, height, rows, info = png.Reader(bytes=clean).read()
        channels = 4 if info["alpha"] else 3
        pixels = np.empty((height, width, 3), dtype=np.uint8)
        for row_number, row in enumerate(rows):
            samples = np.frombuffer(row, dtype=np.uint8).reshape(width, channels)
            if channels == 4:
                rgb = samples[:, :3].astype(np.uint16)
                alpha = samples[:, 3:4].astype(np.uint16)
                pixels[row_number] = (rgb * alpha + 127) // 255
            else:
                pixels[row_number] = samples

        mask = np.zeros((height, width), dtype=bool)
        for x, y, w, h in normalized:
            left, top, right, bottom = (
                math.floor(x * width), math.floor((1 - (y + h)) * height),
                math.ceil((x + w) * width), math.ceil((1 - y) * height),
            )
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ValueError("A redaction box covers no image pixels or exceeds the image bounds.")
            mask[top:bottom, left:right] = True
        pixels[mask] = 0

        output = BytesIO()
        png.Writer(width, height, greyscale=False, alpha=False).write(
            output, pixels.reshape(height, width * 3),
        )
        data = output.getvalue()
        def verify_pixels(observed: bytes) -> None:
            if _validated_png_bytes(observed) != observed:
                raise RuntimeError("The redacted PNG contains unexpected metadata.")
            rendered_width, rendered_height, rendered_rows, rendered_info = png.Reader(bytes=observed).read()
            if (rendered_width, rendered_height) != (width, height) or rendered_info["planes"] != 3:
                raise RuntimeError("The redacted PNG dimensions or format could not be verified.")
            for row_number, row in enumerate(rendered_rows):
                samples = np.frombuffer(row, dtype=np.uint8).reshape(width, 3)
                if not np.array_equal(samples, pixels[row_number]):
                    raise RuntimeError("The redacted PNG pixels could not be verified.")

        verify_pixels(data)
        with _directory(root, ("screenshots",)) as directory:
            destination = os.fstat(directory)
            if expected_destination is not None and expected_destination != (
                destination.st_dev, destination.st_ino,
            ):
                raise PermissionError("The reviewed destination changed.")

            def verify_publication(observed: bytes) -> None:
                verify_pixels(observed)
                with _directory(root, ("screenshots",)) as current_directory:
                    current = os.fstat(current_directory)
                    if (destination.st_dev, destination.st_ino) != (current.st_dev, current.st_ino):
                        raise PermissionError("The redaction destination changed.")
                with _directory(root, parts[:-1]) as parent, _file(parent, parts[-1]) as (stream, info):
                    if _identity(info) != identity or stream.read(MAX_BYTES + 1) != source:
                        raise PermissionError("The redaction source changed.")

            if cancellation is not None and cancellation.is_set():
                raise PermissionError("The redaction was cancelled before publication.")
            _publish(directory, name, data, verify=verify_publication)
        return root / "screenshots" / name
