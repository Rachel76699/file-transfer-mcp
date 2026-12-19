"""Use the operating system's certificate store without disabling verification."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def use_system_certificates() -> bool:
    try:
        import truststore
    except ImportError:
        return False

    try:
        truststore.inject_into_ssl()
        return True
    except Exception as exc:
        # Never block startup because of this.
        log.warning("Could not enable system certificates: %s", exc)
        return False