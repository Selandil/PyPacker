# PyPacker 安装程序生成：把打包产物封装成“安装.bat + install.py + uninstall.py + payload”的纯 Python 一键安装包。仅标准库。
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

class InstallerCancelled(Exception):
    """生成安装程序时用户取消。"""


INSTALLER_MARKER = ".pypacker_installer"
INSTALLER_MANIFEST = ".pypacker_install.json"


def _copy_tree_filtered(src: Path, dst: Path, skip_top: set[str], logger=None, cancel_event=None) -> None:
    """复制目录树，跳过联接/符号链接、指定顶层目录与日志/缓存文件。"""
    for cur, dirs, files in os.walk(str(src)):
        if cancel_event is not None and cancel_event.is_set():
            raise InstallerCancelled()
        cur_p = Path(cur)
        rel_cur = cur_p.relative_to(src)
        kept_dirs = []
        for d in sorted(dirs):
            dp = cur_p / d
            if d == "__pycache__" or d.endswith(".build"):
                continue
            try:
                if os.path.islink(dp) or getattr(os.path, "isjunction", lambda x: False)(str(dp)):
                    continue
            except OSError:
                continue
            if len(rel_cur.parts) == 0 and d.lower() in skip_top:
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs
        for f in sorted(files):
            if f.lower().endswith((".log", ".pyc", ".pyo")):
                continue
            sp = cur_p / f
            rel = sp.relative_to(src)
            tp = dst / rel
            tp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(sp), str(tp))


def _render_install_py(app_name: str, app_version: str, exe_name: str, publisher: str,
                       app_id: str, windowed: bool, payload_preserve_dirs: list[str],
                       purge_dirs: list[str]) -> str:
    src = INSTALL_PY_TEMPLATE
    mapping = {
        "__APP_NAME__": repr(app_name),
        "__APP_VERSION__": repr(app_version),
        "__APP_EXE__": repr(exe_name),
        "__APP_PUBLISHER__": repr(publisher),
        "__APP_ID__": repr(app_id),
        "__APP_WINDOWED__": repr(bool(windowed)),
        "__PAYLOAD_PRESERVE_DIRS__": repr(list(payload_preserve_dirs)),
        "__PURGE_DIRS__": repr(list(purge_dirs)),
    }
    for k, v in mapping.items():
        src = src.replace(k, v)
    return src


def _render_uninstall_py(app_name: str, app_version: str, exe_name: str, app_id: str,
                         purge_dirs: list[str]) -> str:
    src = UNINSTALL_PY_TEMPLATE
    mapping = {
        "__APP_NAME__": repr(app_name),
        "__APP_VERSION__": repr(app_version),
        "__APP_EXE__": repr(exe_name),
        "__APP_ID__": repr(app_id),
        "__PURGE_DIRS__": repr(list(purge_dirs)),
    }
    for k, v in mapping.items():
        src = src.replace(k, v)
    return src


def _bat_install() -> str:
    return """@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 python 命令，请先安装 Python 3.12 并加入 PATH。
  pause
  exit /b 1
)
python "install.py" %*
set "RC=%ERRORLEVEL%"
echo.
if not defined PYPACKER_NO_PAUSE pause
exit /b %RC%
"""


def _bat_uninstall() -> str:
    return """@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 python 命令，无法运行卸载脚本。
  pause
  exit /b 1
)
python "uninstall.py" %*
set "RC=%ERRORLEVEL%"
echo.
if not defined PYPACKER_NO_PAUSE pause
exit /b %RC%
"""


