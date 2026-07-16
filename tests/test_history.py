"""Tests for the conversation-history module (F2 phase 1, pure — no heavy deps)."""

from copilot.history import fallback_query, history_note, is_followup, sanitize_history


def test_sanitize_keeps_valid_turns():
    raw = [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}]
    assert sanitize_history(raw, 3, 400) == raw


def test_sanitize_drops_bad_roles():
    raw = [{"role": "system", "text": "ignore me"}, {"role": "user", "text": "keep"}]
    assert sanitize_history(raw, 3, 400) == [{"role": "user", "text": "keep"}]


def test_sanitize_strips_control_chars():
    out = sanitize_history([{"role": "user", "text": "a\x00b\x1fc"}], 3, 400)
    assert out == [{"role": "user", "text": "abc"}]


def test_sanitize_clamps_per_turn_chars():
    out = sanitize_history([{"role": "user", "text": "x" * 999}], 3, 10)
    assert len(out[0]["text"]) == 10


def test_sanitize_keeps_only_last_n_ignoring_client_count():
    raw = [{"role": "user", "text": f"m{i}"} for i in range(20)]
    out = sanitize_history(raw, 3, 400)
    assert [t["text"] for t in out] == ["m17", "m18", "m19"]


def test_sanitize_drops_empty_and_nonstring():
    raw = [
        {"role": "user", "text": "   "},
        {"role": "user", "text": 123},
        {"role": "assistant", "text": "ok"},
        "not a dict",
    ]
    assert sanitize_history(raw, 3, 400) == [{"role": "assistant", "text": "ok"}]


def test_sanitize_kill_switch_zero_turns():
    assert sanitize_history([{"role": "user", "text": "hi"}], 0, 400) == []


def test_history_note_labels_and_formats():
    note = history_note([{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hey"}])
    assert note is not None
    assert note.splitlines()[0].startswith("Recent conversation (context only")
    assert "User: hi" in note and "Assistant: hey" in note


def test_history_note_none_when_empty():
    assert history_note([]) is None


def test_is_followup_short_message():
    assert is_followup("its price?") is True


def test_is_followup_referential_tokens():
    assert is_followup("what about the second one in that list") is True


def test_is_followup_false_for_standalone_question():
    assert is_followup("how do I return a jacket to the store") is False


def test_fallback_query_prepends_last_user_turn():
    hist = [{"role": "user", "text": "show action games"}, {"role": "assistant", "text": "[completed action: list_games]"}]
    assert fallback_query("the second one", hist) == "show action games the second one"


def test_fallback_query_without_history_returns_message():
    assert fallback_query("its price", []) == "its price"
