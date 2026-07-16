"""error_summary(): human-readable reasons from host API error bodies.

Motivated by the steam-clone all-API test where `update_profile failed (422)`
hid the actual Pydantic message ("The part after the @-sign is a special-use
or reserved name...") that was sitting in the response body.
"""

from copilot.result import _MAX_ERROR_LEN, error_summary


def test_fastapi_detail_string():
    assert error_summary({"detail": "Key not found"}) == "Key not found"


def test_fastapi_validation_list_includes_field_and_msg():
    body = {
        "detail": [
            {
                "type": "value_error",
                "loc": ["body", "email"],
                "msg": "value is not a valid email address: reserved name",
                "input": "alice@steamclone.test",
            }
        ]
    }
    assert error_summary(body) == "email: value is not a valid email address: reserved name"


def test_validation_list_joins_first_three():
    body = {
        "detail": [
            {"loc": ["body", "a"], "msg": "m1"},
            {"loc": ["body", "b"], "msg": "m2"},
            {"loc": ["body", "c"], "msg": "m3"},
            {"loc": ["body", "d"], "msg": "m4"},
        ]
    }
    assert error_summary(body) == "a: m1; b: m2; c: m3"


def test_error_and_message_keys():
    assert error_summary({"error": "boom"}) == "boom"
    assert error_summary({"message": "nope"}) == "nope"
    assert error_summary({"error": {"message": "nested"}}) == "nested"


def test_string_body_truncated():
    assert error_summary("plain text error") == "plain text error"
    assert len(error_summary("x" * 500)) == _MAX_ERROR_LEN


def test_unusable_bodies_return_empty():
    assert error_summary(None) == ""
    assert error_summary(42) == ""
    assert error_summary({}) == ""
    assert error_summary({"detail": [{"loc": ["body"], "no_msg": True}]}) == ""
    assert error_summary({"unrelated": "keys"}) == ""


def test_detail_string_truncated():
    assert len(error_summary({"detail": "y" * 500})) == _MAX_ERROR_LEN
