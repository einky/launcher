"""Console entry point: ``inky-launcher``."""

from __future__ import annotations

import logging
import os
import sys

from launcher.app import App
from launcher.config import AppConfig
from launcher.display.backend import make_backend


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("EINKY_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = AppConfig.from_env()
    log = logging.getLogger("launcher")
    log.info(
        "starting: display=%s input=%s games=%s",
        config.display_backend,
        config.input_source,
        config.games_dir,
    )
    backend = make_backend(config)
    App(config, backend).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
