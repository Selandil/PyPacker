"""最小命令行样例：打印一行问候后正常退出。"""
import sys


def main() -> int:
    print("你好，PyPacker 打包成功！")
    print("收到的参数：", sys.argv[1:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