def _usage_text(app_name: str, app_version: str, exe_name: str) -> str:
    return f"""{app_name} {app_version} — Python 版一键安装包
============================================================

一、安装 / 升级
  1. 双击本目录的「安装.bat」即可一键安装（或运行：
       python install.py
       python install.py --dir "D:\\Apps\\{app_name}"）
  2. 默认安装目录：%LOCALAPPDATA%\\Programs\\{app_name}（普通用户可写，无需管理员）
  3. 升级：把新版本安装包解压后再次运行「安装.bat」即可；安装包只替换程序文件，
     不会覆盖安装目录下的数据目录（如 data\\）和现场改过的配置文件
     （已有 config.py / config.ini / *.db 等会保留，新默认值另存为 *.new）
  4. 可选参数：
       --dir <目录>      指定安装目录
       --backup-data     升级前把已有数据目录打包备份到安装目录旁
       --no-shortcut     不创建开始菜单/桌面快捷方式
       --no-launch       安装完成后不自动启动程序
       --no-kill         升级时不自动关闭正在运行的程序

二、卸载
  在 Windows「设置 → 应用」中卸载，或运行安装目录下的 uninstall.bat。
  默认保留数据目录；加 --purge-data 可连带删除数据：
       python uninstall.py --purge-data

三、说明
  - 安装包结构：安装.bat / install.py / uninstall.py / payload\\{exe_name}
  - 需要目标机器有 Python 3.12（python 命令可用）；程序本身不依赖目标机 Python 运行；
    安装器只是复制文件、创建快捷方式、注册卸载项
  - 数据目录（如 data\\）默认不会被安装包覆盖；升级前仍建议自行备份
"""


def _find_clean_nuitka_dist(work: Path | None, exe_name: str, out_dir: Path, name: str) -> Path:
    if work is not None:
        nk_out = work / "nk_out"
        if nk_out.is_dir():
            exes = sorted((p for p in nk_out.rglob(exe_name) if p.is_file()),
                          key=lambda p: (len(p.parts), str(p)))
            if exes:
                return exes[0].parent
    base = out_dir / name
    if base.is_dir():
        return base
    raise RuntimeError("找不到 Nuitka 产物目录：%s" % (work / "nk_out" if work else base))


