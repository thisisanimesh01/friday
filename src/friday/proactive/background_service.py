"""Lightweight background scheduler, LaunchAgent template, and notifications for Phase 10.5."""

from __future__ import annotations

import fcntl
import hashlib
import os
import plistlib
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from friday.memory.memory_manager import is_memory_enabled, is_private_session
from friday.proactive.manager import ProactiveManager
from friday.proactive.models import ProactiveSecurityError, TaskExecutionRecord
from friday.security.privacy_guard import get_workspace_path
from friday.workspace.debugger import sanitize_error_log


@dataclass(frozen=True)
class NotificationRecord:
    """Recorded notification delivery entry."""

    notification_id: str
    title: str
    body: str
    priority: str
    delivered_native: bool
    timestamp_iso: str


class NotificationService:
    """Manages native macOS notifications with quiet hours, cooldowns, and privacy masking."""

    def __init__(self, *, hide_sensitive: bool = True, cooldown_seconds: float = 60.0) -> None:
        self.hide_sensitive = hide_sensitive
        self.cooldown_seconds = cooldown_seconds
        self.quiet_hours: tuple[int, int] | None = None
        self._last_sent: dict[str, float] = {}
        self.history: list[NotificationRecord] = []

    def set_quiet_hours(self, start_hour: int, end_hour: int) -> None:
        self.quiet_hours = (start_hour % 24, end_hour % 24)

    def _in_quiet_hours(self, hour: int) -> bool:
        if self.quiet_hours is None:
            return False
        start, end = self.quiet_hours
        if start <= end:
            return start <= hour < end
        return hour >= start or hour < end

    def send(
        self,
        title: str,
        body: str,
        *,
        priority: str = "normal",
        native: bool = False,
        now: datetime | None = None,
    ) -> NotificationRecord | None:
        """Deliver a notification if not in quiet hours or cooldown; masks sensitive content by default."""
        ref = now or datetime.now(timezone.utc)
        if priority != "critical" and self._in_quiet_hours(ref.hour):
            return None

        nid = hashlib.sha256(f"{title}:{body}".encode("utf-8")).hexdigest()[:12]
        now_ts = ref.timestamp()
        last = self._last_sent.get(nid)
        if last is not None and (now_ts - last) < self.cooldown_seconds:
            return None

        safe_title = sanitize_error_log(title, max_chars=80)
        safe_body = "You have a new FRIDAY notification." if self.hide_sensitive else sanitize_error_log(body, max_chars=200)

        delivered_native = False
        if native and sys.platform == "darwin":
            try:
                esc_body = safe_body.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")
                esc_title = safe_title.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")
                script = f'display notification "{esc_body}" with title "{esc_title}"'
                res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=3)
                delivered_native = res.returncode == 0
            except Exception:
                delivered_native = False

        self._last_sent[nid] = now_ts
        rec = NotificationRecord(
            notification_id=nid,
            title=safe_title,
            body=safe_body,
            priority=priority,
            delivered_native=delivered_native,
            timestamp_iso=ref.isoformat(),
        )
        self.history.append(rec)
        return rec


class SingleInstanceLock:
    """Non-blocking file lock preventing duplicate background scheduler execution."""

    def __init__(self, lock_path: Path | None = None) -> None:
        if lock_path is None:
            lock_path = get_workspace_path("proactive") / "friday_bg.lock"
        self.lock_path = Path(lock_path)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fd: int | None = None

    def acquire(self) -> bool:
        if self._fd is not None:
            return True
        fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fd = fd
            return True
        except BlockingIOError:
            os.close(fd)
            return False

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None


def build_launch_agent_plist(
    label: str = "com.friday.proactive.agent",
    python_executable: str | None = None,
    main_py_path: str | None = None,
) -> bytes:
    """Build a user-level macOS LaunchAgent plist without installing it."""
    py = python_executable or sys.executable
    main_py = main_py_path or str(Path(__file__).resolve().parents[3] / "main.py")
    payload = {
        "Label": label,
        "ProgramArguments": [py, main_py, "--bg-status"],
        "RunAtLoad": False,
        "StartInterval": 300,
        "ProcessType": "Background",
    }
    return plistlib.dumps(payload)


def save_launch_agent_template(out_path: Path | None = None, label: str = "com.friday.proactive.agent") -> Path:
    """Save LaunchAgent plist template strictly inside FRIDAY's proactive workspace."""
    ws_dir = get_workspace_path("proactive").resolve()
    target = (out_path or (ws_dir / f"{label}.plist")).resolve()
    if not target.is_relative_to(ws_dir):
        raise ProactiveSecurityError("LaunchAgent template must be saved inside FRIDAY proactive workspace.")
    target.write_bytes(build_launch_agent_plist(label=label))
    return target


@dataclass
class BackgroundServiceStatus:
    enabled: bool
    paused: bool
    emergency_stopped: bool
    lock_held: bool
    notifications_sent: int = 0


class BackgroundSchedulerService:
    """Event-driven, user-level background scheduler (disabled by default)."""

    def __init__(
        self,
        manager: ProactiveManager,
        *,
        notifications: NotificationService | None = None,
        lock_path: Path | None = None,
    ) -> None:
        self.manager = manager
        self.notifications = notifications or NotificationService()
        self.lock = SingleInstanceLock(lock_path=lock_path)
        self.enabled: bool = False

    def enable(self) -> None:
        self.enabled = True
        self.manager.enable()

    def disable(self) -> None:
        self.enabled = False
        self.manager.disable()

    def status(self) -> BackgroundServiceStatus:
        return BackgroundServiceStatus(
            enabled=self.enabled,
            paused=self.manager.paused,
            emergency_stopped=self.manager.emergency_stopped,
            lock_held=self.lock._fd is not None,
            notifications_sent=len(self.notifications.history),
        )

    def run_once(self, handler_map: dict[str, Callable], *, native_notify: bool = False) -> list[TaskExecutionRecord]:
        """Acquire single-instance lock, recover missed tasks, and execute due approved tasks."""
        if not self.enabled or self.manager.paused or self.manager.emergency_stopped:
            raise ProactiveSecurityError("Background service is disabled, paused, or emergency-stopped.")
        if is_private_session() or not is_memory_enabled():
            return []
        if not self.lock.acquire():
            raise ProactiveSecurityError("Another FRIDAY background service instance holds the lock.")
        try:
            self.manager.recover_on_restart()
            records = self.manager.run_due_tasks(handler_map)
            for rec in records:
                self.notifications.send(
                    "FRIDAY Task",
                    f"Task {rec.task_id}: {rec.status.value}",
                    native=native_notify,
                    now=self.manager._clock(),
                )
            return records
        finally:
            self.lock.release()
