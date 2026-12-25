# PyPacker 独立安装程序生成：Tkinter 安装向导 + 卸载器，经本机 PyInstaller 冻结成单个 Setup.exe / Uninstall.exe（目标机无需 Python）。仅标准库调用。
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from packer_installer import (
    InstallerCancelled,
    _clean_rel_patterns,
    _copy_tree_filtered,
    _long_path,
    fill_payload,
)


def _render(template: str, mapping: dict[str, str]) -> str:
    return re.sub(r"__[A-Z][A-Z0-9_]*__", lambda m: mapping.get(m.group(0), m.group(0)), template)


def _replace_file(src: Path, dst: Path) -> None:
    """原子替换输出文件；对杀软短暂占用刚生成的 exe 做重试。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    last = None
    try:
        for i in range(8):
            try:
                if tmp.exists():
                    tmp.unlink()
                shutil.copy2(str(src), str(tmp))
                break
            except PermissionError as exc:
                last = exc
                time.sleep(0.25 * (i + 1))
        else:
            raise last if last is not None else RuntimeError("复制安装程序失败")
        for i in range(6):
            try:
                os.replace(str(tmp), str(dst))
                break
            except PermissionError as exc:
                last = exc
                time.sleep(0.25 * (i + 1))
        else:
            raise RuntimeError("旧安装程序可能正在运行或被占用：%s（%s）" % (dst, last))
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def make_installer_exe(*, app_name: str, app_version: str, author: str, onefile: bool, engine: str,
                       out_dir: Path, exe_path: Path, work: Path | None, redirect_dirs: list[str],
                       windowed: bool, keep_dirs: list[str] | None = None,
                       keep_files: list[str] | None = None, default_install_dir: str = "",
                       py_exe: str, run_build, icon: str = "", logger=None,
                       cancel_event=None) -> Path:
    """生成 <out_dir>/<name>-Setup.exe（内嵌 Tkinter 安装向导、payload.zip 与 Uninstall.exe）。"""
    if os.name != "nt":
        raise RuntimeError("独立安装程序目前仅支持在 Windows 上生成")
    out_dir = Path(out_dir)
    exe_path = Path(exe_path)
    work = Path(work) if work else None
    name = app_name
    exe_name = name + ".exe"
    app_version = (app_version or "1.0.0").strip()
    publisher = (author or "").strip() or "PyPacker"
    slug = re.sub(r"[^0-9A-Za-z_.-]+", "_", name).strip("_") or "App"
    app_id = "PyPacker_%s_%s" % (slug[:40], uuid.uuid5(uuid.NAMESPACE_URL, "pypacker:" + name).hex[:8])
    redirect_clean = []
    for d in redirect_dirs or []:
        s = str(d).replace("\\", "/").strip("/")
        if s and ".." not in s.split("/") and s not in redirect_clean:
            redirect_clean.append(s)
    user_keep_dirs = _clean_rel_patterns(list(keep_dirs or []), "安装时额外保留目录", allow_glob=False)
    user_keep_files = _clean_rel_patterns(list(keep_files or []), "安装时额外保留文件", allow_glob=True)
    keep_dirs_all = sorted({x.lower(): x for x in (["data", "instance"] + redirect_clean + user_keep_dirs)}.values())
    default_dir = (default_install_dir or "").strip().strip('"')

    own_temp = None
    if work is None:
        own_temp = Path(tempfile.mkdtemp(prefix="pp_setupexe_"))
        staging = own_temp
    else:
        staging = work / "installer_exe"
        if staging.exists():
            shutil.rmtree(str(staging), ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
    try:
        if logger:
            logger.log("收集独立安装程序 payload（%s）…" % ("单文件" if onefile else "目录版"))
        payload = staging / "payload"
        fill_payload(payload, onefile=onefile, engine=engine, out_dir=out_dir, name=name,
                     exe_path=exe_path, work=work, keep_dirs_all=keep_dirs_all,
                     cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            raise InstallerCancelled()

        payload_zip = staging / "payload.zip"
        nfiles = 0
        with zipfile.ZipFile(str(payload_zip), "w", zipfile.ZIP_DEFLATED) as zf:
            for cur, dirs, files in os.walk(str(payload), topdown=True, followlinks=False):
                if cancel_event is not None and cancel_event.is_set():
                    raise InstallerCancelled()
                curp = Path(cur)
                keep = []
                for d in sorted(dirs):
                    dp = curp / d
                    if dp.is_symlink() or getattr(os.path, "isjunction", lambda x: False)(str(dp)):
                        continue
                    if d == "__pycache__":
                        continue
                    keep.append(d)
                dirs[:] = keep
                for f in sorted(files):
                    fp = curp / f
                    if fp.is_symlink():
                        continue
                    rel = fp.relative_to(payload).as_posix()
                    zf.write(_long_path(fp), rel)
                    nfiles += 1
        if logger:
            logger.log("payload 已压缩：%d 个文件，%.1f MB" % (
                nfiles, payload_zip.stat().st_size / 1024 / 1024))

        uninstaller_src = staging / "uninstall_main.py"
        uninstaller_src.write_text(
            _render(UNINSTALL_EXE_TEMPLATE, {
                "__APP_NAME__": repr(name),
                "__APP_VERSION__": repr(app_version),
                "__APP_EXE__": repr(exe_name),
                "__APP_ID__": repr(app_id),
                "__KEEP_DIRS__": repr(keep_dirs_all),
                "__EXTRA_KEEP_FILES__": repr(user_keep_files),
            }),
            encoding="utf-8", newline="\n",
        )
        setup_src = staging / "setup_main.py"
        setup_src.write_text(
            _render(SETUP_EXE_TEMPLATE, {
                "__APP_NAME__": repr(name),
                "__APP_VERSION__": repr(app_version),
                "__APP_EXE__": repr(exe_name),
                "__APP_PUBLISHER__": repr(publisher),
                "__APP_ID__": repr(app_id),
                "__APP_WINDOWED__": repr(bool(windowed)),
                "__KEEP_DIRS__": repr(keep_dirs_all),
                "__EXTRA_KEEP_FILES__": repr(user_keep_files),
                "__DEFAULT_INSTALL_DIR__": repr(default_dir),
            }),
            encoding="utf-8", newline="\n",
        )

        un_dist = staging / "dist_uninstaller"
        un_work = staging / "build_uninstaller"
        un_spec = staging / "spec_uninstaller"
        cmd_un = [
            py_exe, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
            "--onefile", "--windowed", "--name", "uninstall",
            "--distpath", str(un_dist), "--workpath", str(un_work), "--specpath", str(un_spec),
        ]
        if icon and Path(icon).is_file():
            cmd_un += ["--icon", str(icon)]
        cmd_un.append(str(uninstaller_src))
        if logger:
            logger.log("冻结卸载程序 Uninstall.exe …")
        run_build(cmd_un, "冻结卸载程序")
        un_built = un_dist / "uninstall.exe"
        if not un_built.is_file():
            raise RuntimeError("PyInstaller 未生成卸载程序：%s" % un_built)
        uninstaller_exe = staging / "uninstall.exe"
        shutil.copy2(str(un_built), str(uninstaller_exe))

        setup_dist = staging / "dist_setup"
        setup_work = staging / "build_setup"
        setup_spec = staging / "spec_setup"
        cmd_setup = [
            py_exe, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
            "--onefile", "--windowed", "--name", "setup",
            "--distpath", str(setup_dist), "--workpath", str(setup_work), "--specpath", str(setup_spec),
            "--add-data", "%s%s%s" % (payload_zip, os.pathsep, "payload"),
            "--add-data", "%s%s%s" % (uninstaller_exe, os.pathsep, "payload"),
        ]
        if icon and Path(icon).is_file():
            cmd_setup += ["--icon", str(icon)]
        cmd_setup.append(str(setup_src))
        if logger:
            logger.log("冻结安装向导 Setup.exe（内嵌 payload 与卸载程序）…")
        run_build(cmd_setup, "冻结安装向导")
        setup_built = setup_dist / "setup.exe"
        if not setup_built.is_file():
            raise RuntimeError("PyInstaller 未生成安装向导：%s" % setup_built)

        final_path = out_dir / (name + "-Setup.exe")
        try:
            _replace_file(setup_built, final_path)
        except OSError as exc:
            raise RuntimeError("写入独立安装程序失败（可能旧 Setup.exe 正在运行）：%s（%s）" % (final_path, exc))
        if logger:
            logger.log("独立安装程序已生成：%s（%.1f MB）" % (
                final_path, final_path.stat().st_size / 1024 / 1024))
        return final_path
    finally:
        if own_temp is not None:
            shutil.rmtree(str(own_temp), ignore_errors=True)


# ============================================================ 安装向导模板（PyInstaller 冻结）

SETUP_EXE_TEMPLATE = r'''# -*- coding: utf-8 -*-
"""__APP_NAME__ 图形安装向导（PyPacker 生成，PyInstaller 冻结，目标机无需 Python）。"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

