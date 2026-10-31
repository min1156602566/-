from nonebot import get_plugin_config

from march7th_core.config import Config

__all__ = ["Config", "plugin_config"]

plugin_config = get_plugin_config(Config)
