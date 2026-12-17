"""Starting FIDM with Windows: the Run-key entry (written under a test key)."""

import sys

import pytest

from core import autostart
from core.config import AppConfig

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")

BASE = "Software\\FIDM-tests\\autostart\\"


@pytest.fixture
def base():
    yield BASE
    from tests.test_browser_integration import _delete_tree
    _delete_tree("Software\\FIDM-tests\\autostart")


def test_enable_disable_round_trip(base):
    assert not autostart.is_enabled(base)
    autostart.set_enabled(True, base)
    assert autostart.is_enabled(base)
    command = autostart.current_command(base)
    assert command == autostart.startup_command()
    assert command.endswith(autostart.BACKGROUND_FLAG)
    autostart.set_enabled(False, base)
    assert not autostart.is_enabled(base)
    autostart.set_enabled(False, base)  # turning off twice is fine


def test_repair_points_an_old_location_here(base):
    assert not autostart.repair_if_moved(base)  # off: nothing to repair
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + autostart.RUN_KEY) as key:
        winreg.SetValueEx(key, autostart.VALUE_NAME, 0, winreg.REG_SZ, r'"C:\old\FIDM.exe" --background')
    assert autostart.repair_if_moved(base)
    assert autostart.current_command(base) == autostart.startup_command()
    assert not autostart.repair_if_moved(base)


def test_background_defaults():
    config = AppConfig()
    assert config.close_to_tray is True
    assert config.start_with_windows is False
