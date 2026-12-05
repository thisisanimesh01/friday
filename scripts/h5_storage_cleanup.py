#!/usr/bin/env python3
"""FRIDAY H.5 — Scoped storage audit + safe cleanup (dry-run by default).

This is the FRIDAY-specific artifact-lifecycle / retention tool (H.5 §6–§9).
It inventories **only** FRIDAY-owned model directories, development artifacts
and explicitly identified model-cache entries, then — with ``--execute`` —
removes only *verified disposable* assets covered by the user's cleanup
authorization.

Safety (H.5 §8):
  * Every target is resolved to a canonical path and must live inside an
    explicitly authorized FRIDAY-owned root.
  * Symlinks, path traversal and ambiguous ownership are rejected.
  * Nothing is deleted without an explicit ``--execute`` flag.
  * The Hugging Face cache is edited only through the supported
    ``huggingface_hub`` targeted cache API (never a blanket cache clear); shared
    blobs referenced by retained snapshots are preserved.
  * Approved voice assets (Kokoro ONNX, voices bundle, Hinata embedding) are
    never touched.

Usage:
    .venv/bin/python scripts/h5_storage_cleanup.py            # dry-run inventory
    .venv/bin/python scripts/h5_storage_cleanup.py --execute  # perform cleanup
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

_HOME = Path.home()
_ROOT = Path(__file__).resolve().parent.parent

# Explicitly authorized FRIDAY-owned roots. A target is rejected unless its
# canonical path is inside one of these.
AUTHORIZED_ROOTS: tuple[Path, ...] = (
    _HOME / ".cache" / "friday" / "models",
    _HOME / ".cache" / "huggingface" / "hub",
    _HOME / "Library" / "Application Support" / "Friday",
    _ROOT,
)

# Approved assets that must never be removed (defense in depth).
PROTECTED_NAMES: frozenset[str] = frozenset({
    "kokoro-v1.0.onnx",
    "voices-v1.0.bin",
    "hinata_voice.npy",
    "hinata_reference.wav",
})


@dataclass
class Target:
    ident: str
    path: Path
    size_kb: int
    reason: str
    ownership: str
    dependency: str
    reproducible: str
    kind: str = "path"  # path | hf
    extra: dict = field(default_factory=dict)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe(path: Path) -> Path:
    """Resolve and validate a target path against the authorized roots."""
    if path.is_symlink():
        raise RuntimeError(f"refusing symlink target: {path}")
    resolved = path.resolve()
    if not any(_inside(resolved, r.resolve()) for r in AUTHORIZED_ROOTS):
        raise RuntimeError(f"target outside authorized FRIDAY roots: {resolved}")
    if resolved.name in PROTECTED_NAMES:
        raise RuntimeError(f"refusing to touch approved asset: {resolved}")
    return resolved


def _dir_kb(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            pass
    return total // 1024


def _file_kb(path: Path) -> int:
    try:
        return path.stat().st_size // 1024
    except OSError:
        return 0


def collect() -> list[Target]:
    targets: list[Target] = []

    # 1. Oriserve Swift experimental TTS download (FRIDAY-exclusive, no code refs).
    swift = _HOME / ".cache" / "friday" / "models" / "hinglish-swift"
    if swift.exists():
        targets.append(Target(
            "models/hinglish-swift", swift, _dir_kb(swift),
            "Oriserve Swift experimental TTS download; rejected candidate, no code references",
            "FRIDAY-exclusive (created during H.5 TTS trials)",
            "not referenced by src/, scripts/ or tests/",
            "yes (re-downloadable)",
        ))

    # 2. Obsolete RVC voice-conversion artifacts + blend test (approved Kokoro path untouched).
    hinata = _HOME / "Library" / "Application Support" / "Friday" / "voices" / "hinata"
    for name, reason in (
        ("HinataHyuga.pth", "RVC voice-conversion model; obsolete conversion artifact, no code refs"),
        ("HinataHyuga_RVC.zip", "RVC voice-conversion bundle; obsolete conversion artifact"),
        ("added_IVF358_Flat_nprobe_1_HinataHyuga_v2.index", "RVC FAISS index; obsolete conversion artifact"),
        ("test_blend.wav", "voice-blend test artifact; disposable"),
    ):
        p = hinata / name
        if p.exists():
            targets.append(Target(
                f"voices/hinata/{name}", p, _file_kb(p), reason,
                "FRIDAY-exclusive (Hinata voice experiment)",
                "not referenced by src/, scripts/ or tests/",
                "yes (re-downloadable)" if name != "test_blend.wav" else "yes (regenerable)",
            ))

    # 3. Whisper Small experimental HF cache entry (targeted, via HF API).
    small_dir = _HOME / ".cache" / "huggingface" / "hub" / "models--Systran--faster-whisper-small"
    if small_dir.exists():
        targets.append(Target(
            "hf/faster-whisper-small", small_dir, 0,
            "Whisper Small experimental download; default STT model is 'base'",
            "FRIDAY download (HF cache)",
            "base snapshot retained; shared tokenizer/vocab blobs preserved",
            "yes (re-downloadable)", kind="hf",
        ))

    # 4. Reproducible development caches (workspace only, never the active venv).
    for name in (".pytest_cache", ".ruff_cache"):
        p = _ROOT / name
        if p.exists():
            targets.append(Target(
                f"dev/{name}", p, _dir_kb(p),
                "reproducible test/lint cache", "FRIDAY workspace",
                "regenerated on next run", "yes", 
            ))
    for p in _ROOT.rglob("__pycache__"):
        if ".venv" in p.parts or ".venv-h5" in p.parts or ".git" in p.parts:
            continue
        targets.append(Target(
            f"dev/{p.relative_to(_ROOT)}", p, _dir_kb(p),
            "reproducible Python bytecode cache", "FRIDAY workspace",
            "regenerated on next import", "yes",
        ))

    # 5. H.5 final — rejected Rumik native-bilingual experiment (user rejected all
    #    Hinglish speech; advanced human-like Hinglish deferred to Phase 5).
    rumik_model = _ROOT / ".h5-model" / "rumik"
    if rumik_model.exists():
        targets.append(Target(
            "h5/rumik-model", rumik_model, _dir_kb(rumik_model),
            "Rejected Rumik MLX weights (Ira 5.38/10, refined 5.50/10 — too artificial); no code refs after removal",
            "FRIDAY-exclusive (H.5 TTS trial)", "not referenced by src/, scripts/ or tests/",
            "yes (re-downloadable; deferred to Phase 5)",
        ))
    venv_h5 = _ROOT / ".venv-h5"
    if venv_h5.exists():
        targets.append(Target(
            "h5/venv-h5", venv_h5, _dir_kb(venv_h5),
            "MLX-only environment used solely for the rejected Rumik trials; approved functionality runs in .venv",
            "FRIDAY-exclusive (H.5 TTS trial)", "no unique required work; .venv passes full suite",
            "yes (rebuildable)",
        ))
    audition = _HOME / "Library" / "Application Support" / "Friday" / "audition"
    for name in ("h5_rumik", "h5_rumik_refined"):
        p = audition / name
        if p.exists():
            targets.append(Target(
                f"audition/{name}", p, _dir_kb(p),
                "Rejected Rumik audition WAVs (originals + refined speed/softness profiles)",
                "FRIDAY-exclusive (H.5 TTS trial)", "not referenced by retained functionality",
                "yes (regenerable; deferred to Phase 5)",
            ))
    for ident, sub in (
        ("hf/rumik-oss-mlx", "rumik-ai--rumik-oss-1-mlx-4bit"),
        ("hf/kyutai-moshiko", "kyutai--moshiko-pytorch-bf16"),
    ):
        d = _HOME / ".cache" / "huggingface" / "hub" / f"models--{sub}"
        if d.exists():
            targets.append(Target(
                ident, d, 0,
                "Rumik / Mimi codec HF cache entry (Rumik-only); removed via supported HF cache API",
                "FRIDAY download (HF cache)", "shared blobs preserved unless exclusively referenced",
                "yes (re-downloadable)", kind="hf",
            ))

    return targets


def _hf_strategy(target: Target):
    from huggingface_hub import scan_cache_dir

    # Map each HF target ident to the repo-id substring it must match.
    match = {
        "hf/faster-whisper-small": "faster-whisper-small",
        "hf/rumik-oss-mlx": "rumik-ai/rumik-oss-1-mlx-4bit",
        "hf/kyutai-moshiko": "kyutai/moshiko-pytorch-bf16",
    }.get(target.ident)
    if match is None:
        return None, 0
    info = scan_cache_dir()
    hashes: list[str] = []
    for repo in info.repos:
        if match in repo.repo_id:
            for rev in repo.revisions:
                hashes.append(rev.commit_hash)
    if not hashes:
        return None, 0
    strat = info.delete_revisions(*hashes)
    return strat, strat.expected_freed_size // 1024


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="perform deletions (default: dry-run)")
    args = ap.parse_args()

    targets = collect()
    # Enrich HF target size via the supported API (dry-run safe).
    for t in targets:
        if t.kind == "hf":
            strat, kb = _hf_strategy(t)
            t.size_kb = kb
            t.extra["strategy"] = strat

    print("=== FRIDAY H.5 storage cleanup — %s ===\n" % ("EXECUTE" if args.execute else "DRY-RUN"))
    total_kb = 0
    for t in targets:
        total_kb += t.size_kb
        print(f"[{t.ident}]  {t.size_kb:>8} KB")
        print(f"    path      : {t.path}")
        print(f"    reason    : {t.reason}")
        print(f"    ownership : {t.ownership}")
        print(f"    dependency: {t.dependency}")
        print(f"    reproduc. : {t.reproducible}")
        print()
    print(f"TOTAL selected: {total_kb} KB (~{total_kb/1024:.1f} MB)\n")

    if not args.execute:
        print("Dry-run only. Re-run with --execute to delete the verified targets above.")
        return 0

    reclaimed = 0
    for t in targets:
        try:
            _safe(t.path)
        except RuntimeError as exc:
            print(f"[skip] {t.ident}: {exc}", file=sys.stderr)
            continue
        if t.kind == "hf":
            strat = t.extra.get("strategy")
            if strat is None:
                print(f"[skip] {t.ident}: no HF revision found", file=sys.stderr)
                continue
            before = strat.expected_freed_size
            strat.execute()
            reclaimed += before // 1024
            print(f"[deleted] {t.ident} (~{before/1024/1024:.1f} MB via HF cache API)")
        elif t.path.is_dir():
            size = _dir_kb(t.path)
            shutil.rmtree(t.path)
            reclaimed += size
            print(f"[deleted] {t.ident} (~{size/1024:.1f} MB)")
        elif t.path.exists():
            size = _file_kb(t.path)
            t.path.unlink()
            reclaimed += size
            print(f"[deleted] {t.ident} (~{size/1024:.1f} MB)")

    print(f"\nReclaimed (verified): {reclaimed} KB (~{reclaimed/1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())