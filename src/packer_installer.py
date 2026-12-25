# PyPacker 安装程序生成：把打包产物封装成“安装.bat + install.py + uninstall.py + payload”的纯 Python 一键安装包。仅标准库。
from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import shutil
import time
import uuid
from pathlib import Path

class InstallerCancelled(Exception):
    """生成安装程序时用户取消。"""


INSTALLER_MARKER = ".pypacker_installer"
INSTALLER_MANIFEST = ".pypacker_install.json"


def _long_path(path) -> str:
    r"""Windows 下给超长路径加 \\?\ 前缀，避免 MAX_PATH(260) 报 WinError 3。"""
    s = os.path.abspath(str(path))
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def _match_path(path: str, patterns: list[str]) -> bool:
    """路径匹配保留目录/文件：支持相对路径、目录前缀、fnmatch 通配（* ? []）。"""
    low = path.replace("\\", "/").strip("/").lower()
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


def _copy_tree_filtered(src: Path, dst: Path, root_rel: str = "", keep_dirs: list[str] | None = None,
                        logger=None, cancel_event=None) -> None:
    """复制目录树，跳过联接/符号链接、保留目录与日志/缓存文件。"""
    keep_dirs = list(keep_dirs or [])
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
            rel_posix = "/".join([x for x in (root_rel.replace("\\", "/").strip("/"),
                                              rel_cur.as_posix(), d) if x and x != "."])
            if _match_path(rel_posix, keep_dirs):
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs
        for f in sorted(files):
            if f.lower().endswith((".log", ".pyc", ".pyo")):
                continue
            sp = cur_p / f
            rel = sp.relative_to(src)
            rel_posix = "/".join([x for x in (root_rel.replace("\\", "/").strip("/"),
                                              rel.as_posix()) if x and x != "."])
            if _match_path(rel_posix, keep_dirs):
                continue
            tp = dst / rel
            try:
                os.makedirs(_long_path(tp.parent), exist_ok=True)
                shutil.copy2(_long_path(sp), _long_path(tp))
            except OSError as exc:
                raise RuntimeError("复制安装包文件失败：%s（%s）" % (rel_posix, exc))


def _clean_rel_patterns(items: list[str], label: str, allow_glob: bool) -> list[str]:
    out: list[str] = []
    for raw in items or []:
        s = str(raw).replace("\\", "/").strip()
        if not s:
            continue
        s = posixpath.normpath(s)
        if s in (".", ".."):
            raise RuntimeError("%s 不能是安装目录本身或其上级目录：%s" % (label, raw))
        if os.path.isabs(s) or re.match(r"^[A-Za-z]:", s) or any(part == ".." for part in s.split("/")):
            raise RuntimeError("%s 只能是安装目录内的相对路径，不能是绝对路径或包含 ..：%s" % (label, raw))
        if s.lower() == "_internal" or (allow_glob and re.sub(r"[*?\[\]]+", "", s).strip("/").lower() == "_internal"):
            kind = "文件/通配" if allow_glob else "目录"
            raise RuntimeError("%s 不能匹配整个 _internal（会导致程序文件无法升级）：%s" % (kind, raw))
        if not allow_glob and any(ch in s for ch in "*?["):
            raise RuntimeError("%s 不支持通配符，请填具体目录名：%s" % (label, raw))
        if s not in out:
            out.append(s)
    return out


def _render_install_py(app_name: str, app_version: str, exe_name: str, publisher: str,
                       app_id: str, windowed: bool, keep_dirs: list[str],
                       extra_keep_files: list[str], default_install_dir: str) -> str:
    src = INSTALL_PY_TEMPLATE
    mapping = {
        "__APP_NAME__": repr(app_name),
        "__APP_VERSION__": repr(app_version),
        "__APP_EXE__": repr(exe_name),
        "__APP_PUBLISHER__": repr(publisher),
        "__APP_ID__": repr(app_id),
        "__APP_WINDOWED__": repr(bool(windowed)),
        "__KEEP_DIRS__": repr(list(keep_dirs)),
        "__EXTRA_KEEP_FILES__": repr(list(extra_keep_files)),
        "__DEFAULT_INSTALL_DIR__": repr(default_install_dir or ""),
    }
    return re.sub(r"__[A-Z][A-Z0-9_]*__", lambda m: mapping.get(m.group(0), m.group(0)), src)


