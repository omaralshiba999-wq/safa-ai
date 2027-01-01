import pytest

from app.tools import maybe_run_tool, safe_calculate


def test_safe_calculate():
    assert safe_calculate("2 + 3 * 4") == 14
    assert safe_calculate("(2 + 3) ** 2") == 25


def test_safe_calculate_rejects_code():
    with pytest.raises((ValueError, SyntaxError)):
        safe_calculate("__import__('os').system('echo unsafe')")


def test_time_tool():
    reply = maybe_run_tool("كم الساعة الآن؟")
    assert reply is not None
    assert "UTC" in reply
