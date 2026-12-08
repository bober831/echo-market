from __future__ import annotations

import json
import math
from typing import Any

OPERATORS = ("__not_in", "__contains", "__min", "__max", "__in", "__not")
MAX_CRITERIA_BYTES = 12000


def _split_operator(raw: str) -> tuple[str, str]:
    for suffix in OPERATORS:
        if raw.endswith(suffix):
            return raw[:-len(suffix)], suffix[2:]
    if "__" in raw:
        raise ValueError(f"Неизвестный оператор в поле «{raw}».")
    return raw, "eq"


def validate_criteria(criteria: Any) -> dict:
    if not isinstance(criteria, dict) or not criteria:
        raise ValueError("Нужен непустой объект условий фильтра.")
    try:
        encoded = json.dumps(criteria, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Условия фильтра должны содержать только обычные JSON-значения.") from exc
    if len(encoded.encode("utf-8")) > MAX_CRITERIA_BYTES:
        raise ValueError("Условия фильтра превышают лимит 12000 байт.")
    for raw, expected in criteria.items():
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("Название поля фильтра не может быть пустым.")
        key, op = _split_operator(raw)
        if not key or key.startswith(".") or key.endswith(".") or ".." in key:
            raise ValueError(f"Некорректное имя поля: «{raw}».")
        if op in ("in", "not_in") and not isinstance(expected, list):
            raise ValueError(f"Для оператора __{op} нужно передать список.")
        if op in ("min", "max"):
            try:
                number = float(expected)
                if not math.isfinite(number):
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError(f"Для оператора __{op} нужно указать число.")
    return criteria


def get_value(item: dict, dotted: str):
    value = item
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _same(left, right) -> bool:
    if isinstance(left, str) or isinstance(right, str):
        return str(left).casefold() == str(right).casefold()
    return left == right


def matches(item: dict, criteria: dict) -> bool:
    validate_criteria(criteria)
    for raw, expected in criteria.items():
        key, op = _split_operator(raw)
        actual = get_value(item, key)
        missing = actual is None

        if op == "not":
            if not missing and _same(actual, expected):
                return False
            continue
        if op == "not_in":
            if not missing and any(_same(actual, value) for value in expected):
                return False
            continue
        if missing:
            return False

        try:
            if op == "min" and float(actual) < float(expected):
                return False
            if op == "max" and float(actual) > float(expected):
                return False
            if op == "in" and not any(_same(actual, value) for value in expected):
                return False
            if op == "contains" and str(expected).casefold() not in str(actual).casefold():
                return False
            if op == "eq" and isinstance(expected, list) and not any(_same(actual, value) for value in expected):
                return False
            if op == "eq" and not isinstance(expected, list) and not _same(actual, expected):
                return False
        except (TypeError, ValueError):
            return False
    return True
