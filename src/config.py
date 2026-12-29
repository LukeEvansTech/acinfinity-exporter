"""Settings that the exporter and the fan sync controller read the same way."""

import logging
import os
import sys

logger = logging.getLogger(__name__)


def get_interval(name: str, default: int) -> int:
    """Read a number of seconds, and stop unless it is a whole number above 0.

    The loops wait this long between API calls. With 0 or less they would not
    wait at all.
    """
    value = os.environ.get(name) or str(default)
    try:
        seconds = int(value)
    except ValueError:
        seconds = 0
    if seconds < 1:
        logger.error("%s must be a whole number of seconds above 0: %r", name, value)
        sys.exit(1)
    return seconds
