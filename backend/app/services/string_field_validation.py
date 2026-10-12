"""Validate VARCHAR inputs before persistence, without coercion or truncation."""


class StringFieldValidationError(ValueError):
    """An input/output field cannot be stored under the existing schema contract."""


def validate_string_fields(data: dict, limits: dict[str, int], *, nullable: set[str] | None = None) -> None:
    if not isinstance(data, dict):
        raise StringFieldValidationError("字段数据必须为对象")
    for field, maximum in limits.items():
        if field not in data:
            continue
        value = data[field]
        if value is None and field in (nullable or set()):
            continue
        if not isinstance(value, str):
            raise StringFieldValidationError(f"{field} 必须为字符串")
        if len(value) > maximum:
            raise StringFieldValidationError(f"{field} 超过 {maximum} 字上限")
