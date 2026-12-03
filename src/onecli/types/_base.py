"""The base of every model the SDK reads from or sends to the API."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)

__all__ = ["Model", "OpenEnum"]


class Model(BaseModel):
    """A shape of the OneCLI API.

    Attributes have Python names (``vault_id``); ``model_dump(by_alias=True)``
    gives the API's own names (``vaultId``). A field the SDK does not know yet
    is kept: read it with ``model_extra``.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="allow", validate_by_name=True, validate_by_alias=True
    )


def _open_enum(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:  # noqa: ANN401
    """Keep a text value the enum does not list: a newer server may send one."""
    try:
        return handler(value)
    except ValidationError:
        if isinstance(value, str):
            return value
        raise


OpenEnum = WrapValidator(_open_enum)
"""Read an enum open: a value it does not list is kept as text, never refused."""
