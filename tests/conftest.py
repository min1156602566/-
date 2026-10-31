from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import nonebot
from nonebot.adapters.onebot.v11 import Adapter

try:
    nonebot.init(_env_file=str(ROOT / ".env"))
except ValueError:
    pass

_driver = nonebot.get_driver()
if "OneBot V11" not in _driver._adapters:
    _driver.register_adapter(Adapter)
