"""Tests for copilot.sensitivity."""

import pytest

from copilot.sensitivity import SensitivityLevel, is_downgrade, parse_level


def test_enum_ordering():
    assert SensitivityLevel.L1_AUTONOMOUS < SensitivityLevel.L2_CONFIRM
    assert SensitivityLevel.L2_CONFIRM < SensitivityLevel.L3_CRITICAL
    assert SensitivityLevel.L1_AUTONOMOUS < SensitivityLevel.L3_CRITICAL


def test_enum_int_values():
    assert int(SensitivityLevel.L1_AUTONOMOUS) == 1
    assert int(SensitivityLevel.L2_CONFIRM) == 2
    assert int(SensitivityLevel.L3_CRITICAL) == 3


def test_parse_level_by_name():
    assert parse_level("L1_AUTONOMOUS") == SensitivityLevel.L1_AUTONOMOUS
    assert parse_level("L2_CONFIRM") == SensitivityLevel.L2_CONFIRM
    assert parse_level("L3_CRITICAL") == SensitivityLevel.L3_CRITICAL


def test_parse_level_case_insensitive():
    assert parse_level("l1_autonomous") == SensitivityLevel.L1_AUTONOMOUS
    assert parse_level("l2_confirm") == SensitivityLevel.L2_CONFIRM
    assert parse_level("l3_critical") == SensitivityLevel.L3_CRITICAL


def test_parse_level_by_int_string():
    assert parse_level("1") == SensitivityLevel.L1_AUTONOMOUS
    assert parse_level("2") == SensitivityLevel.L2_CONFIRM
    assert parse_level("3") == SensitivityLevel.L3_CRITICAL


def test_parse_level_invalid_raises():
    with pytest.raises(ValueError):
        parse_level("unknown")
    with pytest.raises(ValueError):
        parse_level("0")
    with pytest.raises(ValueError):
        parse_level("L4")


def test_is_downgrade_lower_than_registered():
    # Requesting L1 when L2 is registered → downgrade
    assert is_downgrade(SensitivityLevel.L1_AUTONOMOUS, SensitivityLevel.L2_CONFIRM) is True
    # Requesting L1 when L3 is registered → downgrade
    assert is_downgrade(SensitivityLevel.L1_AUTONOMOUS, SensitivityLevel.L3_CRITICAL) is True
    # Requesting L2 when L3 is registered → downgrade
    assert is_downgrade(SensitivityLevel.L2_CONFIRM, SensitivityLevel.L3_CRITICAL) is True


def test_is_downgrade_same_level():
    assert is_downgrade(SensitivityLevel.L1_AUTONOMOUS, SensitivityLevel.L1_AUTONOMOUS) is False
    assert is_downgrade(SensitivityLevel.L2_CONFIRM, SensitivityLevel.L2_CONFIRM) is False
    assert is_downgrade(SensitivityLevel.L3_CRITICAL, SensitivityLevel.L3_CRITICAL) is False


def test_is_downgrade_upgrade():
    # Requesting L3 when L1 is registered → not a downgrade (it's an upgrade)
    assert is_downgrade(SensitivityLevel.L3_CRITICAL, SensitivityLevel.L1_AUTONOMOUS) is False
    assert is_downgrade(SensitivityLevel.L2_CONFIRM, SensitivityLevel.L1_AUTONOMOUS) is False