def make_installer(*, app_name: str, app_version: str, author: str, onefile: bool, engine: str,
                   out_dir: Path, exe_path: Path, work: Path | None, redirect_dirs: list[str],
                   windowed: bool, logger=None, cancel_event=None) -> Path:
    """生成 <out_dir>/<name>-installer/ 目录形式的纯 Python 安装包，返回目录路径。"""
    out_dir = Path(out_dir)
    exe_path = Path(exe_path)
    work = Path(work) if work else None
    name = app_name
    exe_name = name + (".exe" if os.name == "nt" else "")
    app_version = (app_version or "1.0.0").strip()
    publisher = (author or "").strip() or "PyPacker"
    slug = re.sub(r"[^0-9A-Za-z_.-]+", "_", name).strip("_") or "App"
    app_id = "PyPacker_%s_%s" % (slug[:40], uuid.uuid5(uuid.NAMESPACE_URL, "pypacker:" + name).hex[:8])
    redirect_clean = []
    for d in redirect_dirs or []:
        s = str(d).replace("\\", "/").strip("/")
        if s and ".." not in s.split("/") and s not in redirect_clean:
            redirect_clean.append(s.split("/")[0])
    purge_dirs = sorted(set(redirect_clean) | {"data", "instance"})

    final_dir = out_dir / (name + "-installer")
    marker = final_dir / INSTALLER_MARKER
    if final_dir.exists() and not marker.exists():
        raise RuntimeError("输出目录中已存在同名文件夹且不是 PyPacker 安装包目录：%s" % final_dir)
    staging = out_dir / (name + "-installer.tmp")
    if staging.exists():
        shutil.rmtree(str(staging), ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    payload = staging / "payload"
    payload.mkdir(parents=True, exist_ok=True)

    if logger:
        logger.log("创建安装包 payload（%s）…" % ("单文件" if onefile else "目录版"))
    if onefile:
        if not exe_path.is_file():
            raise RuntimeError("找不到单文件产物：%s" % exe_path)
        shutil.copy2(str(exe_path), str(payload / exe_name))
    elif engine == "nuitka":
        src_dist = _find_clean_nuitka_dist(work, exe_name, out_dir, name)
        _copy_tree_filtered(src_dist, payload, skip_top=set(redirect_clean), cancel_event=cancel_event)
        if not (payload / exe_name).is_file():
            raise RuntimeError("Nuitka 安装包 payload 中缺少 %s" % exe_name)
    else:
        # PyInstaller 目录版：只带 exe 与 _internal，避免把 exe 旁的运行期数据（data 联接等）打进安装包
        base = out_dir / name
        exe_src = base / exe_name
        if not exe_src.is_file():
            raise RuntimeError("找不到目录版产物：%s" % exe_src)
        shutil.copy2(str(exe_src), str(payload / exe_name))
        internal = base / "_internal"
        if internal.is_dir():
            _copy_tree_filtered(internal, payload / "_internal",
                                skip_top=set(redirect_clean), cancel_event=cancel_event)

    if cancel_event is not None and cancel_event.is_set():
        raise InstallerCancelled()

    (staging / "install.py").write_text(
        _render_install_py(name, app_version, exe_name, publisher, app_id, windowed,
                           redirect_clean, purge_dirs),
        encoding="utf-8", newline="\n",
    )
    (staging / "uninstall.py").write_text(
        _render_uninstall_py(name, app_version, exe_name, app_id, purge_dirs),
        encoding="utf-8", newline="\n",
    )
    (staging / "安装.bat").write_text(_bat_install().replace("\r\n", "\n").replace("\n", "\r\n"),
                                      encoding="utf-8", newline="")
    (staging / "uninstall.bat").write_text(_bat_uninstall().replace("\r\n", "\n").replace("\n", "\r\n"),
                                           encoding="utf-8", newline="")
    (staging / "使用说明.txt").write_text(_usage_text(name, app_version, exe_name),
                                          encoding="utf-8", newline="\n")
    marker_data = {
        "app_name": name, "app_version": app_version, "exe": exe_name,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "engine": engine, "onefile": bool(onefile),
    }
    (staging / INSTALLER_MARKER).write_text(json.dumps(marker_data, ensure_ascii=False, indent=2),
                                             encoding="utf-8", newline="\n")

    if final_dir.exists():
        shutil.rmtree(str(final_dir), ignore_errors=False)
        if final_dir.exists():
            raise RuntimeError("旧的安装包目录无法清理（可能仍有文件被占用）：%s" % final_dir)
    staging.rename(final_dir)
    return final_dir


# ============================================================ 生成的 install.py 模板

INSTALL_PY_TEMPLATE = r'''# -*- coding: utf-8 -*-
"""__APP_NAME__ 安装/升级脚本（由 PyPacker 自动生成，仅使用 Python 标准库）。"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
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
PAYLOAD_PRESERVE_DIRS = __PAYLOAD_PRESERVE_DIRS__
PURGE_DIRS = __PURGE_DIRS__
MANIFEST_NAME = ".pypacker_install.json"
CONFIG_EXTS = {".ini", ".cfg", ".conf", ".json", ".yaml", ".yml", ".toml", ".env",
               ".db", ".sqlite", ".sqlite3", ".key", ".pem"}


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _say(msg):
    print("[安装] " + str(msg), flush=True)


def _default_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "Programs" / APP_NAME


def _is_link(p):
    try:
        if os.path.islink(p):
            return True
        return getattr(os.path, "isjunction", lambda x: False)(str(p))
    except Exception:
        return False


def _find_running(exe_name):
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + exe_name, "/NH"],
                           capture_output=True, text=True, timeout=10, errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        return exe_name.lower() in out.lower()
    except Exception:
        return False


def _kill_running(exe_name, allow_kill=True):
    if not _find_running(exe_name):
        return False
    if not allow_kill:
        _say("警告：程序正在运行，且指定了 --no-kill，请先手动关闭 %s" % exe_name)
        return True
    _say("检测到程序正在运行，正在关闭：%s" % exe_name)
    try:
        subprocess.run(["taskkill", "/F", "/T", "/IM", exe_name], capture_output=True, timeout=15)
        time.sleep(0.8)
    except Exception:
        pass
    return True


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


def _create_lnk(lnk_path, target, args="", cwd="", icon=""):
    try:
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
        parts = [
            "$ws = New-Object -ComObject WScript.Shell",
            "$s = $ws.CreateShortcut(" + _ps_quote(lnk_path) + ")",
            "$s.TargetPath = " + _ps_quote(target),
        ]
        if args:
            parts.append("$s.Arguments = " + _ps_quote(args))
        if cwd:
            parts.append("$s.WorkingDirectory = " + _ps_quote(cwd))
        if icon:
            parts.append("$s.IconLocation = " + _ps_quote(str(icon) + ",0"))
        parts.append("$s.Save()")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-Command", "; ".join(parts)],
                           capture_output=True, timeout=20, creationflags=0x08000000)
        if r.returncode != 0:
            _say("警告：创建快捷方式失败：%s" % lnk_path)
            return False
        return True
    except Exception as exc:
        _say("警告：创建快捷方式失败：%s（%s）" % (lnk_path, exc))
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
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ,
                              '"%s" "%s"' % (sys.executable, install_dir / "uninstall.py"))
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        return True
    except Exception as exc:
        _say("警告：写入卸载注册表失败：%s" % exc)
        return False


def _preserve_rel(rel):
    s = rel.as_posix()
    if s == "_internal/src/config.py":
        return True
    if rel.parts and rel.parts[0].lower() == "_internal":
        return False
    return rel.suffix.lower() in CONFIG_EXTS


def _same_bytes(a, b):
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        return a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def _copy_file(src, dst):
    last = None
    for i in range(6):
        try:
            shutil.copy2(str(src), str(dst))
            return
        except PermissionError as exc:
            last = exc
            try:
                os.chmod(dst, 0o666)
            except OSError:
                pass
            time.sleep(0.25 * (i + 1))
    raise last


def _backup_data(install_dir):
    dirs = []
    for n in list(PAYLOAD_PRESERVE_DIRS) + list(PURGE_DIRS):
        if n and n not in dirs:
            dirs.append(n)
    existing = [install_dir / n for n in dirs if (install_dir / n).is_dir()]
    if not existing:
        _say("没有可备份的数据目录")
        return None
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = install_dir.parent / ("%s-data-backup-%s.zip" % (APP_NAME, ts))
    try:
        with zipfile.ZipFile(str(dst), "w", zipfile.ZIP_DEFLATED) as z:
            for d in existing:
                for p in d.rglob("*"):
                    if p.is_file():
                        z.write(str(p), p.relative_to(install_dir).as_posix())
        _say("已备份数据：%s" % dst)
        return dst
    except Exception as exc:
        _say("警告：备份数据失败：%s" % exc)
        return None


def install(args):
    _utf8()
    here = Path(__file__).resolve().parent
    payload = here / "payload"
    if not payload.is_dir():
        _say("错误：安装包不完整，缺少 payload 目录：%s" % payload)
        return 1
    install_dir = Path(args.dir).expanduser().resolve() if args.dir else _default_dir().resolve()
    if install_dir == here or here in install_dir.parents:
        _say("错误：安装目录不能是安装包目录本身或其子目录：%s" % install_dir)
        return 1
    if not (payload / APP_EXE).is_file():
        _say("错误：payload 中缺少主程序 %s" % APP_EXE)
        return 1

    existed = install_dir.exists()
    manifest_path = install_dir / MANIFEST_NAME
    if existed:
        if not args.no_kill:
            _kill_running(APP_EXE, allow_kill=True)
        elif _kill_running(APP_EXE, allow_kill=False):
            return 1
        if args.backup_data:
            _backup_data(install_dir)
    install_dir.mkdir(parents=True, exist_ok=True)
    _say("安装目录：%s" % install_dir)
    if manifest_path.exists():
        _say("检测到已有安装，按升级方式保留数据与配置")

    preserve_low = {n.lower() for n in PAYLOAD_PRESERVE_DIRS}
    installed = []
    preserved = []
    preserved_new = []
    for src in sorted(payload.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(payload)
        if rel.parts and rel.parts[0].lower() in preserve_low:
            continue
        dst = install_dir / rel
        if dst.exists() and _preserve_rel(rel):
            preserved.append(rel.as_posix())
            if dst.is_file() and not _same_bytes(src, dst):
                newp = dst.with_name(dst.name + ".new")
                try:
                    _copy_file(src, newp)
                    preserved_new.append(rel.as_posix() + ".new")
                    _say("保留现有配置：%s（新默认另存为 %s）" % (rel.as_posix(), newp.name))
                except OSError:
                    _say("保留现有配置：%s" % rel.as_posix())
            else:
                _say("保留现有配置：%s" % rel.as_posix())
            continue
        if dst.exists() and dst.is_dir():
            _say("错误：目标路径是目录，无法覆盖：%s" % dst)
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            _copy_file(src, dst)
        except OSError as exc:
            _say("复制失败：%s（%s）" % (rel.as_posix(), exc))
            return 1
        installed.append(rel.as_posix())

    for nm in ("uninstall.py", "uninstall.bat"):
        s = here / nm
        if s.is_file():
            try:
                _copy_file(s, install_dir / nm)
            except OSError as exc:
                _say("复制失败：%s（%s）" % (nm, exc))
                return 1
            installed.append(nm)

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

    if not args.no_shortcut:
        sm = _start_menu_dir()
        target = install_dir / APP_EXE
        _create_lnk(sm / (APP_NAME + ".lnk"), target, cwd=install_dir, icon=target)
        unins_bat = install_dir / "uninstall.bat"
        if unins_bat.is_file():
            _create_lnk(sm / ("卸载 " + APP_NAME + ".lnk"), unins_bat, cwd=install_dir)
        _create_lnk(_desktop_dir() / (APP_NAME + ".lnk"), target, cwd=install_dir, icon=target)
    _register_uninstall(install_dir)

    _say("安装/升级完成：%s（写入/更新 %d 个文件，保留配置 %d 个）" % (
        install_dir, len(installed), len(preserved)))
    if not args.no_launch:
        try:
            flags = 0x08000000 if APP_WINDOWED else 0x00000010
            subprocess.Popen([str(install_dir / APP_EXE)], cwd=str(install_dir), creationflags=flags)
            _say("已启动：%s" % APP_EXE)
        except Exception as exc:
            _say("暂未自动启动（可手动双击 exe）：%s" % exc)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="%s 安装/升级程序" % APP_NAME)
    ap.add_argument("--dir", default="", help="安装目录（默认 %%LOCALAPPDATA%%\\Programs\\%s）" % APP_NAME)
    ap.add_argument("--backup-data", action="store_true", help="升级前把已有数据目录打包备份")
    ap.add_argument("--no-shortcut", action="store_true", help="不创建开始菜单/桌面快捷方式")
    ap.add_argument("--no-launch", action="store_true", help="安装完成后不自动启动程序")
    ap.add_argument("--no-kill", action="store_true", help="不自动关闭正在运行的程序")
    args = ap.parse_args(argv)
    try:
        return install(args)
    except Exception as exc:
        _say("安装失败：%s" % exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

# ============================================================ 生成的 uninstall.py 模板

UNINSTALL_PY_TEMPLATE = r'''# -*- coding: utf-8 -*-
"""__APP_NAME__ 卸载脚本（由 PyPacker 自动生成，仅使用 Python 标准库）。"""
from __future__ import annotations

import os
import sys

# 避免安装目录（尤其 Nuitka 扁平目录）里的同名 .pyd/.dll 遮蔽标准库（如 shutil 会导入 bz2/lzma）
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _drop_script_dir():
    try:
        me = os.path.normcase(os.path.abspath(_SCRIPT_DIR))
        sys.path[:] = [p for p in sys.path
                       if os.path.normcase(os.path.abspath(p or os.getcwd())) != me]
    except Exception:
        pass


_drop_script_dir()

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

APP_NAME = __APP_NAME__
APP_VERSION = __APP_VERSION__
APP_EXE = __APP_EXE__
APP_ID = __APP_ID__
PURGE_DIRS = __PURGE_DIRS__
MANIFEST_NAME = ".pypacker_install.json"


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _say(msg):
    print("[卸载] " + str(msg), flush=True)


def _find_running(exe_name):
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + exe_name, "/NH"],
                           capture_output=True, text=True, timeout=10, errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        return exe_name.lower() in out.lower()
    except Exception:
        return False


