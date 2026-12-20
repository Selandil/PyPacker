"""按名称动态加载插件（静态分析看不到 import 目标）。"""
import importlib


def run_plugin(name: str) -> str:
    mod = importlib.import_module("plugins." + name)
    return mod.hello()
