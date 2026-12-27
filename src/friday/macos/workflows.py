"""Bounded workflow review and execution through the existing action registry."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from secrets import token_hex
from typing import Any

from friday.logger import get_logger
from friday.security.privacy_guard import references_protected_location

logger = get_logger("WorkflowEngine")


class WorkflowStatus(str, Enum):
    IDLE = "IDLE"
    PLANNED = "PLANNED"
    AWAITING_AUTHORIZATION = "AWAITING_AUTHORIZATION"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    STOPPED = "STOPPED"
    CANCELLED = "CANCELLED"
    ROLLED_BACK = "ROLLED_BACK"
    UNVERIFIED = "UNVERIFIED"


@dataclass
class WorkflowStep:
    id: str
    action: str
    args: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    depends_on: list[str] = field(default_factory=list)
    target: str = ""
    risk: str = ""
    expected_outcome: str = ""
    confirmation_required: bool = True
    failure_behavior: str = "Stop dependent steps and preserve receipts."
    retry_count: int = 0  # max 2 bounded retries
    timeout_s: float = 10.0
    reversible: bool = False
    rollback_action: str | None = None
    rollback_args: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowDefinition:
    id: str
    name: str
    description: str
    steps: list[WorkflowStep]
    timeout_s: float = 60.0
    author: str = "system"  # 'system' or 'user'
    is_builtin: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "timeout_s": self.timeout_s,
            "author": self.author,
            "is_builtin": self.is_builtin,
            "steps": [asdict(step) for step in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowDefinition:
        steps = []
        for s in data.get("steps", []):
            steps.append(
                WorkflowStep(
                    id=s.get("id", f"step_{len(steps)+1}"),
                    action=s.get("action", ""),
                    args=s.get("args", {}),
                    description=s.get("description", ""),
                    depends_on=s.get("depends_on", []),
                    target=s.get("target", ""),
                    risk=s.get("risk", ""),
                    expected_outcome=s.get("expected_outcome", ""),
                    confirmation_required=bool(s.get("confirmation_required", True)),
                    failure_behavior=s.get("failure_behavior", "Stop dependent steps and preserve receipts."),
                    retry_count=min(2, max(0, int(s.get("retry_count", 0)))),
                    timeout_s=float(s.get("timeout_s", 10.0)),
                    reversible=bool(s.get("reversible", False)),
                    rollback_action=s.get("rollback_action"),
                    rollback_args=s.get("rollback_args", {}),
                )
            )
        return cls(
            id=data.get("id", "custom_workflow"),
            name=data.get("name", "Custom Workflow"),
            description=data.get("description", ""),
            steps=steps,
            timeout_s=float(data.get("timeout_s", 60.0)),
            author=data.get("author", "user"),
            is_builtin=bool(data.get("is_builtin", False)),
        )


@dataclass
class WorkflowExecutionResult:
    workflow_id: str
    status: WorkflowStatus
    total_steps: int
    executed_steps: int
    successful_steps: int
    failed_steps: int
    duration_s: float
    step_results: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    rolled_back: bool = False
    message: str = ""


# Global cancellation flag and lock for live workflows
_CANCELLATION_REQUESTED = False
_ACTIVE_WORKFLOW_LOCK = threading.Lock()
_ACTIVE_WORKFLOW_NAME: str | None = None


def _control_dir() -> Path:
    override = os.environ.get("FRIDAY_WORKFLOW_CONTROL_DIR")
    if override:
        return Path(override)
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return Path(tempfile.gettempdir()) / f"friday_workflow_control_{uid}"


def _open_secure_control_dir(*, create: bool) -> int | None:
    """Open the workflow control directory safely without following symlinks."""
    ctrl = _control_dir()
    if create:
        os.makedirs(ctrl, mode=0o700, exist_ok=True)
    elif not ctrl.exists():
        return None
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        dir_fd = os.open(ctrl, flags)
    except OSError:
        return None
    try:
        info = os.fstat(dir_fd)
        if not stat.S_ISDIR(info.st_mode):
            os.close(dir_fd)
            return None
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            os.close(dir_fd)
            return None
        if (info.st_mode & 0o077) != 0:
            os.fchmod(dir_fd, 0o700)
        return dir_fd
    except OSError:
        os.close(dir_fd)
        return None


def _write_control_file(dir_fd: int, name: str, payload: str) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(name, flags, 0o600, dir_fd=dir_fd)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload)


def _read_control_file(dir_fd: int, name: str) -> str | None:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except OSError:
        return None
    with os.fdopen(fd, "r", encoding="utf-8") as handle:
        return handle.read(512)


def _unlink_control_file(dir_fd: int, name: str) -> None:
    try:
        os.unlink(name, dir_fd=dir_fd)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def _pid_alive(pid: int) -> bool:
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _write_active_marker() -> None:
    dir_fd = _open_secure_control_dir(create=True)
    if dir_fd is None:
        return
    try:
        _unlink_control_file(dir_fd, "stop.signal")
        _write_control_file(dir_fd, "active.json", json.dumps({"pid": os.getpid()}))
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _clear_active_marker() -> None:
    dir_fd = _open_secure_control_dir(create=False)
    if dir_fd is None:
        return
    try:
        raw = _read_control_file(dir_fd, "active.json")
        if raw is not None:
            data = json.loads(raw)
            if data.get("pid") == os.getpid():
                _unlink_control_file(dir_fd, "active.json")
                _unlink_control_file(dir_fd, "stop.signal")
    except (OSError, ValueError):
        pass
    finally:
        os.close(dir_fd)


def request_workflow_stop() -> dict[str, Any]:
    """Request a stop after the current action returns (same-process or cross-process)."""
    global _CANCELLATION_REQUESTED, _ACTIVE_WORKFLOW_NAME
    with _ACTIVE_WORKFLOW_LOCK:
        if _ACTIVE_WORKFLOW_NAME:
            _CANCELLATION_REQUESTED = True
            name = _ACTIVE_WORKFLOW_NAME
            logger.info(f"Cancellation requested for workflow '{name}'.")
            dir_fd = _open_secure_control_dir(create=True)
            if dir_fd is not None:
                try:
                    _write_control_file(dir_fd, "stop.signal", "1")
                except OSError:
                    pass
                finally:
                    os.close(dir_fd)
            return {"status": "stopping", "message": "Stop signal sent to the active workflow. Remaining steps will not run."}
        # Check for an active workflow in another FRIDAY CLI process
        dir_fd = _open_secure_control_dir(create=False)
        if dir_fd is not None:
            try:
                raw = _read_control_file(dir_fd, "active.json")
                if raw is not None:
                    data = json.loads(raw)
                    pid = data.get("pid")
                    if _pid_alive(pid):
                        _write_control_file(dir_fd, "stop.signal", "1")
                        logger.info("Cross-process workflow cancellation requested for PID %s.", pid)
                        return {"status": "stopping", "message": "Stop signal sent to the active workflow. Remaining steps will not run."}
                    _unlink_control_file(dir_fd, "active.json")
                    _unlink_control_file(dir_fd, "stop.signal")
            except (OSError, ValueError):
                pass
            finally:
                os.close(dir_fd)
        return {"status": "idle", "message": "No workflow is currently running."}


def is_stop_requested() -> bool:
    global _CANCELLATION_REQUESTED
    if _CANCELLATION_REQUESTED:
        return True
    if not _ACTIVE_WORKFLOW_NAME:
        return False
    dir_fd = _open_secure_control_dir(create=False)
    if dir_fd is None:
        return False
    try:
        return _read_control_file(dir_fd, "stop.signal") is not None
    except OSError:
        return False
    finally:
        os.close(dir_fd)


# ── Built-in Workflows Definitions ───────────────────────────────────────────


def get_builtin_workflows() -> dict[str, WorkflowDefinition]:
    """Returns catalog of built-in predefined desktop workflows."""
    return {
        "developer_mode": WorkflowDefinition(
            id="developer_mode",
            name="Developer Mode",
            description="Launches developer tools, snaps code editor, sets dark mode, and configures volume.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="set_dark",
                    action="set_appearance",
                    args={"dark_mode": True},
                    description="Switch system appearance to Dark Mode",
                    reversible=True,
                    rollback_action="set_appearance",
                    rollback_args={"dark_mode": False},
                ),
                WorkflowStep(
                    id="set_dev_volume",
                    action="set_volume",
                    args={"level": 20},
                    description="Set low focused volume",
                    reversible=True,
                    rollback_action="set_volume",
                    rollback_args={"level": 50},
                ),
                WorkflowStep(
                    id="launch_terminal",
                    action="launch_app",
                    args={"app_name": "Terminal"},
                    description="Launch macOS Terminal",
                    reversible=False,
                ),
                WorkflowStep(
                    id="snap_terminal",
                    action="position_window",
                    args={"app_name": "Terminal", "position": "left_half"},
                    description="Snap Terminal to left half of display",
                    depends_on=["launch_terminal"],
                ),
            ],
        ),
        "study_mode": WorkflowDefinition(
            id="study_mode",
            name="Study Mode",
            description="Enables Do Not Disturb focus mode, sets mute, and minimizes distractions.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="enable_focus",
                    action="toggle_focus_mode",
                    args={},
                    description="Enable Focus / Do Not Disturb",
                    reversible=True,
                    rollback_action="toggle_focus_mode",
                    rollback_args={},
                ),
                WorkflowStep(
                    id="mute_audio",
                    action="set_mute",
                    args={"mute": True},
                    description="Mute system audio",
                    reversible=True,
                    rollback_action="set_mute",
                    rollback_args={"mute": False},
                ),
            ],
        ),
        "system_health_check": WorkflowDefinition(
            id="system_health_check",
            name="System Health Check",
            description="Inspects battery, thermals, hardware metrics, and generates a markdown health report in friday_workspace/reports/.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="check_battery",
                    action="get_battery",
                    args={},
                    description="Query battery and charging status",
                ),
                WorkflowStep(
                    id="check_thermal",
                    action="get_thermal",
                    args={},
                    description="Check thermal state and throttling",
                ),
                WorkflowStep(
                    id="check_hw",
                    action="get_hardware_metrics",
                    args={},
                    description="Sample CPU, RAM, and Disk utilization",
                ),
                WorkflowStep(
                    id="generate_report",
                    action="generate_health_report",
                    args={"output_filename": "system_health_report.md"},
                    description="Generate system health report file",
                    depends_on=["check_hw"],
                ),
            ],
        ),
        "python_project_setup": WorkflowDefinition(
            id="python_project_setup",
            name="Python Project Setup",
            description="Creates a structured Python workspace inside ~/Desktop/friday_workspace/projects/ with starter files.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="init_project_dir",
                    action="setup_project_workspace",
                    args={"project_name": "friday_prototype"},
                    description="Initialize project directory structure and files in workspace",
                    reversible=True,
                    rollback_action="cleanup_project_workspace",
                    rollback_args={"project_name": "friday_prototype"},
                ),
                WorkflowStep(
                    id="check_metrics",
                    action="get_hardware_metrics",
                    args={},
                    description="Verify environment hardware resources",
                ),
            ],
        ),
        "morning_routine": WorkflowDefinition(
            id="morning_routine",
            name="Morning Routine",
            description="Sets light mode, restores daytime volume, checks battery, and checks system appearance.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="morning_appearance",
                    action="set_appearance",
                    args={"dark_mode": False},
                    description="Switch to Light Mode for daytime work",
                    reversible=True,
                    rollback_action="set_appearance",
                    rollback_args={"dark_mode": True},
                ),
                WorkflowStep(
                    id="morning_volume",
                    action="set_volume",
                    args={"level": 45},
                    description="Set daytime audio volume to 45%",
                ),
                WorkflowStep(
                    id="unmute_audio",
                    action="set_mute",
                    args={"mute": False},
                    description="Unmute audio output",
                ),
                WorkflowStep(
                    id="battery_brief",
                    action="get_battery",
                    args={},
                    description="Inspect morning battery levels",
                ),
            ],
        ),
        "night_mode": WorkflowDefinition(
            id="night_mode",
            name="Night Mode",
            description="Enables dark mode, dims volume, and activates Do Not Disturb focus mode.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="night_dark",
                    action="set_appearance",
                    args={"dark_mode": True},
                    description="Switch to Dark Mode",
                    reversible=True,
                    rollback_action="set_appearance",
                    rollback_args={"dark_mode": False},
                ),
                WorkflowStep(
                    id="night_volume",
                    action="set_volume",
                    args={"level": 15},
                    description="Lower audio volume to 15%",
                ),
                WorkflowStep(
                    id="night_focus",
                    action="toggle_focus_mode",
                    args={},
                    description="Enable Focus / Do Not Disturb",
                ),
            ],
        ),
        "focus_mode": WorkflowDefinition(
            id="focus_mode",
            name="Focus Mode",
            description="Turns on Do Not Disturb and mutes audio.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="focus_toggle",
                    action="toggle_focus_mode",
                    args={},
                    description="Toggle Do Not Disturb mode",
                ),
                WorkflowStep(
                    id="focus_mute",
                    action="set_mute",
                    args={"mute": True},
                    description="Mute background audio notifications",
                ),
            ],
        ),
        "workspace_organization": WorkflowDefinition(
            id="workspace_organization",
            name="Workspace Organization",
            description="Inspects and ensures standard subdirectories exist within ~/Desktop/friday_workspace/.",
            is_builtin=True,
            author="system",
            steps=[
                WorkflowStep(
                    id="organize_dirs",
                    action="organize_workspace_structure",
                    args={},
                    description="Ensure standard subfolders (reports, workflows, projects, exports) exist",
                ),
            ],
        ),
    }


# Persisted definitions are declarative and remain subordinate to the live
# action registry. Saving never grants execution authorization.
def _custom_workflows_dir(*, create: bool = False) -> Path | None:
    from friday.security.privacy_guard import WORKSPACE_ROOT

    root = Path(WORKSPACE_ROOT).expanduser().resolve(strict=False)
    candidate = root / "workflows"
    if references_protected_location(candidate):
        return None
    if create:
        try:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            candidate.mkdir(mode=0o700, exist_ok=True)
        except OSError:
            return None
    if not candidate.is_dir():
        return None
    try:
        mode = stat.S_IMODE(candidate.stat().st_mode)
        if candidate.is_symlink() or mode & 0o022:
            return None
    except OSError:
        return None
    return candidate


def list_custom_workflows() -> list[WorkflowDefinition]:
    directory = _custom_workflows_dir()
    if directory is None:
        return []
    workflows: list[WorkflowDefinition] = []
    try:
        entries = sorted(directory.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    for path in entries:
        if path.suffix != ".json" or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", path.stem):
            continue
        try:
            if path.is_symlink() or path.stat().st_nlink != 1:
                continue
            with path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            workflow = WorkflowDefinition.from_dict(data)
            if workflow.id != path.stem:
                continue
            steps = [asdict(step) for step in workflow.steps]
            if not WorkflowEngine()._validate(steps, dry_run=True):
                continue
            workflows.append(workflow)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return workflows


def get_workflow_by_id(wf_id: str) -> WorkflowDefinition | None:
    if type(wf_id) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", wf_id):
        return None
    builtin = get_builtin_workflows().get(wf_id)
    if builtin is not None:
        return builtin
    for workflow in list_custom_workflows():
        if workflow.id == wf_id:
            return workflow
    return None


def save_custom_workflow(wf_def: WorkflowDefinition) -> dict[str, Any]:
    if not isinstance(wf_def, WorkflowDefinition) or wf_def.is_builtin:
        return {"error": "Only validated user-owned declarative workflows can be saved."}
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", wf_def.id):
        return {"error": "The workflow ID is invalid."}
    if references_protected_location(wf_def.name) or references_protected_location(wf_def.description):
        return {"error": "Protected locations are permanently denied."}
    steps = [asdict(step) for step in wf_def.steps]
    try:
        WorkflowEngine()._validate(steps, dry_run=True)
    except (OSError, ValueError, TypeError):
        return {"error": "The workflow definition failed validation."}
    directory = _custom_workflows_dir(create=True)
    if directory is None:
        return {"error": "The authorized workflow directory is unavailable."}
    path = directory / f"{wf_def.id}.json"
    if path.exists():
        try:
            if path.is_symlink() or path.stat().st_nlink != 1:
                return {"error": "A link cannot replace a saved workflow."}
        except OSError:
            return {"error": "The saved workflow path failed the safety check."}
    payload = json.dumps(wf_def.to_dict(), ensure_ascii=False, allow_nan=False, sort_keys=True)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
    except (OSError, TypeError, ValueError):
        return {"error": "The workflow could not be saved safely."}
    return {"status": "SAVED", "workflow_id": wf_def.id, "authorized": False}


def delete_custom_workflow(wf_id: str) -> dict[str, Any]:
    if type(wf_id) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", wf_id):
        return {"error": "The workflow ID is invalid."}
    directory = _custom_workflows_dir()
    if directory is None:
        return {"error": "The authorized workflow directory is unavailable."}
    path = directory / f"{wf_id}.json"
    try:
        if path.is_symlink() or path.stat().st_nlink != 1:
            return {"error": "The saved workflow failed the safety check."}
        path.unlink()
    except FileNotFoundError:
        return {"error": "The saved workflow was not found."}
    except OSError:
        return {"error": "The saved workflow could not be deleted safely."}
    return {"status": "DELETED", "workflow_id": wf_id}


MAX_STEPS = 5
MAX_REVIEW_SECONDS = 45
MAX_WORKFLOW_SECONDS = 30
STEP_SECONDS = {
    "launch_app": 8,
    "switch_app": 3,
    "set_volume": 9,
    "get_volume": 3,
    "workspace_mkdir": 2,
    "get_battery": 3,
    "position_window": 4,
    "set_appearance": 4,
    "get_hardware_metrics": 3,
    "workspace_organize_preview": 4,
    "generate_health_report": 5,
}
ACTIONS = frozenset(STEP_SECONDS)
READS = frozenset({"get_volume", "get_battery"})
EXPECTED = {
    "launch_app": "The requested bundle reports running.",
    "switch_app": "The target application reports activated.",
    "set_volume": "The requested output volume is read back.",
    "get_volume": "Current output volume is a valid percentage.",
    "workspace_mkdir": "A new directory exists at the requested workspace path.",
    "get_battery": "Current battery percentage is a valid reading.",
    "position_window": "The target window reports positioned.",
    "set_appearance": "System appearance is updated.",
    "get_hardware_metrics": "Current hardware metrics are reported.",
    "workspace_organize_preview": "Workspace organization preview is generated.",
    "generate_health_report": "Health report is saved inside the workspace.",
}


class WorkflowEngine:
    def __init__(self, registry: Any = None):
        self._registry = registry
        self._plans: dict[str, tuple] = {}
        self._review_lock = threading.Lock()
        self._active_progress: dict[str, Any] | None = None
        self._last_execution: dict[str, Any] | None = None
        self._consumed_approvals: set[str] = set()
        self._expired_approvals: set[str] = set()

    @property
    def registry(self):
        if self._registry is None:
            from friday.macos.registry import default_registry
            self._registry = default_registry
        return self._registry

    def propose(
        self,
        objective: str,
        steps: list,
        *,
        dry_run: bool = False,
        replace_token: str | None = None,
        session_key: str = "",
    ) -> dict:
        """Treat textual or structured proposals as untrusted until reviewed."""
        if replace_token is not None:
            with self._review_lock:
                self._plans.pop(replace_token, None)
        if type(objective) is not str or not 1 <= len(objective) <= 400 or not objective.isprintable():
            return {"error": "Supply a concise workflow objective."}
        if references_protected_location(objective):
            return {"error": "Protected locations are permanently denied."}
        if type(steps) is not list or not 1 <= len(steps) <= MAX_STEPS:
            return {"error": f"Provide one to {MAX_STEPS} ordered steps."}
        try:
            canonical = json.dumps(steps, ensure_ascii=False, allow_nan=False)
            if len(canonical) > 4000:
                raise ValueError("Workflow exceeds the argument size limit.")
            metadata = self._validate(json.loads(canonical), dry_run=dry_run)
        except (ValueError, TypeError, OSError, RecursionError) as exc:
            return {"error": str(exc) if type(exc) in {ValueError, FileExistsError} else "Workflow validation failed."}
        token = token_hex(12)
        with self._review_lock:
            now = time.monotonic()
            self._plans = {k: plan for k, plan in self._plans.items() if plan[3] > now}
            if len(self._plans) >= 20:
                return {"error": "Too many plans are awaiting review."}
            approval_hash = hashlib.sha256(
                json.dumps(
                    {"objective": objective, "steps": json.loads(canonical), "dry_run": dry_run, "session": session_key},
                    sort_keys=True,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            self._plans[token] = (
                objective,
                canonical,
                metadata,
                now + MAX_REVIEW_SECONDS,
                dry_run,
                session_key,
                approval_hash,
            )
        return self._preview(token, objective, canonical, metadata, dry_run)

    def _validate(self, steps: list, *, dry_run: bool) -> list[tuple]:
        from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES
        from friday.sandbox.workspace_io import review_new_directory

        reviewed = {}
        resources = set()
        metadata = []
        for step in steps:
            required_keys = {"id", "action", "args", "depends_on"}
            optional_keys = {
                "reversible", "rollback_action", "rollback_args", "description", "target",
                "risk", "expected_outcome", "confirmation_required", "failure_behavior",
                "retry_count", "timeout_s",
            }
            if type(step) is not dict or not required_keys.issubset(step) or not set(step).issubset(required_keys | optional_keys):
                raise ValueError("Each step needs an ID, an action, arguments and dependencies.")
            if step.get("rollback_action") is not None and step["rollback_action"] not in ACTIONS:
                raise ValueError("Rollback action is unavailable in reviewed workflows.")
            step_id, action, args, dependencies = (step[key] for key in ("id", "action", "args", "depends_on"))
            if type(step_id) is not str or not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", step_id) or step_id in reviewed:
                raise ValueError("Workflow step IDs must be unique and valid.")
            if type(action) is not str or action not in ACTIONS:
                raise ValueError("An action is unavailable in reviewed workflows.")
            if type(dependencies) is not list or any(type(dep) is not str or dep not in reviewed for dep in dependencies):
                raise ValueError("Dependencies must refer to earlier steps.")
            if len(set(dependencies)) != len(dependencies) or type(args) is not dict:
                raise ValueError("Invalid dependencies or arguments.")
            if any(references_protected_location(value) for value in args.values() if type(value) is str):
                raise ValueError("Protected locations are permanently denied.")
            definition = self.registry.get(action)
            if (
                definition is None or definition.requires_confirmation or definition.requires_network
                or definition.risk.value not in {"READ_ONLY", "LOW", "MEDIUM"}
            ):
                raise ValueError("The action's current policy is incompatible with a workflow.")
            schema_args = dict(args)
            if action == "set_volume" and type(args.get("level")) is dict:
                reference = args["level"]
                if (
                    set(reference) != {"step", "field"} or reference["field"] != "volume"
                    or type(reference["step"]) is not str or reference["step"] not in dependencies
                    or reviewed.get(reference["step"]) != "get_volume"
                ):
                    raise ValueError("Only a dependent get_volume result may provide a volume level.")
                schema_args["level"] = 0
            if action == "generate_health_report":
                filename = args.get("output_filename")
                if (
                    set(args) != {"output_filename"}
                    or type(filename) is not str
                    or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", filename)
                    or filename.endswith("/")
                ):
                    raise ValueError("Specify a safe health report filename.")
            bound = None
            if action == "launch_app":
                if set(args) != {"bundle_id"} or type(args.get("bundle_id")) is not str:
                    raise ValueError("Specify an exact supported application.")
                from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES, resolve_application
                bundle = args["bundle_id"]
                canonical = WORKFLOW_APP_BUNDLES.get(bundle)
                if canonical:
                    schema_args["app_name"] = canonical
                else:
                    resolution = resolve_application(bundle)
                    if resolution.status != "resolved" or not resolution.resolved or not resolution.candidates:
                        raise ValueError("Specify an exact installed, unambiguous application.")
                    candidate = resolution.candidates[0]
                    if not candidate.bundle_id or candidate.bundle_id.casefold() != bundle.casefold():
                        raise ValueError("The application bundle identity could not be verified.")
                    canonical = candidate.name
                    schema_args["app_name"] = canonical
                bound = (bundle, canonical)
                resource = ("app", args["bundle_id"])
            elif action == "workspace_mkdir":
                if not {"path"}.issubset(args) or not set(args).issubset({"path", "exist_ok"}) or type(args["path"]) is not str:
                    raise ValueError("Specify an exact new workspace folder.")
                if "exist_ok" in args and type(args["exist_ok"]) is not bool:
                    raise ValueError("Specify an exact new workspace folder.")
                bound = review_new_directory(args["path"], simulated=dry_run, exist_ok=bool(args.get("exist_ok", False)))
                resource = ("directory", unicodedata.normalize("NFKC", args["path"]).casefold())
            elif action == "set_volume":
                resource = ("volume",)
            elif action == "set_appearance":
                resource = ("appearance",)
            elif action == "switch_app":
                target_app = args.get("app_name")
                if not isinstance(target_app, str) or target_app not in set(WORKFLOW_APP_BUNDLES.values()):
                    raise ValueError("Specify a supported workflow application to switch to.")
                resource = ("focus", target_app)
            elif action == "position_window":
                target_app = args.get("app_name") or "frontmost"
                if args.get("app_name") is not None:
                    from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES, resolve_application
                    requested = args["app_name"]
                    canonical = next(
                        (name for bundle, name in WORKFLOW_APP_BUNDLES.items() if name.casefold() == requested.casefold()),
                        None,
                    )
                    if canonical is None:
                        resolution = resolve_application(requested)
                        if resolution.status != "resolved" or not resolution.resolved or not resolution.candidates:
                            raise ValueError("Specify an exact installed, unambiguous workflow window target.")
                        canonical = resolution.candidates[0].name
                    args["app_name"] = canonical
                    target_app = canonical
                resource = ("window", target_app)
            else:
                resource = None
            if resource is not None:
                if resource in resources:
                    raise ValueError("Multiple steps change the same target.")
                resources.add(resource)
            valid, _ = definition.validate_args(schema_args)
            if not valid:
                raise ValueError("A workflow step has invalid or missing arguments.")
            reviewed[step_id] = action
            metadata.append((definition.risk.value, tuple(sorted(definition.required_permissions)), bound))
        return metadata

    @staticmethod
    def _preview(token, objective, canonical, metadata, dry_run):
        steps = json.loads(canonical)
        for step, (risk, permissions, _) in zip(steps, metadata):
            target = "System appearance" if step["action"] == "set_appearance" else \
                "System volume" if step["action"] in {"set_volume", "get_volume"} else \
                step["args"].get("app_name") or step["args"].get("bundle_id") or \
                step["args"].get("path") or "macOS system"
            step.update(
                risk=risk,
                permissions=permissions,
                target=target,
                expected=EXPECTED[step["action"]],
                confirmation_required=True,
                timeout_s=STEP_SECONDS[step["action"]],
                failure_behavior="Stop dependent steps and preserve verified receipts.",
                budget_seconds=STEP_SECONDS[step["action"]],
            )
        return {
            "status": "PENDING", "workflow_id": token, "objective": objective,
            "steps": steps, "requires_confirmation": True, "simulated": dry_run,
            "expires_in_seconds": MAX_REVIEW_SECONDS, "timeout_seconds": MAX_WORKFLOW_SECONDS,
            "failure_policy": "Stop on the first failed or unverified step. No retries or rollback.",
        }

    def cancel_pending(self) -> int:
        """Cancel any unexpired pending workflow reviews and return how many were cleared."""
        with self._review_lock:
            now = time.monotonic()
            active_pending = sum(1 for plan in self._plans.values() if plan[3] > now)
            self._plans.clear()
            return active_pending

    def get_status(self) -> dict[str, Any]:
        """Return sanitized live workflow progress or last completed workflow summary."""
        with self._review_lock:
            if self._active_progress is not None:
                return {"status": WorkflowStatus.RUNNING.value, **dict(self._active_progress)}
            if self._last_execution is not None:
                return dict(self._last_execution)
            pending = len(self._plans)
        return {
            "status": WorkflowStatus.AWAITING_AUTHORIZATION.value if pending else WorkflowStatus.IDLE.value,
            "pending_reviews": pending,
            "completed_steps": [],
        }

    def followup(self, token: str, instruction: str) -> dict:
        text = instruction.strip().casefold().rstrip(".?!")
        with self._review_lock:
            plan = self._plans.get(token)
            if not plan:
                if token in self._consumed_approvals:
                    return {"error": "This workflow approval has already been used and was already consumed. No workflow actions were repeated."}
                if token in self._expired_approvals:
                    return {"error": "This workflow approval has expired. Review a fresh plan."}
                return {"error": "The workflow review is unknown or was already consumed."}
            if plan[3] <= time.monotonic():
                self._expired_approvals.add(token)
                self._plans.pop(token, None)
                return {"error": "This workflow approval has expired. Review a fresh plan."}
            objective, canonical, metadata, _, dry_run = plan[:5]
            session_key = plan[5] if len(plan) > 5 else ""
            if text in {"show me the plan again", "show the plan", "show plan", "preview this workflow"}:
                preview = self._preview(token, objective, canonical, metadata, dry_run)
                preview["expires_in_seconds"] = max(0, int(plan[3] - time.monotonic()))
                return preview
            del self._plans[token]
        if text in {"cancel", "cancel this workflow", "cancel workflow", "cancel that task",
                    "no", "no, cancel it", "no cancel it", "rehne do", "रहने दो", "रद्द करो"}:
            return {"status": "CANCELLED", "message": "Workflow review cancelled. No actions ran."}
        from friday.macos.router import _settings_level

        steps = json.loads(canonical)
        change = re.fullmatch(r"change the volume in that plan to (.+?)(?:%| percent)?", text)
        if change:
            level = _settings_level(change[1])
            for step in steps:
                if step["action"] == "set_volume" and level is not None:
                    step["args"]["level"] = level
                    return self.propose(objective, steps, dry_run=dry_run, session_key=session_key)
        change_app = re.fullmatch(r"change the target application(?: to)? (.+)", text)
        if change_app:
            from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES

            requested = change_app[1].strip().casefold()
            bundle = next((b for b, name in WORKFLOW_APP_BUNDLES.items() if name.casefold() == requested or (requested == "vs code" and name == "Visual Studio Code")), None)
            if bundle is not None:
                for step in steps:
                    if step["action"] == "launch_app":
                        step["args"]["bundle_id"] = bundle
                        return self.propose(objective, steps, dry_run=dry_run, session_key=session_key)
        remove_match = re.fullmatch(r"remove (?:the )?(first|second|third|fourth|fifth|\d+)(?: step)?", text)
        if remove_match:
            names = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
            raw = remove_match.group(1)
            index = names.get(raw, int(raw) if raw.isdigit() else 0) - 1
            if 0 <= index < len(steps) and len(steps) > 1:
                removed = steps[index]["id"]
                steps.pop(index)
                for step in steps:
                    step["depends_on"] = [dep for dep in step["depends_on"] if dep != removed]
                return self.propose(objective, steps, dry_run=dry_run, session_key=session_key)
        if text in {"remove the folder creation step", "skip this optional step", "skip optional step"}:
            candidates = [step for step in steps if step["action"] == "workspace_mkdir"]
            if not candidates and text in {"skip this optional step", "skip optional step"}:
                candidates = [step for step in steps if step["action"] in READS | {"set_volume", "set_appearance"}]
            if len(candidates) == 1 and len(steps) > 1:
                removed = candidates[0]["id"]
                steps.remove(candidates[0])
                for step in steps:
                    step["depends_on"] = [dep for dep in step["depends_on"] if dep != removed]
                return self.propose(objective, steps, dry_run=dry_run, session_key=session_key)
        return {"error": "I’ve cancelled the previous plan. No actions were performed. Please request a fresh plan."}

    def execute_workflow(self, workflow: WorkflowDefinition | str, dry_run=False, confirmed=False) -> dict:
        """Legacy named entrypoint now prepares a fresh review, even when confirmed."""
        wf = get_workflow_by_id(workflow) if isinstance(workflow, str) else workflow
        if not wf:
            return {"error": "No supported named workflow was found."}
        from friday.macos.apps_windows import WORKFLOW_APP_BUNDLES

        steps = []
        for step in wf.steps:
            args = step.args
            if step.action == "launch_app" and "app_name" in args:
                args = {"bundle_id": next((key for key, name in WORKFLOW_APP_BUNDLES.items()
                                           if name.casefold() == args["app_name"].casefold()), "")}
            steps.append({"id": step.id, "action": step.action, "args": args, "depends_on": step.depends_on})
        return self.propose(wf.name, steps, dry_run=dry_run)

    def execute_reviewed(self, token: str, *, confirmed: bool = False, dry_run: bool = False, session_key: str = "") -> dict:
        global _CANCELLATION_REQUESTED, _ACTIVE_WORKFLOW_NAME

        if not confirmed:
            return {"error": "Explicit confirmation of the reviewed workflow is required."}
        with self._review_lock:
            plan = self._plans.pop(token, None)
        if plan is None:
            if token in self._consumed_approvals:
                return {"error": "This workflow approval has already been used and was already consumed. No workflow actions were repeated."}
            if token in self._expired_approvals:
                return {"error": "This workflow approval has expired. Review a fresh plan."}
            return {"error": "Workflow review is unknown or was already consumed."}
        if plan[3] <= time.monotonic():
            with self._review_lock:
                self._expired_approvals.add(token)
            return {"error": "This workflow approval has expired. Review a fresh plan."}
        if plan[4] != dry_run:
            return {"error": "Workflow review expired, changed mode, or was already used."}
        bound_session = plan[5] if len(plan) > 5 else ""
        if bound_session and bound_session != session_key:
            return {"error": "Workflow review belongs to a different session."}
        approval_hash = plan[6] if len(plan) > 6 else ""
        canonical_hash = hashlib.sha256(
            json.dumps(
                {"objective": plan[0], "steps": json.loads(plan[1]), "dry_run": dry_run, "session": bound_session},
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if approval_hash and approval_hash != canonical_hash:
            return {"error": "Workflow approval no longer matches the reviewed plan."}
        with self._review_lock:
            self._consumed_approvals.add(token)
        steps = json.loads(plan[1])
        with _ACTIVE_WORKFLOW_LOCK:
            if _ACTIVE_WORKFLOW_NAME is not None:
                return {"error": "Another workflow is already running."}
            _ACTIVE_WORKFLOW_NAME = token
            _CANCELLATION_REQUESTED = False
            _write_active_marker()
        with self._review_lock:
            self._active_progress = {"workflow_id": token, "objective": plan[0], "completed_steps": [], "total_steps": len(steps)}
        try:
            result = self._execute_steps(token, steps, plan[2], dry_run)
            result["steps"] = steps
            completed = [
                sid for sid, sr in result.get("step_results", {}).items()
                if sr.get("status") in {"verified", "simulated"}
            ]
            with self._review_lock:
                self._last_execution = {
                    "status": result["status"],
                    "workflow_id": token,
                    "objective": plan[0],
                    "completed_steps": completed,
                    "total_steps": len(steps),
                }
            return result
        finally:
            with self._review_lock:
                self._active_progress = None
            with _ACTIVE_WORKFLOW_LOCK:
                _ACTIVE_WORKFLOW_NAME = None
                _CANCELLATION_REQUESTED = False
                _clear_active_marker()

    def _execute_steps(self, token, steps, reviewed, dry_run):
        results = {step["id"]: {"status": "pending"} for step in steps}
        values = {}
        deadline = time.monotonic() + MAX_WORKFLOW_SECONDS
        for index, step in enumerate(steps):
            step_id, action = step["id"], step["action"]
            if is_stop_requested() or time.monotonic() + STEP_SECONDS[action] > deadline:
                results[step_id]["status"] = "cancelled" if is_stop_requested() else "skipped"
                break
            try:
                current = self._validate(steps, dry_run=dry_run) if index == 0 else self._validate(
                    self._remaining_validation_steps(steps, index), dry_run=dry_run,
                )
                compared = reviewed if index == 0 else [reviewed[index]]
                if current != compared:
                    raise ValueError("Workflow permission or target identity changed.")
            except (OSError, ValueError, TypeError):
                results[step_id] = {"status": "failed", "error": "Workflow permissions or target identity changed."}
                break
            definition = self.registry.get(action)
            if definition is None or definition.requires_confirmation:
                results[step_id] = {"status": "failed", "error": "A workflow step gained a stricter confirmation requirement."}
                break
            args = dict(step["args"])
            bound = reviewed[index][2]
            if action == "launch_app":
                args["app_name"] = bound[1]
            if action == "workspace_mkdir" and not dry_run:
                args["expected_parent"] = bound
            if isinstance(args.get("level"), dict):
                args["level"] = values[args["level"]["step"]]
            results[step_id]["status"] = "running"
            action_result = self.registry.execute(action, dry_run=dry_run, **args)
            state, value = self._interpret_step(action, action_result, dry_run, args)
            if time.monotonic() >= deadline and state in {"verified", "simulated"}:
                state = "unverified"
            entry = {"status": state}
            if value is not None and state in {"verified", "simulated"}:
                entry["value"] = value
                values[step_id] = value
            results[step_id] = entry
            if state in {"verified", "simulated"}:
                with self._review_lock:
                    if self._active_progress and self._active_progress.get("workflow_id") == token:
                        self._active_progress["completed_steps"].append(step_id)
            if state not in {"verified", "simulated"}:
                break
        for entry in results.values():
            if entry["status"] == "pending":
                entry["status"] = "skipped"
        status = (
            "COMPLETED" if all(result["status"] in {"verified", "simulated"} for result in results.values())
            else "STOPPED" if is_stop_requested()
            else "UNVERIFIED" if any(result["status"] == "unverified" for result in results.values())
            else "FAILED"
        )
        return {"status": status, "workflow_id": token, "step_results": results, "simulated": dry_run,
                "rolled_back": False,
                **({"error": "Workflow stopped before all steps were verified."} if status != "COMPLETED" else {})}

    @staticmethod
    def _remaining_validation_steps(steps, index):
        step = steps[index]
        args = step["args"]
        if isinstance(args.get("level"), dict):
            args = {"level": 0}  # Reference shape was validated against the entire reviewed plan.
        return [{**step, "args": args, "depends_on": []}]

    @staticmethod
    def _interpret_step(action, result, dry_run, args):
        if not result.success:
            data = result.data if isinstance(result.data, dict) else {}
            return ("unverified" if data.get("status") == "unverified" else "failed"), None
        if dry_run:
            return "simulated", 0 if action in READS else None
        data = result.data if isinstance(result.data, dict) else {}
        if action in READS:
            value = data.get("volume" if action == "get_volume" else "percentage")
            return ("verified", value) if type(value) is int and 0 <= value <= 100 else ("unverified", None)
        if action == "set_volume":
            if data.get("status") == "success" and type(data.get("volume")) is int and data["volume"] == args["level"]:
                return "verified", None
            return "unverified", None
        if action == "launch_app" and data.get("bundle_id") != args["bundle_id"]:
            return "unverified", None
        if action == "switch_app":
            return ("verified", None) if data.get("status") == "activated" else ("unverified", None)
        if action == "position_window":
            return ("verified", None) if data.get("status") == "positioned" else ("unverified", None)
        if action == "set_appearance":
            return ("verified", None) if data.get("status") == "success" else ("unverified", None)
        if action in {"get_hardware_metrics", "workspace_organize_preview", "generate_health_report"}:
            return ("verified", None) if (data.get("verified") is True or data.get("status") == "success" or "file_path" in data or "cpu_percent" in data) else ("unverified", None)
        return ("verified", None) if data.get("verified") is True else ("unverified", None)


default_workflow_engine = WorkflowEngine()
