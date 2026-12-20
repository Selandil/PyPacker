"""数据文件处理样例：按当前工作目录的相对路径读配置/数据；带 --write 时回写 config.json。"""
import json
import sys
from pathlib import Path

CONFIG = Path("config.json")
WEIGHTS = Path("weights.dat")
MESSAGE = Path("assets/message.txt")


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    print("config:", cfg["name"], cfg["counter"])
    print("weights:", WEIGHTS.read_text(encoding="utf-8").strip())
    print("message:", MESSAGE.read_text(encoding="utf-8").strip())
    if "--write" in sys.argv:
        cfg["counter"] += 1
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        print("saved counter:", cfg["counter"])
    if "--out" in sys.argv:
        Path("output.json").write_text(json.dumps({"saved": cfg["counter"]}, ensure_ascii=False), encoding="utf-8")
        print("saved output.json")


if __name__ == "__main__":
    main()
