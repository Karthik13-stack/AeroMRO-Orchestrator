from __future__ import annotations

from ..core.errors import AeroError


class ErpError(AeroError):
    pass


class HoldsLost(ErpError):
    """A tentative hold lapsed and its resource is no longer free; nothing was written."""

    def __init__(self, detail: str):
        super().__init__(f"HOLDS_LOST: {detail}")
        self.detail = detail


class ErpPermissionError(ErpError):
    """Caller does not hold the ERP write credential."""
