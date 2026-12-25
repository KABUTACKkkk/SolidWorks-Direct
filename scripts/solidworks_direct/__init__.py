"""SolidWorks Direct core SDK for 64-bit Windows."""

from .core import Session, SWError, connect
from .model import Part

__version__ = "0.8.0"
__all__ = ["connect", "Session", "Part", "SWError"]
