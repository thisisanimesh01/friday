"""macOS Action Registry and Permission Framework for Milestone 6.1.

Defines:
- Risk tiers (READ_ONLY, LOW, MEDIUM, HIGH, CRITICAL)
- Strongly typed ActionDefinition with argument validation
- Central ActionRegistry for allowlisted macOS actions
- Execution policy enforcement with execution timeouts and dry-run simulation
- Structured, privacy-safe audit logging
"""

from __future__ import annotations

import enum
import json
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Dict

from friday.logger import get_logger
from friday.macos.system_settings import (
    adjust_brightness,
    adjust_volume,
    automatic_appearance,
    get_audio_volume,
    restore_appearance,
    restore_mute,
    restore_volume,
    set_audio_volume,
)

logger = get_logger("MacOSControl")


class RiskTier(str, enum.Enum):
    READ_ONLY = "READ_ONLY"      # System info, battery, volume read, app listing
    LOW = "LOW"                  # Non-destructive UI adjustments (volume set, brightness)
    MEDIUM = "MEDIUM"            # Application launch, opening files in apps
    HIGH = "HIGH"                # Closing apps, clipboard write, killing processes
    CRITICAL = "CRITICAL"        # System sleep, lock, restarts, deletions


@dataclass
class ActionResult:
    success: bool
    data: Any = None
    error: str | None = None
    action_name: str = ""
    risk: str = RiskTier.READ_ONLY.value
    duration_s: float = 0.0
    dry_run: bool = False
    requires_confirmation: bool = False
    confirmation_prompt: str | None = None
    confirmation_args: dict[str, Any] = field(default_factory=dict)
    simulated: bool = False
    execution_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ActionDefinition:
    name: str
    description: str
    risk: RiskTier
    handler: Callable[..., Any]
    arg_schema: dict[str, type] = field(default_factory=dict)
    required_args: frozenset[str] = field(default_factory=frozenset)
    arg_constraints: dict[str, Callable[[Any], tuple[bool, str | None]]] = field(default_factory=dict)
    timeout_s: float = 5.0
    requires_confirmation: bool = False
    confirmation_prompt: str | None = None
    requires_network: bool = False
    forward_confirmation: bool = False
    platform_requirements: frozenset[str] = field(default_factory=frozenset)
    simulation_supported: bool = True
    required_permissions: frozenset[str] = field(default_factory=frozenset)
    result_schema: dict[str, type] | None = None
    target_resource: str = ""
    side_effects: str = ""

    def validate_args(self, kwargs: dict[str, Any]) -> tuple[bool, str | None]:
        for arg_name in self.required_args:
            if arg_name not in kwargs:
                return False, f"Required argument '{arg_name}' is missing."
        for arg_name, expected_type in self.arg_schema.items():
            if arg_name in kwargs:
                val = kwargs[arg_name]
                if not isinstance(val, expected_type):
                    return False, f"Argument '{arg_name}' must be of type {expected_type.__name__}, got {type(val).__name__}."
        for arg_name, constraint_fn in self.arg_constraints.items():
            if arg_name in kwargs:
                valid, err = constraint_fn(kwargs[arg_name])
                if not valid:
                    return False, f"Argument '{arg_name}' constraint failed: {err}"
        unexpected = set(kwargs.keys()) - set(self.arg_schema.keys())
        if unexpected:
            return False, f"Unexpected arguments: {', '.join(sorted(unexpected))}. Allowed: {', '.join(sorted(self.arg_schema.keys()))}."
        return True, None


_PUBLIC_READERS = frozenset({"web_search", "get_weather", "get_exchange_rate", "find_papers", "get_news"})


def _contains_protected_reference(value: Any) -> bool:
    """Recursively check action arguments against permanent privacy boundaries."""
    from friday.security.privacy_guard import references_protected_location

    if isinstance(value, (str, Path)):
        return references_protected_location(value)
    if isinstance(value, dict):
        return any(_contains_protected_reference(k) or _contains_protected_reference(v) for k, v in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_contains_protected_reference(item) for item in value)
    return False


class ActionRegistry:
    def __init__(self):
        self._actions: dict[str, ActionDefinition] = {}
        self._active_executions: dict[str, dict[str, Any]] = {}
        self._recent_executions: list[dict[str, Any]] = []  # Track recently completed executions
        self._execution_lock = RLock()
        self._max_recent_executions = 100  # Limit history size

    def register(self, action: ActionDefinition):
        self._actions[action.name] = action
        logger.debug(f"Registered macOS action: {action.name} [{action.risk.value}]")

    def get(self, name: str) -> ActionDefinition | None:
        return self._actions.get(name)

    def list_actions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": act.name,
                "description": act.description,
                "risk": act.risk.value,
                "timeout_s": act.timeout_s,
                "requires_confirmation": act.requires_confirmation,
                "platform_requirements": list(act.platform_requirements),
                "simulation_supported": act.simulation_supported,
                "required_permissions": list(act.required_permissions),
                "target_resource": act.target_resource,
                "side_effects": act.side_effects,
            }
            for act in self._actions.values()
        ]

    def _check_duplicate_execution(self, name: str, kwargs: dict[str, Any], risk: RiskTier) -> str | None:
        # Skip duplicate prevention for read-only actions, idempotent stop signals, and idempotent folder checks
        if risk == RiskTier.READ_ONLY or name == "stop_workflow" or (name == "workspace_mkdir" and kwargs.get("exist_ok")):
            return None
        execution_key = f"{name}:{json.dumps(kwargs, sort_keys=True)}"
        now = time.time()
        with self._execution_lock:
            # Check active executions
            if execution_key in self._active_executions:
                existing = self._active_executions[execution_key]
                if now - existing["start_time"] < 30:
                    return existing["execution_id"]
            # Check recently completed executions (within 5 seconds)
            for recent in self._recent_executions:
                if recent["key"] == execution_key and now - recent["end_time"] < 5:
                    return recent["execution_id"]
            return None

    def _register_execution(self, name: str, kwargs: dict[str, Any], execution_id: str) -> None:
        if name in LOCAL_VISUAL_RESULTS or name in _PUBLIC_READERS:
            return
        execution_key = f"{name}:{json.dumps(kwargs, sort_keys=True)}"
        with self._execution_lock:
            self._active_executions[execution_key] = {
                "execution_id": execution_id,
                "start_time": time.time(),
                "name": name,
                "key": execution_key,
            }

    def _unregister_execution(self, name: str, kwargs: dict[str, Any]) -> None:
        if name in LOCAL_VISUAL_RESULTS or name in _PUBLIC_READERS:
            return
        execution_key = f"{name}:{json.dumps(kwargs, sort_keys=True)}"
        now = time.time()
        with self._execution_lock:
            active = self._active_executions.pop(execution_key, None)
            if active:
                # Add to recent executions history
                self._recent_executions.append({
                    "key": execution_key,
                    "execution_id": active["execution_id"],
                    "start_time": active["start_time"],
                    "end_time": now,
                    "name": name,
                })
                # Trim history
                if len(self._recent_executions) > self._max_recent_executions:
                    self._recent_executions = self._recent_executions[-self._max_recent_executions:]

    def cancel_execution(self, execution_id: str) -> bool:
        with self._execution_lock:
            for key, exec_info in list(self._active_executions.items()):
                if exec_info["execution_id"] == execution_id:
                    if exec_info["name"] in _SETTINGS_RESULTS | LOCAL_AUTOMATION_ACTIONS | LOCAL_WORKFLOW_ACTIONS | LOCAL_CAPTURE_ACTIONS:
                        return False  # A synchronous OS write may already have taken effect.
                    del self._active_executions[key]
                    return True
            return False

    def execute(
        self,
        name: str,
        dry_run: bool = False,
        confirmed: bool = False,
        cancellation_token: str | None = None,
        **kwargs: Any,
    ) -> ActionResult:
        act = self.get(name)
        if not act:
            return ActionResult(
                success=False,
                error=f"Unrecognized or disallowed macOS action '{name}'.",
                action_name=name,
            )

        # 0. Permanent privacy boundary: takes precedence over all grants,
        # confirmations, dry-runs, workflows, and model-generated arguments.
        if _contains_protected_reference(kwargs):
            record_audit_log(name, act.risk.value, kwargs, success=False, error="PrivacyViolationError")
            return ActionResult(
                success=False,
                data={"status": "privacy_rejection", "error": "Access permanently denied to a protected path."},
                error="Access permanently denied to a protected path.",
                action_name=name,
                risk=act.risk.value,
            )

        # 1. Argument validation
        valid, err = act.validate_args(kwargs)
        if not valid:
            return ActionResult(
                success=False,
                error=f"Argument validation failed: {err}",
                action_name=name,
                risk=act.risk.value,
            )

        if name == "capture_screen":
            from friday.macos.media_capture import capture_screen, prepare_screen_capture

            if dry_run or kwargs.get("simulated"):
                preview = capture_screen(dry_run=True, **kwargs)
                return ActionResult(
                    success="error" not in preview, error=preview.get("error"), data=preview.get("message"),
                    action_name=name, dry_run=True, simulated=True,
                )
            if not confirmed:
                arguments = {key: value for key, value in kwargs.items() if key not in {"auth_token", "simulated"}}
                review = prepare_screen_capture(**arguments)
                if "auth_token" in review:
                    mode_label = {
                        "window": "the current Calculator window",
                        "fullscreen": "the screen",
                        "display": f"display {kwargs.get('display_index', 1)}",
                    }.get(arguments.get("mode", "window"), "the current Calculator window")
                    message = f"Save one screenshot of {mode_label}? Confirm within 30 seconds."
                    return ActionResult(
                        success=False, requires_confirmation=True, confirmation_prompt=message,
                        confirmation_args={**{key: value for key, value in arguments.items() if key != "capture_session"}, "auth_token": review["auth_token"]}, action_name=name,
                    )
                return ActionResult(success=False, action_name=name, data=review, error=review["error"])

        # Generic action confirmations cannot authorize research or source visits.
        if not dry_run and name in _PUBLIC_READERS | {"research_topic", "get_news", "fact_check"}:
            from friday.network.gateway import lookup_deadline

            deadline = lookup_deadline.get()
            if name not in _PUBLIC_READERS or not confirmed or deadline is None or time.monotonic() >= deadline:
                return ActionResult(success=False, action_name=name,
                                    error="Please request a public lookup with a specific topic for typed review.")

        hybrid_network_approval = False
        if act.requires_network and not dry_run:
            from friday.runtime_mode import external_network_available, is_hybrid_mode

            if not external_network_available():
                return ActionResult(
                    success=False,
                    error="This external action is unavailable in the current network state.",
                    action_name=name,
                    risk=act.risk.value,
                )
            hybrid_network_approval = is_hybrid_mode()

        # 2. Risk & confirmation checks
        needs_confirm = (
            act.requires_confirmation or hybrid_network_approval or
            act.risk in (RiskTier.HIGH, RiskTier.CRITICAL)
        )
        if name == "quit_app" and kwargs.get("force") is not True:
            # Graceful quit is a normal MEDIUM-risk action; force quit stays
            # HIGH and requires confirmation via the branch below.
            needs_confirm = False
        if needs_confirm and not confirmed and not dry_run:
            if act.confirmation_prompt:
                try:
                    prompt = act.confirmation_prompt.format(
                        app_name=kwargs.get("app_name", ""),
                        name=name,
                        risk=act.risk.value,
                    )
                except Exception:
                    prompt = act.confirmation_prompt
            else:
                prompt = (
                    f"Confirmation required to send this {name.replace('_', ' ')} request to an external service."
                    if hybrid_network_approval else
                    f"Confirmation required to execute {act.risk.value} action '{name}' on macOS."
                )
            return ActionResult(
                success=False,
                requires_confirmation=True,
                confirmation_prompt=prompt,
                error=prompt,
                confirmation_args=dict(kwargs),
                action_name=name,
                risk=act.risk.value,
            )

        # 3. Dry-run simulation
        if dry_run and name in {"workflow_preview", "workflow_execute", "workflow_followup", "run_workflow"}:
            preview = act.handler(**kwargs, dry_run=True, **({"confirmed": confirmed} if act.forward_confirmation else {}))
            return ActionResult(
                success="error" not in preview, data=preview, error=preview.get("error"),
                action_name=name, risk=act.risk.value, dry_run=True, simulated=True,
            )

        if dry_run and name in LOCAL_CONTEXT_ACTIONS:
            return ActionResult(
                success=True, data="Desktop context preview. No desktop metadata was read.",
                action_name=name, dry_run=True, simulated=True,
            )

        if dry_run and name in LOCAL_OCR_ACTIONS:
            return ActionResult(
                success=True, data="OCR preview only. No image was read.", action_name=name,
                dry_run=True, simulated=True,
            )

        if dry_run:
            if not act.simulation_supported:
                return ActionResult(
                    success=False,
                    error=f"Action '{name}' does not support simulation mode.",
                    action_name=name,
                    risk=act.risk.value,
                )
            if name in {"run_script_template", "run_shortcut", "approve_shortcut"}:
                preview = act.handler(**kwargs, dry_run=True)
                return ActionResult(
                    success="error" not in preview,
                    data=preview.get("message"),
                    error=preview.get("error"),
                    action_name=name,
                    risk=act.risk.value,
                    dry_run=True,
                    simulated=True,
                )
            return ActionResult(
                success=True,
                data=f"[DRY-RUN] Simulated execution of '{name}' with args {kwargs}",
                action_name=name,
                risk=act.risk.value,
                dry_run=True,
                simulated=True,
            )

        # 4. Duplicate execution prevention
        execution_id = str(uuid.uuid4())[:8]
        with self._execution_lock:
            duplicate_id = self._check_duplicate_execution(name, kwargs, act.risk)
            if not duplicate_id:
                self._register_execution(name, kwargs, execution_id)
        if duplicate_id:
            return ActionResult(
                success=False,
                error=f"Duplicate execution detected for action '{name}' with same arguments. Existing execution: {duplicate_id}.",
                action_name=name,
                risk=act.risk.value,
                metadata={"duplicate_of": duplicate_id},
            )

        # 5. Timed execution with timeout guard
        t0 = time.time()
        try:
            handler_args = {**kwargs, "confirmed": confirmed} if act.forward_confirmation else kwargs
            res = act.handler(**handler_args)
            duration = time.time() - t0

            if (name in _SETTINGS_RESULTS | LOCAL_AUTOMATION_ACTIONS | LOCAL_WORKFLOW_ACTIONS | {"launch_app", "capture_screen"} | LOCAL_OCR_ACTIONS | LOCAL_CONTEXT_ACTIONS | LOCAL_VISUAL_RESULTS
                    or name.startswith("workspace_")) and isinstance(res, dict):
                error = res.get("error")
                if res.get("status") == "unsupported":
                    error = error or res.get("message", "Action unavailable.")
                if error:
                    record_audit_log(name, act.risk.value, kwargs, success=False, error=error, duration_s=duration)
                    self._unregister_execution(name, kwargs)
                    return ActionResult(
                        success=False, data=res, error=error, action_name=name,
                        risk=act.risk.value, duration_s=duration, execution_id=execution_id,
                    )

            # 6. Result validation against schema if provided
            if act.result_schema and isinstance(res, dict):
                for key, expected_type in act.result_schema.items():
                    if key in res and not isinstance(res[key], expected_type):
                        logger.warning(f"Action '{name}' result key '{key}' type mismatch: expected {expected_type.__name__}, got {type(res[key]).__name__}")

            record_audit_log(name, act.risk.value, kwargs, success=True, duration_s=duration)
            self._unregister_execution(name, kwargs)
            return ActionResult(
                success=True,
                data=res,
                action_name=name,
                risk=act.risk.value,
                duration_s=duration,
                execution_id=execution_id,
                metadata={"confirmed": confirmed},
            )
        except subprocess.TimeoutExpired:
            duration = time.time() - t0
            record_audit_log(name, act.risk.value, kwargs, success=False, error="TimeoutExpired", duration_s=duration)
            self._unregister_execution(name, kwargs)
            return ActionResult(
                success=False,
                error=f"Execution of action '{name}' timed out after {act.timeout_s}s.",
                action_name=name,
                risk=act.risk.value,
                duration_s=duration,
                execution_id=execution_id,
                metadata={"timed_out": True},
            )
        except Exception as e:
            duration = time.time() - t0
            if name in _PUBLIC_READERS:
                from friday.network.gateway import NetworkError

                code = e.code.value if isinstance(e, NetworkError) else "INVALID_RESPONSE"
                record_audit_log(name, act.risk.value, {}, success=False, error=code, duration_s=duration)
                self._unregister_execution(name, kwargs)
                return ActionResult(success=False, error=code, action_name=name)
            record_audit_log(name, act.risk.value, kwargs, success=False, error=str(e), duration_s=duration)
            self._unregister_execution(name, kwargs)
            return ActionResult(
                success=False,
                error="The local visual action could not be completed." if name in LOCAL_VISUAL_RESULTS
                else f"Action execution error: {e}",
                action_name=name,
                risk=act.risk.value,
                duration_s=duration,
                execution_id=execution_id,
            )


