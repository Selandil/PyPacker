"""PyPacker 命令行：build 打包 / record 录制依赖 / env 环境探测。"""
from __future__ import annotations

import argparse
import sys
import time

import packer_core as core


def _fix_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _split_list(value: str) -> list[str]:
    return [x.strip() for x in (value or "").replace("、", ",").split(",") if x.strip()]


def cmd_build(args) -> int:
    if not (args.installer or args.installer_exe or args.installer_script) and (args.installer_keep_dirs or args.installer_keep_files or args.installer_default_dir):
        print("提示：指定了 --installer-* 参数但未加 --installer / --installer-exe / --installer-script，本次不会生成安装程序")
    cfg = core.BuildConfig(
        project_dir=args.project,
        entry=args.entry or "",
        name=args.name or "",
        onefile=(args.mode != "onedir"),
        windowed=(args.ui == "windowed"),
        icon=args.icon or "",
        output_dir=args.output or "",
        python_exe=args.python or "",
        clean_venv=args.clean_venv,
        pip_index=args.pip_index or "",
        collect_all=not args.no_collect_all,
        selfcheck=not args.no_selfcheck,
        selfcheck_timeout=args.selfcheck_timeout,
        extra_hidden=_split_list(args.hidden_import or ""),
        excludes=_split_list(args.exclude_module or ""),
        allow_pip_install=not args.no_auto_install,
        use_recorded=not args.no_recorded,
        zip_onedir=args.zip_onedir,
        data_mode=args.data_mode,
        config_files=_split_list(args.config_files or ""),
        torch_compat=args.torch_compat,
        fix_subprocess=args.fix_subprocess,
        collect_all_gui=args.collect_all_gui,
        pyi_log_level=args.pyi_log_level,
        author=args.author,
        version=args.version,
        release_date=args.release_date,
        description=args.description,
        copyright=args.copyright,
        extra_collect=_split_list(args.extra_collect or ""),
        hook_dirs=_split_list(args.hook_dir or ""),
        extra_runtime_hooks=_split_list(args.runtime_hook or ""),
        redirect_dirs=_split_list(args.redirect_dir or ""),
        auto_trim=args.auto_trim,
        scan_strings=args.scan_strings,
        engine=args.engine,
        make_installer=args.installer,
        installer_exe=args.installer_exe,
        installer_script=args.installer_script,
        installer_keep_dirs=_split_list(args.installer_keep_dirs or ""),
        installer_keep_files=_split_list(args.installer_keep_files or ""),
        installer_default_dir=args.installer_default_dir or "",
    )
    result = core.build(cfg, on_log=lambda line: print(line, flush=True))
    print("")
    print("=" * 60)
    print(core.format_report(result))
    return 0 if result.ok else 1


def cmd_record(args) -> int:
    project = args.project
    entry = args.entry or core.detect_entry(project)
    if not entry:
        print("无法自动识别入口文件，请用 --entry 指定", file=sys.stderr)
        return 1
    py = args.python or core.auto_python(project)
    if not py:
        print("未找到可用的 Python 解释器，请用 --python 指定", file=sys.stderr)
        return 1
    print("使用解释器：%s" % py)
    print("正在启动项目：%s（请把各个功能点用一遍，然后正常关闭程序窗口）" % entry)
    proc, out_file = core.record_start(py, project, entry)
    try:
        proc.wait()
    except KeyboardInterrupt:
        print("\n收到中断，停止录制并保存已记录内容 ...")
        core.record_stop(proc)
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
    mods = core.record_finish(py, project, out_file)
    print("录制完成：记录到 %d 个需要纳入打包的模块（非标准库）" % len(mods))
    if mods:
        preview = "、".join(mods[:15]) + (" ..." if len(mods) > 15 else "")
        print("模块：%s" % preview)
    print("下次打包该项目的目录时会自动带上这些模块（可用 --no-recorded 关闭）。")
    return 0


