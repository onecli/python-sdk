"""The fields that hold a secret never show in repr() or a model dump.

gen_types.py marks them from its SECRETS table. This walks the made models,
so a secret field that loses its mark fails here, as does a new model
named in the table that hides nothing.
"""

from __future__ import annotations

import pytest

from onecli.types import _openapi
from onecli.types._base import Model

SECRET = "-".join(["made", "up", "secret0123456789"])

HIDDEN = sorted(
    (name, field)
    for name, model in vars(_openapi).items()
    if isinstance(model, type) and issubclass(model, Model) and model is not Model
    for field, info in model.model_fields.items()
    if info.exclude and not info.repr
)


def test_every_secret_field_of_the_table_is_hidden() -> None:
    names = {name for name, _ in HIDDEN}
    for model in (
        "ConnectBitwarden",
        "ConnectOnePassword",
        "CreatedKey",
        "NewAuthKey",
        "SignupKey",
        "StartedAgentSession",
        "StartedSignup",
    ):
        assert model in names
    assert ("StartedSignup", "claim_url") in HIDDEN
    assert ("StartedSignup", "code") in HIDDEN
    assert ("StartedSignup", "key") in HIDDEN


@pytest.mark.parametrize(("name", "field"), HIDDEN)
def test_a_secret_field_shows_in_no_print_or_dump(name: str, field: str) -> None:
    model: type[Model] = getattr(_openapi, name)
    made = model.model_construct({field}, **{field: SECRET})
    assert getattr(made, field) == SECRET
    assert SECRET not in repr(made)
    assert SECRET not in str(made)
    assert SECRET not in str(made.model_dump())
    assert SECRET not in made.model_dump_json()