# ── Audit Logging ─────────────────────────────────────────────────────────────
AUDIT_LOG_FILE = Path.home() / "Library" / "Application Support" / "Friday" / "logs" / "macos_actions.jsonl"
_DEFAULT_AUDIT_LOG_FILE = AUDIT_LOG_FILE


def record_audit_log(
    action_name: str,
    risk: str,
    params: dict[str, Any],
    success: bool,
    error: str | None = None,
    duration_s: float = 0.0,
):
    """Write a privacy-sanitized structured audit record to disk.

    Private-session suppression: Suppressed completely during private sessions
    to prevent logging user actions or activity to disk.
    """
    if action_name in _PUBLIC_READERS:
        params, error = {}, None if success else "Provider unavailable"
    if action_name in LOCAL_VISUAL_RESULTS:
        return

    try:
        from friday.memory.memory_manager import is_private_session
        if is_private_session():
            logger.debug(f"Private session active; suppressing audit log for '{action_name}'.")
            return
    except Exception:
        pass

    try:
        from friday.memory.memory_manager import is_private_session
        if is_private_session():
            logger.debug(f"Private session active; suppressing audit log for '{action_name}'.")
            return
    except Exception:
        pass

    try:
        # Sanitize parameters against sensitive info
        sanitized_params = {}
        for k, v in params.items():
            if action_name.startswith("workspace_") or action_name in LOCAL_AUTOMATION_ACTIONS | LOCAL_WORKFLOW_ACTIONS | LOCAL_CAPTURE_ACTIONS:
                sanitized_params[k] = "[REDACTED]"
                continue
            if any(s in k.lower() for s in ("key", "pass", "token", "auth", "secret", "title")):
                sanitized_params[k] = "[REDACTED]"
            else:
                sanitized_params[k] = str(v)[:100]

        entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "action": action_name,
            "risk": risk,
            "params": sanitized_params,
            "success": success,
            "error": error,
            "duration_s": round(duration_s, 4),
        }
        # During automated-testing isolation, keep the real home audit log clean
        # by redirecting only the *default* path to a temp file. An explicitly
        # overridden AUDIT_LOG_FILE (e.g. a test tmp_path) is honoured as-is.
        target_file = AUDIT_LOG_FILE
        try:
            from friday.isolation import is_test_mode

            if is_test_mode() and target_file == _DEFAULT_AUDIT_LOG_FILE:
                import tempfile

                target_file = Path(tempfile.gettempdir()) / "friday_test_audit.jsonl"
        except Exception:
            pass
        target_file.parent.mkdir(parents=True, exist_ok=True)
        with open(target_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        logger.debug(f"Failed to record audit log: {e}")


# ── Built-in Harmless macOS Handlers ───────────────────────────────────────────
def get_system_battery() -> dict[str, Any]:
    """Read macOS battery percentage and charging status via pmset."""
    try:
        out = subprocess.check_output(["pmset", "-g", "batt"], text=True, timeout=3.0)
        percent_match = re.search(r"(\d+)%", out)
        lower_out = out.lower()
        is_discharging = "discharging" in lower_out
        is_charging = ("charging" in lower_out or "ac power" in lower_out) and not is_discharging
        percent = int(percent_match.group(1)) if percent_match else None
        return {"percentage": percent, "is_charging": is_charging}
    except Exception as e:
        return {"error": str(e)}


def get_system_volume() -> dict[str, Any]:
    """Read macOS audio output volume via AppleScript."""
    return get_audio_volume()


def set_system_volume(level: int) -> dict[str, Any]:
    """Set and verify macOS audio output volume."""
    return set_audio_volume(level)


def get_running_applications() -> list[str]:
    """List names of currently running front-facing GUI applications via AppleScript."""
    try:
        script = 'tell application "System Events" to get name of every process whose visible is true'
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        apps = [app.strip() for app in out.split(",") if app.strip()]
        return apps
    except Exception as e:
        return [f"Error listing applications: {e}"]


def get_macos_appearance() -> dict[str, Any]:
    """Check if macOS is currently in Dark Mode or Light Mode."""
    try:
        script = 'tell application "System Events" to tell appearance preferences to get dark mode'
        out = subprocess.check_output(["osascript", "-e", script], text=True, timeout=3.0).strip()
        is_dark = out.lower() == "true"
        return {"dark_mode": is_dark, "appearance": "Dark" if is_dark else "Light"}
    except Exception as e:
        return {"error": str(e)}


def get_system_storage() -> dict[str, Any]:
    """Read filesystem disk capacity and usage."""
    try:
        stat = os.statvfs("/")
        total_gb = (stat.f_blocks * stat.f_frsize) / (1024**3)
        free_gb = (stat.f_bavail * stat.f_frsize) / (1024**3)
        used_gb = total_gb - free_gb
        return {
            "total_gb": round(total_gb, 2),
            "used_gb": round(used_gb, 2),
            "free_gb": round(free_gb, 2),
            "used_percent": round((used_gb / total_gb) * 100, 1),
        }
    except Exception as e:
        return {"error": str(e)}


# ── Global Registry Setup ─────────────────────────────────────────────────────
LOCAL_WORKFLOW_ACTIONS = frozenset({
    "workflow_preview", "workflow_execute", "workflow_followup", "run_workflow",
    "stop_workflow", "list_workflows", "create_workflow", "delete_workflow",
})


LOCAL_CONTEXT_ACTIONS = frozenset({"get_desktop_context", "get_active_window_context", "get_display_layout"})


LOCAL_OCR_ACTIONS = frozenset({"extract_text", "ocr_image"})


LOCAL_VISUAL_RESULTS = LOCAL_CONTEXT_ACTIONS | LOCAL_OCR_ACTIONS | frozenset({
    "inspect_document", "summarize_document", "ask_document", "redact_text", "redact_image",
    "compare_documents", "extract_document_tables", "calculate_document_table_total",
    "preview_sensitive_image_regions", "read_selected_document",
})

LOCAL_CAPTURE_ACTIONS = frozenset({"capture_screen", "check_screen_recording_permission", "cancel_capture"})


LOCAL_AUTOMATION_ACTIONS = frozenset({
    "run_script_template", "list_script_templates", "list_shortcuts", "run_shortcut", "approve_shortcut",
})


_SETTINGS_RESULTS = frozenset({
    "get_volume", "set_volume", "set_mute", "toggle_mute", "adjust_volume",
    "get_brightness", "set_brightness", "adjust_brightness", "get_appearance",
    "set_appearance", "toggle_appearance", "automatic_appearance",
    "restore_volume", "restore_mute", "restore_appearance",
})


def _workspace_action(operation: str, **kwargs: Any) -> dict:
    from friday.sandbox.workspace_io import operate

    return operate(operation, **kwargs)


def create_default_registry() -> ActionRegistry:
    reg = ActionRegistry()

    for name, handler, permission in (
        ("adjust_volume", adjust_volume, "audio_output"),
        ("adjust_brightness", adjust_brightness, "display"),
    ):
        reg.register(ActionDefinition(
            name=name,
            description=f"{name.replace('_', ' ').capitalize()} by percentage points.",
            risk=RiskTier.LOW,
            handler=handler,
            required_args=frozenset({"delta"}),
            arg_schema={"delta": int},
            arg_constraints={"delta": lambda value: (
                type(value) is int and 1 <= abs(value) <= 100, "Adjustment must be 1–100 points"
            )},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({permission}),
        ))
    for name, handler, permission in (
        ("restore_volume", restore_volume, "audio_output"),
        ("restore_mute", restore_mute, "audio_output"),
        ("restore_appearance", restore_appearance, "display"),
    ):
        reg.register(ActionDefinition(
            name=name,
            description=f"{name.replace('_', ' ').capitalize()} from the previous verified change.",
            risk=RiskTier.LOW,
            handler=handler,
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({permission}),
        ))
    reg.register(ActionDefinition(
        name="automatic_appearance",
        description="Enable and verify automatic macOS appearance.",
        risk=RiskTier.LOW,
        handler=automatic_appearance,
        platform_requirements=frozenset({"macos"}),
        simulation_supported=True,
        required_permissions=frozenset({"display"}),
    ))

    from friday.sandbox.workspace_io import apply_copies, plan_copies

    for operation, args in (
        ("list", {"path": str}),
        ("find", {"path": str, "query": str}),
        ("search", {"path": str, "query": str}),
        ("duplicates", {"path": str}),
        ("recent", {"path": str, "limit": int}),
        ("organize_preview", {"path": str}),
        ("organize", {"path": str}),
        ("metadata", {"path": str}),
        ("read", {"path": str}),
        ("mkdir", {"path": str, "expected_parent": tuple, "exist_ok": bool}),
        ("write", {"path": str, "content": str}),
        ("copy", {"path": str, "destination": str}),
        ("move", {"path": str, "destination": str}),
    ):
        reg.register(ActionDefinition(
            name=f"workspace_{operation}",
            description=f"Perform local workspace {operation}.",
            risk=RiskTier.HIGH if operation == "organize" else (
                RiskTier.LOW if operation in {"mkdir", "write", "copy", "move"} else RiskTier.READ_ONLY
            ),
            handler=partial(_workspace_action, operation),
            arg_schema=args,
            required_args=frozenset(args) - {"expected_parent", "limit", "exist_ok"} - (
                {"path"} if operation in {"list", "find", "search", "duplicates", "recent", "organize_preview", "organize"} else set()
            ),
            requires_confirmation=(operation == "organize"),
            simulation_supported=True,
            target_resource="friday_workspace",
            side_effects="moves_files_into_buckets" if operation == "organize" else (
                "mutates_workspace" if operation in {"mkdir", "write", "copy", "move"} else "none"
            ),
        ))

    reg.register(ActionDefinition(
        name="workspace_plan", description="Preview a batch of workspace copies.",
        risk=RiskTier.READ_ONLY, handler=plan_copies, arg_schema={"content": str},
        required_args=frozenset({"content"}),
    ))
    reg.register(ActionDefinition(
        name="workspace_apply", description="Apply a reviewed workspace copy plan once.",
        risk=RiskTier.HIGH, handler=apply_copies, arg_schema={"token": str},
        required_args=frozenset({"token"}), forward_confirmation=True,
    ))
    for operation, risk, confirmation in (
        ("append", RiskTier.LOW, False),
        ("update", RiskTier.HIGH, True),
    ):
        reg.register(ActionDefinition(
            name=f"workspace_{operation}",
            description=f"Perform local workspace {operation}.",
            risk=risk,
            handler=partial(_workspace_action, operation),
            arg_schema={"path": str, "content": str},
            required_args=frozenset({"path", "content"}),
            requires_confirmation=confirmation,
            forward_confirmation=confirmation,
            simulation_supported=True,
            target_resource="friday_workspace",
            side_effects="mutates_workspace",
        ))

    # 1. Battery status
    reg.register(
        ActionDefinition(
            name="get_battery",
            description="Get macOS battery level and charging status.",
            risk=RiskTier.READ_ONLY,
            handler=get_system_battery,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"percentage": (int, type(None)), "is_charging": bool},
        )
    )

    # 2. Volume read
    reg.register(
        ActionDefinition(
            name="get_volume",
            description="Get current macOS output volume level.",
            risk=RiskTier.READ_ONLY,
            handler=get_system_volume,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"volume": int},
        )
    )

    # 3. Volume set
    reg.register(
        ActionDefinition(
            name="set_volume",
            description="Set macOS output volume level (0 - 100).",
            risk=RiskTier.LOW,
            handler=set_system_volume,
            required_args=frozenset({"level"}),
            arg_schema={"level": int},
            arg_constraints={"level": lambda v: (type(v) is int and 0 <= v <= 100, "Volume must be between 0 and 100")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"audio_output"}),
            result_schema={"volume": int, "status": str},
        )
    )

    # 4. List running GUI apps
    reg.register(
        ActionDefinition(
            name="list_apps",
            description="List visible running applications on macOS.",
            risk=RiskTier.READ_ONLY,
            handler=get_running_applications,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"__list__": str},
        )
    )

    # 5. Get Dark/Light mode appearance
    reg.register(
        ActionDefinition(
            name="get_appearance",
            description="Get macOS system appearance (Dark or Light Mode).",
            risk=RiskTier.READ_ONLY,
            handler=get_macos_appearance,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"dark_mode": bool, "appearance": str},
        )
    )

    # 6. Storage info
    reg.register(
        ActionDefinition(
            name="get_storage",
            description="Get macOS root disk total, used, and free space.",
            risk=RiskTier.READ_ONLY,
            handler=get_system_storage,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"total_gb": float, "used_gb": float, "free_gb": float, "used_percent": float},
        )
    )

    # ── Milestone 6.2 Actions ─────────────────────────────────────────────────
    from friday.macos.apps_windows import (
        check_accessibility_permission,
        focus_window,
        get_active_application,
        get_active_window,
        hide_application,
        is_application_running,
        launch_application,
        list_application_windows,
        list_running_applications_detailed,
        minimize_window,
        position_window,
        quit_application,
        restore_window,
        set_fullscreen_window,
        set_window_bounds,
        switch_application,
        unhide_application,
        zoom_window,
    )
    from friday.macos.media_capture import capture_camera_photo

    # 7. Launch application
    reg.register(
        ActionDefinition(
            name="launch_app",
            description="Launch an installed macOS application.",
            risk=RiskTier.MEDIUM,
            handler=launch_application,
            required_args=frozenset({"app_name"}),
            arg_schema={"app_name": str, "bundle_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_launch"}),
            result_schema={"application": str, "status": str},
        )
    )

    # 8. Force-quit application (separate high-risk, confirmation-gated).
    reg.register(
        ActionDefinition(
            name="quit_app",
            description="Force-quit a running macOS application after explicit confirmation.",
            risk=RiskTier.HIGH,
            handler=quit_application,
            forward_confirmation=True,
            required_args=frozenset({"app_name"}),
            arg_schema={"app_name": str, "force": bool},
            arg_constraints={
                "force": lambda v: (v is True, "force must be true for quit_app"),
            },
            confirmation_prompt="Force-quit {app_name}? Unsaved work may be lost. Confirm to terminate only this application.",
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_terminate"}),
            result_schema={"application": str, "status": str},
        )
    )

    # 8b. Graceful quit preserves save dialogs and never discards unsaved work.
    reg.register(
        ActionDefinition(
            name="quit_app_graceful",
            description="Gracefully quit a running macOS application, preserving save dialogs.",
            risk=RiskTier.MEDIUM,
            handler=quit_application,
            required_args=frozenset({"app_name"}),
            arg_schema={"app_name": str, "force": bool, "window_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_terminate"}),
            result_schema={"application": str, "status": str},
        )
    )

    # 9. Switch application
    reg.register(
        ActionDefinition(
            name="switch_app",
            description="Switch to and activate a target macOS application.",
            risk=RiskTier.LOW,
            handler=switch_application,
            required_args=frozenset({"app_name"}),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_focus"}),
            result_schema={"application": str, "status": str},
        )
    )

    # 10. Hide application
    reg.register(
        ActionDefinition(
            name="hide_app",
            description="Hide an application or the active frontmost application.",
            risk=RiskTier.LOW,
            handler=hide_application,
            required_args=frozenset(),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_focus"}),
            result_schema={"application": str, "status": str},
        )
    )

    # 11. Get active application
    reg.register(
        ActionDefinition(
            name="get_active_app",
            description="Get the frontmost active application name on macOS.",
            risk=RiskTier.READ_ONLY,
            handler=get_active_application,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"active_application": str},
        )
    )

    # 11b. Check whether application is running
    reg.register(
        ActionDefinition(
            name="is_app_running",
            description="Check whether a macOS application is currently running.",
            risk=RiskTier.READ_ONLY,
            handler=is_application_running,
            required_args=frozenset({"app_name"}),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_info"}),
            target_resource="application",
            side_effects="none",
        )
    )

    # 11c. Get active window metadata
    reg.register(
        ActionDefinition(
            name="get_active_window",
            description="Get non-sensitive metadata for the current frontmost window.",
            risk=RiskTier.READ_ONLY,
            handler=get_active_window,
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            target_resource="active_window",
            side_effects="none",
        )
    )

    # 11d. Read-only Accessibility permission check
    reg.register(
        ActionDefinition(
            name="check_accessibility",
            description="Check macOS Accessibility authorization without bypassing TCC.",
            risk=RiskTier.READ_ONLY,
            handler=check_accessibility_permission,
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_info"}),
            target_resource="accessibility_tcc",
            side_effects="none",
        )
    )

    # 12. Minimize window
    reg.register(
        ActionDefinition(
            name="minimize_window",
            description="Minimize the front window of an application or the active window.",
            risk=RiskTier.LOW,
            handler=minimize_window,
            required_args=frozenset(),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"target": str, "status": str},
        )
    )

    # 13. Restore window
    reg.register(
        ActionDefinition(
            name="restore_window",
            description="Restore/unminimize the window of an application.",
            risk=RiskTier.LOW,
            handler=restore_window,
            required_args=frozenset(),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"target": str, "status": str},
        )
    )

    # 14. Fullscreen window (enter, exit or toggle)
    reg.register(
        ActionDefinition(
            name="fullscreen_window",
            description="Enter, exit or toggle full-screen mode for a window.",
            risk=RiskTier.LOW,
            handler=set_fullscreen_window,
            required_args=frozenset(),
            arg_schema={"app_name": str, "window_id": str, "enabled": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"target": str, "status": str},
        )
    )

    # 15. Position window (left, right, center, maximize)
    reg.register(
        ActionDefinition(
            name="position_window",
            description="Position and snap window (left_half, right_half, top_half, bottom_half, center, maximize, custom).",
            risk=RiskTier.LOW,
            handler=position_window,
            required_args=frozenset({"position"}),
            arg_schema={"position": str, "app_name": str, "display_index": int},
            arg_constraints={
                "position": lambda v: (v in {"left_half", "right_half", "top_half", "bottom_half", "center", "maximize", "left", "right", "top", "bottom", "max"}, "Invalid position value"),
                "display_index": lambda v: (v >= 1, "Display index must be >= 1"),
            },
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"position": str, "status": str},
        )
    )

    # 15b. Set exact window bounds
    reg.register(
        ActionDefinition(
            name="set_window_bounds",
            description="Set exact window position and size with display boundary validation.",
            risk=RiskTier.LOW,
            handler=set_window_bounds,
            required_args=frozenset({"x", "y", "width", "height"}),
            arg_schema={"x": int, "y": int, "width": int, "height": int, "app_name": str, "keep_position": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"status": str, "bounds": dict},
        )
    )

    # 15c. Zoom window (macOS native green traffic light behavior)
    reg.register(
        ActionDefinition(
            name="zoom_window",
            description="Zoom (green traffic light) the frontmost window - macOS native maximize behavior.",
            risk=RiskTier.LOW,
            handler=zoom_window,
            required_args=frozenset(),
            arg_schema={"app_name": str, "window_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"status": str, "target": str},
        )
    )

    # 15d. List application windows
    reg.register(
        ActionDefinition(
            name="list_windows",
            description="List all windows for an application or the frontmost application.",
            risk=RiskTier.READ_ONLY,
            handler=list_application_windows,
            required_args=frozenset(),
            arg_schema={"app_name": str, "window_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"windows": list, "application": str},
        )
    )

    # 15d-bis. Detailed running application inventory
    reg.register(
        ActionDefinition(
            name="list_apps_detailed",
            description="List running applications with bundle id, pid, visibility and foreground state.",
            risk=RiskTier.READ_ONLY,
            handler=list_running_applications_detailed,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"applications": list, "count": int},
        )
    )

    # 15e. Focus specific window
    reg.register(
        ActionDefinition(
            name="focus_window",
            description="Focus a specific window by title within an application.",
            risk=RiskTier.LOW,
            handler=focus_window,
            required_args=frozenset({"window_title"}),
            arg_schema={"window_title": str, "app_name": str, "window_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"window_management"}),
            result_schema={"status": str, "window": str, "application": str},
        )
    )

    # 15f. Unhide application
    reg.register(
        ActionDefinition(
            name="unhide_app",
            description="Unhide/show a hidden application or all hidden applications.",
            risk=RiskTier.LOW,
            handler=unhide_application,
            required_args=frozenset(),
            arg_schema={"app_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"app_focus"}),
            result_schema={"status": str, "application": str},
        )
    )

    # 16. Capture camera photo (explicit on-demand, saved strictly to friday_workspace/camera/)
    reg.register(
        ActionDefinition(
            name="capture_photo",
            description="Capture single on-demand camera photo to friday_workspace/camera/.",
            risk=RiskTier.MEDIUM,
            handler=capture_camera_photo,
            required_args=frozenset({"filename"}),
            arg_schema={"filename": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"camera"}),
            result_schema={"file_path": str, "status": str},
        )
    )

    # 17b. Milestone 7.1 Enhanced Screen Capture Actions
    from friday.macos.media_capture import (
        capture_screen,
        check_screen_recording_permission,
        discover_displays,
        get_active_window_geometry,
        get_display_info,
        get_display_safe_bounds,
        get_frontmost_window_bounds,
        get_screen_observation,
    )

    def _cancel_capture_handler(**kwargs: Any) -> dict[str, Any]:
        from friday.macos.media_capture import revoke_capture_authorization

        if session := kwargs.get("capture_session"):
            revoke_capture_authorization(session)
        return {"status": "cancelled", "message": "Capture authorization revoked."}

    def _capture_screen_handler(
        mode: str = "window",
        display_index: int = 1,
        region: tuple[int, int, int, int] | None = None,
        target_window: str | None = None,
        output_filename: str | None = None,
        auth_token: str | None = None,
        simulated: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        dry_run = kwargs.get("dry_run", False)
        return capture_screen(
            mode=mode,
            display_index=display_index,
            region=region,
            target_window=target_window,
            output_filename=output_filename,
            dry_run=dry_run,
            auth_token=auth_token,
            simulated=simulated,
            capture_session=kwargs.get("capture_session"),
        )

    reg.register(
        ActionDefinition(
            name="capture_screen",
            description="Capture one explicitly reviewed active Calculator window.",
            risk=RiskTier.MEDIUM,
            handler=_capture_screen_handler,
            required_args=frozenset({"mode"}),
            arg_schema={
                "mode": str,
                "display_index": int,
                "region": tuple,
                "target_window": str,
                "output_filename": str,
                "auth_token": str,
                "capture_session": str,
                "simulated": bool,
            },
            arg_constraints={"mode": lambda v: (v in {"window", "fullscreen", "region", "display"}, "Invalid capture mode")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"screen_capture"}),
            result_schema={"file_path": str, "mode": str, "file_size_bytes": int, "status": str, "simulated": bool},
        )
    )

    reg.register(
        ActionDefinition(
            name="check_screen_recording_permission",
            description="Check macOS Screen Recording TCC permission status.",
            risk=RiskTier.READ_ONLY,
            handler=check_screen_recording_permission,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"granted": bool, "message": str, "guidance": str},
        )
    )

    reg.register(
        ActionDefinition(
            name="discover_displays",
            description="Discover connected displays, resolutions, and primary/secondary status.",
            risk=RiskTier.READ_ONLY,
            handler=discover_displays,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"__list__": dict},
        )
    )

    def _get_display_info_handler(display_index: int = 1, **kwargs: Any) -> dict[str, Any]:
        return get_display_info(display_index=display_index)

    def _get_display_safe_bounds_handler(display_index: int = 1, **kwargs: Any) -> dict[str, Any]:
        return get_display_safe_bounds(display_index=display_index)

    def _get_active_window_geometry_handler(**kwargs: Any) -> dict[str, Any]:
        return get_active_window_geometry()

    def _get_screen_observation_handler(**kwargs: Any) -> dict[str, Any]:
        return get_screen_observation()

    reg.register(
        ActionDefinition(
            name="get_display_info",
            description="Report display dimensions and safe bounds for a display index.",
            risk=RiskTier.READ_ONLY,
            handler=_get_display_info_handler,
            required_args=frozenset(),
            arg_schema={"display_index": int},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"index": int, "width": int, "height": int, "safe_bounds": dict},
        )
    )

    reg.register(
        ActionDefinition(
            name="get_display_safe_bounds",
            description="Report the safe bounds (menu bar and margins excluded) of one display.",
            risk=RiskTier.READ_ONLY,
            handler=_get_display_safe_bounds_handler,
            required_args=frozenset(),
            arg_schema={"display_index": int},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"x": int, "y": int, "width": int, "height": int},
        )
    )

    reg.register(
        ActionDefinition(
            name="get_active_window_geometry",
            description="Report the current frontmost window bounding geometry.",
            risk=RiskTier.READ_ONLY,
            handler=_get_active_window_geometry_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"app_name": str, "window_title": str, "x": int, "y": int, "width": int, "height": int},
        )
    )

    reg.register(
        ActionDefinition(
            name="get_screen_observation",
            description="Combined read-only screen observation: displays, safe bounds, foreground app, window geometry and recording permission.",
            risk=RiskTier.READ_ONLY,
            handler=_get_screen_observation_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"displays": list, "frontmost_app": str, "active_window": dict, "screen_recording_permission": dict},
        )
    )

    reg.register(
        ActionDefinition(
            name="get_window_geometry",
            description="Query active frontmost window bounding box and dimensions.",
            risk=RiskTier.READ_ONLY,
            handler=get_frontmost_window_bounds,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"app_name": str, "window_title": str, "width": int, "height": int, "x": int, "y": int},
        )
    )

    reg.register(
        ActionDefinition(
            name="cancel_capture",
            description="Revoke active capture authorization token and cancel pending capture.",
            risk=RiskTier.LOW,
            handler=_cancel_capture_handler,
            required_args=frozenset(),
            arg_schema={"capture_session": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"status": str, "message": str},
        )
    )

    # ── Milestone 6.3 AppleScript & Shortcuts Automations ───────────────────────
    from friday.macos.applescript_automation import (
        APPLESCRIPT_TEMPLATES,
        execute_template,
    )
    from friday.macos.shortcuts_automation import ShortcutsManager

    # Handler wrappers
    def _run_applescript_template(template_name: str, params: dict | None = None, **kwargs) -> dict:
        dry_run = kwargs.get("dry_run", False)
        confirmed = kwargs.get("confirmed", False)
        return execute_template(template_name, params=params, dry_run=dry_run, confirmed=confirmed)

    def _list_applescript_templates(**kwargs) -> list[dict]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "enabled": t.enabled,
                "parameters": list(t.parameters),
            }
            for t in APPLESCRIPT_TEMPLATES.values()
        ]

    shortcuts_mgr = ShortcutsManager()

    def _run_shortcut(
        shortcut_name: str,
        input_path: str | None = None,
        output_filename: str | None = None,
        **kwargs,
    ) -> dict:
        dry_run = kwargs.get("dry_run", False)
        return shortcuts_mgr.run_shortcut(
            name=shortcut_name,
            input_path=input_path,
            output_filename=output_filename,
            dry_run=dry_run,
        )

    def _list_shortcuts(approved_only: bool = False) -> list[dict] | dict:
        return shortcuts_mgr.list_all_shortcuts(approved_only=approved_only)

    # 18. Run allowlisted AppleScript template
    reg.register(
        ActionDefinition(
            name="run_script_template",
            description="Execute a predefined allowlisted AppleScript template with strict argument validation.",
            risk=RiskTier.LOW,
            handler=_run_applescript_template,
            required_args=frozenset({"template_name"}),
            arg_schema={"template_name": str, "params": dict},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"automation"}),
            result_schema={"template": str, "output": str, "status": str, "script_preview": str},
        )
    )

    # 19. List AppleScript templates
    reg.register(
        ActionDefinition(
            name="list_script_templates",
            description="List all available allowlisted AppleScript automation templates.",
            risk=RiskTier.READ_ONLY,
            handler=_list_applescript_templates,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"__list__": dict},
        )
    )

    # 20. Run verified macOS shortcut
    reg.register(
        ActionDefinition(
            name="run_shortcut",
            description="Report why opaque macOS shortcuts cannot be executed.",
            risk=RiskTier.LOW,
            handler=_run_shortcut,
            required_args=frozenset({"shortcut_name"}),
            arg_schema={"shortcut_name": str, "input_path": str, "output_filename": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"shortcuts"}),
            result_schema={"shortcut": str, "duration_s": float, "status": str, "resource_boundary": str, "actions_summary": str},
        )
    )

    # 21. List macOS shortcuts
    reg.register(
        ActionDefinition(
            name="list_shortcuts",
            description="List installed shortcut names without granting execution permission.",
            risk=RiskTier.READ_ONLY,
            handler=_list_shortcuts,
            required_args=frozenset(),
            arg_schema={"approved_only": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"__list__": dict},
        )
    )

    reg.register(ActionDefinition(
        name="approve_shortcut",
        description="Report why name-only shortcut approval is unavailable.",
        risk=RiskTier.READ_ONLY,
        handler=shortcuts_mgr.approve_shortcut,
        arg_schema={"shortcut_name": str},
        required_args=frozenset({"shortcut_name"}),
    ))

    # ── Milestone 6.4 System Settings, Hardware Controls & Monitoring ──────────
    from friday.macos.system_settings import (
        generate_system_health_report,
        get_audio_devices,
        get_bluetooth_status,
        get_display_brightness,
        get_focus_mode,
        get_hardware_metrics,
        get_system_health,
        get_thermal_status,
        get_wifi_status,
        lock_screen,
        set_appearance,
        set_audio_device,
        set_audio_mute,
        set_bluetooth_power,
        set_display_brightness,
        set_wifi_power,
        system_restart,
        system_shutdown,
        system_sleep,
        toggle_appearance,
        toggle_audio_mute,
        toggle_focus_mode,
    )

    # Wrappers for Confirmation-Guarded Controls
    def _wifi_power_handler(enabled: bool, **kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return set_wifi_power(enabled=enabled, confirmed=confirmed, simulated=dry_run or not confirmed)

    def _bluetooth_power_handler(enabled: bool, **kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return set_bluetooth_power(enabled=enabled, confirmed=confirmed, simulated=dry_run or not confirmed)

    def _lock_screen_handler(**kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return lock_screen(confirmed=confirmed, simulated=dry_run or not confirmed)

    def _system_sleep_handler(**kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return system_sleep(confirmed=confirmed, simulated=dry_run or not confirmed)

    def _system_restart_handler(**kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return system_restart(confirmed=confirmed, simulated=dry_run or not confirmed)

    def _system_shutdown_handler(**kwargs):
        confirmed = kwargs.get("confirmed", False)
        dry_run = kwargs.get("dry_run", False)
        return system_shutdown(confirmed=confirmed, simulated=dry_run or not confirmed)

    # 22. Audio Mute
    reg.register(
        ActionDefinition(
            name="set_mute",
            description="Mute, unmute, or toggle macOS system audio output.",
            risk=RiskTier.LOW,
            handler=set_audio_mute,
            required_args=frozenset({"mute"}),
            arg_schema={"mute": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"audio_output"}),
            result_schema={"muted": bool, "status": str},
        )
    )

    # 23. Audio Toggle Mute
    reg.register(
        ActionDefinition(
            name="toggle_mute",
            description="Toggle current macOS audio mute state.",
            risk=RiskTier.LOW,
            handler=toggle_audio_mute,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"audio_output"}),
            result_schema={"muted": bool, "status": str},
        )
    )

    # 24. List Audio Devices
    reg.register(
        ActionDefinition(
            name="get_audio_devices",
            description="List available macOS audio input and output devices.",
            risk=RiskTier.READ_ONLY,
            handler=get_audio_devices,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"devices": list, "count": int},
        )
    )

    # 25. Select Audio Device
    reg.register(
        ActionDefinition(
            name="set_audio_device",
            description="Select active audio input or output device.",
            risk=RiskTier.LOW,
            handler=set_audio_device,
            required_args=frozenset({"device_name", "device_type"}),
            arg_schema={"device_name": str, "device_type": str},
            arg_constraints={"device_type": lambda v: (v in {"input", "output"}, "device_type must be 'input' or 'output'")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"audio_output"}),
            result_schema={"device": str, "type": str, "status": str},
        )
    )

    # 26. Display Brightness
    reg.register(
        ActionDefinition(
            name="get_brightness",
            description="Get macOS display brightness level.",
            risk=RiskTier.READ_ONLY,
            handler=get_display_brightness,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"brightness": int, "status": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="set_brightness",
            description="Set macOS display brightness level (0-100).",
            risk=RiskTier.LOW,
            handler=set_display_brightness,
            required_args=frozenset({"level"}),
            arg_schema={"level": int, "target": str},
            arg_constraints={"level": lambda v: (type(v) is int and 0 <= v <= 100, "Brightness must be between 0 and 100")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"display"}),
            result_schema={"brightness": int, "status": str},
        )
    )

    # 27. Set Appearance
    reg.register(
        ActionDefinition(
            name="set_appearance",
            description="Set macOS Dark Mode or Light Mode.",
            risk=RiskTier.LOW,
            handler=set_appearance,
            required_args=frozenset({"dark_mode"}),
            arg_schema={"dark_mode": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"display"}),
            result_schema={"appearance": str, "status": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="toggle_appearance",
            description="Toggle macOS Dark / Light appearance.",
            risk=RiskTier.LOW,
            handler=toggle_appearance,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"display"}),
            result_schema={"appearance": str, "status": str},
        )
    )

    # 28. Focus Mode
    reg.register(
        ActionDefinition(
            name="get_focus_mode",
            description="Query macOS Focus / Do Not Disturb state.",
            risk=RiskTier.READ_ONLY,
            handler=get_focus_mode,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"focus_mode": str, "message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="toggle_focus_mode",
            description="Toggle macOS Focus Mode / Do Not Disturb.",
            risk=RiskTier.LOW,
            handler=toggle_focus_mode,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"notifications"}),
            result_schema={"focus_mode": str, "message": str},
        )
    )

    # 29. Hardware & System Monitoring
    reg.register(
        ActionDefinition(
            name="get_thermal",
            description="Query macOS thermal state and throttling warnings.",
            risk=RiskTier.READ_ONLY,
            handler=get_thermal_status,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"thermal_state": str, "throttling": bool, "details": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_system_health",
            description="Report read-only battery, thermal, CPU, memory, storage and connectivity telemetry.",
            risk=RiskTier.READ_ONLY,
            handler=get_system_health,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"status": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_hardware_metrics",
            description="Query CPU, RAM, and Disk storage utilization.",
            risk=RiskTier.READ_ONLY,
            handler=get_hardware_metrics,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"cpu_percent": (float, type(None)), "ram_available_gb": (float, type(None)), "ram_total_gb": (float, type(None)), "disk_free_gb": (float, type(None)), "disk_percent": (float, type(None)), "processor": str, "architecture": str, "resource": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_wifi",
            description="Query macOS Wi-Fi power and connection status.",
            risk=RiskTier.READ_ONLY,
            handler=get_wifi_status,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"power": str, "ssid": str, "connected": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_bluetooth",
            description="Query macOS Bluetooth power and adapter status.",
            risk=RiskTier.READ_ONLY,
            handler=get_bluetooth_status,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"power": str, "connected_devices": int},
        )
    )

    # 30. Guarded Connectivity & Power Controls
    reg.register(
        ActionDefinition(
            name="set_wifi_power",
            forward_confirmation=True,
            description="Turn macOS Wi-Fi on or off (Requires confirmation).",
            risk=RiskTier.HIGH,
            handler=_wifi_power_handler,
            required_args=frozenset({"enabled"}),
            arg_schema={"enabled": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"network_config"}),
            requires_confirmation=True,
            result_schema={"wifi_power": str, "status": str, "simulated": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="set_bluetooth_power",
            forward_confirmation=True,
            description="Turn macOS Bluetooth on or off (Requires confirmation).",
            risk=RiskTier.HIGH,
            handler=_bluetooth_power_handler,
            required_args=frozenset({"enabled"}),
            arg_schema={"enabled": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"network_config"}),
            requires_confirmation=True,
            result_schema={"bluetooth_power": str, "status": str, "simulated": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="lock_screen",
            forward_confirmation=True,
            description="Lock macOS display screen (Requires confirmation).",
            risk=RiskTier.HIGH,
            handler=_lock_screen_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_power"}),
            requires_confirmation=True,
            result_schema={"message": str, "status": str, "simulated": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="system_sleep",
            forward_confirmation=True,
            description="Put macOS to sleep (Requires confirmation).",
            risk=RiskTier.HIGH,
            handler=_system_sleep_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_power"}),
            requires_confirmation=True,
            result_schema={"message": str, "status": str, "simulated": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="system_restart",
            forward_confirmation=True,
            description="Restart macOS safely protecting unsaved work (Requires fresh confirmation).",
            risk=RiskTier.CRITICAL,
            handler=_system_restart_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_power"}),
            requires_confirmation=True,
            result_schema={"message": str, "status": str, "simulated": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="system_shutdown",
            forward_confirmation=True,
            description="Shut down macOS safely protecting unsaved work (Requires fresh confirmation).",
            risk=RiskTier.CRITICAL,
            handler=_system_shutdown_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"system_power"}),
            requires_confirmation=True,
            result_schema={"message": str, "status": str, "simulated": bool},
        )
    )

    # 31. System Health Report
    reg.register(
        ActionDefinition(
            name="generate_health_report",
            description="Generate comprehensive system health report saved in friday_workspace/reports/.",
            risk=RiskTier.LOW,
            handler=generate_system_health_report,
            required_args=frozenset({"output_filename"}),
            arg_schema={"output_filename": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"filesystem_write"}),
            result_schema={"file_path": str, "status": str},
        )
    )

    # 32. Milestone 6.5 Desktop Workflows
    from friday.macos.workflows import (
        WorkflowDefinition,
        default_workflow_engine,
        delete_custom_workflow,
        get_builtin_workflows,
        list_custom_workflows,
        request_workflow_stop,
        save_custom_workflow,
    )

    def _run_workflow_handler(workflow_name: str, dry_run: bool = False) -> dict:
        return default_workflow_engine.execute_workflow(workflow_name, dry_run=dry_run)

    def _preview_workflow(objective: str, steps: list, dry_run: bool = False, replace_token: str | None = None, session_key: str = "") -> dict:
        return default_workflow_engine.propose(objective, steps, dry_run=dry_run, replace_token=replace_token, session_key=session_key)

    def _followup_workflow(token: str, instruction: str, dry_run: bool = False) -> dict:
        return default_workflow_engine.followup(token, instruction)

    for name, handler, schema, risk in (
        ("workflow_preview", _preview_workflow, {"objective": str, "steps": list, "replace_token": str, "session_key": str}, RiskTier.READ_ONLY),
        ("workflow_followup", _followup_workflow, {"token": str, "instruction": str}, RiskTier.READ_ONLY),
        ("workflow_execute", default_workflow_engine.execute_reviewed, {"token": str, "session_key": str}, RiskTier.HIGH),
        ("workflow_status", default_workflow_engine.get_status, {}, RiskTier.READ_ONLY),
    ):
        reg.register(ActionDefinition(
            name=name, description="Review, inspect, or execute a bounded workflow.",
            risk=risk, handler=handler, arg_schema=schema, required_args=frozenset(schema) - {"replace_token", "session_key"},
            requires_confirmation=name == "workflow_execute", forward_confirmation=name == "workflow_execute",
        ))

    def _list_workflows_handler() -> dict[str, Any]:
        builtins = get_builtin_workflows()
        customs = list_custom_workflows()
        b_list = [{"id": k, "name": v.name, "description": v.description, "steps_count": len(v.steps)} for k, v in builtins.items()]
        c_list = [{"id": v.id, "name": v.name, "description": v.description, "steps_count": len(v.steps)} for v in customs]
        return {
            "built_in": b_list,
            "custom": c_list,
            "total_count": len(b_list) + len(c_list),
        }

    def _stop_workflow_handler() -> dict[str, Any]:
        return request_workflow_stop()

    def _create_workflow_handler(definition_json: str) -> dict[str, Any]:
        try:
            data = json.loads(definition_json)
            if not isinstance(data, dict):
                return {"error": "The workflow definition must be a JSON object."}
            wf = WorkflowDefinition.from_dict(data)
            wf.author = "user"
            wf.is_builtin = False
            return save_custom_workflow(wf)
        except (json.JSONDecodeError, TypeError, ValueError, OSError):
            return {"error": "The workflow JSON failed validation."}

    def _delete_workflow_handler(workflow_id: str) -> dict[str, Any]:
        return delete_custom_workflow(workflow_id)

    reg.register(
        ActionDefinition(
            name="run_workflow",
            description="Review a supported multi-step desktop workflow by name.",
            risk=RiskTier.MEDIUM,
            handler=_run_workflow_handler,
            required_args=frozenset({"workflow_name"}),
            arg_schema={"workflow_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workflow_execution"}),
            result_schema={"status": str, "workflow_id": str, "total_steps": int, "executed_steps": int, "successful_steps": int, "failed_steps": int, "duration_s": float, "rolled_back": bool, "error": str, "message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="list_workflows",
            description="List available built-in and custom desktop workflows.",
            risk=RiskTier.READ_ONLY,
            handler=_list_workflows_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"built_in": list, "custom": list, "total_count": int},
        )
    )
    reg.register(
        ActionDefinition(
            name="stop_workflow",
            description="Stop an active workflow after the current action returns.",
            risk=RiskTier.LOW,
            handler=_stop_workflow_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workflow_execution"}),
            result_schema={"message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="create_workflow",
            description="Create a custom workflow definition from JSON.",
            risk=RiskTier.MEDIUM,
            handler=_create_workflow_handler,
            required_args=frozenset({"definition_json"}),
            arg_schema={"definition_json": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workflow_management"}),
            result_schema={"id": str, "status": str, "error": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="delete_workflow",
            description="Delete a custom workflow from the workspace.",
            risk=RiskTier.HIGH,
            handler=_delete_workflow_handler,
            required_args=frozenset({"workflow_id"}),
            arg_schema={"workflow_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workflow_management"}),
            requires_confirmation=True,
            result_schema={"id": str, "status": str, "error": str},
        )
    )

    # 35. Milestone 7.2: Local OCR & Text Extraction Engine
    from threading import Event

    ocr_args = {
        "image_path": str, "languages": list, "preferred_engine": str, "export_format": str,
        "is_private_session": bool, "capture_session": str, "recognition_mode": str, "cancellation": Event,
    }
    def _extract_text_handler(
        image_path: str,
        languages: list[str] | None = None,
        preferred_engine: str = "auto",
        export_format: str | None = None,
        is_private_session: bool = False,
        capture_session: str = "",
        recognition_mode: str = "general",
        cancellation=None,
    ) -> dict[str, Any]:
        from friday.macos.ocr import (
            OCRCancelledError,
            OCRLanguageError,
            OCRUnavailableError,
            extract_text_from_image,
        )

        if languages and any(language not in {"en", "en-US", "eng"} for language in languages):
            return {"status": "unsupported_language", "error": "Production OCR supports English only."}
        languages = ["en-US"]

        try:
            result = extract_text_from_image(
                image_path=image_path,
                languages=languages,
                preferred_engine=preferred_engine,
                export_format=export_format,
                is_private_session=is_private_session,
                capture_session=capture_session,
                recognition_mode=recognition_mode,
                cancellation=cancellation,
            )
            data = result.to_dict()
            if capture_session and result.source_fingerprint:
                data["_source_fingerprint"] = result.source_fingerprint
            return data
        except OCRCancelledError:
            return {"status": "cancelled", "error": "Text extraction was cancelled."}
        except PermissionError:
            return {"status": "privacy_rejection", "error": "I couldn't verify an authorized workspace image."}
        except OCRLanguageError as exc:
            return {"status": "unsupported_language", "error": str(exc)}
        except OCRUnavailableError as exc:
            return {"status": "engine_unavailable", "error": str(exc)}
        except FileNotFoundError as exc:
            return {"status": "unsupported_input", "error": str(exc)}
        except ValueError:
            return {"status": "unsupported_input", "error": "Choose a valid, supported workspace PNG image."}
        except (OSError, RuntimeError, subprocess.SubprocessError, TypeError, KeyError):
            return {"status": "processing_failure", "error": "The local OCR engine could not process the image."}

    def _inspect_ocr_languages_handler() -> dict[str, Any]:
        from friday.macos.ocr import inspect_ocr_languages

        return inspect_ocr_languages()

    def _get_ocr_engine_status_handler() -> dict[str, Any]:
        from friday.macos.ocr import get_ocr_engine_status

        return get_ocr_engine_status()

    reg.register(
        ActionDefinition(
            name="extract_text",
            description="Extract text and structured bounding boxes from an authorized workspace image.",
            risk=RiskTier.READ_ONLY,
            handler=_extract_text_handler,
            required_args=frozenset({"image_path"}),
            arg_schema=ocr_args,
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"ocr"}),
            result_schema={"text": str, "engine": str, "latency_seconds": float, "has_prompt_injection": bool, "injection_warnings": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="ocr_image",
            description="Alias for extract_text with optional language and export configuration.",
            risk=RiskTier.READ_ONLY,
            handler=_extract_text_handler,
            required_args=frozenset({"image_path"}),
            arg_schema=ocr_args,
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"ocr"}),
            result_schema={"text": str, "engine": str, "latency_seconds": float, "has_prompt_injection": bool, "injection_warnings": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="inspect_ocr_languages",
            description="Inspect runtime supported OCR languages and Apple Vision API revisions.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_ocr_languages_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"primary_engine": str, "apple_vision": dict, "tesseract": dict},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_ocr_engine_status",
            description="Check readiness and capabilities of local offline OCR engine.",
            risk=RiskTier.READ_ONLY,
            handler=_get_ocr_engine_status_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"status": str, "primary_engine": str, "hindi_supported": bool, "english_supported": bool, "offline_only": bool},
        )
    )

    # 36. Scoped desktop metadata and optional interactive session identity.
    from friday.macos import desktop_context

    def _get_desktop_context_handler(
        scope: str = "context", filter_privacy: bool = True, is_private_session: bool = False,
        desktop_session: desktop_context.DesktopSession | None = None, follow: bool = False,
    ) -> dict[str, Any]:
        if desktop_session is not None:
            return desktop_session.observe(scope, follow=follow)
        if follow:
            return desktop_context._context_status("missing_reference")
        return desktop_context.observe_desktop_context(scope)

    def _get_active_window_context_handler(scope: str = "window", **kwargs) -> dict[str, Any]:
        return _get_desktop_context_handler(scope=scope, **kwargs)

    def _get_display_layout_handler(scope: str = "displays", **kwargs) -> dict[str, Any]:
        return _get_desktop_context_handler(scope=scope, **kwargs)

    session_schema = {"desktop_session": desktop_context.DesktopSession, "follow": bool}
    for context_name, description, context_handler, schema in (
        ("get_desktop_context", "Read scoped desktop context.", _get_desktop_context_handler,
         {"scope": str, "filter_privacy": bool, "is_private_session": bool, **session_schema}),
        ("get_active_window_context", "Read foreground app or focused window metadata.",
         _get_active_window_context_handler, {"scope": str, **session_schema}),
        ("get_display_layout", "Read display resolutions or active-window display association.",
         _get_display_layout_handler, {"scope": str, **session_schema}),
    ):
        reg.register(
            ActionDefinition(
                name=context_name,
                description=description,
                risk=RiskTier.READ_ONLY,
                handler=context_handler,
                required_args=frozenset(),
                arg_schema=schema,
                platform_requirements=frozenset({"macos"}),
                simulation_supported=True,
                required_permissions=frozenset(),
                result_schema={"status": str, "app": str, "window": dict, "displays": list, "display": dict},
            )
        )

    # 37. Milestone 7.4: Visual Document Understanding & Intelligence
    def _inspect_document_handler(
        file_path: str,
        dry_run: bool = False,
        is_private_session: bool = False,
    ) -> dict[str, Any]:
        from friday.macos.document_intelligence import process_document

        res = process_document(file_path=file_path, dry_run=dry_run, is_private_session=is_private_session)
        return {**res.to_dict(), "_source_fingerprint": res.source_fingerprint}

    def _read_selected_document(source: tuple, operation: str) -> dict[str, Any]:
        from friday.macos.document_intelligence import (
            answer_document_question,
            process_document,
            summarize_document,
        )

        if len(source) != 7 or not isinstance(source[-1], str):
            return {"status": "failed", "error": "Select a workspace document first."}
        analysis = process_document(source[-1], expected_source=source)
        if analysis.status != "success":
            return {"status": "failed", "error": "The selected document is unavailable or changed. Select it again."}
        if operation == "summary":
            return {"status": "success", "response": summarize_document(analysis)}
        if operation == "deadline":
            return {"status": "success", "response": answer_document_question(analysis, "What is the deadline?")}
        if operation == "table":
            return {"status": "success", "pages": analysis.to_dict()["pages"]}
        return {"status": "failed", "error": "Unsupported document follow-up."}

    reg.register(ActionDefinition(
        name="read_selected_document",
        description="Read verified evidence from a conversation-selected workspace document.",
        risk=RiskTier.READ_ONLY,
        handler=_read_selected_document,
        required_args=frozenset({"source", "operation"}),
        arg_schema={"source": tuple, "operation": str},
        platform_requirements=frozenset({"macos"}),
        simulation_supported=True,
        required_permissions=frozenset({"document_read"}),
        result_schema={"status": str},
    ))

    def _summarize_document_handler(
        file_path: str,
        dry_run: bool = False,
        is_private_session: bool = False,
    ) -> dict[str, Any]:
        from friday.macos.document_intelligence import summarize_document

        try:
            summary = summarize_document(document_input=file_path, dry_run=dry_run, is_private_session=is_private_session)
            return {"status": "success", "file_path": file_path, "summary": summary}
        except FileNotFoundError:
            return {"error": f"Authorized file '{file_path}' could not be found in the FRIDAY workspace."}
        except ValueError as exc:
            return {"error": str(exc)}

    def _ask_document_handler(
        file_path: str,
        question: str,
        dry_run: bool = False,
        is_private_session: bool = False,
    ) -> dict[str, Any]:
        from friday.macos.document_intelligence import answer_document_question

        answer = answer_document_question(document_input=file_path, question=question, dry_run=dry_run, is_private_session=is_private_session)
        return {"status": "success", "file_path": file_path, "question": question, "answer": answer}

    reg.register(
        ActionDefinition(
            name="inspect_document",
            description="Extract text, pages, and tables from an authorized PDF or document file.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_document_handler,
            required_args=frozenset({"file_path"}),
            arg_schema={"file_path": str, "dry_run": bool, "is_private_session": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"document_read"}),
            result_schema={"status": str, "file_path": str, "pages": list, "tables": list, "text": str, "metadata": dict},
        )
    )
    reg.register(
        ActionDefinition(
            name="extract_document_tables",
            description="Show bounded table excerpts from a selected workspace document.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_document_handler,
            required_args=frozenset({"file_path"}),
            arg_schema={"file_path": str, "dry_run": bool, "is_private_session": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"document_read"}),
            result_schema={"status": str, "pages": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="summarize_document",
            description="Generate a grounded extractive summary of an authorized document.",
            risk=RiskTier.READ_ONLY,
            handler=_summarize_document_handler,
            required_args=frozenset({"file_path"}),
            arg_schema={"file_path": str, "dry_run": bool, "is_private_session": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"document_read"}),
            result_schema={"status": str, "file_path": str, "summary": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="ask_document",
            description="Answer questions grounded in document text with citations.",
            risk=RiskTier.READ_ONLY,
            handler=_ask_document_handler,
            required_args=frozenset({"file_path", "question"}),
            arg_schema={"file_path": str, "question": str, "dry_run": bool, "is_private_session": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"document_read"}),
            result_schema={"status": str, "file_path": str, "question": str, "answer": str},
        )
    )

    # 38. Milestone 7.5: Vision Privacy & Sensitive Data Redaction
    def _redact_text_handler(
        text: str,
        mask_style: str = "token",
    ) -> dict[str, Any]:
        from friday.macos.redaction import SensitiveDataRedactor
        redactor = SensitiveDataRedactor(mask_style=mask_style)
        res = redactor.redact_text(text).to_dict()
        del res["original_text"]
        return res

    def _preview_sensitive_image_regions(image_path: str) -> dict[str, Any]:
        from friday.macos.redaction import sensitive_ocr_regions

        observation = _extract_text_handler(image_path)
        if observation.get("status") not in {"success", "low_confidence"}:
            return {"status": "failed", "error": observation.get("error") or "Local OCR is unavailable."}
        regions, uncertain = sensitive_ocr_regions(
            observation["elements"], observation["image_width"], observation["image_height"],
        )
        return {
            "status": "success", "regions": regions, "image_width": observation["image_width"],
            "image_height": observation["image_height"],
            "uncertain": uncertain or observation["status"] == "low_confidence",
        }

    reg.register(ActionDefinition(
        name="preview_sensitive_image_regions",
        description="Propose sensitive regions from local OCR of an explicitly selected workspace PNG.",
        risk=RiskTier.READ_ONLY,
        handler=_preview_sensitive_image_regions,
        required_args=frozenset({"image_path"}),
        arg_schema={"image_path": str},
        platform_requirements=frozenset({"macos"}),
        simulation_supported=True,
        required_permissions=frozenset({"image_processing"}),
        result_schema={"status": str, "regions": list, "uncertain": bool},
    ))

    def _redact_image_handler(
        image_path: str,
        bounding_boxes_json: str,
        output_filename: str | None = None,
        expected_source: tuple | None = None,
        expected_destination: tuple | None = None,
    ) -> dict[str, Any]:
        import json

        from friday.macos.redaction import SensitiveDataRedactor
        from friday.memory.memory_manager import is_private_session

        if is_private_session():
            return {"status": "failed", "error": "Image exports are unavailable in private sessions."}
        if len(bounding_boxes_json) > 32_768:
            return {"status": "failed", "error": "The redaction box data exceeds the input limit."}

        redactor = SensitiveDataRedactor()
        boxes = json.loads(bounding_boxes_json)
        out_p = redactor.redact_image_boxes(
            image_path, boxes, output_filename=output_filename,
            expected_source=expected_source, expected_destination=expected_destination,
        )
        return {"status": "success", "redacted_image_path": str(out_p)}

    reg.register(
        ActionDefinition(
            name="redact_text",
            description="Deterministically mask sensitive credentials, API keys, paths, and identifiers in text.",
            risk=RiskTier.READ_ONLY,
            handler=_redact_text_handler,
            required_args=frozenset({"text"}),
            arg_schema={"text": str, "mask_style": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"redacted_text": str, "matches": list, "mask_style": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="redact_image",
            description="Mask bounding boxes in an authorized workspace image, saving a redacted copy.",
            risk=RiskTier.LOW,
            handler=_redact_image_handler,
            required_args=frozenset({"image_path", "bounding_boxes_json"}),
            arg_schema={
                "image_path": str, "bounding_boxes_json": str, "output_filename": str,
                "expected_source": tuple, "expected_destination": tuple,
            },
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"filesystem_write", "image_processing"}),
            requires_confirmation=True,
            confirmation_prompt="Create a redacted PNG in the workspace screenshots directory?",
            result_schema={"status": str, "redacted_image_path": str},
        )
    )

    def _calculate_document_table_total_handler(file_path: str, column: str) -> dict[str, Any]:
        from friday.macos.document_intelligence import calculate_document_table_total

        return calculate_document_table_total(file_path, column)

    reg.register(
        ActionDefinition(
            name="calculate_document_table_total",
            description="Add the values in an explicitly selected CSV column using Decimal.",
            risk=RiskTier.READ_ONLY,
            handler=_calculate_document_table_total_handler,
            required_args=frozenset({"file_path", "column"}),
            arg_schema={"file_path": str, "column": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"document_read"}),
            result_schema={"status": str, "total": str},
        )
    )

    def _compare_documents_handler(file_path_a: str, file_path_b: str, dry_run: bool = False) -> dict[str, Any]:
        from friday.macos.document_intelligence import compare_documents

        return compare_documents(file_path_a, file_path_b, dry_run=dry_run)

    reg.register(
        ActionDefinition(
            name="compare_documents",
            description="Compare two authorized local documents without external transmission.",
            risk=RiskTier.READ_ONLY,
            handler=_compare_documents_handler,
            required_args=frozenset({"file_path_a", "file_path_b"}),
            arg_schema={"file_path_a": str, "file_path_b": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"filesystem_read"}),
            target_resource="authorized_documents",
            side_effects="none",
        )
    )

    # ── Milestone 8.1: Network Foundation & Online Permission Gateway ─────────
    def _get_network_status_handler() -> dict[str, Any]:
        from friday.network.gateway import get_network_gateway
        from friday.runtime_mode import external_network_allowed, get_mode

        gw = get_network_gateway()
        return {
            "mode": get_mode(),
            "external_network_allowed": external_network_allowed(),
            "allowed_domains": sorted(gw.allowed_domains),
            "allowed_capabilities": sorted(gw.allowed_capabilities),
            "rate_limit_per_minute": gw.rate_limit_per_minute,
        }

    def _set_network_mode_handler(mode: str) -> dict[str, Any]:
        from friday.runtime_mode import external_network_allowed, set_mode

        new_mode = set_mode(mode)
        return {
            "mode": new_mode,
            "external_network_allowed": external_network_allowed(),
        }

    def _check_connectivity_handler() -> dict[str, Any]:
        from friday.runtime_mode import check_connectivity, external_network_allowed, get_mode

        if not external_network_allowed():
            return {
                "connected": False,
                "mode": get_mode(),
                "reason": f"External network access is prohibited in '{get_mode()}' mode.",
            }
        return {
            "connected": check_connectivity(),
            "mode": get_mode(),
        }

    def _inspect_network_permissions_handler() -> dict[str, Any]:
        from friday.network.credentials import get_credential_provider
        from friday.network.gateway import get_network_gateway
        from friday.runtime_mode import external_network_allowed, get_mode

        gw = get_network_gateway()
        creds = get_credential_provider()
        return {
            "mode": get_mode(),
            "external_network_allowed": external_network_allowed(),
            "allowed_domains": sorted(gw.allowed_domains),
            "allowed_capabilities": sorted(gw.allowed_capabilities),
            "approved_credential_services": creds.list_approved_services(),
            "ssrf_protection": True,
            "proxy_bypass_blocked": True,
        }

    def _preview_network_request_handler(url: str, capability: str = "api_query", method: str = "GET") -> dict[str, Any]:
        from friday.network.gateway import NetworkRequest, get_network_gateway

        gw = get_network_gateway()
        return gw.preview_request(NetworkRequest(url=url, capability=capability, method=method, dry_run=True))

    def _cancel_network_request_handler(request_id: str) -> dict[str, Any]:
        from friday.network.gateway import get_network_gateway

        gw = get_network_gateway()
        gw.cancel_request(request_id)
        return {"status": "cancelled", "request_id": request_id}

    def _get_network_diagnostics_handler() -> dict[str, Any]:
        from friday.network.gateway import get_network_gateway
        from friday.runtime_mode import external_network_allowed, get_mode

        gw = get_network_gateway()
        return {
            "mode": get_mode(),
            "external_network_allowed": external_network_allowed(),
            "audit_log_count": len(gw.get_audit_logs()),
            "recent_audit_logs": gw.get_audit_logs()[-5:],
        }

    reg.register(
        ActionDefinition(
            name="get_network_status",
            description="Report current operating mode and network gateway status.",
            risk=RiskTier.READ_ONLY,
            handler=_get_network_status_handler,
            arg_schema={},
        )
    )
    reg.register(
        ActionDefinition(
            name="set_network_mode",
            description="Explicitly switch between offline, online, and private operating modes.",
            risk=RiskTier.MEDIUM,
            handler=_set_network_mode_handler,
            arg_schema={"mode": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="check_internet_connectivity",
            description="Check internet connectivity when explicitly authorized in online mode.",
            risk=RiskTier.READ_ONLY,
            handler=_check_connectivity_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"connected": bool, "mode": str, "reason": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="inspect_network_permissions",
            description="Inspect domain allowlists, capabilities, and credential scopes.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_network_permissions_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"mode": str, "external_network_allowed": bool, "allowed_domains": list, "allowed_capabilities": list, "approved_credential_services": list, "ssrf_protection": bool, "proxy_bypass_blocked": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="preview_network_request",
            description="Dry-run preview of a network request without sending external traffic.",
            risk=RiskTier.READ_ONLY,
            handler=_preview_network_request_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str, "capability": str, "method": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"allowed": bool, "reason": str, "url": str, "capability": str, "method": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="cancel_network_request",
            description="Cancel an active or pending network request by ID.",
            risk=RiskTier.LOW,
            handler=_cancel_network_request_handler,
            required_args=frozenset({"request_id"}),
            arg_schema={"request_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"network_config"}),
            result_schema={"status": str, "request_id": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_network_diagnostics",
            description="Return privacy-filtered network diagnostics and recent audit logs.",
            risk=RiskTier.READ_ONLY,
            handler=_get_network_diagnostics_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"mode": str, "external_network_allowed": bool, "audit_log_count": int, "recent_audit_logs": list},
        )
    )

    # ── Milestone 8.2: Web Search & Website Understanding Actions ────────────
    def _web_search_handler(query: str, limit: int = 5, provider: str = "auto") -> dict[str, Any]:
        from friday.network.search import get_web_search_engine
        engine = get_web_search_engine()
        res = engine.search(query=query, limit=int(limit), provider=provider)
        return res.to_dict()

    def _read_url_handler(url: str) -> dict[str, Any]:
        from friday.network.website import get_website_engine
        engine = get_website_engine()
        parsed = engine.fetch_and_parse(url)
        return parsed.to_dict()

    def _summarize_url_handler(url: str) -> dict[str, Any]:
        from friday.network.website import get_website_engine
        engine = get_website_engine()
        parsed = engine.fetch_and_parse(url)
        summary = engine.summarize(parsed)
        return {"url": url, "summary": summary, "title": parsed.title}

    def _ask_url_handler(url: str, question: str) -> dict[str, Any]:
        from friday.network.website import get_website_engine
        engine = get_website_engine()
        parsed = engine.fetch_and_parse(url)
        answer = engine.ask(parsed, question)
        return {"url": url, "question": question, "answer": answer, "title": parsed.title}

    def _export_website_handler(url: str, format_type: str = "txt") -> dict[str, Any]:
        from friday.network.website import get_website_engine
        engine = get_website_engine()
        parsed = engine.fetch_and_parse(url)
        out_p = engine.export(parsed, format_type=format_type)
        return {"status": "success", "export_path": str(out_p)}

    reg.register(
        ActionDefinition(
            name="web_search",
            requires_network=True,
            description="Perform a public web search via Tavily through NetworkGateway.",
            risk=RiskTier.READ_ONLY,
            handler=_web_search_handler,
            required_args=frozenset({"query"}),
            arg_schema={"query": str, "limit": int, "provider": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_search"}),
            result_schema={"query": str, "results": list, "provider": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="read_url",
            requires_network=True,
            description="Retrieve and parse a public HTTPS webpage, extracting text, headings, and tables.",
            risk=RiskTier.READ_ONLY,
            handler=_read_url_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"url": str, "title": str, "content": str, "headings": list, "tables": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="summarize_url",
            requires_network=True,
            description="Retrieve and summarize a public webpage locally using Ollama qwen2.5:3b.",
            risk=RiskTier.READ_ONLY,
            handler=_summarize_url_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"url": str, "summary": str, "title": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="ask_url",
            requires_network=True,
            description="Answer questions grounded in public webpage content using Ollama qwen2.5:3b.",
            risk=RiskTier.READ_ONLY,
            handler=_ask_url_handler,
            required_args=frozenset({"url", "question"}),
            arg_schema={"url": str, "question": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"url": str, "question": str, "answer": str, "title": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="export_website",
            requires_network=True,
            description="Export parsed webpage contents to txt, md, or json in ~/Desktop/friday_workspace/exports/.",
            risk=RiskTier.LOW,
            handler=_export_website_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str, "format_type": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse", "filesystem_write"}),
            result_schema={"status": str, "export_path": str},
        )
    )

    # ── Milestone 8.3: Intelligent Web Research & Real-Time Info Actions ─────
    def _research_topic_handler(topic: str, depth: str = "standard", dry_run: bool = False) -> dict[str, Any]:
        from friday.network.research import ResearchDepth, get_research_engine
        engine = get_research_engine()
        d_enum = ResearchDepth.DEEP if depth.lower() == "deep" else (ResearchDepth.QUICK if depth.lower() == "quick" else ResearchDepth.STANDARD)
        report = engine.conduct_research(topic=topic, depth=d_enum, dry_run=dry_run)
        return report.to_dict()

    def _get_weather_handler(city: str, dry_run: bool = False, detail: str = "current") -> dict[str, Any]:
        from friday.network.realtime import get_realtime_engine
        engine = get_realtime_engine()
        if detail == "openweather" and not dry_run:
            from datetime import datetime, timezone

            from friday.network.openweather import OpenWeatherAdapter
            from friday.network.realtime import CITY_COORDINATES

            latitude, longitude, _ = CITY_COORDINATES[city]
            weather = OpenWeatherAdapter().fetch_current(latitude, longitude)
            if not weather["ok"] or type(weather.get("timestamp")) is not int:
                raise ValueError("No valid OpenWeather observation")
            return dict(city=city, temperature_celsius=weather["temperature_c"],
                        observation=datetime.fromtimestamp(weather["timestamp"], timezone.utc).isoformat(),
                        source_url=weather["source_url"])
        w = engine.get_weather(city=city, dry_run=dry_run, detail=detail)
        return w.to_dict()

    def _get_news_handler(topic: str, limit: int = 5, dry_run: bool = False, provider: str = "") -> dict[str, Any]:
        from friday.network.news import get_news_via_tavily
        from friday.network.newsdata import get_newsdata_provider

        newsdata_provider = get_newsdata_provider()

        if provider == "newsapi" and not dry_run:
            from friday.network.newsapi import NewsAPIAdapter

            result = NewsAPIAdapter().fetch_news(topic, limit=limit)
            if not result["ok"]:
                raise ValueError("NewsAPI unavailable")
            return dict(topic=topic, articles=result["articles"], provider=provider)
        if provider == "newsdata":
            response = newsdata_provider.search(query=topic, limit=limit, dry_run=dry_run)
            return dict(topic=topic, articles=[a.to_dict() for a in response.articles], provider=provider)

        # Check if this is a breaking news request
        is_breaking = any(p in topic.lower() for p in ("breaking news", "live news", "just now", "real.time", "real time"))

        if newsdata_provider.enabled and not is_breaking:
            # Use NewsData.io for general, Indian, regional, technology, sports news
            from friday.network.news import get_news
            res = get_news(topic=topic, limit=limit, dry_run=dry_run)
            # Fall back to Tavily if NewsData.io returns no valid articles
            if not res.articles:
                res = get_news_via_tavily(query=topic, limit=limit, dry_run=dry_run)
                return {
                    "topic": topic,
                    "articles": [a.to_dict() for a in res.articles],
                    "provider": "tavily",
                    "warning": "NewsData.io returned no articles; falling back to Tavily",
                }
            return {
                "topic": topic,
                "articles": [a.to_dict() for a in res.articles],
                "provider": "newsdata",
                "warning": res.warning,
            }
        else:
            # Use Tavily for breaking news or when NewsData.io is disabled
            res = get_news_via_tavily(query=topic, limit=limit, dry_run=dry_run)
            return {
                "topic": topic,
                "articles": [a.to_dict() for a in res.articles],
                "provider": "tavily",
                "warning": res.warning,
            }

    def _find_papers_handler(query: str, limit: int = 5, dry_run: bool = False) -> dict[str, Any]:
        from friday.network.realtime import get_realtime_engine
        engine = get_realtime_engine()
        papers = engine.find_papers(query=query, limit=int(limit), dry_run=dry_run)
        return {"query": query, "papers": [p.to_dict() for p in papers]}

    def _get_exchange_rate_handler(base: str = "USD", target: str = "INR", dry_run: bool = False) -> dict[str, Any]:
        from friday.network.realtime import get_realtime_engine
        engine = get_realtime_engine()
        rate = engine.get_exchange_rate(base=base, target=target, dry_run=dry_run)
        return rate.to_dict()

    def _fact_check_handler(claim: str, dry_run: bool = False) -> dict[str, Any]:
        from friday.network.research import ResearchDepth, get_research_engine
        engine = get_research_engine()
        report = engine.conduct_research(topic=f"Fact check: {claim}", depth=ResearchDepth.QUICK, dry_run=dry_run)
        return {
            "claim": claim,
            "verdict": report.summary,
            "evidence": [e.to_dict() for e in report.evidence],
            "contradictions": report.contradictions,
        }

    reg.register(
        ActionDefinition(
            name="research_topic",
            requires_network=True,
            description="Decompose, search, retrieve multi-source evidence and synthesize research report.",
            risk=RiskTier.READ_ONLY,
            handler=_research_topic_handler,
            required_args=frozenset({"topic"}),
            arg_schema={"topic": str, "depth": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_search", "web_browse"}),
            result_schema={"topic": str, "summary": str, "evidence": list, "contradictions": list, "depth": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_weather",
            requires_network=True,
            description="Retrieve real-time weather and forecast via Open-Meteo API.",
            risk=RiskTier.READ_ONLY,
            handler=_get_weather_handler,
            required_args=frozenset({"city"}),
            arg_schema={"city": str, "dry_run": bool, "detail": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"city": str, "temperature": float, "conditions": str, "forecast": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_news",
            requires_network=True,
            description="Retrieve public real-time news headlines on a topic.",
            risk=RiskTier.READ_ONLY,
            handler=_get_news_handler,
            required_args=frozenset({"topic"}),
            arg_schema={"topic": str, "limit": int, "dry_run": bool, "provider": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"topic": str, "articles": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="find_papers",
            requires_network=True,
            description="Find academic research papers via Crossref or arXiv.",
            risk=RiskTier.READ_ONLY,
            handler=_find_papers_handler,
            required_args=frozenset({"query"}),
            arg_schema={"query": str, "limit": int, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"query": str, "papers": list},
        )
    )
    reg.register(
        ActionDefinition(
            name="get_exchange_rate",
            requires_network=True,
            description="Retrieve current fiat currency exchange rates via Frankfurter API.",
            risk=RiskTier.READ_ONLY,
            handler=_get_exchange_rate_handler,
            required_args=frozenset({"base", "target"}),
            arg_schema={"base": str, "target": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"base": str, "target": str, "rate": float, "timestamp": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="fact_check",
            requires_network=True,
            description="Fact-check a claim against multi-source web evidence and report contradictions.",
            risk=RiskTier.READ_ONLY,
            handler=_fact_check_handler,
            required_args=frozenset({"claim"}),
            arg_schema={"claim": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_search", "web_browse"}),
            result_schema={"claim": str, "verdict": str, "evidence": list, "contradictions": list},
        )
    )

    # ── Milestone 8.4: Controlled Browser Automation Actions ─────────────────
    def _browser_launch_handler(dry_run: bool = False) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.launch(dry_run=dry_run).to_dict()

    def _browser_close_handler() -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.close().to_dict()

    def _browser_navigate_handler(url: str, dry_run: bool = False) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.navigate(url=url, dry_run=dry_run).to_dict()

    def _browser_read_page_handler() -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        text = engine.read_page()
        return {"url": engine.active_tab.url, "title": engine.active_tab.title, "content": text}

    def _browser_click_handler(target: str, dry_run: bool = False) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.click(target_name=target, dry_run=dry_run).to_dict()

    def _browser_type_handler(field: str, text: str, dry_run: bool = False) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.type_text(field_name=field, text=text, dry_run=dry_run).to_dict()

    def _browser_scroll_handler(direction: str = "down", amount: int = 400) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.scroll(direction=direction, amount_px=int(amount)).to_dict()

    def _browser_tabs_handler(action: str = "list", tab_id: int | None = None) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        if action == "new":
            return engine.new_tab().to_dict()
        if action == "close" and tab_id is not None:
            return engine.close_tab(tab_id=int(tab_id)).to_dict()
        if action == "switch" and tab_id is not None:
            return engine.switch_tab(tab_id=int(tab_id)).to_dict()
        return {"tabs": engine.list_tabs(), "active_tab": engine.active_tab_id}

    def _browser_download_handler(url: str, confirmed: bool = False, dry_run: bool = False) -> dict[str, Any]:
        from friday.browser.engine import get_browser_engine
        engine = get_browser_engine()
        return engine.download_file(url=url, confirmed=confirmed, dry_run=dry_run).to_dict()

    reg.register(
        ActionDefinition(
            name="browser_launch",
            description="Launch isolated temporary browser session.",
            risk=RiskTier.LOW,
            handler=_browser_launch_handler,
            required_args=frozenset(),
            arg_schema={"dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"browser_launch"}),
            result_schema={"status": str, "session_id": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_close",
            description="Close browser session and wipe ephemeral profile.",
            risk=RiskTier.LOW,
            handler=_browser_close_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"browser_launch"}),
            result_schema={"status": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_navigate",
            requires_network=True,
            description="Navigate active tab to an authorized public HTTPS URL.",
            risk=RiskTier.READ_ONLY,
            handler=_browser_navigate_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"status": str, "url": str, "title": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_read_page",
            description="Read clean sanitized text from active browser tab.",
            risk=RiskTier.READ_ONLY,
            handler=_browser_read_page_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"url": str, "title": str, "content": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_click",
            description="Click on an accessible element (button, link) in active tab.",
            risk=RiskTier.LOW,
            handler=_browser_click_handler,
            required_args=frozenset({"target"}),
            arg_schema={"target": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"status": str, "target": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_type",
            description="Type non-sensitive text into an accessible form input field.",
            risk=RiskTier.LOW,
            handler=_browser_type_handler,
            required_args=frozenset({"field", "text"}),
            arg_schema={"field": str, "text": str, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"status": str, "field": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_scroll",
            description="Scroll active browser tab up or down.",
            risk=RiskTier.READ_ONLY,
            handler=_browser_scroll_handler,
            required_args=frozenset({"direction"}),
            arg_schema={"direction": str, "amount": int},
            arg_constraints={"direction": lambda v: (v in {"up", "down"}, "Direction must be 'up' or 'down'")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"status": str, "direction": str, "amount_px": int},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_tabs",
            description="Manage browser tabs (list, new, switch, close).",
            risk=RiskTier.READ_ONLY,
            handler=_browser_tabs_handler,
            required_args=frozenset({"action"}),
            arg_schema={"action": str, "tab_id": int},
            arg_constraints={"action": lambda v: (v in {"list", "new", "close", "switch"}, "Invalid tab action")},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse"}),
            result_schema={"tabs": list, "active_tab": int},
        )
    )
    reg.register(
        ActionDefinition(
            name="browser_download",
            description="Download file safely to ~/Desktop/friday_workspace/downloads/ with confirmation.",
            risk=RiskTier.MEDIUM,
            requires_confirmation=True,
            handler=_browser_download_handler,
            required_args=frozenset({"url"}),
            arg_schema={"url": str, "confirmed": bool, "dry_run": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"web_browse", "filesystem_write"}),
            result_schema={"status": str, "file_path": str, "confirmed": bool},
        )
    )

    # ── Milestone 8.5: Plugin Framework Actions ──────────────────────────────
    def _list_plugins_handler() -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        plugins = default_plugin_manager.list_plugins()
        return {"plugins": plugins, "count": len(plugins)}

    def _plugin_info_handler(plugin_id: str) -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        manifest = default_plugin_manager.get_manifest(plugin_id)
        if not manifest:
            raise ValueError(f"Plugin '{plugin_id}' not found.")
        data = manifest.to_dict()
        data["is_enabled"] = default_plugin_manager.is_enabled(plugin_id)
        return data

    def _enable_plugin_handler(plugin_id: str) -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        success = default_plugin_manager.enable_plugin(plugin_id)
        if not success:
            raise ValueError(f"Failed to enable plugin '{plugin_id}'.")
        return {"plugin_id": plugin_id, "enabled": True, "message": f"Plugin '{plugin_id}' enabled."}

    def _disable_plugin_handler(plugin_id: str) -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        success = default_plugin_manager.disable_plugin(plugin_id)
        if not success:
            raise ValueError(f"Failed to disable plugin '{plugin_id}'.")
        return {"plugin_id": plugin_id, "enabled": False, "message": f"Plugin '{plugin_id}' disabled."}

    def _plugin_health_handler(plugin_id: str) -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        res = default_plugin_manager.health_check(plugin_id)
        return {
            "plugin_id": res.plugin_id,
            "state": res.state.value,
            "message": res.message,
            "latency_ms": res.latency_ms,
            "details": res.details,
        }

    def _run_plugin_handler(plugin_id: str, action: str, **kwargs: Any) -> Dict[str, Any]:
        from friday.plugins.builtin import default_plugin_manager
        res = default_plugin_manager.execute_action(plugin_id, action, **kwargs)
        if not res.success:
            raise RuntimeError(res.error or "Plugin action failed.")
        return {
            "plugin_id": res.plugin_id,
            "action": res.action,
            "success": res.success,
            "data": res.data,
            "execution_time_ms": res.execution_time_ms,
        }

    reg.register(
        ActionDefinition(
            name="list_plugins",
            description="List all available Friday plugins and their enabled status.",
            risk=RiskTier.READ_ONLY,
            handler=_list_plugins_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"plugins": list, "count": int},
        )
    )
    reg.register(
        ActionDefinition(
            name="plugin_info",
            description="Inspect detailed manifest, permissions, and metadata of a plugin.",
            risk=RiskTier.READ_ONLY,
            handler=_plugin_info_handler,
            required_args=frozenset({"plugin_id"}),
            arg_schema={"plugin_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"id": str, "name": str, "version": str, "description": str, "permissions": list, "is_enabled": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="enable_plugin",
            description="Enable a registered Friday plugin.",
            risk=RiskTier.LOW,
            handler=_enable_plugin_handler,
            required_args=frozenset({"plugin_id"}),
            arg_schema={"plugin_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"plugin_management"}),
            result_schema={"plugin_id": str, "enabled": bool, "message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="disable_plugin",
            description="Disable a registered Friday plugin and release its resources.",
            risk=RiskTier.LOW,
            handler=_disable_plugin_handler,
            required_args=frozenset({"plugin_id"}),
            arg_schema={"plugin_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"plugin_management"}),
            result_schema={"plugin_id": str, "enabled": bool, "message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="plugin_health",
            description="Run diagnostics and health check for a plugin.",
            risk=RiskTier.READ_ONLY,
            handler=_plugin_health_handler,
            required_args=frozenset({"plugin_id"}),
            arg_schema={"plugin_id": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"plugin_id": str, "state": str, "message": str, "latency_ms": float, "details": dict},
        )
    )
    reg.register(
        ActionDefinition(
            name="run_plugin",
            description="Execute a specific capability action on an enabled plugin.",
            risk=RiskTier.MEDIUM,
            handler=_run_plugin_handler,
            required_args=frozenset({"plugin_id", "action"}),
            arg_schema={"plugin_id": str, "action": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"plugin_execution"}),
            result_schema={"plugin_id": str, "action": str, "success": bool, "data": dict, "execution_time_ms": float},
        )
    )

    # ── Milestone 8.6: Hybrid Online/Offline Intelligence Actions ────────────
    def _inspect_route_handler(query: str) -> dict[str, Any]:
        from friday.core import get_capability_router
        router = get_capability_router()
        decision = router.route(query)
        return decision.to_dict()

    def _preview_capability_handler(query: str) -> dict[str, Any]:
        from friday.core import get_capability_router
        router = get_capability_router()
        decision = router.route(query)
        return {
            "query": decision.raw_query,
            "intent": decision.intent,
            "primary_capability": decision.primary_capability.value,
            "target_handler": decision.target_handler,
            "requires_network": decision.requires_network,
            "mode": decision.mode,
            "authorized": decision.authorized,
            "authorization_reason": decision.authorization_reason,
            "steps": [s.to_dict() for s in decision.plan],
            "fallback_available": decision.fallback_available,
        }

    def _provider_availability_handler() -> dict[str, Any]:
        from friday.network.circuit import get_connectivity_manager
        mgr = get_connectivity_manager()
        return mgr.status_report()

    def _inspect_cache_handler() -> dict[str, Any]:
        from friday.network.cache import get_public_cache
        cache = get_public_cache()
        return {
            "entry_count": cache.size(),
            "entries": cache.inspect(),
        }

    def _clear_cache_handler() -> dict[str, Any]:
        from friday.network.cache import get_public_cache
        cache = get_public_cache()
        cleared = cache.clear()
        return {
            "cleared_count": cleared,
            "status": "success",
        }

    reg.register(
        ActionDefinition(
            name="inspect_route",
            description="Inspect unified router classification, capability choice, and execution plan for a query.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_route_handler,
            required_args=frozenset({"query"}),
            arg_schema={"query": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"query": str, "intent": str, "primary_capability": str, "target_handler": str, "requires_network": bool, "mode": str, "authorized": bool, "authorization_reason": str, "steps": list, "fallback_available": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="preview_capability",
            description="Preview capability execution plan, authorization status, and fallbacks.",
            risk=RiskTier.READ_ONLY,
            handler=_preview_capability_handler,
            required_args=frozenset({"query"}),
            arg_schema={"query": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"query": str, "intent": str, "primary_capability": str, "target_handler": str, "requires_network": bool, "mode": str, "authorized": bool, "authorization_reason": str, "steps": list, "fallback_available": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="provider_availability",
            description="Report on-demand network connectivity and circuit breaker availability status.",
            risk=RiskTier.READ_ONLY,
            handler=_provider_availability_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"providers": dict, "circuit_breakers": dict},
        )
    )
    reg.register(
        ActionDefinition(
            name="inspect_cache",
            description="Inspect active non-sensitive public cache entries, sources, and freshness.",
            risk=RiskTier.READ_ONLY,
            handler=_inspect_cache_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"entry_count": int, "entries": dict},
        )
    )
    reg.register(
        ActionDefinition(
            name="clear_cache",
            description="Clear all non-sensitive public cache entries.",
            risk=RiskTier.LOW,
            handler=_clear_cache_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"cache_management"}),
            result_schema={"cleared_count": int, "status": str},
        )
    )

    def _authorize_workspace_handler(path: str) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        grant = intel.authorize_project(path)
        return {
            "success": True,
            "message": f"Authorized read-only workspace access for '{grant.project_root}'.",
            "project_root": str(grant.project_root),
            "read_only": grant.read_only,
        }

    def _analyze_workspace_handler(path: str, save_report: bool = False) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        summary = intel.analyze_project(path)
        report_path = None
        if save_report:
            report_path = str(intel.save_report(summary))
        return {
            "success": True,
            "message": summary.markdown_report,
            "project_name": summary.analysis.project_name,
            "total_files": summary.analysis.total_files,
            "frameworks": summary.analysis.frameworks,
            "report_path": report_path,
        }

    def _query_workspace_handler(path: str, question: str) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        answer = intel.query_project(path, question)
        return {
            "success": True,
            "message": answer,
        }

    def _list_workspaces_handler() -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        grants = intel.authorizer.list_authorized()
        roots = [str(g.project_root) for g in grants]
        return {
            "success": True,
            "message": "Authorized workspaces: " + (", ".join(roots) if roots else "none"),
            "workspaces": roots,
        }

    reg.register(
        ActionDefinition(
            name="authorize_workspace",
            description="Explicitly authorize scoped read-only access to a developer project directory.",
            risk=RiskTier.LOW,
            handler=_authorize_workspace_handler,
            required_args=frozenset({"path"}),
            arg_schema={"path": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_authorization"}),
            result_schema={"success": bool, "message": str, "project_root": str, "read_only": bool},
        )
    )
    reg.register(
        ActionDefinition(
            name="analyze_workspace",
            description="Analyze an authorized developer workspace (languages, frameworks, dependencies, entrypoints).",
            risk=RiskTier.READ_ONLY,
            handler=_analyze_workspace_handler,
            required_args=frozenset({"path"}),
            arg_schema={"path": str, "save_report": bool},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "message": str, "project_name": str, "total_files": int, "frameworks": list, "report_path": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="query_workspace",
            description="Answer a natural-language developer question about an authorized workspace.",
            risk=RiskTier.READ_ONLY,
            handler=_query_workspace_handler,
            required_args=frozenset({"path", "question"}),
            arg_schema={"path": str, "question": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "message": str},
        )
    )
    reg.register(
        ActionDefinition(
            name="list_workspaces",
            description="List currently authorized read-only developer workspaces.",
            risk=RiskTier.READ_ONLY,
            handler=_list_workspaces_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "message": str, "workspaces": list},
        )
    )

    def _analyze_code_handler(path: str) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        ca = intel.analyze_code(path)
        return {
            "success": True,
            "message": intel.format_code_summary(ca),
            "analyzed_files": len(ca.files),
            "symbols": sum(len(f.symbols) for f in ca.files.values()),
            "diagnostics": len(ca.diagnostics),
        }

    def _search_code_handler(path: str, query: str) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        hits = intel.search_code(path, query)
        return {
            "success": True,
            "message": "\n".join(hits) if hits else "No matching symbols or diagnostics found.",
            "hits": hits,
        }

    reg.register(
        ActionDefinition(
            name="analyze_code",
            description="Run static & AST code analysis on an authorized developer workspace.",
            risk=RiskTier.READ_ONLY,
            handler=_analyze_code_handler,
            required_args=frozenset({"path"}),
            arg_schema={"path": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "message": str, "analyzed_files": int, "symbols": int, "diagnostics": int},
        )
    )
    reg.register(
        ActionDefinition(
            name="search_code",
            description="Search symbols and diagnostics in an authorized developer workspace.",
            risk=RiskTier.READ_ONLY,
            handler=_search_code_handler,
            required_args=frozenset({"path", "query"}),
            arg_schema={"path": str, "query": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "message": str, "hits": list},
        )
    )

    def _debug_error_handler(error_log: str, path: str | None = None) -> dict[str, Any]:
        from friday.workspace.intelligence import get_workspace_intelligence

        intel = get_workspace_intelligence()
        report = intel.debug_error(error_log, project_path=path)
        return {
            "success": True,
            "message": report.markdown_report,
            "category": report.error_category,
            "exception_type": report.exception_type,
            "causes": len(report.causes),
        }

    reg.register(
        ActionDefinition(
            name="debug_error",
            description="Analyze a terminal, CI, or compiler error log in read-only mode.",
            risk=RiskTier.READ_ONLY,
            handler=_debug_error_handler,
            required_args=frozenset({"error_log"}),
            arg_schema={"error_log": str, "path": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "message": str, "category": str, "exception_type": str, "causes": int},
        )
    )

    def _propose_code_edit_handler(target_path: str, proposed_content: str, language: str = "Python") -> dict[str, Any]:
        from friday.workspace.code_editor import create_edit_proposal

        prop = create_edit_proposal(target_path, proposed_content, language=language)
        return {
            "success": True,
            "proposal_id": prop.proposal_id,
            "syntax_valid": prop.syntax_valid,
            "syntax_error": prop.syntax_error,
            "message": prop.unified_diff or "No diff (new or identical file).",
        }

    reg.register(
        ActionDefinition(
            name="propose_code_edit",
            description="Generate a previewable unified-diff edit proposal without modifying files.",
            risk=RiskTier.READ_ONLY,
            handler=_propose_code_edit_handler,
            required_args=frozenset({"target_path", "proposed_content"}),
            arg_schema={"target_path": str, "proposed_content": str, "language": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "proposal_id": str, "syntax_valid": bool, "syntax_error": str, "message": str},
        )
    )

    def _git_status_workspace_handler(path: str) -> dict[str, Any]:
        from friday.workspace.git_github import inspect_git_status, suggest_commit_message

        st = inspect_git_status(path)
        suggestion = suggest_commit_message(path)
        return {
            "success": True,
            "branch": st.branch,
            "is_clean": st.is_clean,
            "staged": st.staged,
            "unstaged": st.unstaged,
            "untracked": st.untracked,
            "conflicts": st.conflicts,
            "suggested_commit": suggestion,
            "message": f"Branch '{st.branch}' ({'clean' if st.is_clean else 'dirty'}). Suggested commit: {suggestion}",
        }

    reg.register(
        ActionDefinition(
            name="git_status_workspace",
            description="Inspect Git status, branch, conflicts, and suggested commit message (read-only).",
            risk=RiskTier.READ_ONLY,
            handler=_git_status_workspace_handler,
            required_args=frozenset({"path"}),
            arg_schema={"path": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "branch": str, "is_clean": bool, "staged": list, "unstaged": list, "untracked": list, "conflicts": list, "suggested_commit": str, "message": str},
        )
    )

    def _plan_dev_workflow_handler(workflow_name: str, path: str = ".") -> dict[str, Any]:
        from friday.workspace.terminal_runner import plan_dev_workflow

        plan = plan_dev_workflow(workflow_name, path)
        return {
            "success": True,
            **plan,
            "message": f"Workflow '{workflow_name}' ({plan['mode']}): " + " -> ".join(plan["steps"]),
        }

    reg.register(
        ActionDefinition(
            name="plan_dev_workflow",
            description="Plan a safe development workflow (read-only suggestion for external projects).",
            risk=RiskTier.READ_ONLY,
            handler=_plan_dev_workflow_handler,
            required_args=frozenset({"workflow_name"}),
            arg_schema={"workflow_name": str, "path": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset({"workspace_read"}),
            result_schema={"success": bool, "mode": str, "steps": list, "message": str},
        )
    )

    def _proactive_status_handler() -> dict[str, Any]:
        from friday.proactive.manager import ProactiveManager

        mgr = ProactiveManager()
        pending = mgr.store.list_tasks()
        return {
            "success": True,
            "enabled": mgr.enabled,
            "paused": mgr.paused,
            "emergency_stopped": mgr.emergency_stopped,
            "total_tasks": len(pending),
            "message": f"Proactive Intelligence: enabled={mgr.enabled}, paused={mgr.paused}, tasks={len(pending)}",
        }

    reg.register(
        ActionDefinition(
            name="proactive_status",
            description="Inspect Proactive Intelligence status and stored task count (read-only).",
            risk=RiskTier.READ_ONLY,
            handler=_proactive_status_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "enabled": bool, "paused": bool, "emergency_stopped": bool, "total_tasks": int, "message": str},
        )
    )

    def _parse_reminder_handler(text: str, timezone_name: str = "UTC") -> dict[str, Any]:
        from friday.proactive.reminders import parse_schedule_text

        parsed = parse_schedule_text(text, timezone_name=timezone_name)
        return {
            "success": True,
            "ambiguous": parsed.ambiguous,
            "run_at_iso": parsed.run_at_iso,
            "timezone": parsed.timezone_name,
            "recurrence": parsed.recurrence.value,
            "clarification_prompt": parsed.clarification_prompt,
            "message": (
                parsed.clarification_prompt
                if parsed.ambiguous
                else f"Scheduled for {parsed.run_at_iso} ({parsed.timezone_name}, recurrence={parsed.recurrence.value})"
            ),
        }

    reg.register(
        ActionDefinition(
            name="parse_reminder",
            description="Parse natural-language EN/HI/Hinglish reminder schedule (read-only preview).",
            risk=RiskTier.READ_ONLY,
            handler=_parse_reminder_handler,
            required_args=frozenset({"text"}),
            arg_schema={"text": str, "timezone_name": str},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "ambiguous": bool, "run_at_iso": str, "timezone": str, "recurrence": str, "clarification_prompt": str, "message": str},
        )
    )

    def _context_suggestions_status_handler() -> dict[str, Any]:
        from friday.proactive.context_engine import ContextEngine

        eng = ContextEngine()
        return {
            "success": True,
            "enabled": eng.enabled,
            "advisory_only": True,
            "message": f"Contextual Suggestions: enabled={eng.enabled}, advisory_only=True",
        }

    reg.register(
        ActionDefinition(
            name="context_suggestions_status",
            description="Check Contextual Awareness & Suggestions status (disabled by default, advisory-only).",
            risk=RiskTier.READ_ONLY,
            handler=_context_suggestions_status_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "enabled": bool, "advisory_only": bool, "message": str},
        )
    )

    def _list_routines_handler() -> dict[str, Any]:
        from friday.proactive.routines import BUILTIN_ROUTINE_TEMPLATES

        names = sorted(BUILTIN_ROUTINE_TEMPLATES.keys())
        return {
            "success": True,
            "templates": names,
            "message": "Built-in routine templates: " + ", ".join(names),
        }

    reg.register(
        ActionDefinition(
            name="list_routines",
            description="List built-in personalized routine templates (read-only).",
            risk=RiskTier.READ_ONLY,
            handler=_list_routines_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "templates": list, "message": str},
        )
    )

    def _background_service_status_handler() -> dict[str, Any]:
        return {
            "success": True,
            "enabled": False,
            "message": "Background Scheduler Service: disabled by default (user-level LaunchAgent).",
        }

    reg.register(
        ActionDefinition(
            name="background_service_status",
            description="Check Background Scheduler Service status (disabled by default, user-level).",
            risk=RiskTier.READ_ONLY,
            handler=_background_service_status_handler,
            required_args=frozenset(),
            arg_schema={},
            platform_requirements=frozenset({"macos"}),
            simulation_supported=True,
            required_permissions=frozenset(),
            result_schema={"success": bool, "enabled": bool, "message": str},
        )
    )

    return reg


default_registry = create_default_registry()