def _render_uninstall_py(app_name: str, app_version: str, exe_name: str, app_id: str,
                         keep_dirs: list[str], extra_keep_files: list[str]) -> str:
    src = UNINSTALL_PY_TEMPLATE
    mapping = {
        "__APP_NAME__": repr(app_name),
        "__APP_VERSION__": repr(app_version),
        "__APP_EXE__": repr(exe_name),
        "__APP_ID__": repr(app_id),
        "__KEEP_DIRS__": repr(list(keep_dirs)),
        "__EXTRA_KEEP_FILES__": repr(list(extra_keep_files)),
    }
    return re.sub(r"__[A-Z][A-Z0-9_]*__", lambda m: mapping.get(m.group(0), m.group(0)), src)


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


def _usage_text(app_name: str, app_version: str, exe_name: str, keep_dirs: list[str],
                extra_keep_files: list[str], default_install_dir: str) -> str:
    default_line = default_install_dir or ("%LOCALAPPDATA%\\Programs\\" + app_name)
    dirs_line = "、".join(keep_dirs) if keep_dirs else "（无）"
    files_line = "、".join(extra_keep_files) if extra_keep_files else "（无，使用内置规则）"
    return f"""{app_name} {app_version} — Python 版一键安装包
============================================================

一、安装 / 升级
  1. 双击本目录的「安装.bat」即可一键安装（或运行：
       python install.py
       python install.py --dir "D:\\Apps\\{app_name}"）
  2. 默认安装目录：{default_line}（普通用户可写目录无需管理员）
  3. 升级：把新版本安装包解压后再次运行「安装.bat」即可；安装包只替换程序文件，
     不会覆盖安装目录下的保留目录（{dirs_line}）与已有配置/数据文件
     （新默认值另存为 *.new）
  4. 可选参数：
       --dir <目录>      指定安装目录
       --backup-data     升级前把保留目录打包备份到安装目录旁
       --no-shortcut     不创建开始菜单/桌面快捷方式
       --no-launch       安装完成后不自动启动程序
       --no-kill         升级时不自动关闭正在运行的程序
       --force-dir       允许安装到非空且无安装清单的目录（谨慎）

二、卸载
  在 Windows「设置 → 应用」中卸载，或运行安装目录下的 uninstall.bat。
  默认保留上面的保留目录与现场配置；加 --purge-data 可连带删除数据：
       python uninstall.py --purge-data
  若安装目录还有无法归类的未知文件，--purge-data 会保留它们并提示；
  确认后可在同一目录执行：
       python uninstall.py --purge-data --force-purge
  注意：uninstall.py 只能在安装目录（存在 .pypacker_install.json）运行，
  不要在安装包（安装.bat 所在目录）里直接运行。

三、保护规则
  - 保留目录（不覆盖、卸载默认保留）：{dirs_line}
  - 额外保留文件/通配（已有则保留，新默认另存 .new）：{files_line}
  - 内置规则：_internal\\src\\config.py 以及 exe 旁 config.* / *.db / *.key 等
  - 安装包结构：安装.bat / install.py / uninstall.py / payload\\{exe_name}

四、说明
  - 需要目标机器有 Python 3.12（python 命令可用）；程序本身不依赖目标机 Python 运行；
    安装器只是复制文件、创建快捷方式、注册卸载项
  - 升级前仍建议自行备份重要数据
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


def fill_payload(payload: Path, *, onefile: bool, engine: str, out_dir: Path, name: str,
                 exe_path: Path, work: Path | None, keep_dirs_all: list[str],
                 cancel_event=None):
    """把干净构建产物复制进 payload 目录（单文件只 exe；目录版 exe + _internal/或 Nuitka 目录）。"""
    exe_name = name + (".exe" if os.name == "nt" else "")
    payload.mkdir(parents=True, exist_ok=True)
    if onefile:
        if not exe_path.is_file():
            raise RuntimeError("找不到单文件产物：%s" % exe_path)
        shutil.copy2(str(exe_path), str(payload / exe_name))
    elif engine == "nuitka":
        src_dist = _find_clean_nuitka_dist(work, exe_name, out_dir, name)
        _copy_tree_filtered(src_dist, payload, root_rel="", keep_dirs=keep_dirs_all,
                            cancel_event=cancel_event)
        if not (payload / exe_name).is_file():
            raise RuntimeError("Nuitka 安装包 payload 中缺少 %s" % exe_name)
    else:
        base = out_dir / name
        exe_src = base / exe_name
        if not exe_src.is_file():
            raise RuntimeError("找不到目录版产物：%s" % exe_src)
        shutil.copy2(str(exe_src), str(payload / exe_name))
        internal = base / "_internal"
        if not internal.is_dir():
            raise RuntimeError("目录版产物缺少 _internal，无法生成安装包：%s" % internal)
        _copy_tree_filtered(internal, payload / "_internal", root_rel="_internal",
                            keep_dirs=keep_dirs_all, cancel_event=cancel_event)


def make_installer(*, app_name: str, app_version: str, author: str, onefile: bool, engine: str,
                   out_dir: Path, exe_path: Path, work: Path | None, redirect_dirs: list[str],
                   windowed: bool, keep_dirs: list[str] | None = None,
                   keep_files: list[str] | None = None, default_install_dir: str = "",
                   logger=None, cancel_event=None) -> Path:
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
            redirect_clean.append(s)
    user_keep_dirs = _clean_rel_patterns(list(keep_dirs or []), "安装时额外保留目录", allow_glob=False)
    user_keep_files = _clean_rel_patterns(list(keep_files or []), "安装时额外保留文件", allow_glob=True)
    keep_dirs_all = sorted({x.lower(): x for x in (["data", "instance"] + redirect_clean + user_keep_dirs)}.values())
    default_dir = (default_install_dir or "").strip().strip('"')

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
    fill_payload(payload, onefile=onefile, engine=engine, out_dir=out_dir, name=name,
                 exe_path=exe_path, work=work, keep_dirs_all=keep_dirs_all,
                 cancel_event=cancel_event)

    if cancel_event is not None and cancel_event.is_set():
        raise InstallerCancelled()
    if logger:
        try:
            nfiles = sum(1 for x in payload.rglob("*") if x.is_file())
            logger.log("安装包 payload 文件数：%d" % nfiles)
        except OSError:
            pass

    (staging / "install.py").write_text(
        _render_install_py(name, app_version, exe_name, publisher, app_id, windowed,
                           keep_dirs_all, user_keep_files, default_dir),
        encoding="utf-8", newline="\n",
    )
    (staging / "uninstall.py").write_text(
        _render_uninstall_py(name, app_version, exe_name, app_id, keep_dirs_all, user_keep_files),
        encoding="utf-8", newline="\n",
    )
    (staging / "安装.bat").write_text(_bat_install().replace("\r\n", "\n").replace("\n", "\r\n"),
                                      encoding="utf-8", newline="")
    (staging / "uninstall.bat").write_text(_bat_uninstall().replace("\r\n", "\n").replace("\n", "\r\n"),
                                           encoding="utf-8", newline="")
    (staging / "使用说明.txt").write_text(
        _usage_text(name, app_version, exe_name, keep_dirs_all, user_keep_files, default_dir),
        encoding="utf-8", newline="\n")
    marker_data = {
        "app_name": name, "app_version": app_version, "exe": exe_name,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "engine": engine, "onefile": bool(onefile),
    }
    (staging / INSTALLER_MARKER).write_text(json.dumps(marker_data, ensure_ascii=False, indent=2),
                                             encoding="utf-8", newline="\n")

    old_dir = None
    if final_dir.exists():
        old_dir = out_dir / (name + "-installer.old-" + str(int(time.time())))
        try:
            final_dir.rename(old_dir)
        except OSError as exc:
            raise RuntimeError("旧安装包目录被占用，无法替换：%s（%s）" % (final_dir, exc))
    try:
        staging.rename(final_dir)
    except Exception:
        if old_dir is not None and old_dir.exists() and not final_dir.exists():
            try:
                old_dir.rename(final_dir)
            except OSError:
                pass
        raise
    if old_dir is not None:
        shutil.rmtree(str(old_dir), ignore_errors=True)
    return final_dir


# ============================================================ 生成的 install.py 模板

INSTALL_PY_TEMPLATE = r'''# -*- coding: utf-8 -*-
"""__APP_NAME__ 安装/升级脚本（由 PyPacker 自动生成，仅使用 Python 标准库）。"""
from __future__ import annotations

import argparse
import fnmatch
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
KEEP_DIRS = __KEEP_DIRS__
EXTRA_KEEP_FILES = __EXTRA_KEEP_FILES__
DEFAULT_INSTALL_DIR = __DEFAULT_INSTALL_DIR__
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
    if DEFAULT_INSTALL_DIR:
        return Path(os.path.expandvars(os.path.expanduser(DEFAULT_INSTALL_DIR)))
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "Programs" / APP_NAME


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


def _is_link(p):
    try:
        if os.path.islink(p):
            return True
        return getattr(os.path, "isjunction", lambda x: False)(str(p))
    except Exception:
        return False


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
    if _match_path(s, EXTRA_KEEP_FILES):
        return True
    if rel.parts and rel.parts[0].lower() == "_internal":
        return False
    return rel.suffix.lower() in CONFIG_EXTS


def _same_bytes(a, b):
    try:
        if os.path.getsize(_long(a)) != os.path.getsize(_long(b)):
            return False
        with open(_long(a), "rb") as fa, open(_long(b), "rb") as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def _long(path):
    s = os.path.abspath(str(path))
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def _copy_file(src, dst):
    last = None
    for i in range(6):
        try:
            os.makedirs(_long(os.path.dirname(str(dst))), exist_ok=True)
            shutil.copy2(_long(src), _long(dst))
            return
        except PermissionError as exc:
            last = exc
            try:
                os.chmod(_long(dst), 0o666)
            except OSError:
                pass
            if i < 5:
                time.sleep(0.25 * (i + 1))
    raise last


def _backup_data(install_dir):
    dirs = list(KEEP_DIRS)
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
    if install_dir in here.parents:
        _say("错误：安装目录不能是安装包目录的上级目录：%s" % install_dir)
        return 1
    if not (payload / APP_EXE).is_file():
        _say("错误：payload 中缺少主程序 %s" % APP_EXE)
        return 1

    existed = install_dir.exists()
    manifest_path = install_dir / MANIFEST_NAME
    old_app = ""
    other_app = False
    if manifest_path.is_file():
        try:
            old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            old_app = str(old_manifest.get("app") or "")
            if old_app and old_app != APP_NAME:
                other_app = True
        except Exception:
            other_app = True
    if existed and other_app and not args.force_dir:
        _say("错误：目标目录已安装其他应用（%s）：%s" % (old_app or "未知", install_dir))
        _say("请换一个安装目录，或确认无误后加 --force-dir 参数")
        return 1
    if existed and not manifest_path.is_file() and not args.force_dir:
        try:
            nonempty = any(install_dir.iterdir())
        except OSError:
            nonempty = True
        if nonempty:
            _say("错误：安装目录非空且不是已有安装（可能是其他程序的目录）：%s" % install_dir)
            _say("请换一个安装目录，或确认无误后加 --force-dir 参数")
            return 1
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

    installed = []
    preserved = []
    preserved_new = []
    for src in sorted(payload.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(payload)
        if _match_path(rel.as_posix(), KEEP_DIRS):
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
        os.makedirs(_long(dst.parent), exist_ok=True)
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
    ap.add_argument("--dir", default="",
                    help="安装目录（默认：%s）" % (DEFAULT_INSTALL_DIR or ("%%LOCALAPPDATA%%\\Programs\\" + APP_NAME)))
    ap.add_argument("--backup-data", action="store_true", help="升级前把已有数据目录打包备份")
    ap.add_argument("--no-shortcut", action="store_true", help="不创建开始菜单/桌面快捷方式")
    ap.add_argument("--no-launch", action="store_true", help="安装完成后不自动启动程序")
    ap.add_argument("--no-kill", action="store_true", help="不自动关闭正在运行的程序")
    ap.add_argument("--force-dir", action="store_true", help="允许安装到非空的非安装目录（谨慎使用）")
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
import fnmatch
import json
import shutil
import subprocess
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


def _is_link(p: Path) -> bool:
    try:
        return p.is_symlink() or getattr(os.path, "isjunction", lambda x: False)(str(p))
    except Exception:
        return False


def _remove_link_or_dir(p: Path) -> None:
    try:
        if _is_link(p):
            if p.is_symlink():
                try:
                    p.unlink()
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


def _is_kept_file(rel_posix: str) -> bool:
    if rel_posix == "_internal/src/config.py":
        return True
    if _match_path(rel_posix, EXTRA_KEEP_FILES):
        return True
    low = rel_posix.lower()
    if low.startswith("_internal/"):
        return False
    return Path(rel_posix).suffix.lower() in CONFIG_EXTS


def uninstall(args):
    _utf8()
    install_dir = Path(__file__).resolve().parent
    manifest_path = install_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        _say("错误：当前目录不是安装目录（缺少 %s）：%s" % (MANIFEST_NAME, install_dir))
        _say("请在安装目录下运行 uninstall.py；不要在安装包（安装.bat 所在目录）里直接运行")
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        _say("错误：安装清单损坏，无法卸载：%s" % exc)
        return 1
    recorded = str(manifest.get("install_dir") or "")
    if recorded and os.path.normcase(os.path.abspath(recorded)) != os.path.normcase(os.path.abspath(str(install_dir))):
        _say("错误：安装清单记录的安装目录与本目录不一致：%s" % recorded)
        return 1
    if args.force_purge and not args.purge_data:
        _say("提示：--force-purge 仅在同时使用 --purge-data 时生效")
    if not args.no_kill:
        _kill_running(APP_EXE, allow_kill=True)
    elif _kill_running(APP_EXE, allow_kill=False):
        return 1

    removed = 0
    failed = 0
    files = list(manifest.get("files", []))
    always = list(manifest.get("preserved_new", []))
    self_files = ("uninstall.py", "uninstall.bat", MANIFEST_NAME)
    for rel in files:
        rel_norm = str(rel).replace("\\", "/")
        if rel_norm in self_files or _is_kept_file(rel_norm):
            continue
        p = install_dir / rel
        if not _inside(p, install_dir):
            continue
        try:
            if p.is_file() or p.is_symlink():
                p.unlink()
                removed += 1
        except OSError:
            failed += 1
    for rel in always:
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
        for n in sorted(set(list(KEEP_DIRS) + ["data", "instance"])):
            d = install_dir / n
            if _inside(d, install_dir) and (d.exists() or _is_link(d)):
                _remove_link_or_dir(d)
                _say("已删除数据目录：%s" % d)
        for rel in list(manifest.get("files", [])) + list(manifest.get("preserved", [])) + list(manifest.get("preserved_new", [])):
            if str(rel).replace("\\", "/") in self_files:
                continue
            p = install_dir / rel
            if _inside(p, install_dir):
                try:
                    if p.is_file():
                        p.unlink()
                        removed += 1
                except OSError:
                    failed += 1
        leftovers = []
        dirs_all = []
        links = []
        for cur, dirs, fnames in os.walk(str(install_dir), topdown=True, followlinks=False):
            curp = Path(cur)
            keep_dirs = []
            for d in dirs:
                dp = curp / d
                if _is_link(dp):
                    links.append(dp)
                else:
                    keep_dirs.append(d)
            dirs[:] = keep_dirs
            dirs_all.append(curp)
            for f in fnames:
                fp = curp / f
                rel = fp.relative_to(install_dir).as_posix()
                if _is_link(fp):
                    links.append(fp)
                elif rel in self_files:
                    continue
                elif fp.is_file():
                    leftovers.append(fp)
        for lp in links:
            _remove_link_or_dir(lp)
        if leftovers and not args.force_purge:
            names = "、".join(str(p.relative_to(install_dir)) for p in leftovers[:8])
            _say("保留 %d 个未知文件未删除（加 --force-purge 重新运行可强制清除）：%s%s" % (
                len(leftovers), names, "..." if len(leftovers) > 8 else ""))
            _say("安装清单与卸载脚本已保留，可在本目录重新运行 uninstall.py --purge-data --force-purge")
            return 1
        for fp in leftovers:
            try:
                fp.unlink()
                removed += 1
            except OSError:
                failed += 1
        for d in sorted(dirs_all, key=lambda x: len(x.parts), reverse=True):
            if d == install_dir:
                continue
            try:
                d.rmdir()
            except OSError:
                pass
        for nm in self_files:
            p = install_dir / nm
            try:
                if p.is_file() or p.is_symlink():
                    p.unlink()
            except OSError:
                pass
        try:
            install_dir.rmdir()
        except OSError:
            pass
        _say("卸载完成：删除 %d 个文件%s" % (removed, "，%d 个未能删除" % failed if failed else ""))
        return 0 if failed == 0 else 1
    else:
        kept = [n for n in sorted(set(list(KEEP_DIRS) + ["data", "instance"]))
                if (install_dir / n).is_dir()]
        if kept:
            _say("已保留数据目录：%s" % "、".join(kept))

    if failed:
        _say("有 %d 个文件未能删除（可能被占用或只读）；已保留卸载脚本与清单，处理后可在本目录重新运行 uninstall.py" % failed)
    else:
        for nm in self_files:
            p = install_dir / nm
            try:
                if p.is_file() or p.is_symlink():
                    p.unlink()
            except OSError:
                pass
    # 自删：清掉空的子目录与安装目录（数据目录保留时删不掉，属正常）
    for cur, dirs, fnames in os.walk(str(install_dir), topdown=False, followlinks=False):
        curp = Path(cur)
        for d in list(dirs):
            dp = curp / d
            if _is_link(dp):
                _remove_link_or_dir(dp)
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
    ap.add_argument("--force-purge", action="store_true", help="--purge-data 时连同无法归类的未知文件一起删除（谨慎）")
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
