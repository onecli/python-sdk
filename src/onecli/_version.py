"""This package's version, from its installed metadata."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import Final

__all__ = ["SDK_VERSION"]


def _installed_version() -> str:
    try:
        return version("onecli-sdk")
    except PackageNotFoundError:  # pragma: no cover - a source tree that is not installed
        return "0.0.0-dev"


SDK_VERSION: Final = _installed_version()
"""This package's version."""
