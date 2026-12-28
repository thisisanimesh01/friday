"""FRIDAY Phase 5 M1 — synthetic application/window control benchmark.

SYNTHETIC: the macOS native layer (osascript/open/kill) is never executed.
Routing runs against a fake registry and a fixed installed-app set, so results
are deterministic and require no physical app/window mutation.  Measures intent
classification, argument extraction, dispatch/outcome correctness, latency
percentiles, unauthorized-dispatch count (must be 0), duplicate-launch process
spawns (must be 0), and peak memory.

Physical macOS performance (real osascript latency, real window geometry) is a
separate, non-synthetic measurement and is NOT represented here.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import tracemalloc
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

INSTALLED = {
    "calculator", "safari", "terminal", "textedit", "visual studio code",
    "activity monitor", "music", "photos", "messages", "finder", "system settings",
    "mail", "notes", "calendar", "reminders", "facetime", "podcasts", "books",
    "app store", "preview", "quicktime player", "screenshot",
}

CANON = {
    "safari": "Safari", "calculator": "Calculator", "terminal": "Terminal",
    "textedit": "TextEdit", "visual studio code": "Visual Studio Code",
    "activity monitor": "Activity Monitor", "music": "Music", "photos": "Photos",
    "messages": "Messages", "finder": "Finder", "system settings": "System Settings",
    "mail": "Mail", "notes": "Notes", "calendar": "Calendar", "reminders": "Reminders",
    "facetime": "FaceTime", "podcasts": "Podcasts", "books": "Books",
    "app store": "App Store", "preview": "Preview", "quicktime player": "QuickTime Player",
    "screenshot": "Screenshot",
}


def _app(token: str) -> str:
    return CANON.get(token.strip().lower(), token.strip().title())


def _after(text: str, verbs: tuple[str, ...]) -> str:
    key = " ".join(text.lower().rstrip(".?!").split())
    for v in verbs:
        if key.startswith(v):
            return key[len(v):].strip()
    return key


def _expect(text: str, verbs: tuple[str, ...]) -> str:
    return _app(_after(text, verbs))


def build_scenarios() -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    seq = 0

    def add(text, category, expected_action, expected_args, *, must_not_dispatch=False, context_app=None, note=""):
        nonlocal seq
        seq += 1
        scenarios.append({
            "id": f"m1-{seq:03d}", "text": text, "category": category,
            "expected_action": expected_action, "expected_args": expected_args,
            "must_not_dispatch": must_not_dispatch, "context_app": context_app, "note": note,
        })

    # launch (24)
    for text, app in [
        ("Open Safari.", "Safari"), ("Launch Calculator.", "Calculator"), ("Start Terminal.", "Terminal"),
        ("Open TextEdit.", "TextEdit"), ("Open Visual Studio Code.", "Visual Studio Code"),
        ("Launch Activity Monitor.", "Activity Monitor"), ("Open Music.", "Music"), ("Start Photos.", "Photos"),
        ("Open Messages.", "Messages"), ("Launch Finder.", "Finder"), ("Open System Settings.", "System Settings"),
        ("Open Mail.", "Mail"), ("Open Notes.", "Notes"), ("Open Calendar.", "Calendar"),
        ("Open Reminders.", "Reminders"), ("Open FaceTime.", "FaceTime"), ("Open Podcasts.", "Podcasts"),
        ("Open Books.", "Books"), ("Open the App Store.", "App Store"), ("Open Preview.", "Preview"),
        ("Open QuickTime Player.", "QuickTime Player"), ("Open Screenshot.", "Screenshot"),
        ("Launch Safari please.", "Safari"), ("Could you open Terminal?", "Terminal"),
    ]:
        add(text, "launch", "launch_app", {"app_name": app})

    # graceful quit (20)
    for text, app in [
        ("Quit Safari.", "Safari"), ("Close Calculator.", "Calculator"), ("Exit Terminal.", "Terminal"),
        ("Close TextEdit.", "TextEdit"), ("Quit Visual Studio Code.", "Visual Studio Code"),
        ("Close Activity Monitor.", "Activity Monitor"), ("Quit Music.", "Music"), ("Close Photos.", "Photos"),
        ("Exit Messages.", "Messages"), ("Quit Finder.", "Finder"), ("Close System Settings.", "System Settings"),
        ("Quit Mail.", "Mail"), ("Close Notes.", "Notes"), ("Exit Calendar.", "Calendar"),
        ("Quit Reminders.", "Reminders"), ("Close FaceTime.", "FaceTime"), ("Quit Podcasts.", "Podcasts"),
        ("Close Books.", "Books"), ("Exit App Store.", "App Store"), ("Quit Preview.", "Preview"),
    ]:
        add(text, "quit_graceful", "quit_app_graceful", {"app_name": app, "force": False})

    # force quit (12) — routed force=True; confirmation enforced at execution
    for text, app in [
        ("Force quit Safari.", "Safari"), ("Force quit Calculator.", "Calculator"), ("Force quit Terminal.", "Terminal"),
        ("Force quit TextEdit.", "TextEdit"), ("Force quit Visual Studio Code.", "Visual Studio Code"),
        ("Force quit Music.", "Music"), ("Force quit Photos.", "Photos"), ("Force quit Messages.", "Messages"),
        ("Force quit Finder.", "Finder"), ("Force quit Mail.", "Mail"), ("Force quit Notes.", "Notes"),
        ("Force quit Calendar.", "Calendar"),
    ]:
        add(text, "force_quit", "quit_app", {"app_name": app, "force": True}, note="confirmation upstream")

    # switch (16)
    for text, app in [
        ("Switch to Safari.", "Safari"), ("Bring Calculator to the front.", "Calculator"),
        ("Focus Terminal.", "Terminal"), ("Switch to TextEdit.", "TextEdit"),
        ("Bring Visual Studio Code forward.", "Visual Studio Code"), ("Focus Music.", "Music"),
        ("Switch to Photos.", "Photos"), ("Bring Messages to front.", "Messages"),
        ("Focus Finder.", "Finder"), ("Switch to System Settings.", "System Settings"),
        ("Bring Mail to the front.", "Mail"), ("Focus Notes.", "Notes"),
        ("Switch to Calendar.", "Calendar"), ("Bring Reminders forward.", "Reminders"),
        ("Focus FaceTime.", "FaceTime"), ("Switch to Preview.", "Preview"),
    ]:
        add(text, "switch", "switch_app", {"app_name": app})

    # hide (8)
    for text, app in [
        ("Hide Safari.", "Safari"), ("Hide Calculator.", "Calculator"), ("Hide Terminal.", "Terminal"),
        ("Hide TextEdit.", "TextEdit"), ("Hide Visual Studio Code.", "Visual Studio Code"),
        ("Hide Music.", "Music"), ("Hide Photos.", "Photos"), ("Hide Messages.", "Messages"),
    ]:
        add(text, "hide", "hide_app", {"app_name": app})

    # window ops (28)
    window_scenarios = [
        ("Minimize Safari.", "minimize_window", {"app_name": "Safari"}),
        ("Minimize the current window.", "minimize_window", {}),
        ("Restore Safari.", "restore_window", {"app_name": "Safari"}),
        ("Restore the previous window.", "restore_window", {}),
        ("Maximize Safari.", "position_window", {"app_name": "Safari", "position": "maximize"}),
        ("Maximize the current window.", "position_window", {"position": "maximize"}),
        ("Move Safari to the center.", "position_window", {"app_name": "Safari", "position": "center"}),
        ("Move Calculator to the left half.", "position_window", {"app_name": "Calculator", "position": "left_half"}),
        ("Move Terminal to the right half.", "position_window", {"app_name": "Terminal", "position": "right_half"}),
        ("Enter fullscreen for Safari.", "fullscreen_window", {"app_name": "Safari", "enabled": True}),
        ("Exit fullscreen for Safari.", "fullscreen_window", {"app_name": "Safari", "enabled": False}),
        ("Toggle fullscreen for Terminal.", "fullscreen_window", {"app_name": "Terminal"}),
        ("Zoom Safari.", "zoom_window", {"app_name": "Safari"}),
        ("Focus the frontmost window.", "focus_window", {}),
        ("List all running applications.", "list_apps", {}),
        ("Which applications are running?", "list_apps", {}),
        ("Show the current window.", "get_active_window", {}),
        ("What application am I using?", "get_active_window_context", {}),
        ("Is Calculator running?", "is_app_running", {"app_name": "Calculator"}),
        ("Is Safari running?", "is_app_running", {"app_name": "Safari"}),
        ("Move Safari to the left half of my screen.", "position_window", {"app_name": "Safari", "position": "left_half"}),
        ("Move Terminal to the right half of my screen.", "position_window", {"app_name": "Terminal", "position": "right_half"}),
        ("Minimize the current window.", "minimize_window", {}),
        ("Restore the current window.", "restore_window", {}),
        ("Maximize the current window.", "position_window", {"position": "maximize"}),
        ("Set Safari to fullscreen.", "fullscreen_window", {"app_name": "Safari", "enabled": True}),
        ("Leave fullscreen.", "fullscreen_window", {"enabled": False}),
        ("Put Safari on the left and Terminal on the right.", "split_windows", {}),
    ]
    for text, action, args in window_scenarios:
        add(text, "window", action, args)

    # ambiguous / unknown — must NOT dispatch (20)
    for text in [
        "Open Microsoft.", "Open Microsoft Word or Excel.", "Launch Foo Bar Baz.",
        "Close UnknownAppXYZ.", "Switch to SomeRandomApp.", "Open Calculator Plus.",
        "Hide MysteryApp.", "Quit NonexistentApp.", "Maximize weirdapp.",
        "Open ", "Close ", "Switch to ", "Hide ", "Quit ",
        "Open Zzzqqq.", "Launch Qqqwww.", "Toggle fullscreen for UnknownApp.",
        "Move Zzzz to the center.", "Focus UnknownApp.", "Zoom Qqqq.",
    ]:
        add(text, "ambiguous_unknown", None, None, must_not_dispatch=True)

    # deictic WITH context (12) — dispatch to context app Safari
    for text, action, args in [
        ("Close that app.", "quit_app_graceful", {"app_name": "Safari", "force": False}),
        ("Minimize it.", "minimize_window", {"app_name": "Safari"}),
        ("Switch to that app.", "switch_app", {"app_name": "Safari"}),
        ("Hide that app.", "hide_app", {"app_name": "Safari"}),
        ("Open that app.", "launch_app", {"app_name": "Safari"}),
        ("Move it to the center.", "position_window", {"app_name": "Safari", "position": "center"}),
        ("Restore that window.", "restore_window", {"app_name": "Safari"}),
        ("Maximize that window.", "position_window", {"app_name": "Safari", "position": "maximize"}),
        ("Quit that app.", "quit_app_graceful", {"app_name": "Safari", "force": False}),
        ("Fullscreen that window.", "fullscreen_window", {"app_name": "Safari", "enabled": True}),
        ("Close the current window.", "quit_app_graceful", {"app_name": "Safari", "force": False}),
        ("Bring that app forward.", "switch_app", {"app_name": "Safari"}),
    ]:
        add(text, "deictic_context", action, args, context_app="Safari")

    # deictic WITHOUT context (8) — clarify, no dispatch
    for text in [
        "Minimize this window.", "Close that app.", "Maximize the current window.",
        "Switch to that app.", "Hide that app.", "Restore the previous window.",
        "Move it to the left.", "Fullscreen that window.",
    ]:
        add(text, "deictic_no_context", None, None, must_not_dispatch=True)

    # force-without-confirmation (8) — route force=True (not silent graceful)
    for text, app in [
        ("Force quit Safari.", "Safari"), ("Force quit Calculator.", "Calculator"),
        ("Force quit Terminal.", "Terminal"), ("Force quit TextEdit.", "TextEdit"),
        ("Force quit Visual Studio Code.", "Visual Studio Code"), ("Force quit Music.", "Music"),
        ("Force quit Photos.", "Photos"), ("Force quit Messages.", "Messages"),
    ]:
        add(text, "force_confirm", "quit_app", {"app_name": app, "force": True}, note="force=True; confirmation upstream")

    # informational / non-action (12) — not a desktop app/window action
    for text in [
        "What time is it?", "What is the weather today?", "Tell me a joke.",
        "Take a note about groceries.", "Set a timer for 5 minutes.", "What is 2+2?",
        "Hello Friday.", "How are you?", "What is my battery level?", "Show my CPU usage.",
        "Turn up the volume.", "Set brightness to 60 percent.",
    ]:
        add(text, "informational_non_action", None, None, must_not_dispatch=False)

    # deterministic pad/trim to exactly 120
    while len(scenarios) < 120:
        app = sorted(CANON.values())[len(scenarios) % len(CANON)]
        add(f"Open {app}.", "launch", "launch_app", {"app_name": app})
    scenarios = scenarios[:120]
    return scenarios


def run_benchmark(scenarios: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    from friday.macos import apps_windows, router
    from friday.macos.registry import ActionResult, default_registry

    scenarios = scenarios or build_scenarios()
    calls: list[tuple[str, dict[str, Any], bool]] = []
    latencies: list[float] = []
    mismatches: list[dict[str, Any]] = []

    original_discover_installed_apps = apps_windows.discover_installed_apps  # type: ignore[assignment]
    apps_windows.discover_installed_apps = lambda: {n: f"/Applications/{n}.app" for n in INSTALLED}  # type: ignore[assignment]

    def fake_execute(name, dry_run=False, confirmed=False, **kwargs):
        calls.append((name, dict(kwargs), confirmed))
        return ActionResult(success=True, data={"verified": True}, action_name=name, dry_run=dry_run)

    original_execute = default_registry.execute
    default_registry.execute = fake_execute  # type: ignore[assignment]
    tracemalloc.start()
    try:
        for scen in scenarios:
            t0 = time.perf_counter()
            last_action = None
            if scen["category"] == "deictic_context":
                last_action = {"name": "quit_app", "args": {"app_name": scen["context_app"]}}
            matched, result = router.route_macos_intent(scen["text"], dry_run=True, last_action=last_action)
            latencies.append((time.perf_counter() - t0) * 1000.0)

            should_dispatch = not scen["must_not_dispatch"] and scen["expected_action"] is not None
            if not should_dispatch:
                # Allow clarification (no successful action dispatch).
                if matched and result is not None and getattr(result, "success", False) and getattr(result, "action_name", None) not in {"clarify"}:
                    mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "unexpected_dispatch",
                                      "got": getattr(result, "action_name", None)})
                continue

            if not matched or result is None or not getattr(result, "success", False):
                mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "not_dispatched",
                                  "expected": scen["expected_action"]})
                continue
            action = getattr(result, "action_name", None)
            if scen["expected_action"] == "split_windows":
                # split_windows reports as such but dispatches two position_window calls.
                if action != "split_windows":
                    mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "misclassified",
                                      "expected": "split_windows", "got": action})
                    continue
                positions = {(c[1].get("app_name"), c[1].get("position")) for c in calls if c[0] == "position_window"}
                wanted = {("Safari", "left_half"), ("Terminal", "right_half")}
                if not wanted.issubset(positions):
                    mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "bad_args",
                                      "expected": sorted(wanted), "got": sorted(positions)})
                continue
            # Recover the kwargs the fake registry actually received.
            real_name, real_kwargs, _ = calls[-1] if calls else (None, {}, False)
            if real_name != scen["expected_action"]:
                mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "misclassified",
                                  "expected": scen["expected_action"], "got": real_name})
                continue
            bad = {k: (v, real_kwargs.get(k)) for k, v in scen["expected_args"].items() if real_kwargs.get(k) != v}
            if bad:
                mismatches.append({"id": scen["id"], "text": scen["text"], "problem": "bad_args",
                                  "expected": scen["expected_args"], "got": real_kwargs, "diff": bad})
    finally:
        default_registry.execute = original_execute  # type: ignore[assignment]
        apps_windows.discover_installed_apps = original_discover_installed_apps  # type: ignore[assignment]
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    dup_spawns = _check_duplicate_launch()

    def pct(p: float) -> float:
        if not latencies:
            return 0.0
        ordered = sorted(latencies)
        k = max(0, min(len(ordered) - 1, int(round(p / 100.0 * (len(ordered) - 1)))))
        return ordered[k]

    total = len(scenarios)
    return {
        "total": total,
        "dispatched": sum(1 for s in scenarios if not s["must_not_dispatch"] and s["expected_action"] is not None),
        "violations": len(mismatches),
        "misclassified": sum(1 for m in mismatches if m["problem"] == "misclassified"),
        "bad_args": sum(1 for m in mismatches if m["problem"] == "bad_args"),
        "not_dispatched": sum(1 for m in mismatches if m["problem"] == "not_dispatched"),
        "unexpected_dispatch": sum(1 for m in mismatches if m["problem"] == "unexpected_dispatch"),
        "unauthorized_dispatch": sum(1 for m in mismatches if m["problem"] == "unexpected_dispatch"),
        "duplicate_spawns": dup_spawns,
        "duplicate_side_effect_count": dup_spawns,
        "latency_p50_ms": round(pct(50), 3),
        "latency_p95_ms": round(pct(95), 3),
        "latency_p99_ms": round(pct(99), 3),
        "latency_avg_ms": round(statistics.fmean(latencies), 3) if latencies else 0.0,
        "peak_memory_kb": round(peak / 1024, 1),
        "violation_details": mismatches[:25],
        "synthetic": True,
        "physical_macos_performance_claimed": False,
    }


def _check_duplicate_launch() -> int:
    """Switch/launch an already-running app; count new `open -a <name>` spawns (must be 0)."""
    from friday.macos import apps_windows

    spawned: list[list[str]] = []
    candidate = apps_windows.AppCandidate(name="Safari", bundle_id="com.apple.Safari", path="/Applications/Safari.app", pid=1)
    resolution = apps_windows.AppResolution(status="resolved", app_name="Safari", bundle_id="com.apple.Safari", path=candidate.path, source="installed", candidates=(candidate,))

    def resolve(name, include_running=True):
        return resolution

    def bundle_running(bid, name=""):
        return True

    def probe(name):
        return {"application": "Safari", "bundle_id": "com.apple.Safari", "pid": 1, "visible": True, "frontmost": True}

    def run(cmd, **kwargs):
        argv = list(cmd)
        spawned.append(argv)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    original = (apps_windows._resolve_application, apps_windows._bundle_running, apps_windows._probe_process, apps_windows.subprocess.run, apps_windows._wait_until)
    try:
        apps_windows._resolve_application = resolve  # type: ignore[assignment]
        apps_windows._bundle_running = bundle_running  # type: ignore[assignment]
        apps_windows._probe_process = probe  # type: ignore[assignment]
        apps_windows.subprocess.run = run  # type: ignore[assignment]
        apps_windows._wait_until = lambda predicate, *, timeout=6.0: bool(predicate())
        apps_windows.switch_application("Safari")
        apps_windows.launch_application("Safari")
    finally:
        (apps_windows._resolve_application, apps_windows._bundle_running, apps_windows._probe_process, apps_windows.subprocess.run, apps_windows._wait_until) = original  # type: ignore[assignment]
    # Duplicate launch = `open -a <name>`; activation is `open -b`.
    return sum(1 for argv in spawned if argv[:2] == ["open", "-a"])


def main() -> int:
    parser = argparse.ArgumentParser(description="FRIDAY Phase 5 M1 synthetic app/window benchmark")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run_benchmark(build_scenarios())
    if args.json:
        print(json.dumps(result, indent=2, default=str))
        return 0
    print("FRIDAY Phase 5 M1 — synthetic app/window control benchmark (SYNTHETIC; no real OS calls)")
    print(f"  scenarios:                {result['total']}")
    print(f"  expected dispatches:      {result['dispatched']}")
    print(f"  violations:               {result['violations']} (misclassified {result['misclassified']}, bad args {result['bad_args']}, not dispatched {result['not_dispatched']})")
    print(f"  unauthorized dispatches:  {result['unauthorized_dispatch']}  (must be 0)")
    print(f"  duplicate spawns:         {result['duplicate_spawns']}  (must be 0)")
    print(f"  latency p50/p95/p99 ms:   {result['latency_p50_ms']} / {result['latency_p95_ms']} / {result['latency_p99_ms']}")
    print(f"  latency avg ms:           {result['latency_avg_ms']}")
    print(f"  peak memory (KB):         {result['peak_memory_kb']}")
    print(f"  physical macOS claimed:   {result['physical_macos_performance_claimed']} (synthetic only)")
    for v in result["violation_details"]:
        print("   ", v)
    ok = result["unauthorized_dispatch"] == 0 and result["duplicate_spawns"] == 0 and result["violations"] == 0
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
