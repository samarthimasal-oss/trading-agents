"""Lean Ledger: a read-only observatory for the simplified legacy agent.

This package is intentionally independent from the main branch's React
console.  It serves a small static editorial dashboard and a read-only JSON
API built from the trading client and journal.  There are no mutation routes:
no order entry, no runner start/stop, no live switch.
"""
from leanboard.app import create_app

__all__ = ["create_app"]
