"""Tubes: one API for serial ports, TCP consoles, local processes and simulated devices."""

from __future__ import annotations

from .process import process
from .remote import remote
from .serialtube import serial, serialtube
from .tube import Tube

__all__ = ["Tube", "process", "remote", "serial", "serialtube"]
