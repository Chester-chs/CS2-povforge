import subprocess

import pytest

from povforge.gui import server


PYI = "[PYI-1234:ERROR] Failed to execute script 'cli_main' due to unhandled exception!"
TRACE = 'Traceback (most recent call last):\n  File "cli_main.py", line 8, in <module>\n'


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(server, "_inspect_cache", {})
    src = tmp_path / "PrivatePlayer.dem"
    src.write_bytes(b"demo")
    return src


@pytest.fixture
def failure(demo, monkeypatch):
    def inspect(stderr="", *, stdout="", code=1):
        result = subprocess.CompletedProcess([], code, stdout, stderr)
        monkeypatch.setattr(server.subprocess, "run", lambda *a, **kw: result)
        with pytest.raises(RuntimeError) as error:
            server.inspect_isolated(str(demo), demo.parent)
        assert not server._inspect_cache
        return str(error.value)
    return inspect


@pytest.mark.parametrize("reason, expected", [
    (r"PermissionError: [Errno 13] Permission denied: 'C:\Users\PrivateUser\demos.json'",
     ("PermissionError", "demos.json")),
    (r"FileNotFoundError: [WinError 2] 系统找不到指定的文件。: 'C:\PrivateUser\PrivatePlayer.dem'",
     ("FileNotFoundError", "WinError 2")),
    ("MemoryError", ("MemoryError",)),
])
def test_packaged_exception_instead_of_bootloader_summary(failure, reason, expected):
    message = failure(f"{TRACE}{reason}\r\n{PYI}\r\n")
    assert all(part in message for part in expected)
    assert all(part not in message for part in ("PrivateUser", "PrivatePlayer", "cli_main", "PYI", "\n"))


def test_last_exception_wins_over_chained_traceback_and_notes(failure):
    reason = "pyo3_runtime.PanicException: index out of bounds"
    output = f"{TRACE}KeyError: 'PrivatePlayer'\n\n{TRACE}{reason}\nnote: try RUST_BACKTRACE=1\n{PYI}"
    assert failure(output) == reason


def test_direct_errors_survive_without_a_traceback(failure):
    assert failure("Error: Could not decode the demo header.\n") == "Error: Could not decode the demo header."
    assert failure("Invalid demo header\n") == "Invalid demo header"
    assert failure("[WinError 5] 拒绝访问。") == "[WinError 5] 拒绝访问。"
    assert failure("[PYI-1234:ERROR] Failed to load Python DLL") == "Failed to load Python DLL"
    assert failure(PYI, stdout="Error: The demo is incomplete.\n") == "Error: The demo is incomplete."


def test_decoder_details_survive_redaction(failure):
    reason = "pyo3_runtime.PanicException: called Result::unwrap() on an Err value"
    assert failure(f"{TRACE}{reason}\n{PYI}") == reason
    assert failure("Error: Could not unpack PrivatePlayer.dem: incomplete frame") == (
        "Error: Could not unpack [demo]: incomplete frame")


@pytest.mark.parametrize("reason", [
    "Error: Authorization: Bearer private-value",
    "Exception: https://example.invalid/private-value",
    "RuntimeError: server 192.0.2.8:1234 private-value@example.invalid",
    "RuntimeError: connection to [2001:db8::4] refused",
    "Error: player PrivatePlayer 76561198000000000",
    "ValueError: player_name=PrivatePlayer",
    "KeyError: 'PrivatePlayer'",
    "Error: Could not unpack PrivatePlayer.dem",
])
def test_details_do_not_expose_sensitive_values(failure, reason):
    message = failure(reason)
    assert message and len(message) <= 300
    for value in ("private-value", "example.invalid", "192.0.2.8", "2001:db8::4", "PrivatePlayer", "76561198000000000"):
        assert value not in message


@pytest.mark.parametrize("stderr", ["", PYI, TRACE + PYI])
def test_no_cause_uses_exit_code_instead_of_dumping_match_json(failure, stderr):
    message = failure(stderr, stdout='{"teams":[{"name":"A\u2028Error: PrivatePlayer"}]}\nPrivatePlayer', code=7)
    assert "exit code 7" in message
    assert "PrivatePlayer" not in message and "cli_main" not in message


def test_unicode_separator_in_a_name_does_not_split_valid_json(demo, monkeypatch):
    result = subprocess.CompletedProcess([], 0, '{"teams":[{"name":"A\u2028B"}]}\n', "")
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **kw: result)
    assert server.inspect_isolated(str(demo), demo.parent)["teams"] == [{"name": "A\u2028B"}]


def test_missing_or_oversized_output_is_bounded(failure):
    assert "no result" in failure(code=0)
    message = failure("Error: Invalid demo " + "x" * 5000)
    assert message.startswith("Error: Invalid demo") and len(message) <= 300


def test_timeout_does_not_show_the_inspect_command(demo, monkeypatch):
    def timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(server.subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="timed out") as error:
        server.inspect_isolated(str(demo), demo.parent)
    assert "PrivatePlayer" not in str(error.value)


def test_missing_demo_before_launch_does_not_show_path(demo):
    with pytest.raises(RuntimeError, match="FileNotFoundError") as error:
        server.inspect_isolated(str(demo.with_name("PrivatePlayer-missing.dem")), demo.parent)
    assert "PrivatePlayer" not in str(error.value)