APP_NAME = __APP_NAME__
APP_VERSION = __APP_VERSION__
APP_EXE = __APP_EXE__
APP_PUBLISHER = __APP_PUBLISHER__
APP_ID = __APP_ID__
APP_WINDOWED = __APP_WINDOWED__
KEEP_DIRS = __KEEP_DIRS__
EXTRA_KEEP_FILES = __EXTRA_KEEP_FILES__
DEFAULT_INSTALL_DIR = __DEFAULT_INSTALL_DIR__
MANIFEST_NAME = ".pypacker_install.json"
CONFIG_EXTS = {".ini", ".cfg", ".conf", ".json", ".yaml", ".yml", ".toml", ".env",
               ".db", ".sqlite", ".sqlite3", ".key", ".pem"}


def _bundle_file(*parts):
    base = getattr(sys, "_MEIPASS", None) or str(Path(__file__).resolve().parent)
    return Path(base).joinpath(*parts)


def _long(path):
    s = os.path.abspath(str(path))
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def _match_path(path, patterns):
    low = str(path).replace("\\", "/").strip("/").lower()
    for raw in patterns or []:
        pat = str(raw).replace("\\", "/").strip().strip("/").lower()
        if not pat:
            continue
        if low == pat or low.startswith(pat + "/"):
            return True
        try:
            if fnmatch.fnmatchcase(low, pat):
                return True
            if fnmatch.fnmatchcase(low, pat.rstrip("/") + "/*"):
                return True
        except Exception:
            continue
    return False


