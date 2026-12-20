"""PyTorch 兼容模式验证样例：无需安装 torch，只检查运行时环境设置。"""
import asyncio
import os

try:
    import torch  # noqa: F401  项目里有 torch 时 GUI 会自动勾选兼容模式
except Exception:
    torch = None


def main():
    print("KMP_DUPLICATE_LIB_OK =", os.environ.get("KMP_DUPLICATE_LIB_OK"))
    print("OMP_NUM_THREADS =", os.environ.get("OMP_NUM_THREADS"))
    print("TORCH_SHOW_CPP_STACKTRACES =", os.environ.get("TORCH_SHOW_CPP_STACKTRACES"))
    print("event_loop_policy =", type(asyncio.get_event_loop_policy()).__name__)


if __name__ == "__main__":
    main()
