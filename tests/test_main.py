"""ONCALL 纯逻辑单测：配置读取、静默时段解析与跨午夜判断（不导入真实 astrbot）。"""

import sys
import types
import unittest
from pathlib import Path

_WARNINGS: list[str] = []


class _Logger:
    def info(self, *args, **kwargs):
        pass

    def warning(self, fmt, *args):
        _WARNINGS.append(fmt % args if args else fmt)


def _install_astrbot_stubs() -> None:
    if "astrbot.api" in sys.modules:
        return
    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = dict
    api.logger = _Logger()
    event = types.ModuleType("astrbot.api.event")
    event.MessageChain = type("MessageChain", (), {})
    star = types.ModuleType("astrbot.api.star")
    star.Context = type("Context", (), {})
    star.Star = type("Star", (), {"__init__": lambda self, context: None})
    web = types.ModuleType("astrbot.api.web")
    web.error_response = web.json_response = web.request = None
    sys.modules.update(
        {
            "astrbot": types.ModuleType("astrbot"),
            "astrbot.api": api,
            "astrbot.api.event": event,
            "astrbot.api.star": star,
            "astrbot.api.web": web,
        }
    )


_install_astrbot_stubs()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main as oncall  # noqa: E402


class TestQuietHours(unittest.TestCase):
    def setUp(self) -> None:
        _WARNINGS.clear()

    def test_config_list(self):
        """_config_list：改错后类型不对的配置被静默当成空列表，白名单悄悄变成全通过。"""
        self.assertEqual(oncall._config_list({"umos": ["a"]}, "umos"), ["a"])
        for bad in ({"umos": "a"}, {"umos": 1}, {}, {"umos": None}):
            with self.assertRaises(TypeError, msg=str(bad)) as ctx:
                oncall._config_list(bad, "umos")
            self.assertIn("umos", str(ctx.exception))

    def test_parse_quiet_ranges(self):
        """_parse_quiet_ranges：改错后非法时段被静默接受或合法时段被丢，静默时段失效。"""
        self.assertEqual(
            oncall._parse_quiet_ranges(["09:00-17:30", "23:00-07:30"]),
            [(540, 1050), (1380, 450)],
        )
        self.assertEqual(_WARNINGS, [])

        self.assertEqual(
            oncall._parse_quiet_ranges(["25:00-26:00", "9:00", "10:00-10:00", None]),
            [],
        )
        self.assertEqual(len(_WARNINGS), 4, _WARNINGS)

    def test_in_ranges(self):
        """_in_ranges：改错后跨午夜时段在凌晨放行或边界分钟判反，静默时段失效。"""
        cross = [(1380, 450)]  # 23:00-07:30
        for now in (1400, 1380, 0, 300, 449):
            self.assertTrue(oncall._in_ranges(cross, now), now)
        for now in (450, 720, 1379):
            self.assertFalse(oncall._in_ranges(cross, now), now)

        both = [(540, 1050), (1380, 450)]
        for now in (540, 600, 1049, 1380, 100):
            self.assertTrue(oncall._in_ranges(both, now), now)
        for now in (1050, 1100, 1379, 450):
            self.assertFalse(oncall._in_ranges(both, now), now)

        self.assertFalse(oncall._in_ranges([], 600))


if __name__ == "__main__":
    unittest.main()