def _preserve_rel(rel_str):
    rel = Path(rel_str)
    if rel_str == "_internal/src/config.py":
        return True
    if _match_path(rel_str, EXTRA_KEEP_FILES):
        return True
    if rel.parts and rel.parts[0].lower() == "_internal":
        return False
    return rel.suffix.lower() in CONFIG_EXTS


def _default_dir():
    if DEFAULT_INSTALL_DIR:
        return Path(os.path.expandvars(os.path.expanduser(DEFAULT_INSTALL_DIR)))
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "Programs" / APP_NAME


def _existing_install_dir():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + APP_ID) as k:
            val, _ = winreg.QueryValueEx(k, "InstallLocation")
            p = Path(os.path.expandvars(str(val)))
            if (p / MANIFEST_NAME).is_file():
                return p
    except Exception:
        pass
    return None


def _check_target(install_dir, force_dir=False):
    setup_dir = Path(sys.executable).resolve().parent
    if install_dir == setup_dir or install_dir in setup_dir.parents:
        return "err:安装目录不能是安装包所在目录或其上级目录：%s" % install_dir
    manifest_path = install_dir / MANIFEST_NAME
    old_app = ""
    other_app = False
    if manifest_path.is_file():
        try:
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            old_app = str(mf.get("app") or "")
            if old_app and old_app != APP_NAME:
                other_app = True
        except Exception:
            other_app = True
    if other_app and not force_dir:
        return "other:%s" % (old_app or "未知")
    if install_dir.exists() and not manifest_path.is_file():
        try:
            nonempty = any(install_dir.iterdir())
        except OSError:
            nonempty = True
        if nonempty and not force_dir:
            return "nonempty"
    return ""


def _find_running(exe_name):
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + exe_name, "/NH", "/FO", "CSV"],
                           capture_output=True, text=True, timeout=10, errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        low = exe_name.lower()
        for line in out.splitlines():
            s = line.strip().lower()
            if s.startswith('"' + low + '"') or s.startswith(low + ","):
                return True
        return False
    except Exception:
        return False


def _kill_running(exe_name):
    if not _find_running(exe_name):
        return
    try:
        subprocess.run(["taskkill", "/F", "/T", "/IM", exe_name], capture_output=True, timeout=15)
        time.sleep(0.8)
    except Exception:
        pass


def _shell_folder(reg_name, fallback):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, reg_name)
            return Path(os.path.expandvars(val))
    except Exception:
        return fallback


def _start_menu_dir():
    fallback = (Path(os.environ.get("APPDATA", str(Path.home())))
                / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return _shell_folder("Programs", fallback) / APP_NAME


def _desktop_dir():
    return _shell_folder("Desktop", Path.home() / "Desktop")


def _ps_quote(p):
    return "'" + str(p).replace("'", "''") + "'"


def _create_lnk(lnk_path, target, cwd=""):
    try:
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
        parts = [
            "$ws = New-Object -ComObject WScript.Shell",
            "$s = $ws.CreateShortcut(" + _ps_quote(lnk_path) + ")",
            "$s.TargetPath = " + _ps_quote(target),
        ]
        if cwd:
            parts.append("$s.WorkingDirectory = " + _ps_quote(cwd))
        parts.append("$s.Save()")
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "; ".join(parts)],
                       capture_output=True, timeout=20, creationflags=0x08000000)
        return True
    except Exception:
        return False


def _register_uninstall(install_dir):
    try:
        import winreg
        key_path = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + APP_ID
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(install_dir / APP_EXE))
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, '"%s"' % (install_dir / "uninstall.exe"))
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        pass


def _backup_data(install_dir, progress):
    existing = [install_dir / n for n in KEEP_DIRS if (install_dir / n).is_dir()]
    if not existing:
        return None
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = install_dir.parent / ("%s-data-backup-%s.zip" % (APP_NAME, ts))
    try:
        with zipfile.ZipFile(str(dst), "w", zipfile.ZIP_DEFLATED) as z:
            for d in existing:
                for p in d.rglob("*"):
                    if p.is_file():
                        z.write(str(p), p.relative_to(install_dir).as_posix())
        progress("已备份数据：%s" % dst, 0, 0)
        return dst
    except Exception as exc:
        progress("警告：备份数据失败：%s" % exc, 0, 0)
        return None


def _bytes_same(dst, data):
    try:
        if os.path.getsize(_long(dst)) != len(data):
            return False
        with open(_long(dst), "rb") as f:
            return f.read() == data
    except OSError:
        return False


