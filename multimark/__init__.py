"""MultiMark: post-hoc multi-bit watermark for Python code, and a reimplementation of MCSS.

The mark is written into finished code by choosing between equivalent forms of its statements and
expressions (``channels``) and between names of its variables (``names``). ``embed`` writes a
message with a secret key, ``detect`` reads it back, and ``config`` holds the options and the two
profiles, ``multimark`` and ``mcss``. The docstring of each module describes its part of the method;
the deviations from the MCSS paper (``MDn``) are listed in ``docs/mcss_deviations.md``.
"""

from __future__ import annotations

__version__ = "0.0.1"

__all__ = ["__version__"]
