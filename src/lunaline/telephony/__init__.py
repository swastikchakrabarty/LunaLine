"""Dependency-injected telephony provider interfaces and mock implementation."""

from lunaline.telephony.base import (
    CallEndReceipt,
    InboundTurn,
    OutboundTurn,
    TelephonyProvider,
)
from lunaline.telephony.mock import MockTelephonyProvider

__all__ = [
    "CallEndReceipt",
    "InboundTurn",
    "MockTelephonyProvider",
    "OutboundTurn",
    "TelephonyProvider",
]