def install_worker(install_dir, shortcuts, launch, backup, force_dir, progress):
    code = _check_target(install_dir, force_dir)
    if code:
        if code.startswith("other:"):
            raise RuntimeError("目标目录已安装其他应用（%s）：%s" % (code[6:], install_dir))
        if code == "nonempty":
            raise RuntimeError("目标目录非空且不是已有安装：%s" % install_dir)
        raise RuntimeError(code[4:])
    payload_zip = _bundle_file("payload", "payload.zip")
    uninstaller_src = _bundle_file("payload", "uninstall.exe")
    if not payload_zip.is_file() or not uninstaller_src.is_file():
        raise RuntimeError("安装包不完整（缺少内嵌 payload/uninstall.exe）")
    install_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = install_dir / MANIFEST_NAME
    if manifest_path.is_file():
        progress("检测到已有安装，按升级方式保留数据与配置", 0, 0)
    _kill_running(APP_EXE)
    if backup:
        _backup_data(install_dir, progress)

    installed = []
    preserved = []
    preserved_new = []
    with zipfile.ZipFile(str(payload_zip)) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total = len(infos)
        for idx, info in enumerate(infos, 1):
            raw = info.filename.replace("\\", "/")
            if not raw or raw.startswith("/") or ".." in raw.split("/"):
                continue
            rel = Path(raw)
            if _match_path(raw, KEEP_DIRS):
                continue
            dst = install_dir / rel
            if dst.exists() and _preserve_rel(raw):
                preserved.append(raw)
                if dst.is_file():
                    with zf.open(info) as s:
                        data = s.read()
                    if not _bytes_same(dst, data):
                        newp = dst.with_name(dst.name + ".new")
                        os.makedirs(_long(newp.parent), exist_ok=True)
                        with open(_long(newp), "wb") as f:
                            f.write(data)
                        preserved_new.append(raw + ".new")
                progress("保留现有配置：%s" % raw, idx, total)
                continue
            if dst.exists() and dst.is_dir():
                raise RuntimeError("目标路径是目录，无法覆盖：%s" % dst)
            os.makedirs(_long(dst.parent), exist_ok=True)
            with zf.open(info) as s, open(_long(dst), "wb") as d:
                shutil.copyfileobj(s, d, 1024 * 1024)
            installed.append(raw)
            progress("安装：%s" % raw, idx, total)

    un_dst = install_dir / "uninstall.exe"
    os.makedirs(_long(un_dst.parent), exist_ok=True)
    shutil.copy2(_long(uninstaller_src), _long(un_dst))
    installed.append("uninstall.exe")

    manifest = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "installed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "install_dir": str(install_dir),
        "exe": APP_EXE,
        "files": sorted(set(installed)),
        "preserved": preserved,
        "preserved_new": sorted(set(preserved_new)),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if shortcuts:
        sm = _start_menu_dir()
        target = install_dir / APP_EXE
        _create_lnk(sm / (APP_NAME + ".lnk"), target, cwd=install_dir)
        _create_lnk(sm / ("卸载 " + APP_NAME + ".lnk"), un_dst, cwd=install_dir)
        _create_lnk(_desktop_dir() / (APP_NAME + ".lnk"), target, cwd=install_dir)
    _register_uninstall(install_dir)
    progress("安装完成，正在收尾…", total, total)
    if launch:
        try:
            flags = 0x08000000 if APP_WINDOWED else 0x00000010
            subprocess.Popen([str(install_dir / APP_EXE)], cwd=str(install_dir), creationflags=flags)
        except Exception:
            pass
    return {"dir": str(install_dir), "files": len(installed), "preserved": len(preserved)}


def run_headless(args):
    install_dir = Path(args.dir).expanduser().resolve() if args.dir else _default_dir().resolve()
    if not install_dir.is_absolute():
        print("错误：安装目录必须是绝对路径：%s" % install_dir)
        return 1
    code = _check_target(install_dir, bool(args.force_dir))
    if code:
        if code.startswith("other:"):
            print("错误：目标目录已安装其他应用（%s）：%s" % (code[6:], install_dir))
        elif code == "nonempty":
            print("错误：目标目录非空且不是已有安装（确认可加 --force-dir）：%s" % install_dir)
        else:
            print("错误：" + code[4:])
        return 1
    try:
        def prog(msg, cur, total):
            if total:
                print("[%d/%d] %s" % (cur, total, msg), flush=True)
            else:
                print("[安装] " + msg, flush=True)
        summary = install_worker(install_dir, not args.no_shortcut, not args.no_launch,
                                 bool(args.backup_data), bool(args.force_dir), prog)
        print("安装完成：%s（%d 个文件，保留配置 %d 个）" % (
            summary["dir"], summary["files"], summary["preserved"]), flush=True)
        return 0
    except Exception as exc:
        print("安装失败：%s" % exc, flush=True)
        return 1


