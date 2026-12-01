# Phase 10.5: Background Intelligence & Notifications

Extends `src/friday/proactive/` with `background_service.py`:
- `BackgroundSchedulerService`: Disabled by default, event-driven `run_once()`, respects `paused`, `emergency_stopped`, `is_private_session()`, and `not is_memory_enabled()`.
- `SingleInstanceLock`: `fcntl.flock` non-blocking lock preventing duplicate background execution.
- `NotificationService`: Native macOS `osascript` notification support, quiet hours, cooldowns, history, and sensitive content masking by default.
- `build_launch_agent_plist` / `save_launch_agent_template`: User-level LaunchAgent template confined to FRIDAY workspace.
- Integrated into `ActionRegistry` (`background_service_status`) and `cli.py` (`--bg-status`, `--bg-plist`).
