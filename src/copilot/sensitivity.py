"""Server-authoritative sensitivity levels.

SensitivityLevel is a static property of each registered Action.
The LLM classify output never sets or changes the level.
"""

from enum import IntEnum


class SensitivityLevel(IntEnum):
    L1_AUTONOMOUS = 1
    L2_CONFIRM = 2
    L3_CRITICAL = 3


_PARSE_MAP: dict[str, SensitivityLevel] = {
    "L1_AUTONOMOUS": SensitivityLevel.L1_AUTONOMOUS,
    "L2_CONFIRM": SensitivityLevel.L2_CONFIRM,
    "L3_CRITICAL": SensitivityLevel.L3_CRITICAL,
    # Short forms accepted in host action manifests.
    "L1": SensitivityLevel.L1_AUTONOMOUS,
    "L2": SensitivityLevel.L2_CONFIRM,
    "L3": SensitivityLevel.L3_CRITICAL,
    "1": SensitivityLevel.L1_AUTONOMOUS,
    "2": SensitivityLevel.L2_CONFIRM,
    "3": SensitivityLevel.L3_CRITICAL,
}


# used by: future dynamic-catalog seam (runtime action registration with level override detection)
def parse_level(value: str) -> SensitivityLevel:
    """Parse a string representation into SensitivityLevel.

    Accepts the enum name (e.g. 'L1_AUTONOMOUS') or integer string ('1').
    Raises ValueError on unknown input.
    """
    result = _PARSE_MAP.get(value.upper())
    if result is None:
        result = _PARSE_MAP.get(value)
    if result is None:
        raise ValueError(f"Unknown sensitivity level: {value!r}")
    return result


# used by: future dynamic-catalog seam (runtime action registration with level override detection)
def is_downgrade(requested: SensitivityLevel, registered: SensitivityLevel) -> bool:
    """Return True when requested level is lower than the registered level.

    A downgrade means the LLM (or caller) is trying to assign a less-restrictive
    level than the action registry requires. The plan node and run_confirm always
    read from the registry and must use this to detect injection attempts.
    """
    return requested < registered
