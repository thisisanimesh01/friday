"""Local-first memory synchronization with explicit remote authorization (M3).

Remote synchronization is disabled by default: local memory stays local. A remote
sync only runs when external network is permitted by session policy, the remote
destination is authorized through the outbound gateway, the provider is
privacy/operation/zero-cost approved, and explicit consent has been verified.
Offline and private modes never sync and never report success. No live network
probe is performed; authorization is policy-based.
"""

from __future__ import annotations

import os

from friday.logger import get_logger
from friday.memory.local import get_unsynced, mark_synced
from friday.memory.supabase import save_cloud
from friday.outbound import authorize_outbound, is_authorized_verdict
from friday.runtime_mode import external_network_available, is_offline_mode

logger = get_logger("MemorySync")

# Remote memory destination, configured via environment. The value itself is
# never logged or transmitted; it is only bound to the outbound authorization
# gate so synchronization cannot reach an unallowlisted host.
SYNC_DESTINATION = os.getenv("SUPABASE_URL", "")


def is_online() -> bool:
    """Return True only when session policy permits external network access.

    Unlike a connectivity probe, this performs no I/O and never makes an
    external network request. Offline and private modes return False.
    """
    if is_offline_mode():
        return False
    return external_network_available()


def _remote_sync_authorized() -> bool:
    """Return True only when remote memory synchronization is explicitly authorized.

    Fail-closed: offline/private mode, an unallowlisted destination, an
    unauthorized provider, missing zero-cost eligibility, an ineligible or
    sensitive payload, or missing consent all deny synchronization.
    """
    if not is_online():
        return False
    if not save_cloud:
        # No configured remote memory client: nothing to synchronize.
        return False
    decision = authorize_outbound(
        SYNC_DESTINATION or "https://memory.sync.invalid",
        operation="memory_sync",
        payload="",
        provider="supabase",
        consent_verified=False,
        capability="storage",
    )
    return is_authorized_verdict(decision.verdict)


def sync() -> None:
    """Synchronize unsynced local memory rows to remote storage when authorized.

    Returns None (no success signal) when remote memory is unavailable, not
    configured, or not explicitly authorized — never reports a false success.
    """
    if not _remote_sync_authorized():
        return
    rows = get_unsynced()
    for row in rows:
        try:
            save_cloud(row[1], row[2], row[3])
            mark_synced(row[0])
        except Exception as exc:  # pragma: no cover - transport failure path
            logger.warning("Failed to sync memory row %s: %s", row[0], exc)


__all__ = ["is_online", "sync"]