def run_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(APP_NAME + " 安装")
    root.geometry("640x460")
    root.resizable(False, False)

    main = ttk.Frame(root, padding=18)
    main.pack(fill="both", expand=True)
    ttk.Label(main, text=APP_NAME, font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
    ttk.Label(main, text="版本 %s" % APP_VERSION, foreground="#666").pack(anchor="w", pady=(2, 12))

    dir_var = tk.StringVar()
    init_dir = _existing_install_dir() or _default_dir()
    dir_var.set(str(init_dir))

    row = ttk.Frame(main)
    row.pack(fill="x", pady=(0, 4))
    ttk.Label(row, text="安装目录：").pack(side="left")
    entry = ttk.Entry(row, textvariable=dir_var)
    entry.pack(side="left", fill="x", expand=True, padx=(4, 6))

    def browse():
        cur = Path(os.path.expandvars(os.path.expanduser(dir_var.get().strip().strip('"'))))
        initial = cur if cur.is_dir() else (cur.parent if cur.parent.is_dir() else Path.home())
        chosen = filedialog.askdirectory(parent=root, title="选择安装目录", initialdir=str(initial))
        if chosen:
            dir_var.set(chosen)

    browse_btn = ttk.Button(row, text="浏览…", command=browse, width=8)
    browse_btn.pack(side="left")
    hint = ttk.Label(main, text="默认安装到当前用户目录，无需管理员权限；选择已有安装目录将按升级处理（保留 data 与配置）",
                     foreground="#777", wraplength=580)
    hint.pack(anchor="w", pady=(0, 12))

    opt_frame = ttk.LabelFrame(main, text="安装选项", padding=10)
    opt_frame.pack(fill="x", pady=(0, 12))
    v_shortcut = tk.BooleanVar(value=True)
    v_launch = tk.BooleanVar(value=True)
    v_backup = tk.BooleanVar(value=False)
    cb1 = ttk.Checkbutton(opt_frame, text="创建开始菜单和桌面快捷方式", variable=v_shortcut)
    cb1.pack(anchor="w")
    cb2 = ttk.Checkbutton(opt_frame, text="安装完成后启动程序", variable=v_launch)
    cb2.pack(anchor="w")
    cb3 = ttk.Checkbutton(opt_frame, text="升级前备份已有数据目录（data 等）", variable=v_backup)
    cb3.pack(anchor="w")

    status_var = tk.StringVar(value="点击「开始安装」")
    ttk.Label(main, textvariable=status_var, foreground="#333").pack(anchor="w", pady=(0, 4))
    prog = ttk.Progressbar(main, mode="determinate", maximum=100)
    prog.pack(fill="x", pady=(0, 14))

    btn_frame = ttk.Frame(main)
    btn_frame.pack(fill="x")
    install_btn = ttk.Button(btn_frame, text="开始安装", width=16)
    install_btn.pack(side="right")
    cancel_btn = ttk.Button(btn_frame, text="取消", width=10, command=root.destroy)
    cancel_btn.pack(side="right", padx=(0, 8))

    q = queue.Queue()
    installing = [False]
    widgets = (entry, browse_btn, cb1, cb2, cb3, install_btn, cancel_btn)

    def poll():
        try:
            while True:
                item = q.get_nowait()
                kind = item[0]
                if kind == "status":
                    status_var.set(item[1])
                elif kind == "progress":
                    cur, total = item[1], item[2]
                    if total > 0:
                        prog["value"] = min(100, cur * 100.0 / total)
                elif kind == "done":
                    installing[0] = False
                    prog["value"] = 100
                    status_var.set("安装完成")
                    show_finish(item[1])
                    return
                elif kind == "error":
                    installing[0] = False
                    status_var.set("安装失败")
                    messagebox.showerror("安装失败", item[1], parent=root)
                    for w in widgets:
                        try:
                            w.configure(state="normal")
                        except Exception:
                            pass
                    return
        except queue.Empty:
            pass
        if installing[0]:
            root.after(100, poll)

    def show_finish(summary):
        for w in main.winfo_children():
            w.destroy()
        ttk.Label(main, text="安装完成", font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
        ttk.Label(main, text="%s 已安装到：\n%s" % (APP_NAME, summary["dir"]),
                  wraplength=580, justify="left").pack(anchor="w", pady=(10, 6))
        ttk.Label(main, text="写入/更新 %d 个文件，保留现有配置 %d 个" % (
            summary["files"], summary["preserved"]), foreground="#666").pack(anchor="w", pady=(0, 18))
        f = ttk.Frame(main)
        f.pack(fill="x", pady=(20, 0))
        target = Path(summary["dir"]) / APP_EXE
        ttk.Button(f, text="完成", width=12, command=root.destroy).pack(side="right")
        ttk.Button(f, text="打开安装目录", width=14,
                   command=lambda: os.startfile(str(Path(summary["dir"])))).pack(side="right", padx=(0, 8))
        ttk.Button(f, text="启动程序", width=12,
                   command=lambda: subprocess.Popen([str(target)], cwd=str(target.parent))).pack(side="right", padx=(0, 8))

    def start_install():
        raw = dir_var.get().strip().strip('"')
        if not raw:
            messagebox.showerror("目录无效", "请选择安装目录", parent=root)
            return
        install_dir = Path(os.path.expandvars(os.path.expanduser(raw))).resolve()
        force_dir = False
        code = _check_target(install_dir, False)
        if code.startswith("other:"):
            if not messagebox.askyesno("目标目录已有其他应用",
                                       "目标目录已安装其他应用（%s）：\n%s\n\n继续将覆盖其安装清单，是否继续？" % (code[6:], install_dir),
                                       parent=root):
                return
            force_dir = True
        elif code == "nonempty":
            if not messagebox.askyesno("目录非空",
                                       "目标目录非空且不是已有安装：\n%s\n\n确定仍要安装到该目录吗？" % install_dir,
                                       parent=root):
                return
            force_dir = True
        elif code:
            messagebox.showerror("目录无效", code[4:], parent=root)
            return
        installing[0] = True
        for w in widgets:
            try:
                w.configure(state="disabled")
            except Exception:
                pass
        status_var.set("正在安装…")
        prog["value"] = 0

        def worker():
            try:
                def cb(msg, cur, total):
                    q.put(("status", msg))
                    if total:
                        q.put(("progress", cur, total))
                summary = install_worker(install_dir, bool(v_shortcut.get()), bool(v_launch.get()),
                                         bool(v_backup.get()), force_dir, cb)
                q.put(("done", summary))
            except Exception as exc:
                q.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        root.after(100, poll)

    install_btn.configure(command=start_install)

    def on_close():
        if installing[0]:
            messagebox.showinfo("正在安装", "安装正在进行，请稍候…", parent=root)
            return
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="%s 图形安装程序" % APP_NAME)
    ap.add_argument("--silent", action="store_true", help="静默安装（不打开窗口）")
    ap.add_argument("--dir", default="", help="指定安装目录（提供此参数时按命令行安装）")
    ap.add_argument("--no-shortcut", action="store_true", help="不创建快捷方式")
    ap.add_argument("--no-launch", action="store_true", help="安装后不启动程序")
    ap.add_argument("--backup-data", action="store_true", help="升级前备份已有数据目录")
    ap.add_argument("--force-dir", action="store_true", help="允许安装到非空/其他应用目录")
    args = ap.parse_args(argv)
    if args.silent or args.dir:
        return run_headless(args)
    return run_gui()


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:
        code = 1
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb
            _r = _tk.Tk()
            _r.withdraw()
            _mb.showerror("安装程序错误", str(exc))
            _r.destroy()
        except Exception:
            pass
    raise SystemExit(code)
'''

# ============================================================ 卸载器模板（PyInstaller 冻结）

UNINSTALL_EXE_TEMPLATE = r'''# -*- coding: utf-8 -*-
"""__APP_NAME__ 图形卸载程序（PyPacker 生成，PyInstaller 冻结，目标机无需 Python）。"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP_NAME = __APP_NAME__
APP_VERSION = __APP_VERSION__
APP_EXE = __APP_EXE__
APP_ID = __APP_ID__
KEEP_DIRS = __KEEP_DIRS__
EXTRA_KEEP_FILES = __EXTRA_KEEP_FILES__
MANIFEST_NAME = ".pypacker_install.json"
CONFIG_EXTS = {".ini", ".cfg", ".conf", ".json", ".yaml", ".yml", ".toml", ".env",
               ".db", ".sqlite", ".sqlite3", ".key", ".pem"}


def _long(path):
    s = os.path.abspath(str(path))
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def _inside(path, root):
    try:
        p = os.path.normcase(os.path.abspath(str(path)))
        r = os.path.normcase(os.path.abspath(str(root)))
        return os.path.commonpath([p, r]) == r
    except Exception:
        return False


def _is_link(p):
    try:
        return p.is_symlink() or getattr(os.path, "isjunction", lambda x: False)(str(p))
    except Exception:
        return False


def _remove_link_or_dir(p):
    try:
        if _is_link(p):
            if p.is_symlink():
                try:
                    os.unlink(_long(p))
                except OSError:
                    os.rmdir(str(p))
            else:
                os.rmdir(str(p))
        elif p.is_dir():
            shutil.rmtree(str(p), ignore_errors=True)
    except OSError:
        pass


def _match_path(path, patterns):
    low = str(path).replace("\\", "/").strip("/").lower()
    for raw in patterns or []:
        pat = str(raw).replace("\\", "/").strip().strip("/").lower()
        if not pat:
            continue
        if low == pat or low.startswith(pat + "/"):
            return True
        try:
            if fnmatch.fnmatchcase(low, pat):
                return True
            if fnmatch.fnmatchcase(low, pat.rstrip("/") + "/*"):
                return True
        except Exception:
            continue
    return False


def _is_kept_file(rel_posix):
    if rel_posix == "_internal/src/config.py":
        return True
    if _match_path(rel_posix, EXTRA_KEEP_FILES):
        return True
    low = rel_posix.lower()
    if low.startswith("_internal/"):
        return False
    return Path(rel_posix).suffix.lower() in CONFIG_EXTS


def _find_running(exe_name):
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + exe_name, "/NH", "/FO", "CSV"],
                           capture_output=True, text=True, timeout=10, errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        low = exe_name.lower()
        for line in out.splitlines():
            s = line.strip().lower()
            if s.startswith('"' + low + '"') or s.startswith(low + ","):
                return True
        return False
    except Exception:
        return False


def _kill_running(exe_name):
    if not _find_running(exe_name):
        return
    try:
        subprocess.run(["taskkill", "/F", "/T", "/IM", exe_name], capture_output=True, timeout=15)
        time.sleep(0.8)
    except Exception:
        pass


def _shell_folder(reg_name, fallback):
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            val, _ = winreg.QueryValueEx(k, reg_name)
            return Path(os.path.expandvars(val))
    except Exception:
        return fallback


def _start_menu_dir():
    fallback = (Path(os.environ.get("APPDATA", str(Path.home())))
                / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return _shell_folder("Programs", fallback) / APP_NAME


def _desktop_dir():
    return _shell_folder("Desktop", Path.home() / "Desktop")


def _schedule_self_delete():
    exe = Path(sys.executable).resolve()
    install_dir = exe.parent
    try:
        cmdline = 'ping 127.0.0.1 -n 3 >nul & del /f /q "%s" & rmdir "%s"' % (exe, install_dir)
        subprocess.Popen(cmdline, shell=True, creationflags=0x08000000,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
    except Exception:
        pass


def _load_manifest(install_dir):
    manifest_path = install_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return None, "当前目录不是安装目录（缺少 %s）：%s" % (MANIFEST_NAME, install_dir)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, "安装清单损坏，无法卸载：%s" % exc
    recorded = str(manifest.get("install_dir") or "")
    if recorded and os.path.normcase(os.path.abspath(recorded)) != os.path.normcase(os.path.abspath(str(install_dir))):
        return None, "安装清单记录的安装目录与本目录不一致：%s" % recorded
    return manifest, ""


def uninstall_worker(purge_data, force_purge, progress):
    install_dir = Path(sys.executable).resolve().parent
    manifest, err = _load_manifest(install_dir)
    if err:
        raise RuntimeError(err)
    _kill_running(APP_EXE)
    removed = 0
    failed = 0
    self_name = "uninstall.exe"
    manifest_path = install_dir / MANIFEST_NAME
    files = list(manifest.get("files", []))
    always = list(manifest.get("preserved_new", []))
    for rel in files:
        rel_norm = str(rel).replace("\\", "/")
        if rel_norm == self_name or _is_kept_file(rel_norm):
            continue
        p = install_dir / rel
        if not _inside(p, install_dir):
            continue
        try:
            if p.is_file() or p.is_symlink():
                os.unlink(_long(p))
                removed += 1
        except OSError:
            failed += 1
    for rel in always:
        p = install_dir / rel
        if _inside(p, install_dir):
            try:
                if p.is_file() or p.is_symlink():
                    os.unlink(_long(p))
                    removed += 1
            except OSError:
                failed += 1

    try:
        sm = _start_menu_dir()
        for nm in (APP_NAME + ".lnk", "卸载 " + APP_NAME + ".lnk"):
            p = sm / nm
            if p.exists():
                p.unlink()
        try:
            sm.rmdir()
        except OSError:
            pass
        desk = _desktop_dir() / (APP_NAME + ".lnk")
        if desk.exists():
            desk.unlink()
    except Exception:
        pass
    try:
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,
                             "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + APP_ID)
        except OSError:
            pass
    except Exception:
        pass

    warning = ""
    if purge_data:
        progress("正在删除数据目录…")
        for n in sorted(set(list(KEEP_DIRS) + ["data", "instance"])):
            d = install_dir / n
            if _inside(d, install_dir) and (d.exists() or _is_link(d)):
                _remove_link_or_dir(d)
        for rel in list(manifest.get("files", [])) + list(manifest.get("preserved", [])) + list(manifest.get("preserved_new", [])):
            if str(rel).replace("\\", "/") == self_name:
                continue
            p = install_dir / rel
            if _inside(p, install_dir):
                try:
                    if p.is_file():
                        os.unlink(_long(p))
                        removed += 1
                except OSError:
                    failed += 1
        leftovers = []
        dirs_all = []
        links = []
        for cur, dirs, fnames in os.walk(str(install_dir), topdown=True, followlinks=False):
            curp = Path(cur)
            keep = []
            for d in dirs:
                dp = curp / d
                if _is_link(dp):
                    links.append(dp)
                else:
                    keep.append(d)
            dirs[:] = keep
            dirs_all.append(curp)
            for f in fnames:
                fp = curp / f
                rel = fp.relative_to(install_dir).as_posix()
                if _is_link(fp):
                    links.append(fp)
                elif rel in (self_name, MANIFEST_NAME):
                    continue
                elif fp.is_file():
                    leftovers.append(fp)
        for lp in links:
            _remove_link_or_dir(lp)
        if leftovers and not force_purge:
            names = "、".join(str(p.relative_to(install_dir)) for p in leftovers[:8])
            warning = "保留 %d 个未知文件未删除（可运行 uninstall.exe --silent --purge-data --force-purge 强制清除）：%s" % (
                len(leftovers), names)
            return {"removed": removed, "failed": failed, "warning": warning}
        for fp in leftovers:
            try:
                os.unlink(_long(fp))
                removed += 1
            except OSError:
                failed += 1
        for d in sorted(dirs_all, key=lambda x: len(x.parts), reverse=True):
            if d != install_dir:
                try:
                    d.rmdir()
                except OSError:
                    pass
    if failed:
        warning = "有 %d 个文件未能删除（可能被占用或只读）；已保留安装清单与卸载程序，处理后可重试" % failed
        return {"removed": removed, "failed": failed, "warning": warning}
    try:
        manifest_path.unlink()
    except OSError:
        pass
    progress("正在清理程序文件…")
    _schedule_self_delete()
    return {"removed": removed, "failed": failed, "warning": warning}


def run_headless(args):
    try:
        res = uninstall_worker(bool(args.purge_data), bool(args.force_purge),
                               lambda msg: print("[卸载] " + msg, flush=True))
        if res.get("warning"):
            print("[卸载] " + res["warning"], flush=True)
        print("卸载完成：删除 %d 个文件%s" % (
            res["removed"], "，%d 个未能删除" % res["failed"] if res["failed"] else ""), flush=True)
        if res.get("warning"):
            return 1
        return 0 if res["failed"] == 0 else 1
    except Exception as exc:
        print("卸载失败：%s" % exc, flush=True)
        return 1


def run_gui():
    import tkinter as tk
    from tkinter import messagebox, ttk

    install_dir = Path(sys.executable).resolve().parent
    manifest, err = _load_manifest(install_dir)
    root = tk.Tk()
    root.title("卸载 " + APP_NAME)
    root.geometry("540x330")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="卸载 " + APP_NAME, font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
    if err:
        ttk.Label(frame, text=err, wraplength=480, foreground="#b00").pack(anchor="w", pady=(12, 0))
        ttk.Button(frame, text="关闭", command=root.destroy).pack(side="right", pady=(20, 0))
        root.mainloop()
        return 1
    ttk.Label(frame, text="版本 %s\n安装位置：%s" % (APP_VERSION, install_dir),
              foreground="#555", justify="left").pack(anchor="w", pady=(4, 14))
    ttk.Label(frame, text="默认保留 data 数据目录与现场配置，只删除程序文件、快捷方式和卸载项。",
              wraplength=490).pack(anchor="w")
    v_purge = tk.BooleanVar(value=False)
    cb = ttk.Checkbutton(frame, text="同时删除数据目录与现场配置（不可恢复）", variable=v_purge)
    cb.pack(anchor="w", pady=(12, 0))
    status_var = tk.StringVar(value="")
    ttk.Label(frame, textvariable=status_var, foreground="#555").pack(anchor="w", pady=(12, 0))
    f = ttk.Frame(frame)
    f.pack(side="bottom", fill="x", pady=(10, 0))
    btn_un = ttk.Button(f, text="开始卸载", width=14)
    btn_un.pack(side="right")
    btn_cancel = ttk.Button(f, text="取消", width=10, command=root.destroy)
    btn_cancel.pack(side="right", padx=(0, 8))

    result = {"code": 1}

    def do_uninstall():
        purge = bool(v_purge.get())
        if not messagebox.askyesno("确认卸载",
                                   "确定要卸载 %s 吗？%s" % (
                                       APP_NAME, "\n\n将同时删除数据目录与配置，且不可恢复！" if purge else "\n\n数据目录与配置会保留。"),
                                   parent=root):
            return
        btn_un.configure(state="disabled")
        btn_cancel.configure(state="disabled")
        cb.configure(state="disabled")
        status_var.set("正在卸载…")
        root.update_idletasks()

        def worker():
            try:
                res = uninstall_worker(purge, False, lambda m: None)
                try:
                    root.after(0, lambda: finish(res))
                except Exception:
                    pass
            except Exception as exc:
                try:
                    root.after(0, lambda e=exc: fail(str(e)))
                except Exception:
                    pass

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def finish(res):
        msg = "卸载完成：删除 %d 个文件" % res["removed"]
        if res.get("warning"):
            msg += "\n\n" + res["warning"]
        elif res["failed"]:
            msg += "\n\n有 %d 个文件未能删除（可能被占用）" % res["failed"]
        messagebox.showinfo("卸载完成", msg, parent=root)
        result["code"] = 0 if not res.get("warning") and not res["failed"] else 1
        root.destroy()

    def fail(msg):
        messagebox.showerror("卸载失败", msg, parent=root)
        root.destroy()

    btn_un.configure(command=do_uninstall)
    root.mainloop()
    return result["code"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="%s 图形卸载程序" % APP_NAME)
    ap.add_argument("--silent", action="store_true", help="静默卸载")
    ap.add_argument("--purge-data", action="store_true", help="同时删除数据目录与现场配置")
    ap.add_argument("--force-purge", action="store_true", help="强制删除无法归类的未知文件")
    args = ap.parse_args(argv)
    if args.silent:
        return run_headless(args)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
'''
