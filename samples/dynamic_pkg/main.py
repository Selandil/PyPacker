"""动态导入 + 本地子包 + 数据文件样例。"""
from pathlib import Path

from core.engine import run_plugin

BASE = Path(__file__).resolve().parent


def main():
    plugin_name = (BASE / "assets" / "message.txt").read_text(encoding="utf-8").strip()
    print("读取资源文件 assets/message.txt：", plugin_name)
    print(run_plugin(plugin_name))


if __name__ == "__main__":
    main()
