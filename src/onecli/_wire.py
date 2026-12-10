"""What both clients share for the wire: paths, URLs, queries, bodies and errors.

No I/O here. The transport (``_async/_http.py``, and the sync copy made from
it) sends and reads; this module builds what it sends and reads what it got.
"""

from __future__ import annotations

import functools
import json
import types
import typing
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, NoReturn, TypeVar, cast, get_args, get_origin
from urllib.parse import quote, quote_plus

from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic_core import PydanticSerializationError

from onecli._errors import OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._js import js_number, js_pairs, js_usv
from onecli._url import parse_http_url, scheme_of
from onecli._version import SDK_VERSION
from onecli.types._openapi import ErrorDetail

__all__ = [
    "CLIENT_HEADER",
    "CLIENT_VALUE",
    "DEFAULT_TIMEOUT",
    "DEFAULT_URL",
    "IDEMPOTENCY_HEADER",
    "MAX_BODY",
    "NOT_GIVEN",
    "Method",
    "NotGiven",
    "Query",
    "ResponseHook",
    "ResponseInfo",
    "Secret",
    "api_error",
    "check_idempotency_key",
    "check_timeout",
    "check_wait",
    "decode",
    "json_body",
    "normalize_base_url",
    "parse_json",
    "retry_after_of",
    "safe_origin",
    "seg",
    "to_wire",
    "unread",
    "url_with_query",
    "with_if_lost",
]

CLIENT_HEADER: Final = "OneCLI-Client"
"""The header that names this client on every call."""
CLIENT_VALUE: Final = f"python-sdk/{SDK_VERSION}"

DEFAULT_URL: Final = "https://api.onecli.sh"
DEFAULT_TIMEOUT: Final = 10.0
"""Seconds one try of a call may take."""

IDEMPOTENCY_HEADER: Final = "Idempotency-Key"
"""The header that lets the server run a POST once however often it is sent."""
# The server's rule for a key: 1 to 255 visible characters, no space.
_IDEMPOTENCY_KEY_CHARS: Final = frozenset(chr(c) for c in range(0x21, 0x7F))
_IDEMPOTENCY_KEY_MAX: Final = 255

MAX_BODY: Final = 4 << 20
"""The largest answer body the SDK reads, so a broken server cannot exhaust memory."""

Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
Query = Mapping[str, str | int | bool | None]


@dataclass(frozen=True, slots=True)
class ResponseInfo:
    """What ``on_response`` is told about one try. Never a header, a body or a query."""

    method: Method
    path: str
    """The path of the call, without its query."""
    status: int | None
    """The answer's status. None: no answer came (the network failed or the try timed out)."""
    request_id: str | None
    """The X-Request-Id of the answer, to quote when asking for help."""
    attempt: int
    """1 for the first try."""
    duration_ms: int
    """How long the try took, in milliseconds."""


ResponseHook = Callable[[ResponseInfo], object]
"""Called after every try with a :class:`ResponseInfo`. What it raises is ignored."""


@typing.final
class NotGiven:
    """The default of an argument where ``None`` means something: it sends JSON ``null``.

    Left at ``NOT_GIVEN``, the field is not sent at all.
    """

    __slots__ = ()

    def __bool__(self) -> typing.Literal[False]:
        return False

    def __repr__(self) -> str:
        return "NOT_GIVEN"

    def __reduce__(self) -> str:
        return "NOT_GIVEN"


NOT_GIVEN: Final = NotGiven()
"""Leave a field out of the body. See :class:`NotGiven`."""


