"""Broker/local position reconciliation.

The executor keeps a small local ledger (``_risk_state``) for trailing and
partial-profit decisions. That ledger can drift after a restart, an external
manual close, or a broker-side SL/TP fill while the runner was offline. The
broker is the source of truth; this module adopts positions the local ledger
missed and drops records that no longer exist, then journals the mismatch.

It is read-mostly and never opens or closes a trade.
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger("reconciler")


def reconcile(executor, *, store=None) -> dict:
    """Compare local risk records with live broker positions.

    Returns a compact result for logs/tests. ``ok`` is False only when the
    two views disagreed before repair.
    """
    broker = executor.bot_positions()
    broker_by_id = {str(int(p.ticket)): p for p in broker}
    local_ids = set(executor._risk_state)
    broker_ids = set(broker_by_id)
    missing_local = sorted(broker_ids - local_ids)
    stale_local = sorted(local_ids - broker_ids)

    adopted = 0
    for ticket in missing_local:
        try:
            executor._track(broker_by_id[ticket])
            adopted += 1
        except Exception:                            # noqa: BLE001
            log.warning("reconcile: could not adopt #%s", ticket, exc_info=True)
    for ticket in stale_local:
        executor._risk_state.pop(ticket, None)
    if stale_local:
        try:
            executor._save_state()
        except Exception:                            # noqa: BLE001
            log.warning("reconcile: could not persist pruned local state",
                        exc_info=True)

    result = {
        "broker_positions": len(broker_ids),
        "local_positions": len(local_ids),
        "missing_local": missing_local,
        "stale_local": stale_local,
        "adopted": adopted,
        "dropped": len(stale_local),
        "ok": not missing_local and not stale_local,
        "checked_at": time.time(),
    }
    if not result["ok"]:
        log.warning("position reconciliation: broker=%d local=%d missing=%s "
                    "stale=%s (adopted=%d dropped=%d)",
                    len(broker_ids), len(local_ids), missing_local,
                    stale_local, adopted, len(stale_local))
        target = store or getattr(executor, "store", None)
        if target:
            try:
                target.event(
                    kind="RECONCILE", symbol="",
                    detail=(f"broker={len(broker_ids)} local={len(local_ids)} "
                            f"missing={missing_local} stale={stale_local} "
                            f"adopted={adopted} dropped={len(stale_local)}"))
            except Exception:                        # noqa: BLE001
                log.warning("reconcile: journal write failed", exc_info=True)
    return result
