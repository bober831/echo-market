import pytest

from app.filters import matches, validate_criteria


def test_not_matches_when_field_missing():
    assert matches({"name": "Gift"}, {"model__not": "Gold"})


def test_not_in_matches_when_field_missing():
    assert matches({"name": "Gift"}, {"model__not_in": ["Gold", "Blue"]})


def test_positive_operator_fails_when_field_missing():
    assert not matches({"name": "Gift"}, {"model__in": ["Gold"]})


def test_string_comparison_is_case_insensitive():
    assert matches({"collection": "PlushPepe"}, {"collection": "plushpepe"})
    assert matches({"collection": "PlushPepe"}, {"collection__in": ["PLUSHPEPE"]})


def test_unknown_operator_is_rejected():
    with pytest.raises(ValueError, match="Неизвестный оператор"):
        validate_criteria({"price__approx": 10})


def test_in_operators_require_lists():
    with pytest.raises(ValueError, match="нужно передать список"):
        validate_criteria({"model__in": "Gold"})