class Secret:
    """A key or token that never shows in repr, str or a pickle."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        """The value itself. Do not log it."""
        return self._value

    def __bool__(self) -> bool:
        return self._value != ""

    def __repr__(self) -> str:
        return "[redacted]"

    def __reduce__(self) -> NoReturn:
        msg = "A OneCLI secret cannot be pickled."
        raise TypeError(msg)


class HiddenBody:
    """A request body that holds a secret, so it never shows in a repr."""

    __slots__ = ("_value",)

    def __init__(self, value: object) -> None:
        self._value = value

    def reveal(self) -> object:
        """The body itself. Do not log it."""
        return self._value

    def __repr__(self) -> str:
        return "[redacted]"


_T = TypeVar("_T")


def check_timeout(timeout: object) -> float:
    """Refuse a timeout that is not a number of seconds above 0."""
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not 0 < timeout < float("inf")
    ):
        msg = "The timeout must be a number of seconds above 0."
        raise OneCLIError(msg)
    return float(timeout)


def check_wait(seconds: object, name: str) -> float:
    """Refuse a wait that is not a number of seconds, 0 or more."""
    if (
        isinstance(seconds, bool)
        or not isinstance(seconds, int | float)
        or not 0 <= seconds < float("inf")
    ):
        msg = f"{name} must be a number of seconds, 0 or more."
        raise OneCLIError(msg)
    return float(seconds)


def check_idempotency_key(key: object) -> str:
    """Refuse a key the server would refuse.

    An empty or broken key is refused here: sent as it is, the call would fail
    in a way that says nothing about the key, and left out, two calls the
    caller meant as one would both run.
    """
    if (
        not isinstance(key, str)
        or not 0 < len(key) <= _IDEMPOTENCY_KEY_MAX
        or not set(key) <= _IDEMPOTENCY_KEY_CHARS
    ):
        msg = "idempotency_key must be 1 to 255 letters, digits or signs, with no space."
        raise OneCLIError(msg)
    return key


def normalize_base_url(raw: object) -> str:
    """Remove a trailing slash and refuse a URL that is not plain http(s)."""
    if not isinstance(raw, str) or scheme_of(raw) is None:
        msg = "The OneCLI url is not a valid URL."
        raise OneCLIError(msg)
    if scheme_of(raw) not in {"http", "https"}:
        msg = "The OneCLI url must start with http:// or https://."
        raise OneCLIError(msg)
    url = parse_http_url(raw)
    if url is None:
        msg = "The OneCLI url is not a valid URL."
        raise OneCLIError(msg)
    if url.has_userinfo:
        msg = "The OneCLI url must not carry a user or password."
        raise OneCLIError(msg)
    if url.has_query or url.has_fragment or "?" in raw or "#" in raw:
        msg = "The OneCLI url must not carry a query or a fragment."
        raise OneCLIError(msg)
    return raw.rstrip("/")


def safe_origin(url: str) -> str:
    """The host of a URL, with its port when not the scheme's own. Never a path or a query."""
    parsed = parse_http_url(url)
    return parsed.authority if parsed else "the OneCLI API"


def seg(value: object) -> str:
    """Encode an id for one path segment.

    ``.`` and ``..`` are refused: a URL parser would collapse them and send the
    call to another route.
    """
    if not isinstance(value, str) or value == "":
        msg = "An id is required."
        raise OneCLIError(msg)
    if value in {".", ".."}:
        msg = "An id cannot be . or .."
        raise OneCLIError(msg)
    try:
        # The characters JavaScript's encodeURIComponent leaves as they are. It
        # throws on a lone surrogate, and so does this.
        return quote(js_pairs(value), safe="!'()*-._~", encoding="utf-8", errors="strict")
    except UnicodeEncodeError:
        msg = "An id must be text that UTF-8 can carry."
        raise OneCLIError(msg) from None


def _form(value: str) -> str:
    # application/x-www-form-urlencoded, as URLSearchParams writes it: a lone
    # surrogate goes as U+FFFD.
    return quote_plus(js_usv(value), safe="*").replace("~", "%7E")


def _query_value(value: str | int | bool) -> str:  # noqa: FBT001 - a query value, not a flag
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def url_with_query(base: str, path: str, query: Query | None = None) -> str:
    """The full URL of a call. A query value of None is left out."""
    pairs = [
        f"{_form(name)}={_form(_query_value(value))}"
        for name, value in (query or {}).items()
        if value is not None
    ]
    return f"{base}{path}?{'&'.join(pairs)}" if pairs else f"{base}{path}"


def _reject_constant(name: str) -> object:
    msg = f"{name} is not JSON"
    raise ValueError(msg)


def parse_json(text: str) -> object:
    """Parse JSON the way JavaScript's JSON.parse does: NaN and Infinity are not JSON.

    Text nested deeper than Python reads is not JSON here either: it raises
    ValueError as any other bad text does, not RecursionError. The ValueError
    is raised after the RecursionError is let go, so it does not chain json's
    frames, which hold the text.
    """
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except RecursionError:
        pass
    msg = "The text is nested too deep to read."
    raise ValueError(msg)


