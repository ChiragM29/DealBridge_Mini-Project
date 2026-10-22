import pytest

from llm import parse_json_object


def test_plain_json():
    assert parse_json_object('{"a": 1}') == {"a": 1}


def test_json_inside_a_code_fence():
    assert parse_json_object('```json\n{"a": 1, "b": [2]}\n```') == {"a": 1, "b": [2]}


def test_json_with_chatty_text_around_it():
    assert parse_json_object('Sure! Here you go: {"action": "offer"} Hope that helps.') == {"action": "offer"}


def test_nested_object_is_kept_whole():
    assert parse_json_object('{"a": {"b": 1}}') == {"a": {"b": 1}}


@pytest.mark.parametrize("bad", ["", "no json here", "{broken", '{"a": }'])
def test_bad_replies_raise(bad):
    with pytest.raises(ValueError):
        parse_json_object(bad)
