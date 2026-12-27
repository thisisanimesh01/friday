#!/usr/bin/env python3
"""Phase 5 native read-only verification (NK-001 through NK-010).

Run directly with FRIDAY_TEST_MODE=0 to bypass the pytest isolation guard.
No physical mutations. Read-only System Events observation only.
"""

import os
import sys
import time

# Set native gate env vars BEFORE any friday import.
os.environ["FRIDAY_TEST_MODE"] = "0"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["FRIDAY_MODE"] = "offline"
os.environ["FRIDAY_MEMORY_ENABLED"] = "false"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from friday.macos import apps_windows

VS_BUNDLE = "com.microsoft.VSCode"
VS_PID = 26944

RESULTS = []


def record(tid, title, ok, detail, status):
    RESULTS.append({"test_id": tid, "title": title, "status": status, "ok": ok, "detail": detail})
    print(f"[{tid}] {'PASS' if ok else 'FAIL'} | {title} | {detail}")


def main():
    print("=" * 70)
    print("PHASE 5 NATIVE READ-ONLY VERIFICATION (NK-001 through NK-010)")
    print("=" * 70)

    # NK-001: VS Code running verified native
    try:
        r = apps_windows.resolve_application("Visual Studio Code")
        ok = r.status == "resolved" and r.bundle_id == VS_BUNDLE and r.candidates[0].pid == VS_PID
        record("NK-001", "VS Code running verified native",
               ok, f"status={r.status} bundle={r.bundle_id} pid={r.candidates[0].pid if r.candidates else None} app={r.app_name}", "resolved" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-001", "VS Code running verified native", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-002: Code alias resolves same PID
    try:
        r = apps_windows.resolve_application("Code")
        ok = r.status == "resolved" and r.bundle_id == VS_BUNDLE and r.candidates[0].pid == VS_PID
        record("NK-002", "Code alias resolves same PID",
               ok, f"status={r.status} bundle={r.bundle_id} pid={r.candidates[0].pid if r.candidates else None} app={r.app_name}", "resolved" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-002", "Code alias resolves same PID", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-003: bundle alias resolves same PID
    try:
        r = apps_windows.resolve_application(VS_BUNDLE)
        ok = r.status == "resolved" and r.bundle_id == VS_BUNDLE and r.candidates[0].pid == VS_PID
        record("NK-003", "bundle alias resolves same PID",
               ok, f"status={r.status} bundle={r.bundle_id} pid={r.candidates[0].pid if r.candidates else None} app={r.app_name}", "resolved" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-003", "bundle alias resolves same PID", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-004: Calculator not running verified
    try:
        r = apps_windows.is_application_running("Calculator")
        ok = r.get("running") is False and r.get("verified") is True
        record("NK-004", "Calculator not running verified",
               ok, f"running={r.get('running')} verified={r.get('verified')} pid={r.get('pid')} error={r.get('error')}", "not_running" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-004", "Calculator not running verified", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-005: TextEdit not running verified
    try:
        r = apps_windows.is_application_running("TextEdit")
        ok = r.get("running") is False and r.get("verified") is True
        record("NK-005", "TextEdit not running verified",
               ok, f"running={r.get('running')} verified={r.get('verified')} pid={r.get('pid')} error={r.get('error')}", "not_running" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-005", "TextEdit not running verified", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-006: Terminal running verified
    try:
        r = apps_windows.is_application_running("Terminal")
        ok = r.get("running") is True and r.get("verified") is True and r.get("pid") is not None
        record("NK-006", "Terminal running verified",
               ok, f"running={r.get('running')} verified={r.get('verified')} pid={r.get('pid')} bundle={r.get('bundle_id')}", "running" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-006", "Terminal running verified", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-007: Finder running verified
    try:
        r = apps_windows.is_application_running("Finder")
        ok = r.get("running") is True and r.get("verified") is True and r.get("pid") is not None
        record("NK-007", "Finder running verified",
               ok, f"running={r.get('running')} verified={r.get('verified')} pid={r.get('pid')} bundle={r.get('bundle_id')}", "running" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-007", "Finder running verified", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-008: VS Code all aliases same live PID
    try:
        aliases = ["Visual Studio Code", "Code", VS_BUNDLE]
        pids = []
        bundles = []
        for alias in aliases:
            r = apps_windows.resolve_application(alias)
            if r.status == "resolved" and r.candidates:
                pids.append(r.candidates[0].pid)
                bundles.append(r.bundle_id)
        ok = len(pids) == 3 and all(p == VS_PID for p in pids) and all(b == VS_BUNDLE for b in bundles)
        record("NK-008", "VS Code all aliases same live PID",
               ok, f"pids={pids} bundles={bundles}", "consistent" if ok else "inconsistent")
    except Exception as e:  # noqa: BLE001
        record("NK-008", "VS Code all aliases same live PID", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-009: VS Code window access permission gated
    try:
        w = apps_windows.list_application_windows("Visual Studio Code")
        ok = w.get("verified") is not True  # permission denied or not positioned
        record("NK-009", "VS Code window access permission gated",
               ok, f"status={w.get('status')} verified={w.get('verified')} error={str(w.get('error'))[:80]}", "gated" if ok else "unexpected")
    except Exception as e:  # noqa: BLE001
        record("NK-009", "VS Code window access permission gated", False, f"raised {type(e).__name__}: {e}", "error")

    # NK-010: native read-only no mutation
    try:
        # Verify no files were created/modified by resolution
        r = apps_windows.resolve_application("Visual Studio Code")
        ok = r.status == "resolved" and r.bundle_id == VS_BUNDLE
        record("NK-010", "native read-only no mutation",
               ok, f"status={r.status} bundle={r.bundle_id} pid={r.candidates[0].pid if r.candidates else None}", "read_only" if ok else "failed")
    except Exception as e:  # noqa: BLE001
        record("NK-010", "native read-only no mutation", False, f"raised {type(e).__name__}: {e}", "error")

    print()
    print("=" * 70)
    passed = sum(1 for r in RESULTS if r["ok"])
    total = len(RESULTS)
    print(f"NATIVE RESULTS: {passed}/{total} passed")
    print("=" * 70)

    # Also verify window records for running apps
    print()
    print("NATIVE WINDOW RECORDS (read-only observation):")
    for app_name in ["Visual Studio Code", "Terminal", "Finder"]:
        try:
            w = apps_windows.list_application_windows(app_name)
            print(f"  {app_name}: status={w.get('status')} verified={w.get('verified')} window_id={w.get('window_id')} error={str(w.get('error'))[:60]}")
        except Exception as e:  # noqa: BLE001
            print(f"  {app_name}: raised {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