def json_body(body: object) -> bytes:
    r"""A request body, written as JSON.stringify writes it: compact, in UTF-8.

    UTF-8 cannot carry a lone surrogate (text decoded with ``surrogateescape``
    holds them), so such a body is written with every non-ASCII character
    escaped: the same JSON, and a lone surrogate comes out as JSON.stringify
    writes it, ``"\ud800"``.

    A body with a secret comes in as a ``HiddenBody`` and is revealed only
    inside the call that writes it, so it is under no plain name here. A body
    JSON cannot carry (bytes, an object, a value that holds itself) is refused
    with the SDK's own error, raised after json's error is let go: a traceback
    can show a frame's values, and json's frames hold the body.
    """
    try:
        return _written(body)
    except (TypeError, ValueError, RecursionError):
        error = OneCLIError(_NOT_JSON)
    raise error


def _written(body: object) -> bytes:
    try:
        return json.dumps(_revealed(body), ensure_ascii=False, separators=(",", ":")).encode()
    except UnicodeEncodeError:
        return json.dumps(_revealed(body), separators=(",", ":")).encode()


def _revealed(body: object) -> object:
    return body.reveal() if isinstance(body, HiddenBody) else body


def retry_after_of(value: str | None) -> float | None:
    """Seconds from a Retry-After header, or None when it names no wait in seconds."""
    if value is None:
        return None
    # Number() as Node reads the header: "0x10" is 16, "1_0" is no number.
    seconds = js_number(value)
    return seconds if 0 < seconds < float("inf") else None


def api_error(
    *,
    status: int,
    url: str,
    text: str,
    request_id: str | None,
    retry_after: str | None,
) -> OneCLIApiError:
    """The error for a failed answer.

    A body that is not the /v2 error shape keeps the status line as its message.
    """
    code = "unknown"
    message = f"OneCLI returned {status}"
    details: list[ErrorDetail] = []
    try:
        parsed = parse_json(text)
    except ValueError:
        parsed = None  # Not JSON: keep the status line.
    error = _field(parsed, "error")
    given_message = _field(error, "message")
    if isinstance(given_message, str):
        message = given_message
        given_code = _field(error, "code")
        if isinstance(given_code, str):
            code = given_code
        given_details = _field(error, "details")
        if isinstance(given_details, list):
            details = [
                ErrorDetail.model_validate(d)
                for d in cast("list[object]", given_details)
                if _is_detail(d)
            ]
        given_id = _field(error, "requestId")
        if isinstance(given_id, str):
            request_id = given_id
    return OneCLIApiError(
        message,
        url=url,
        status_code=status,
        code=code,
        details=details,
        request_id=request_id,
        retry_after=retry_after_of(retry_after),
    )