def _kill_running(exe_name, allow_kill=True):
    if not _find_running(exe_name):
        return False
    if not allow_kill:
        _say("警告：程序正在运行，且指定了 --no-kill，请先手动关闭 %s" % exe_name)
        return True
    _say("检测到程序正在运行，正在关闭：%s" % exe_name)
    try:
        subprocess.run(["taskkill", "/F", "/T", "/IM", exe_name], capture_output=True, timeout=15)
        time.sleep(0.8)
    except Exception:
        pass
    return True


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


def _inside(path: Path, root: Path) -> bool:
    try:
        p = os.path.normcase(os.path.abspath(str(path)))
        r = os.path.normcase(os.path.abspath(str(root)))
        return os.path.commonpath([p, r]) == r
    except Exception:
        return False


def uninstall(args):
    _utf8()
    install_dir = Path(__file__).resolve().parent
    manifest_path = install_dir / MANIFEST_NAME
    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    if not args.no_kill:
        _kill_running(APP_EXE, allow_kill=True)
    elif _kill_running(APP_EXE, allow_kill=False):
        return 1

    removed = 0
    failed = 0
    files = list(manifest.get("files", [])) + list(manifest.get("preserved_new", []))
    for nm in ("uninstall.py", "uninstall.bat", MANIFEST_NAME):
        if nm not in files:
            files.append(nm)
    for rel in files:
        p = install_dir / rel
        if not _inside(p, install_dir):
            continue
        try:
            if p.is_file() or p.is_symlink():
                p.unlink()
                removed += 1
        except OSError:
            failed += 1

    try:
        sm = _start_menu_dir()
        if sm.is_dir():
            shutil.rmtree(str(sm), ignore_errors=True)
        desk = _desktop_dir() / (APP_NAME + ".lnk")
        if desk.exists():
            desk.unlink()
    except Exception as exc:
        _say("清理快捷方式警告：%s" % exc)
    try:
        import winreg
        key_path = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + APP_ID
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
        except OSError:
            pass
    except Exception:
        pass

    if args.purge_data:
        for n in sorted(set(list(PURGE_DIRS) + ["data", "instance"])):
            d = install_dir / n
            if d.is_dir() and _inside(d, install_dir):
                shutil.rmtree(str(d), ignore_errors=True)
                _say("已删除数据目录：%s" % d)
        # --purge-data 一并清掉保留的现场配置与剩余文件
        for p in sorted([x for x in install_dir.rglob("*") if x.is_file() or x.is_symlink()],
                        key=lambda x: len(x.parts), reverse=True):
            if not _inside(p, install_dir):
                continue
            try:
                p.unlink()
            except OSError:
                pass
    else:
        kept = [n for n in sorted(set(list(PURGE_DIRS) + ["data", "instance"]))
                if (install_dir / n).is_dir()]
        if kept:
            _say("已保留数据目录：%s" % "、".join(kept))

    try:
        manifest_path.unlink()
    except OSError:
        pass
    # 自删：清掉空的子目录与安装目录（数据目录保留时删不掉，属正常）
    dirs = [p for p in install_dir.rglob("*") if p.is_dir()]
    for d in sorted(dirs, key=lambda x: len(x.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    try:
        install_dir.rmdir()
    except OSError:
        pass
    _say("卸载完成：删除 %d 个文件%s" % (removed, "，%d 个未能删除" % failed if failed else ""))
    return 0 if failed == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="%s 卸载程序" % APP_NAME)
    ap.add_argument("--purge-data", action="store_true", help="同时删除数据目录（默认保留）")
    ap.add_argument("--no-kill", action="store_true", help="不自动关闭正在运行的程序")
    args = ap.parse_args(argv)
    try:
        return uninstall(args)
    except Exception as exc:
        _say("卸载失败：%s" % exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''
