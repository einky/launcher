"""Partial vs full refresh policy.

e-ink partial refreshes are fast but accumulate ghosting; a periodic full
refresh clears it. The launcher forces a full refresh on screen transitions and
dialogs (via ``want_full``) and additionally every ``full_refresh_every`` frames.
Everything else — cursor/focus moves within a screen — is a partial refresh.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RefreshDecision:
    full: bool


class RefreshPolicy:
    def __init__(self, full_refresh_every: int) -> None:
        self._full_every = max(1, full_refresh_every)
        self._since_full = 0

    def decide(self, want_full: bool) -> RefreshDecision:
        if want_full or self._since_full >= self._full_every:
            self._since_full = 0
            return RefreshDecision(full=True)
        self._since_full += 1
        return RefreshDecision(full=False)

    def force_full_next(self) -> None:
        """Make the next ``decide()`` return a full refresh regardless of args."""
        self._since_full = self._full_every
