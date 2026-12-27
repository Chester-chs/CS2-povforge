"""Keycap labels for demo actions. Never changes the player's CS2 bindings."""
from __future__ import annotations

DEFAULT_BINDINGS = {"FORWARD": "W", "LEFT": "A", "BACK": "S", "RIGHT": "D",
                    "JUMP": "SPACE", "DUCK": "CTRL", "WALK": "SHIFT"}
_LEGACY_ACTIONS = DEFAULT_BINDINGS.keys() - {"WALK"}
KEYS = (*"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", *(f"F{n}" for n in range(1, 13)),
        "SPACE", "CTRL", "SHIFT", "ALT", "TAB", "CAPS", "ENTER", "UP", "DOWN", "LEFT", "RIGHT",
        *"-=[]\\;',./`")


def normalize_bindings(value=None) -> dict[str, str]:
    """Return a complete, canonical layout. Only legacy or unset layouts use defaults."""
    if value is None or value == {}:
        return DEFAULT_BINDINGS.copy()
    if not isinstance(value, dict) or value.keys() not in (DEFAULT_BINDINGS.keys(), _LEGACY_ACTIONS):
        raise ValueError("请为七个动作分别选择一个按键。 Choose a key for each of the seven actions.")
    result = {}
    for action in DEFAULT_BINDINGS:
        if action not in value:  # Only WALK may be missing from a complete older layout.
            continue
        key = value[action]
        if not isinstance(key, str) or not key.isascii() or key.upper() not in KEYS:
            raise ValueError("不支持这个键。 Unsupported key.")
        result[action] = key.upper()
    if len(set(result.values())) != len(result):
        raise ValueError("按键不能重复。 Use a different key for each action.")
    if "WALK" not in result:
        # Preserve all six existing labels. Follow any swaps to the freed key
        # (e.g. crouch on Shift leaves Ctrl for walk). Defaults are unique.
        bound = {key: action for action, key in result.items()}
        key = DEFAULT_BINDINGS["WALK"]
        while key in bound:
            key = DEFAULT_BINDINGS[bound[key]]
        result["WALK"] = key
    return result


def keyboard_options(values: dict) -> dict:
    """Validate just the supplied switches and labels. An empty layout is still unconfirmed."""
    options = {}
    for name in ("keyboard", "reel_keyboard", "utility_keyboard", "execute_keyboard"):
        if name in values:
            if type(values[name]) is not bool:
                raise ValueError("按键显示开关无效。 Invalid keyboard overlay switch.")
            options[name] = values[name]
    if "key_bindings" in values:
        labels = values["key_bindings"]
        if not isinstance(labels, dict):
            raise ValueError("键位设置无效。 Invalid key bindings.")
        options["key_bindings"] = normalize_bindings(labels) if labels else {}
    return options
