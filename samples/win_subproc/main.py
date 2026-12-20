"""窗口程序调用子进程样例：验证运行时钩子自动加 CREATE_NO_WINDOW，结果写到 exe 同目录。"""
import subprocess
import sys
from pathlib import Path


def main():
    patched = getattr(subprocess.Popen, "_pypacker_no_window", False)
    r = subprocess.run(["cmd", "/c", "echo hello-subproc"], capture_output=True, text=True)
    out = Path(sys.executable).parent / ("subproc_result_%s.txt" % Path(sys.executable).stem)
    out.write_text("patched=%s\nstdout=%s\n" % (patched, r.stdout.strip()), encoding="utf-8")


if __name__ == "__main__":
    main()
