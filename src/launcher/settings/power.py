"""Power actions: poweroff / reboot.

Guarded by ``AppConfig.allow_power`` (set from ``EINKY_ALLOW_POWER`` in the board
overlay) so ``make run-host`` on a workstation can never shut the developer's
machine down — there it just logs. The caller is responsible for putting the
panel to sleep (``backend.close()``) before a real poweroff.
"""

from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)

VALID = ("poweroff", "reboot")


def run_power_action(kind: str, allow: bool) -> bool:
    """Execute ``poweroff``/``reboot``. Returns True if the command was issued."""
    if kind not in VALID:
        raise ValueError(f"unknown power action {kind!r} (expected {VALID})")
    if not allow:
        log.info("power action %r suppressed (EINKY_ALLOW_POWER not set)", kind)
        return False
    log.info("issuing %s", kind)
    subprocess.run([kind], check=False)
    return True
