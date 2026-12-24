from enum import StrEnum
from typing import TypeVar

from sqlalchemy import Enum as SAEnum

_E = TypeVar("_E", bound=StrEnum)


def enum_type(enum_cls: type[_E], name: str) -> SAEnum:
    """Portable VARCHAR-backed, validated enum column type (no native DB enum)."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


class Exchange(StrEnum):
    NSE = "NSE"
    BSE = "BSE"


class AlertCondition(StrEnum):
    ABOVE = "ABOVE"
    BELOW = "BELOW"


class NewsCategory(StrEnum):
    NEWS = "NEWS"
    FILING = "FILING"
    MACRO = "MACRO"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