def cmd_env(args) -> int:
    project = args.project or ""
    print("检测到的 Python 解释器：")
    cands = core.find_pythons(project)
    if not cands:
        print("  （无）")
    for c in cands:
        print("  [%s] Python %s  %s" % (c["source"], c["version"], c["path"]))
    print("自动选择：%s" % (core.auto_python(project) if project else (cands[0]["path"] if cands else "（无）")))
    if project:
        entry = core.detect_entry(project)
        print("自动识别入口：%s" % (entry or "（未识别，请手动指定）"))
        print("候选入口：%s" % ("、".join(core.list_entries(project)[:10]) or "（无 .py 文件）"))
        print("界面类型猜测：%s" % ("窗口程序(无控制台)" if core.guess_windowed(project, entry) else "控制台程序"))
        print("PyTorch 导入：%s" % ("是" if core.project_uses_torch(project) else "否"))
        data_files = core.project_data_files(project)
        print("非代码资源文件：%d 个" % len(data_files))
        print("已录制依赖模块数：%d" % len(core.load_recorded(project)))
    return 0


def cmd_clear_record(args) -> int:
    core.clear_recorded(args.project)
    print("已清除该项目的录制依赖记录")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="PyPackerCLI",
        description="PyPacker：把 Python 项目目录打包成 Windows exe（核心同 GUI）",
    )
    sub = p.add_subparsers(dest="cmd")

    b = sub.add_parser("build", help="打包项目目录")
    b.add_argument("project", help="项目目录")
    b.add_argument("--entry", help="入口 .py（相对项目目录；默认自动识别）")
    b.add_argument("--name", help="输出 exe 名称（默认项目目录名）")
    b.add_argument("--mode", choices=("onefile", "onedir"), default="onefile", help="单文件/目录版，默认 onefile")
    b.add_argument("--ui", choices=("console", "windowed"), default="console", help="控制台/无控制台，默认 console")
    b.add_argument("--icon", help=".ico 图标文件")
    b.add_argument("--output", help="输出目录（默认 <项目>/dist_packer）")
    b.add_argument("--python", help="Python 解释器路径（默认自动探测项目 venv / 系统 3.12）")
    b.add_argument("--clean-venv", action="store_true", help="新建干净 venv 并按 requirements.txt 装依赖")
    b.add_argument("--pip-index", help="pip 镜像地址（默认用系统 pip 配置）")
    b.add_argument("--no-collect-all", action="store_true", help="关闭第三方包全量收集（默认开启）")
    b.add_argument("--no-selfcheck", action="store_true", help="关闭打包后冒烟自检")
    b.add_argument("--selfcheck-timeout", type=float, default=8.0, help="自检等待秒数，默认 8")
    b.add_argument("--hidden-import", default="", help="附加 hidden-import，逗号分隔")
    b.add_argument("--extra-collect", default="", help="额外全量收集的包，逗号分隔（如 mediapipe,tensorflow）")
    b.add_argument("--hook-dir", default="", help="自定义 PyInstaller hook 目录，逗号分隔")
    b.add_argument("--runtime-hook", default="", help="额外 runtime hook 文件，逗号分隔")
    b.add_argument("--redirect-dir", default="", help="外置数据目录（运行时重定向到 exe 旁），逗号分隔；留空自动识别 data，填 off 关闭")
    b.add_argument(
        "--auto-trim", action=argparse.BooleanOptionalAction, default=True,
        help="自动排除未使用的可选子模块（如 onnxruntime.transformers/quantization/tools，避免拉入 torch），默认开",
    )
    b.add_argument(
        "--scan-strings", choices=("off", "dotted", "any"), default="dotted",
        help="字符串动态导入扫描：dotted 仅带点(默认) / any 最大宽松(全文件字符串+GUI全量+关自动裁剪+warn不过滤) / off 严格",
    )
    b.add_argument(
        "--engine", choices=("pyinstaller", "nuitka"), default="pyinstaller",
        help="打包引擎：pyinstaller(默认) / nuitka(本机小工具，需要 C 编译器，自动下载/使用 MinGW64 或 MSVC)",
    )
    b.add_argument(
        "--installer", action="store_true",
        help="同时生成纯 Python 一键安装包目录 <输出>/<名称>-installer/（安装.bat + install.py + uninstall.py + payload）",
    )
    b.add_argument(
        "--installer-exe", action="store_true",
        help="同时生成独立图形安装程序 <输出>/<名称>-Setup.exe（Tkinter 向导+卸载器，目标机无需 Python）",
    )
    b.add_argument(
        "--installer-script", action="store_true",
        help="同时生成 PowerShell 选目录安装脚本目录 <输出>/<名称>-安装/（纯文本，目标机无需 Python，无额外 exe 安装壳）",
    )
    b.add_argument(
        "--installer-keep-dirs", default="",
        help="安装包额外保留目录，逗号分隔（相对于安装目录，如 uploads,logs,agent/config；自动包含 data/instance/外置数据目录）",
    )
    b.add_argument(
        "--installer-keep-files", default="",
        help="安装包额外保留文件/通配，逗号分隔（如 _internal/src/config.py,*.ini,data/*.db；留空用内置规则）",
    )
    b.add_argument(
        "--installer-default-dir", default="",
        help="安装程序默认安装目录（如 D:\\Apps\\my-web；留空=%%LOCALAPPDATA%%\\Programs\\<名称>）",
    )
    b.add_argument("--exclude-module", default="", help="排除模块，逗号分隔")
    b.add_argument("--no-auto-install", action="store_true", help="所选环境没有 PyInstaller 时不自动安装")
    b.add_argument("--no-recorded", action="store_true", help="不使用上次录制依赖记录")
    b.add_argument("--zip-onedir", action="store_true", help="目录版同时打成 zip")
    b.add_argument(
        "--data-mode", choices=("none", "release", "nocopy"), default="none",
        help="数据文件处理：none 不处理(默认) / release 释放到exe同目录 / nocopy 无复制+配置重定向",
    )
    b.add_argument("--config-files", default="", help="nocopy 模式额外重定向的配置文件，逗号分隔（可用 * 通配）")
    b.add_argument("--torch-compat", action="store_true", help="开启 PyTorch 兼容运行时设置（环境变量+Proactor事件循环）")
    b.add_argument(
        "--fix-subprocess", action=argparse.BooleanOptionalAction, default=True,
        help="窗口程序里自动隐藏子进程黑框（默认开，--no-fix-subprocess 关闭）",
    )
    b.add_argument(
        "--collect-all-gui", action="store_true",
        help="GUI 框架(PyQt/PySide)也全量收集；默认按 PyInstaller 内置 hook 精简收集",
    )
    b.add_argument(
        "--pyi-log-level", choices=("DEBUG", "INFO", "WARN", "ERROR"), default="WARN",
        help="PyInstaller 日志级别，默认 WARN（日志更简洁；排查时可改 INFO）",
    )
    g = b.add_argument_group("exe 软件信息（写入 Windows 文件属性）")
    g.add_argument("--author", default="", help="作者/单位名（CompanyName，并作为默认版权）")
    g.add_argument("--version", default="", help="版本号，如 1.2.3（FileVersion/ProductVersion）")
    g.add_argument("--release-date", default="", help="版本日期，默认构建当天，写入 Comments")
    g.add_argument("--description", default="", help="软件说明/文件描述（FileDescription）")
    g.add_argument("--copyright", default="", help="版权信息（LegalCopyright）")
    b.set_defaults(func=cmd_build)

    r = sub.add_parser("record", help="运行项目一遍并录制实际导入的模块")
    r.add_argument("project", help="项目目录")
    r.add_argument("--entry", help="入口 .py（默认自动识别）")
    r.add_argument("--python", help="Python 解释器路径（默认自动探测）")
    r.set_defaults(func=cmd_record)

    e = sub.add_parser("env", help="查看检测到的 Python 解释器与项目入口")
    e.add_argument("project", nargs="?", default="", help="项目目录（可选）")
    e.set_defaults(func=cmd_env)

    c = sub.add_parser("clear-record", help="清除某项目的录制依赖记录")
    c.add_argument("project", help="项目目录")
    c.set_defaults(func=cmd_clear_record)
    return p


def main(argv=None) -> int:
    _fix_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