def _as_dict(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _field(value: object, name: str) -> object:
    """A key of a JSON object, or None when the value is not an object."""
    mapping = _as_dict(value)
    return None if mapping is None else mapping.get(name)


def _is_detail(value: object) -> bool:
    return all(isinstance(_field(value, k), str) for k in ("field", "issue", "message"))


def unread(message: str, *, url: str, status: int, if_lost: str | None) -> OneCLIRequestError:
    """The error for an answer whose body cannot be read.

    A call that carries ``if_lost`` shows something once. It ran, so the error
    says how to find what it made.
    """
    return OneCLIRequestError(with_if_lost(message, if_lost), url=url, status_code=status)


def with_if_lost(message: str, if_lost: str | None) -> str:
    """An error's words, with ``if_lost`` after them for a call that may have run."""
    return message if if_lost is None else f"{message} {if_lost}"


# Reading answers ------------------------------------------------------------


@functools.cache
def _adapter(tp: Any) -> TypeAdapter[Any]:  # noqa: ANN401 - any model type
    return TypeAdapter(tp)


def decode(tp: type[_T] | Any, data: object) -> _T:  # noqa: ANN401 - a type form
    """Read an answer into ``tp``, never failing on a shape the SDK does not know.

    A server newer or older than this SDK may add a field, add a value to an
    enum, or leave a field out. The answer is read the strict way first; when
    that fails, it is read loosely: what fits is typed, the rest is kept as the
    server sent it, and a field the server left out is not set. Node's SDK
    never refuses an answer either.
    """
    try:
        return cast("_T", _adapter(tp).validate_python(data))
    except ValidationError:
        return cast("_T", _loose(tp, data))


def _loose(tp: Any, value: object) -> object:  # noqa: ANN401, PLR0911 - walks a type form
    origin = get_origin(tp)
    if origin is typing.Annotated:
        return _loose(get_args(tp)[0], value)
    if isinstance(tp, type) and issubclass(tp, BaseModel):
        return _loose_model(tp, value)
    if origin in {types.UnionType, typing.Union}:
        return _loose_union(get_args(tp), value)
    if origin is list and isinstance(value, list):
        item: Any = get_args(tp)[0]
        return [_loose(item, v) for v in cast("list[object]", value)]
    if origin is dict and isinstance(value, dict):
        item = get_args(tp)[1]
        return {k: _loose(item, v) for k, v in cast("dict[str, object]", value).items()}
    if tp is Any or origin is Literal:
        return value
    try:
        return _adapter(cast("Any", tp)).validate_python(value)
    except ValidationError:
        return value


def _loose_union(members: tuple[Any, ...], value: object) -> object:
    if value is None and type(None) in members:
        return None
    for member in members:
        try:
            return _adapter(member).validate_python(value)
        except ValidationError:
            continue
    mapping = _as_dict(value)
    if mapping is not None:
        for member in members:
            if isinstance(member, type) and issubclass(member, BaseModel):
                return _loose_model(member, mapping)
    return value


def _loose_model(model: type[BaseModel], value: object) -> object:
    if not isinstance(value, dict):
        return value
    given = cast("dict[str, object]", value)
    fields: dict[str, object] = {}
    used: set[str] = set()
    for name, info in model.model_fields.items():
        key = info.alias or name
        if key in given:
            fields[name] = _loose(info.annotation, given[key])
            used.add(key)
        elif name in given:
            fields[name] = _loose(info.annotation, given[name])
            used.add(name)
    # Keys the model does not know are kept, as a strict read keeps them.
    values = {k: v for k, v in given.items() if k not in used}
    values.update(fields)
    return model.model_construct(_fields_set=set(fields), **values)


# Building bodies -------------------------------------------------------------


def _always_sent(model: type[BaseModel]) -> dict[str, object]:
    """Fields fixed to one value, such as ``kind="network"``: sent even when left as they are."""
    fixed: dict[str, object] = {}
    for name, info in model.model_fields.items():
        args = get_args(info.annotation) if get_origin(info.annotation) is Literal else ()
        if len(args) == 1 and info.default == args[0]:
            fixed[info.alias or name] = args[0]
    return fixed


def _dump(model: BaseModel) -> dict[str, object]:
    sent = _always_sent(type(model))
    sent.update(model.model_dump(mode="json", by_alias=True, exclude_unset=True))
    return sent


def to_wire(value: object, shape: Any = None) -> object:  # noqa: ANN401 - a type form
    """One input value, as the API's JSON.

    A model is sent by its aliases, with only the fields that were set. A
    mapping is read into ``shape`` (a model or a union of models) so its
    Python names become the API's names; a mapping that fits no shape is sent
    as written, and the server judges it. Lists and nested values are walked.
    A mapping or a list that holds itself has no JSON and is refused. So is a
    model that holds itself, a model with a field JSON cannot carry, and a
    value nested deeper than Python walks. Each is raised after the first
    error is let go, so it does not chain its frames, which hold the value.
    """
    try:
        return _to_wire(value, shape, frozenset())
    except RecursionError:
        msg = "A value nested too deep cannot be sent."
    except PydanticSerializationError:
        msg = _NOT_JSON
    except ValueError as error:
        # pydantic's own words for a model that holds itself. Any other
        # ValueError is the caller's own and goes on as it came.
        if not str(error).startswith(_PYDANTIC_CYCLE):
            raise
        msg = _HOLDS_ITSELF
    raise OneCLIError(msg)


_HOLDS_ITSELF: Final = "A value that holds itself cannot be sent."
_NOT_JSON: Final = "The request body cannot be written as JSON."
_PYDANTIC_CYCLE: Final = "Circular reference detected"


def _to_wire(value: object, shape: Any, above: frozenset[int]) -> object:  # noqa: ANN401 - a type form
    """``to_wire``, with the ids of the mappings and lists this value is inside."""
    if isinstance(value, BaseModel):
        return _dump(value)
    me = id(value)
    if not isinstance(value, Mapping | list | tuple):
        return value
    if me in above:
        raise OneCLIError(_HOLDS_ITSELF)
    inside = above | {me}
    if isinstance(value, Mapping):
        mapping = cast("Mapping[str, object]", value)
        if shape is not None:
            try:
                return _to_wire(_adapter(shape).validate_python(dict(mapping)), None, inside)
            except ValidationError:
                pass
        return {str(k): _to_wire(v, None, inside) for k, v in mapping.items()}
    items = cast("Sequence[object]", value)
    return [_to_wire(v, shape, inside) for v in items]
