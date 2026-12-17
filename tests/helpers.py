"""Helpers shared by the tests of the reading of the sites."""

from __future__ import annotations

import textwrap

from multimark.channels import ReadOptions
from multimark.sites import Site, find_sites_in_code


def src(code: str) -> str:
    """Returns a code snippet without its common indentation and leading blank lines.

    Args:
        code: Snippet, usually an indented triple-quoted string.

    Returns:
        The dedented code.
    """
    return textwrap.dedent(code).lstrip("\n")


def read(
    code: str, canonical: str = "kind", guards: bool = True, channels: str = "extended"
) -> list[Site]:
    """Reads the sites of a code snippet.

    Args:
        code: Snippet, dedented with ``src``.
        canonical: Value of the ``canonical`` option of ``ReadOptions``.
        guards: Value of the ``guards`` option of ``ReadOptions``.
        channels: Value of the ``channels`` option of ``ReadOptions``.

    Returns:
        The sites found, as ``find_sites_in_code`` returns them.
    """
    options = ReadOptions(canonical=canonical, guards=guards, channels=channels)
    return find_sites_in_code(src(code), options)


def channel_values(code: str, channel: str, **opts: object) -> list[int]:
    """Returns the values read from the sites of one channel, in rank order.

    Args:
        code: Snippet, dedented with ``src``.
        channel: Name of the channel.
        **opts: Options passed to ``read``.

    Returns:
        The values of the sites of ``channel``.
    """
    return [s.value for s in read(code, **opts) if s.channel == channel]  # type: ignore[arg-type]


def keys_values(code: str, **opts: object) -> list[tuple[tuple[str, int, str, int], int]]:
    """Returns the key and the value of every site of a snippet.

    Args:
        code: Snippet, dedented with ``src``.
        **opts: Options passed to ``read``.

    Returns:
        ``(key, value)`` of every site, in the order of ``read``.
    """
    return [(s.key, s.value) for s in read(code, **opts)]  # type: ignore[arg-type]
