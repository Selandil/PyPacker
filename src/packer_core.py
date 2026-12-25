"""PyPacker 核心：扫描项目、补齐依赖收集、调用 PyInstaller、打包后自检。仅标准库。"""
from __future__ import annotations

import ast
import glob
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

IS_WIN = os.name == "nt"
APP_NAME = "app"  # PyInstaller 内部固定用 ASCII 名，复制产物时再改成用户指定的名字
PYINSTALLER_SPEC = "pyinstaller>=6,<8"
NUITKA_SPEC = "nuitka>=2.4"
SKIP_DIRS = {
    ".venv", "venv", "__pycache__", ".git", ".idea", ".vscode", ".pytest_cache",
    ".mypy_cache", "node_modules", "build", "dist", "dist_packer", ".eggs",
}


# 仅用于依赖/导入扫描与入口识别的跳过目录：示例/测试/文档里的代码不是程序运行依赖（如 samples/torch_compat 会误拉 torch）
SCAN_SKIP_DIRS = SKIP_DIRS | {"samples", "examples", "tests", "test", "benchmarks", "docs", "doc", "demo", "demos"}
SKIP_SUFFIXES = (".pyc", ".pyo")
SKIP_FILES = {".ds_store", "thumbs.db"}
DOTTED_RE = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$")
TOP_RE = re.compile(r"^[A-Za-z_]\w*$")


def _valid_top(top: str) -> bool:
    """合法的顶层包名：标识符，且排除 __pycache__ 这类双下划线目录名。"""
    return bool(TOP_RE.match(top)) and not (top.startswith("__") and top.endswith("__"))
GUARD_RE = re.compile(r"""if\s+__name__\s*==\s*['"]__main__['"]""")
HOOK_LINE_RE = re.compile(r"^.*# __PYPACKER_([A-Z_]+)__$", re.M)
CONFIG_EXTS = {".json", ".ini", ".cfg", ".conf", ".yaml", ".yml", ".toml"}
NON_DATA_EXTS = {".py", ".pyc", ".pyo", ".md", ".log", ".tmp", ".bak", ".backup"}
NON_DATA_NAMES = {"requirements.txt", "license", "license.txt"}
ENTRY_PRIORITY = (
    "main.py", "app.py", "run.py", "start.py", "cli.py", "__main__.py",
    "serve.py", "server.py", "wsgi.py",
    "src/main.py", "src/serve.py", "src/server.py", "src/wsgi.py", "src/app.py", "src/run.py",
    "app/main.py", "app/__main__.py", "app/serve.py",
)
GUI_IMPORT_ROOTS = {
    "tkinter", "customtkinter", "PyQt5", "PyQt6", "PySide2", "PySide6",
    "wx", "kivy", "pygame", "turtle",
}
# 这些 GUI 框架自带成熟的 PyInstaller hook，默认不全量收集（体积更小、无多余插件警告）
GUI_HOOK_TOPS = {"PyQt5", "PyQt6", "PySide2", "PySide6"}
PY2_NAME_RE = re.compile(r"(^|\.)(port_v2|port_py2|py2|python2|py27|_py2)(\.|$)")
MISSING_LINE_RE = re.compile(r"""^missing module named ['"]?([^\s'"]+)['"]?(?:\s+-\s+imported by\s+(.+))?$""")
WEAK_WARN_FLAGS = {"conditional", "delayed", "optional"}
PIP_TIMEOUT = 1800
BUILD_TIMEOUT = 3600


class BuildError(Exception):
    """打包流程中可预期的失败，message 直接展示给用户。"""


class BuildCancelled(BuildError):
    """用户点击停止打包。"""


@dataclass
class BuildConfig:
    project_dir: str
    entry: str = ""
    name: str = ""
    onefile: bool = True
    windowed: bool = False
    icon: str = ""
    output_dir: str = ""
    python_exe: str = ""
    clean_venv: bool = False
    pip_index: str = ""
    collect_all: bool = True
    selfcheck: bool = True
    selfcheck_timeout: float = 8.0
    extra_hidden: list[str] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    allow_pip_install: bool = True
    use_recorded: bool = True
    zip_onedir: bool = False
    data_mode: str = "none"          # none / release / nocopy
    config_files: list[str] = field(default_factory=list)
    torch_compat: bool = False
    fix_subprocess: bool = True
    collect_all_gui: bool = False
    pyi_log_level: str = "WARN"
    author: str = ""
    version: str = ""
    release_date: str = ""
    description: str = ""
    copyright: str = ""
    extra_collect: list[str] = field(default_factory=list)
    hook_dirs: list[str] = field(default_factory=list)
    extra_runtime_hooks: list[str] = field(default_factory=list)
    redirect_dirs: list[str] = field(default_factory=list)
    auto_trim: bool = True
    scan_strings: str = "dotted"
    engine: str = "pyinstaller"       # pyinstaller / nuitka
    make_installer: bool = False      # 同时生成纯 Python 一键安装包目录
    installer_exe: bool = False       # 同时生成独立 Setup.exe（Tkinter 向导 + Uninstall.exe，目标机无需 Python）
    installer_script: bool = False    # 同时生成 PowerShell 选目录安装脚本目录（纯文本，目标机无需 Python）
    installer_keep_dirs: list[str] = field(default_factory=list)   # 安装/升级时额外保留的目录（相对安装目录）
    installer_keep_files: list[str] = field(default_factory=list)  # 安装/升级时额外保留的文件/通配
    installer_default_dir: str = ""   # 安装程序默认安装目录；空=按用户 %LOCALAPPDATA%\Programs\<名称>


@dataclass
class BuildResult:
    ok: bool = False
    engine: str = "pyinstaller"
    installer_dir: str = ""
    installer_exe_path: str = ""
    installer_script_dir: str = ""
    exe_path: str = ""
    output_dir: str = ""
    log_path: str = ""
    error: str = ""
    selfcheck_ok: bool | None = None
    selfcheck_msg: str = ""
    warnings: list[str] = field(default_factory=list)
    pyi_warning_summary: list[str] = field(default_factory=list)
    hidden_added: list[str] = field(default_factory=list)
    collected: list[str] = field(default_factory=list)
    dynamic_unknown: list[str] = field(default_factory=list)
    python_exe: str = ""
    python_version: str = ""
    pyinstaller_version: str = ""
    duration: float = 0.0
    size_bytes: int = 0
    work_dir: str = ""
    build_log: str = ""


class BuildLogger:
    def __init__(self, callback=None):
        self.lines: list[str] = []
        self._cb = callback

    def log(self, msg: str = "", echo: bool = True):
        for line in (str(msg).splitlines() or [""]):
            full = ("[%s] %s" % (time.strftime("%H:%M:%S"), line)) if line else ""
            self.lines.append(full)
            if echo and self._cb:
                try:
                    self._cb(full)
                except Exception:
                    pass

    def text(self) -> str:
        return "\n".join(self.lines)


# ---------------------------------------------------------------- 基础工具


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def _clean_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    # 避免宿主环境的 TCL_LIBRARY/TK_LIBRARY 串到 Nuitka tk-inter/PyInstaller，导致打包错版本 Tcl/Tk
    for _k in ("TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH"):
        env.pop(_k, None)
    if extra:
        env.update(extra)
    return env


def _py_env_extra(py_exe: str) -> dict:
    """把所选解释器自带的 Library/bin、DLLs、Scripts 放 PATH 最前（conda 的 tcl86t/tk86t 等 DLL 在这里）。"""
    if not py_exe:
        return {}
    try:
        p = Path(py_exe).resolve()
        # conda 的 python.exe 在环境根目录；venv 的在 Scripts\python.exe
        prefix = p.parent.parent if p.parent.name.lower() == "scripts" else p.parent
        cands = [
            prefix / "Library" / "bin",
            prefix / "DLLs",
            prefix / "Scripts",
            p.parent,
        ]
        if prefix.name.lower() == "scripts":
            pass
        dirs = []
        for c in cands:
            if c.is_dir() and str(c) not in dirs:
                dirs.append(str(c))
        if not dirs:
            return {}
        old = os.environ.get("PATH", "")
        return {"PATH": os.pathsep.join(dirs + ([old] if old else []))}
    except Exception:
        return {}


def _run_capture(cmd: list[str], timeout: float = 60, stdin_text: str | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(
            cmd, input=stdin_text, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, env=_clean_env(), creationflags=_no_window(),
        )
        out = (r.stdout or "") + (r.stderr or "")
        return r.returncode, out
    except Exception as exc:  # noqa: BLE001
        return -1, str(exc)


def _run_stream(cmd: list[str], logger: BuildLogger, cwd: str | None = None,
                timeout: float = 0, label: str = "", collect: list[str] | None = None,
                cancel_event=None, extra_env: dict | None = None) -> int:
    """执行命令并逐行记日志；timeout<=0 表示不限时。返回退出码，失败抛 BuildError；取消抛 BuildCancelled。"""
    logger.log("$ " + " ".join(cmd))
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=_clean_env(extra_env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", creationflags=_no_window(),
        )
    except OSError as exc:
        raise BuildError("无法启动命令 %s：%s" % (cmd[0], exc)) from exc
    lines: list[str] = []
    q: "queue.Queue[str | None]" = queue.Queue()

    def _reader():
        try:
            for line in proc.stdout:
                q.put(line.rstrip("\r\n"))
        finally:
            q.put(None)

    threading.Thread(target=_reader, daemon=True).start()
    deadline = time.time() + timeout if timeout and timeout > 0 else None
    while True:
        if cancel_event is not None and cancel_event.is_set():
            _kill_tree(proc)
            raise BuildCancelled("已取消打包")
        try:
            line = q.get(timeout=0.2)
        except queue.Empty:
            if deadline and time.time() > deadline:
                _kill_tree(proc)
                raise BuildError("%s 超时（%ss），已终止" % (label or cmd[0], int(timeout)))
            continue
        if line is None:
            break
        lines.append(line)
        if collect is not None:
            collect.append(line)
        if line.strip():
            logger.log("  " + line)
    rc = proc.wait()
    if rc != 0:
        tail = " | ".join(x.strip() for x in lines[-5:] if x.strip())
        raise BuildError("%s 失败（退出码 %s）：%s" % (label or cmd[0], rc, tail or "无输出"))
    return rc


def _kill_tree(proc: subprocess.Popen):
    if proc.poll() is not None:
        return
    if IS_WIN:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True, timeout=15, creationflags=_no_window(),
            )
        except Exception:
            pass
    try:
        proc.kill()
    except Exception:
        pass


def _is_dotted(name: str) -> bool:
    return bool(DOTTED_RE.match(name or ""))


# ---------------------------------------------------------------- Python 解释器


def _python_version(exe: str) -> str:
    rc, out = _run_capture(
        [exe, "-c", "import sys;print('.'.join(map(str,sys.version_info[:3])))"], timeout=20,
    )
    if rc == 0 and out.strip():
        return out.strip().splitlines()[-1].strip()
    return ""


def find_pythons(project_dir: str = "") -> list[dict]:
    """查找可用 Python：项目 venv 优先，其次当前解释器/PATH/py 启动器/常见安装路径。"""
    items: list[tuple[str, str]] = []
    if project_dir:
        for sub in (".venv", "venv"):
            for rel in ("Scripts/python.exe", "bin/python"):
                p = Path(project_dir) / sub / rel
                if p.exists():
                    items.append((str(p), "项目虚拟环境"))
    env_py = os.environ.get("PYPACKER_PYTHON")
    if env_py and os.path.isfile(env_py):
        items.append((env_py, "环境变量"))
    if not getattr(sys, "frozen", False) and sys.executable:
        items.append((sys.executable, "当前 Python"))
    for name in ("python", "python3"):
        p = shutil.which(name)
        if p:
            items.append((p, "PATH"))
    if IS_WIN:
        rc, out = _run_capture(["py", "-0p"], timeout=15)
        if rc == 0:
            for line in out.splitlines():
                m = re.search(r"(-V:\S+)\s+\*?\s*([A-Za-z]:\\.*?python\.exe)", line)
                if m:
                    items.append((m.group(2).strip(), "py 启动器"))
        patterns = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python3*", "python.exe"),
            r"C:\Python3*\python.exe",
            r"C:\Program Files\Python3*\python.exe",
        ]
        for pat in patterns:
            for p in sorted(glob.glob(pat)):
                items.append((p, "常见路径"))
    seen = set()
    result: list[dict] = []
    for path, source in items:
        if not path or not os.path.isfile(path):
            continue
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        ver = _python_version(path)
        if not ver or not ver.startswith("3."):
            continue
        result.append({"path": os.path.abspath(path), "version": ver, "source": source})

    def _rank(item: dict) -> tuple:
        return (
            0 if item["source"] == "项目虚拟环境" else 1,
            0 if item["version"].startswith("3.12") else 1,
            0 if item["source"] == "当前 Python" else 1,
        )

    result.sort(key=_rank)
    return result


def auto_python(project_dir: str) -> str:
    cands = find_pythons(project_dir)
    if not cands:
        return ""
    for c in cands:
        if c["source"] == "项目虚拟环境":
            return c["path"]
    for c in cands:
        if c["version"].startswith("3.12"):
            return c["path"]
    return cands[0]["path"]


def _pyinstaller_version(py: str) -> str:
    rc, out = _run_capture([py, "-c", "import PyInstaller;print(PyInstaller.__version__)"], timeout=60)
    if rc == 0:
        for line in reversed(out.strip().splitlines()):
            if line.strip():
                return line.strip()
    return ""


# ---------------------------------------------------------------- 项目扫描


def _walk_project(project_dir: Path, scan_only: bool = False):
    """返回 (py 文件列表, 相对路径 posix 列表)，跳过构建/缓存目录；scan_only=True 时再跳过示例/测试/文档目录。"""
    results: list[tuple[Path, str]] = []
    root = str(project_dir)
    skip_dirs = SCAN_SKIP_DIRS if scan_only else SKIP_DIRS
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in skip_dirs and not d.lower().endswith(".egg-info"))
        for f in sorted(files):
            low = f.lower()
            if low.endswith(SKIP_SUFFIXES) or low in SKIP_FILES or low.startswith(".pypacker"):
                continue
            p = Path(cur) / f
            rel = p.relative_to(project_dir).as_posix()
            results.append((p, rel))
    py_files = [(p, rel) for p, rel in results if rel.lower().endswith(".py")]
    return py_files, [rel for _, rel in results]


def list_entries(project_dir: str) -> list[str]:
    py_files, _ = _walk_project(Path(project_dir), scan_only=True)
    rels = [rel for _, rel in py_files]

    def _key(rel: str) -> tuple:
        return (ENTRY_PRIORITY.index(rel) if rel in ENTRY_PRIORITY else 99, rel.count("/"), rel.lower())

    return sorted(rels, key=_key)[:300]


def detect_entry(project_dir: str) -> str:
    entries = list_entries(project_dir)
    guarded = []
    for p, rel in _walk_project(Path(project_dir), scan_only=True)[0]:
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if GUARD_RE.search(src):
            guarded.append(rel)
    # 1) 优先名单里且带 main guard 的；2) 优先名单（Tk 脚本等可能无 guard）；3) 根目录唯一 .py
    for cand in ENTRY_PRIORITY:
        if cand in guarded:
            return cand
    for cand in ENTRY_PRIORITY:
        if cand in entries:
            return cand
    # 3) 唯一 guarded 入口（排除 tools/tests 等辅助目录）优先于“根目录唯一 .py”，避免误把 setup.py 当入口
    skip_parts = {"tools", "tests", "test", "scripts", "examples", "samples", "agent"}
    useful = [rel for rel in guarded if not any(p.lower() in skip_parts for p in rel.split("/")[:-1])]
    if len(useful) == 1:
        return useful[0]
    top = [rel for rel in entries if "/" not in rel]
    if len(top) == 1:
        return top[0]
    return ""


def _module_name(rel_posix: str) -> str:
    if not rel_posix.lower().endswith(".py"):
        return ""
    parts = rel_posix[:-3].split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts or not all(p.isidentifier() for p in parts):
        return ""
    return ".".join(parts)


def scan_local_modules(src_root: str, entry_rel: str) -> tuple[set[str], set[str]]:
    """收集项目内全部模块名（相对项目根 + 相对入口目录），用于全量 hidden-import。"""
    mods: set[str] = set()
    py_files, _ = _walk_project(Path(src_root), scan_only=True)
    entry_dir = entry_rel.replace("\\", "/").rsplit("/", 1)[0] if "/" in entry_rel.replace("\\", "/") else ""
    for _, rel in py_files:
        m = _module_name(rel)
        if m:
            mods.add(m)
        if entry_dir and rel.startswith(entry_dir + "/"):
            sub = _module_name(rel[len(entry_dir) + 1:])
            if sub:
                mods.add(sub)
    tops = {m.split(".")[0] for m in mods}
    return mods, tops


def scan_imports(py_files: list[Path]) -> dict:
    imports: set[str] = set()
    dyn_const: set[str] = set()
    dyn_unknown: list[str] = []
    strings: set[str] = set()
    all_strings: set[str] = set()
    for p in py_files:
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=str(p))
        except (SyntaxError, OSError, ValueError):
            continue
        file_strings: set[str] = set()
        has_dyn_call = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    imports.add(a.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    imports.add(node.module)
            elif isinstance(node, ast.Call):
                fn = node.func
                fname = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
                if fname in ("import_module", "__import__"):
                    has_dyn_call = True
                    arg = node.args[0] if node.args else None
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and _is_dotted(arg.value):
                        dyn_const.add(arg.value)
                    else:
                        dyn_unknown.append("%s:%s" % (p.name, getattr(node, "lineno", "?")))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                v = node.value
                if 0 < len(v) <= 80 and _is_dotted(v):
                    file_strings.add(v)
        all_strings.update(file_strings)
        # 标准模式：只有真的存在动态 import 调用的文件，其字符串常量才作为候选
        if has_dyn_call:
            strings.update(file_strings)
    return {"imports": imports, "dyn_const": dyn_const, "dyn_unknown": dyn_unknown,
            "strings": strings, "all_strings": all_strings}


def guess_windowed(project_dir: str, entry: str = "") -> bool:
    py_files, _ = _walk_project(Path(project_dir), scan_only=True)
    info = scan_imports([p for p, _ in py_files])
    roots = {n.split(".")[0] for n in info["imports"]}
    return bool(roots & GUI_IMPORT_ROOTS)


def project_uses_torch(project_dir: str) -> bool:
    py_files, _ = _walk_project(Path(project_dir), scan_only=True)
    info = scan_imports([p for p, _ in py_files])
    return any(n.split(".")[0] == "torch" for n in info["imports"] | info["dyn_const"])


def detect_redirect_dirs(project_dir: str | Path) -> list[str]:
    """保守识别运行期数据目录：强特征（secret.key/master.json/wal/journal，db 且带 backup/uploads，
    或 data/instance 同时带 backups/attachments 运行期子目录与顶层 json），避免把样例库误判。"""
    root = Path(project_dir)
    found: list[str] = []
    try:
        dirs = [p for p in root.iterdir() if p.is_dir() and p.name.lower() in ("data", "instance")]
    except OSError:
        return found
    for d in dirs:
        hit = False
        has_db = False
        try:
            child_dirs = {c.name.lower() for c in d.iterdir() if c.is_dir()}
            child_files = {c.name.lower() for c in d.iterdir() if c.is_file()}
        except OSError:
            child_dirs = set()
            child_files = set()
        try:
            for p in d.rglob("*"):
                if not p.is_file():
                    continue
                low = p.name.lower()
                suf = p.suffix.lower()
                if suf in (".db-wal", ".db-journal", ".sqlite-wal", ".sqlite-journal") or low in ("secret.key", "master.json"):
                    hit = True
                    break
                if suf in (".db", ".sqlite", ".sqlite3"):
                    has_db = True
        except OSError:
            pass
        if not hit and has_db and (child_dirs & {"backup", "backups", "uploads", "attachments"}):
            hit = True
        if not hit and (child_dirs & {"backups", "attachments"}) and any(
                f.endswith(".json") for f in child_files):
            hit = True
        if hit:
            found.append(d.name)
    return sorted(found)


def _ignore_copy_with_skip(project_root: Path, skip_top: set[str], skip_paths: list[tuple[str, ...]] | None = None):
    root_abs = os.path.abspath(str(project_root))
    root_key = os.path.normcase(root_abs)

    def _ign(directory, names):
        ignored = set(_ignore_copy(directory, names))
        try:
            dir_abs = os.path.abspath(directory)
            if os.path.normcase(dir_abs) == root_key:
                for n in names:
                    if n.lower() in skip_top:
                        ignored.add(n)
            if skip_paths:
                rel = os.path.relpath(dir_abs, root_abs)
                if rel != ".":
                    cur = tuple(p.lower() for p in Path(rel).parts)
                    for pref in skip_paths:
                        p_low = tuple(p.lower() for p in pref)
                        if len(cur) < len(p_low) and p_low[:len(cur)] == cur:
                            target = p_low[len(cur)]
                            for n in names:
                                if n.lower() == target:
                                    ignored.add(n)
        except Exception:
            pass
        return ignored

    return _ign


def project_data_files(project_dir: str) -> list[str]:
    """项目中非代码的资源文件（相对路径 posix），用于释放/无复制钩子。"""
    _, rels = _walk_project(Path(project_dir))
    out = []
    for rel in rels:
        name = rel.rsplit("/", 1)[-1]
        low = name.lower()
        if low.startswith("."):
            continue
        if low in NON_DATA_NAMES or low.startswith("readme"):
            continue
        if Path(name).suffix.lower() in NON_DATA_EXTS:
            continue
        out.append(rel)
    return sorted(out)


def pick_config_files(project_dir: str, data_files: list[str], extra: list[str]) -> list[str]:
    """挑出需要重定向读写的配置文件（json/ini/cfg/conf/yaml/yml/toml + 用户追加）。"""
    root = Path(project_dir)
    picked = set()
    for rel in data_files:
        p = root / rel
        name = rel.rsplit("/", 1)[-1].lower()
        suffix = Path(name).suffix
        if suffix not in CONFIG_EXTS and name not in ("config.txt", "settings.txt"):
            continue
        try:
            if p.stat().st_size > 2 * 1024 * 1024:
                continue
        except OSError:
            continue
        picked.add(rel)
    for pat in extra:
        pat = pat.strip().replace("\\", "/")
        if pat.startswith("./"):
            pat = pat[2:]
        if pat:
            picked.add(pat)
    return sorted(picked)


def data_fingerprint(project_dir: str, data_files: list[str]) -> str:
    items = []
    root = Path(project_dir)
    for rel in data_files:
        try:
            st = (root / rel).stat()
            items.append("%s:%d:%d" % (rel, st.st_size, st.st_mtime_ns))
        except OSError:
            items.append(rel)
    return hashlib.sha1("|".join(items).encode("utf-8")).hexdigest()[:16]


def _env_info(py: str, logger: BuildLogger) -> dict:
    code = r'''
import sys, json, importlib.metadata as md
pm = {}
try:
    pm = md.packages_distributions()
except Exception:
    pass
dists = {}
for d in md.distributions():
    try:
        name = d.metadata["Name"]
    except Exception:
        name = None
    if not name:
        continue
    norm = name.lower().replace("_", "-")
    if norm not in dists:
        dists[norm] = {"name": name, "version": d.version or ""}
print("<<PPJ>>" + json.dumps({"version": ".".join(map(str, sys.version_info[:3])),
      "top_map": pm, "dists": dists, "stdlib": sorted(sys.stdlib_module_names)}, ensure_ascii=False))
'''
    rc, out = _run_capture([py, "-c", code], timeout=120)
    if rc != 0:
        raise BuildError("读取 Python 环境信息失败：%s" % out.strip()[-500:])
    for line in out.splitlines():
        if line.startswith("<<PPJ>>"):
            return json.loads(line[len("<<PPJ>>"):])
    raise BuildError("读取 Python 环境信息失败（无输出）")


def find_spec_many(py: str, names: list[str]) -> list[str]:
    if not names:
        return []
    code = r'''
import sys, json, importlib.util, os
names = json.load(sys.stdin)
out = []
for n in names:
    try:
        spec = importlib.util.find_spec(n)
        if spec is None:
            continue
        origin = spec.origin or ""
        if origin and origin not in ("built-in", "frozen") and os.path.exists(origin):
            out.append(n)
        elif spec.submodule_search_locations:
            out.append(n)
    except Exception:
        pass
print("<<PPJ>>" + json.dumps(out))
'''
    rc, out = _run_capture([py, "-c", code], timeout=180, stdin_text=json.dumps(names))
    if rc != 0:
        return []
    for line in out.splitlines():
        if line.startswith("<<PPJ>>"):
            try:
                return json.loads(line[len("<<PPJ>>"):])
            except ValueError:
                return []
    return []


def import_check_many(py: str, names: list[str]) -> list[str]:
    """在构建环境子进程真实 import 一遍候选模块，import 失败的剔除（校验异常时保守全保留）。"""
    if not names:
        return []
    code = r'''
import sys, json, importlib
names = json.load(sys.stdin)
out = []
for n in names:
    try:
        importlib.import_module(n)
        out.append(n)
    except BaseException:
        pass
print("<<PPJ>>" + json.dumps(out))
'''
    rc, out = _run_capture([py, "-c", code], timeout=240, stdin_text=json.dumps(names))
    if rc != 0:
        return names
    for line in out.splitlines():
        if line.startswith("<<PPJ>>"):
            try:
                return json.loads(line[len("<<PPJ>>"):])
            except ValueError:
                return names
    return names


def _stdlib_names(py: str) -> set[str]:
    rc, out = _run_capture(
        [py, "-c", "import sys,json;print('<<PPJ>>'+json.dumps(sorted(sys.stdlib_module_names)))"], timeout=30,
    )
    for line in out.splitlines():
        if line.startswith("<<PPJ>>"):
            try:
                return set(json.loads(line[len("<<PPJ>>"):]))
            except ValueError:
                pass
    return set(sys.stdlib_module_names)


# ---------------------------------------------------------------- 录制依赖


def _state_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".pypacker")
    p = Path(base) / "PyPacker"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _recorded_path(project_dir: str) -> Path:
    norm = os.path.normcase(os.path.abspath(project_dir))
    key = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]
    d = _state_dir() / "recorded"
    d.mkdir(parents=True, exist_ok=True)
    return d / (key + ".txt")


def load_recorded(project_dir: str) -> list[str]:
    p = _recorded_path(project_dir)
    if not p.exists():
        return []
    try:
        return [x.strip() for x in p.read_text(encoding="utf-8", errors="replace").splitlines() if _is_dotted(x.strip())]
    except OSError:
        return []


def clear_recorded(project_dir: str):
    try:
        _recorded_path(project_dir).write_text("", encoding="utf-8")
    except OSError:
        pass


_RECORD_DRIVER = r'''
import sys, os, runpy
out_path, entry, proj = sys.argv[1], sys.argv[2], sys.argv[3]
extra = sys.argv[4:]
f = open(out_path, "a", encoding="utf-8")
seen = set()

def _note(name):
    if isinstance(name, str) and name not in seen:
        seen.add(name)
        try:
            f.write(name + "\n"); f.flush()
        except Exception:
            pass

class _Recorder:
    # 放在 sys.meta_path 最前面，所有 import（含 importlib.import_module）都会经过
    def find_spec(self, fullname, path=None, target=None):
        _note(fullname)
        return None

def _hook(event, args):
    if event == "import":
        _note(args[0])

sys.addaudithook(_hook)
sys.meta_path.insert(0, _Recorder())
sys.path.insert(0, proj)
sys.path.insert(0, os.path.dirname(entry))
os.chdir(proj)
sys.argv = [entry] + extra
try:
    runpy.run_path(entry, run_name="__main__")
except SystemExit:
    pass
finally:
    try:
        f.close()
    except Exception:
        pass
'''


def record_start(py_exe: str, project_dir: str, entry: str) -> tuple[subprocess.Popen, str]:
    """启动项目并记录实际导入的模块；返回 (进程, 记录文件路径)。"""
    project_abs = os.path.abspath(project_dir)
    entry_abs = os.path.join(project_abs, entry)
    if not os.path.isfile(entry_abs):
        raise BuildError("入口文件不存在：%s" % entry_abs)
    state = _state_dir()
    driver = state / "record_driver.py"
    driver.write_text(_RECORD_DRIVER, encoding="utf-8")
    out_file = str(state / ("record_%s_%d.txt" % (time.strftime("%Y%m%d_%H%M%S"), os.getpid())))
    Path(out_file).write_text("", encoding="utf-8")
    cmd = [py_exe, str(driver), out_file, entry_abs, project_abs]
    flags = _no_window()
    if IS_WIN and not guess_windowed(project_abs, entry):
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    proc = subprocess.Popen(cmd, env=_clean_env(), creationflags=flags)
    return proc, out_file


def record_stop(proc: subprocess.Popen):
    _kill_tree(proc)


def record_finish(py_exe: str, project_dir: str, out_file: str) -> list[str]:
    """读取记录结果，过滤出非标准库且当前环境可导入的模块并保存。"""
    try:
        names = [x.strip() for x in Path(out_file).read_text(encoding="utf-8", errors="replace").splitlines()]
    except OSError:
        return []
    local_mods, local_tops = scan_local_modules(project_dir, detect_entry(project_dir) or "")
    stdlib = _stdlib_names(py_exe)
    keep: list[str] = []
    check: list[str] = []
    seen = set()
    for n in names:
        if not _is_dotted(n) or n in seen:
            continue
        seen.add(n)
        root = n.split(".")[0]
        if root in local_tops or n in local_mods:
            keep.append(n)
        elif root in stdlib:
            continue
        else:
            check.append(n)
    if check:
        keep.extend(find_spec_many(py_exe, check))
    keep = sorted(set(keep))
    try:
        _recorded_path(project_dir).write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    except OSError:
        pass
    try:
        Path(out_file).unlink()
    except OSError:
        pass
    return keep


# ---------------------------------------------------------------- 打包


def _ignore_copy(src: str, names: list[str]) -> set[str]:
    ignored = set()
    for n in names:
        low = n.lower()
        full = os.path.join(src, n)
        if os.path.isdir(full):
            if low in SKIP_DIRS or low.endswith(".egg-info"):
                ignored.add(n)
        else:
            if low.endswith(SKIP_SUFFIXES) or low in SKIP_FILES or low.startswith(".pypacker"):
                ignored.add(n)
    return ignored


def _work_root(logger: BuildLogger, output_dir: str = "") -> str:
    cands: list[str] = []
    if os.environ.get("PYPACKER_WORK"):
        cands.append(os.environ["PYPACKER_WORK"])
    if IS_WIN:
        if output_dir:
            drive = os.path.splitdrive(os.path.abspath(output_dir))[0]
            if drive:
                cands.append(drive + os.sep + "PyPackerWork")
        cands.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "PyPackerWork"))
        local = os.environ.get("LOCALAPPDATA")
        if local:
            cands.append(os.path.join(local, "PyPacker", "work"))
        cands.append(os.path.join(tempfile.gettempdir(), "PyPackerWork"))
    else:
        cands.append(os.path.join(tempfile.gettempdir(), "pypacker-work"))
    seen = set()
    for c in cands:
        try:
            key = os.path.normcase(os.path.abspath(c))
            if key in seen or not c.isascii():
                continue
            seen.add(key)
            os.makedirs(c, exist_ok=True)
            probe = os.path.join(c, ".write_test")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.unlink(probe)
            return c
        except OSError:
            continue
    fallback = tempfile.mkdtemp(prefix="pp_root_")
    if not fallback.isascii():
        logger.log("警告：未找到纯英文可写构建目录，临时目录含非 ASCII 字符，可能影响 PyInstaller")
    return fallback


def _hook_template() -> str:
    names = ("runtime_hook_pypacker.py", "runtime_hook_pypacker.py.txt")
    cands: list[Path] = [Path(__file__).with_name(n) for n in names]
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        for n in names:
            cands += [meipass / n, meipass / "src" / n]
    exe = getattr(sys, "executable", "")
    if exe:
        exe_dir = Path(exe).parent
        for n in names:
            cands += [exe_dir / n, exe_dir / "src" / n]
    for p in cands:
        try:
            if p.exists() and p.is_file():
                return p.read_text(encoding="utf-8")
        except OSError:
            continue
    raise BuildError("缺少运行时钩子模板 runtime_hook_pypacker.py（应与打包器同目录或打在 exe 内）")


def _write_runtime_hook(work: Path, windowed: bool, data_mode: str, data_files: list[str],
                        config_files: list[str], fingerprint: str, fix_subprocess: bool,
                        torch_compat: bool, redirect_dirs: list[str] | None = None) -> Path:
    src = _hook_template()
    values = {
        "WINDOWED": repr(bool(windowed)),
        "DATA": repr(data_mode),
        "DATA_FILES": repr(list(data_files)),
        "CONFIG_FILES": repr(list(config_files)),
        "FINGERPRINT": repr(fingerprint),
        "SUBPROCESS": repr(bool(fix_subprocess)),
        "TORCH": repr(bool(torch_compat)),
        "REDIRECT": repr(list(redirect_dirs or [])),
    }

    def _sub(m):
        key = m.group(1)
        value = values.get(key)
        if value is None:
            return m.group(0)
        return "_%s = %s  # __PYPACKER_%s__" % (
            {"WINDOWED": "IS_WINDOWED", "DATA": "DATA_MODE", "DATA_FILES": "DATA_FILES",
             "CONFIG_FILES": "CONFIG_FILES", "FINGERPRINT": "DATA_FINGERPRINT",
             "SUBPROCESS": "FIX_SUBPROCESS", "TORCH": "TORCH_COMPAT",
             "REDIRECT": "REDIRECT_DIRS"}[key], value, key)

    src = HOOK_LINE_RE.sub(_sub, src)
    dest = work / "runtime_hook_pypacker.py"
    dest.write_text(src, encoding="utf-8")
    return dest


def _prepare_venv(base_py: str, work: Path, cfg: BuildConfig, logger: BuildLogger, cancel_event=None) -> str:
    venv_dir = work / "venv"
    logger.log("创建干净虚拟环境：%s" % venv_dir)
    _run_stream([base_py, "-m", "venv", str(venv_dir)], logger, timeout=600, label="创建 venv",
                cancel_event=cancel_event, extra_env=_py_env_extra(base_py))
    py = str(venv_dir / ("Scripts/python.exe" if IS_WIN else "bin/python"))
    req = Path(cfg.project_dir) / "requirements.txt"
    pip = [py, "-m", "pip", "install", "--no-input", "--disable-pip-version-check"]
    if cfg.pip_index:
        pip += ["-i", cfg.pip_index]
    if req.exists():
        logger.log("安装 requirements.txt 依赖")
        _run_stream(pip + ["-r", str(req)], logger, timeout=PIP_TIMEOUT, label="pip 安装依赖",
                    cancel_event=cancel_event, extra_env=_py_env_extra(py))
    else:
        logger.log("未找到 requirements.txt，跳过依赖安装")
    return py


def _ensure_pyinstaller(py: str, cfg: BuildConfig, logger: BuildLogger, cancel_event=None) -> str:
    ver = _pyinstaller_version(py)
    if ver:
        logger.log("PyInstaller 版本：%s" % ver)
        return ver
    if not cfg.allow_pip_install:
        raise BuildError(
            "所选 Python 未安装 PyInstaller：%s\n可执行：\"%s\" -m pip install \"%s\"%s"
            % (py, py, PYINSTALLER_SPEC, (" -i " + cfg.pip_index) if cfg.pip_index else "")
        )
    logger.log("所选 Python 未安装 PyInstaller，尝试从镜像安装 ...")
    cmd = [py, "-m", "pip", "install", "--no-input", "--disable-pip-version-check", PYINSTALLER_SPEC]
    if cfg.pip_index:
        cmd += ["-i", cfg.pip_index]
    _run_stream(cmd, logger, timeout=PIP_TIMEOUT, label="pip 安装 PyInstaller",
                cancel_event=cancel_event, extra_env=_py_env_extra(py))
    ver = _pyinstaller_version(py)
    if not ver:
        raise BuildError("安装 PyInstaller 后仍无法导入，请检查 pip 镜像配置")
    logger.log("PyInstaller 版本：%s" % ver)
    return ver


def parse_warn_files(build_root: Path) -> dict[str, set[str]]:
    """解析 warn-*.txt：模块名 -> 所有导入标注（conditional/delayed/optional 等）。"""
    result: dict[str, set[str]] = {}
    for wp in glob.glob(str(build_root / "**" / "warn-*.txt"), recursive=True):
        try:
            text = Path(wp).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            m = MISSING_LINE_RE.match(line.strip())
            if not m:
                continue
            n = m.group(1).strip().rstrip(".,;")
            if not _is_dotted(n):
                continue
            flags = result.setdefault(n, set())
            for grp in re.findall(r"\(([^)]*)\)", m.group(2) or ""):
                for part in grp.split(","):
                    part = part.strip().lower()
                    if part:
                        flags.add(part)
    return result


def _nuitka_version(py: str) -> str:
    rc, out = _run_capture(
        [py, "-c", "from nuitka.Version import getNuitkaVersion;print(getNuitkaVersion())"], timeout=60,
    )
    if rc == 0:
        for line in reversed(out.strip().splitlines()):
            if line.strip():
                return line.strip()
    return ""


def _ensure_nuitka(py: str, cfg: BuildConfig, logger: BuildLogger, cancel_event=None) -> str:
    ver = _nuitka_version(py)
    if ver:
        logger.log("Nuitka 版本：%s" % ver)
        return ver
    if not cfg.allow_pip_install:
        raise BuildError(
            "所选 Python 未安装 Nuitka：%s\n可执行：\"%s\" -m pip install \"%s\"%s"
            % (py, py, NUITKA_SPEC, (" -i " + cfg.pip_index) if cfg.pip_index else "")
        )
    logger.log("所选 Python 未安装 Nuitka，尝试从 pip 镜像安装 ...")
    cmd = [py, "-m", "pip", "install", "--no-input", "--disable-pip-version-check", NUITKA_SPEC]
    if cfg.pip_index:
        cmd += ["-i", cfg.pip_index]
    _run_stream(cmd, logger, timeout=PIP_TIMEOUT, label="pip 安装 Nuitka",
                cancel_event=cancel_event, extra_env=_py_env_extra(py))
    ver = _nuitka_version(py)
    if not ver:
        raise BuildError("安装 Nuitka 后仍无法导入，请检查 pip 镜像配置")
    logger.log("Nuitka 版本：%s" % ver)
    return ver


def _nuitka_numeric_version(version: str) -> str:
    nums = re.findall(r"\d+", version or "")
    if not nums:
        return "1.0.0"
    return ".".join((nums + ["0", "0", "0"])[:3])


def _nuitka_preamble(cfg: BuildConfig) -> str:
    """生成为 Nuitka 入口注入的运行时前导代码（崩溃日志、torch 兼容、窗口子进程修复）。"""
    lines = [
        "# ---- PyPacker Nuitka runtime init (auto generated) ----",
        "import os as _pp_os, sys as _pp_sys, traceback as _pp_tb, time as _pp_time",
        "_PP_WINDOWED = %r" % bool(cfg.windowed),
        "def _pp_crash_dir():",
        "    d = _pp_os.environ.get('PYPACKER_CRASH_DIR')",
        "    if not d:",
        "        base = _pp_os.environ.get('LOCALAPPDATA') or _pp_os.environ.get('TEMP') or _pp_os.path.expanduser('~')",
        "        d = _pp_os.path.join(base, 'PyPacker', 'crashlogs')",
        "    try:",
        "        _pp_os.makedirs(d, exist_ok=True)",
        "    except OSError:",
        "        d = _pp_os.environ.get('TEMP') or '.'",
        "    return d",
        "def _pp_excepthook(t, v, tb):",
        "    try:",
        "        p = _pp_os.path.join(_pp_crash_dir(), _pp_time.strftime('%Y%m%d_%H%M%S') + '_crash.log')",
        "        with open(p, 'a', encoding='utf-8') as f:",
        "            f.write('--- %s %s\\n' % (_pp_time.strftime('%Y-%m-%d %H:%M:%S'), _pp_sys.executable))",
        "            f.write(''.join(_pp_tb.format_exception(t, v, tb)))",
        "            f.write('\\n')",
        "        if _PP_WINDOWED and not _pp_os.environ.get('PYPACKER_NO_POPUP') and _pp_os.name == 'nt':",
        "            import ctypes as _pp_ct",
        "            _pp_ct.windll.user32.MessageBoxW(0, '程序发生未捕获错误：\\n%s: %s\\n\\n日志：%s' % (getattr(t, '__name__', t), v, p), 'PyPacker 运行时错误', 0x10)",
        "    except Exception:",
        "        pass",
        "_pp_sys.excepthook = _pp_excepthook",
        "try:",
        "    import threading as _pp_th",
        "    def _pp_th_hook(args):",
        "        _pp_excepthook(args.exc_type, args.exc_value, args.exc_traceback)",
        "    _pp_th.excepthook = _pp_th_hook",
        "except Exception:",
        "    pass",
    ]
    if cfg.torch_compat:
        for k, v in (("KMP_DUPLICATE_LIB_OK", "TRUE"), ("OMP_NUM_THREADS", "1"),
                     ("TORCH_SHOW_CPP_STACKTRACES", "0"), ("TORCH_USE_CUDA_DSA", "0"),
                     ("CUDA_DEVICE_ORDER", "PCI_BUS_ID")):
            lines.append("_pp_os.environ.setdefault(%r, %r)" % (k, v))
        lines += [
            "try:",
            "    import asyncio as _pp_asyncio",
            "    if _pp_sys.platform == 'win32' and hasattr(_pp_asyncio, 'WindowsProactorEventLoopPolicy'):",
            "        _pp_asyncio.set_event_loop_policy(_pp_asyncio.WindowsProactorEventLoopPolicy())",
            "except Exception:",
            "    pass",
        ]
    if cfg.fix_subprocess and cfg.windowed:
        lines += [
            "try:",
            "    import subprocess as _pp_sp",
            "    _pp_orig_popen = _pp_sp.Popen",
            "    if not getattr(_pp_orig_popen, '_pypacker_no_window', False):",
            "        class _PPNoWinPopen(_pp_orig_popen):",
            "            _pypacker_no_window = True",
            "            def __init__(self, *a, **k):",
            "                if not k.get('creationflags') and k.get('startupinfo') is None:",
            "                    k['creationflags'] = getattr(_pp_sp, 'CREATE_NO_WINDOW', 0)",
            "                super().__init__(*a, **k)",
            "        _pp_sp.Popen = _PPNoWinPopen",
            "except Exception:",
            "    pass",
        ]
    lines.append("# ---- end PyPacker Nuitka runtime init ----")
    return "\n".join(lines)


def _inject_python_preamble(src_path: Path, preamble: str) -> None:
    try:
        src = src_path.read_text(encoding="utf-8")
    except OSError:
        return
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return
    body = getattr(tree, "body", [])
    insert_line = 0
    idx = 0
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(getattr(body[0], "value", None), ast.Constant)
            and isinstance(body[0].value.value, str)):
        insert_line = int(getattr(body[0], "end_lineno", body[0].lineno) or body[0].lineno)
        idx = 1
    while idx < len(body) and isinstance(body[idx], ast.ImportFrom) and body[idx].module == "__future__":
        insert_line = int(getattr(body[idx], "end_lineno", body[idx].lineno) or body[idx].lineno)
        idx += 1
    lines = src.splitlines(keepends=True)
    prefix = "".join(lines[:insert_line])
    rest = "".join(lines[insert_line:])
    if prefix and not prefix.endswith("\n"):
        prefix += "\n"
    src_path.write_text(prefix + preamble + "\n" + rest, encoding="utf-8")


def _nuitka_local_modules(src_copy: Path, entry: str) -> list[str]:
    entry_dir = entry.rsplit("/", 1)[0] if "/" in entry else ""
    entry_stem = Path(entry).stem
    skip_parts = {"tools", "tests", "test", "scripts", "examples", "samples", "agent"}
    mods: set[str] = set()
    for _, rel in _walk_project(src_copy)[0]:
        if entry_dir:
            if not rel.startswith(entry_dir + "/"):
                continue
            sub = rel[len(entry_dir) + 1:]
        else:
            sub = rel
        parts = sub.split("/")
        if any(p.lower() in skip_parts for p in parts[:-1]):
            continue
        m = _module_name(sub)
        if not m:
            continue
        if "/" not in sub and m == entry_stem:
            continue
        mods.add(m)
    return sorted(mods)


def _prepare_nuitka_data(src_copy: Path, work: Path) -> tuple[Path | None, int]:
    stage = work / "nuitka_data"
    count = 0
    for rel in project_data_files(str(src_copy)):
        src = src_copy / rel
        if not src.is_file():
            continue
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        count += 1
    # PyPacker 自身被 Nuitka 打包时，_hook_template() 需要运行时钩子模板源码；
    # Nuitka 的 --include-data-dir 会忽略 .py 数据文件，所以用 .py.txt 副本随包携带
    for rel in ("runtime_hook_pypacker.py", "src/runtime_hook_pypacker.py"):
        p = src_copy / rel
        if p.is_file():
            for dest_rel in ("runtime_hook_pypacker.py.txt", "src/runtime_hook_pypacker.py.txt"):
                dst = stage / dest_rel
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
                    count += 1
    return (stage if count else None), count


def _copy_nuitka_output(nk_out: Path, work: Path, cfg: BuildConfig, out_dir: Path,
                        name: str, logger: BuildLogger) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    exe_name = name + (".exe" if IS_WIN else "")
    exes = sorted((p for p in nk_out.rglob(exe_name) if p.is_file()),
                  key=lambda p: (len(p.parts), str(p)))
    if not exes:
        raise BuildError("Nuitka 构建完成但未找到产物 exe：%s" % (nk_out / exe_name))
    if cfg.onefile:
        dest = out_dir / exe_name
        _move_or_copy_file(exes[0], dest, logger)
        return dest
    src_dist = exes[0].parent
    dest_dir = out_dir / name
    keep_dir = work / "nk_keep_old"
    kept: list[tuple[str, Path]] = []
    if dest_dir.exists():
        keep_dir.mkdir(parents=True, exist_ok=True)
        failed: list[str] = []
        for ent in list(dest_dir.iterdir()):
            try:
                target = keep_dir / ent.name
                shutil.move(str(ent), str(target))
                kept.append((ent.name, target))
            except OSError as exc:
                failed.append("%s（%s）" % (ent.name, exc))
        if failed:
            for nm, tp in kept:
                try:
                    shutil.move(str(tp), str(dest_dir / nm))
                except OSError:
                    pass
            raise BuildError("输出目录中的文件无法移动，已中止（未删除原输出目录）：%s" % "、".join(failed[:5]))
        if kept:
            logger.log("保留输出目录中已有数据/文件：%s%s" % (
                "、".join(n for n, _ in kept[:8]), "..." if len(kept) > 8 else ""))
        shutil.rmtree(str(dest_dir), ignore_errors=True)
        if dest_dir.exists():
            for nm, tp in kept:
                try:
                    shutil.move(str(tp), str(dest_dir / nm))
                except OSError:
                    pass
            raise BuildError("输出目录被占用或无法清理（旧 exe 可能仍在运行）：%s" % dest_dir)
    try:
        shutil.copytree(str(src_dist), str(dest_dir))
        exe_path = dest_dir / exe_name
        if not exe_path.exists():
            cand = dest_dir / exes[0].name
            if cand.exists():
                cand.replace(exe_path)
        if cfg.zip_onedir:
            zpath = out_dir / (name + ".zip")
            if zpath.exists():
                zpath.unlink()
            logger.log("生成目录版压缩包：%s" % zpath)
            with zipfile.ZipFile(str(zpath), "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(dest_dir.rglob("*")):
                    if p.is_file():
                        zf.write(str(p), name + "/" + p.relative_to(dest_dir).as_posix())
    except BaseException as exc:
        if isinstance(exc, Exception):
            raise BuildError("复制 Nuitka 产物失败：%s" % exc)
        raise
    # 还原 exe 旁原有、但新产物里没有的数据/文件（如用户自己放的 data 目录）
    for nm, tp in kept:
        dst = dest_dir / nm
        if not dst.exists():
            try:
                shutil.move(str(tp), str(dst))
            except OSError:
                pass
    shutil.rmtree(str(keep_dir), ignore_errors=True)
    return dest_dir / exe_name


def _nuitka_tk_dirs(py: str) -> tuple[str, str]:
    """取所选解释器自己的 Tcl/Tk 数据目录，避免继承宿主错误版本（如 tcl9.0 配 8.6 的 _tkinter）。"""
    rc, out = _run_capture(
        [py, "-c", "import sys,_tkinter;print(sys.prefix);print(_tkinter.TCL_VERSION);print(_tkinter.TK_VERSION)"],
        timeout=30,
    )
    if rc != 0:
        return "", ""
    lines = [x.strip() for x in out.splitlines() if x.strip()]
    if len(lines) < 3:
        return "", ""
    prefix, tcl_ver, tk_ver = lines[-3], lines[-2], lines[-1]
    root = Path(prefix)

    def _find(kind: str, ver: str) -> str:
        for base in (root / "Library" / "lib", root / "lib", root / "tcl", root):
            cand = base / (kind + ver)
            if cand.is_dir():
                return str(cand)
        return ""

    return _find("tcl", tcl_ver), _find("tk", tk_ver)


def _build_nuitka(py: str, src_copy: Path, entry: str, work: Path, cfg: BuildConfig,
                  out_dir: Path, name: str, logger: BuildLogger, *,
                  used_tops: set[str], hidden: list[str], local_mods: set[str],
                  collect_tops: list[str], extra_collect: list[str],
                  excludes: set[str], cancel_event=None) -> Path:
    entry_abs = src_copy / entry
    _inject_python_preamble(entry_abs, _nuitka_preamble(cfg))
    logger.log("Nuitka 入口已注入运行时钩子（崩溃日志%s%s）" % (
        "、PyTorch 兼容" if cfg.torch_compat else "",
        "、窗口子进程修复" if (cfg.fix_subprocess and cfg.windowed) else ""))
    stage, data_count = _prepare_nuitka_data(src_copy, work)
    nk_out = work / "nk_out"
    args = [
        py, "-m", "nuitka",
        "--onefile" if cfg.onefile else "--standalone",
        "--assume-yes-for-downloads",
        "--mingw64",
        "--progress-bar=none",
        "--output-dir=%s" % nk_out,
        "--output-filename=%s" % (name + (".exe" if IS_WIN else "")),
        "--windows-console-mode=%s" % ("disable" if cfg.windowed else "force"),
    ]
    author = cfg.author.strip()
    desc = cfg.description.strip()
    ver_raw = cfg.version.strip()
    copyright_ = cfg.copyright.strip() or (("© %s %s" % (time.strftime("%Y"), author)) if author else "")
    meta_any = bool(author or desc or ver_raw or copyright_)
    if meta_any:
        ver = _nuitka_numeric_version(ver_raw or "1.0.0")
        if author:
            args.append("--company-name=%s" % author)
        args.append("--file-description=%s" % (desc or name))
        args.append("--product-name=%s" % name)
        args += ["--file-version=%s" % ver, "--product-version=%s" % ver]
        if copyright_:
            args.append("--copyright=%s" % copyright_)
        logger.log("写入 exe 软件信息（Nuitka）：作者=%s，版本=%s%s" % (
            author or "（空）", ver_raw or "1.0.0",
            "，说明/版权已设" if (desc or copyright_) else ""))
    if cfg.icon:
        args.append("--windows-icon-from-ico=%s" % Path(cfg.icon).resolve())
    tops_low = {t.lower() for t in used_tops}
    plugins: list[str] = []
    if "tkinter" in tops_low:
        plugins.append("tk-inter")
    for top, plug in (("PyQt5", "pyqt5"), ("PyQt6", "pyqt6"), ("PySide2", "pyside2"), ("PySide6", "pyside6")):
        if top.lower() in tops_low:
            plugins.append(plug)
    for plug in plugins:
        args.append("--enable-plugin=%s" % plug)
    if "tk-inter" in plugins:
        tcl_dir, tk_dir = _nuitka_tk_dirs(py)
        if tcl_dir:
            args.append("--tcl-library-dir=%s" % tcl_dir)
        if tk_dir:
            args.append("--tk-library-dir=%s" % tk_dir)
    for t in sorted(set(collect_tops) | set(extra_collect)):
        args.append("--include-package=%s" % t)
    mods: list[str] = []
    mods.extend(cfg.extra_hidden)
    mods.extend(_nuitka_local_modules(src_copy, entry))
    for m in hidden:
        if m not in local_mods:
            mods.append(m)
    seen: set[str] = set()
    skip_parts_mod = ("tools.", "tests.", "scripts.", "examples.", "samples.")
    for m in mods:
        if not m or m in seen or not _is_dotted(m) or m.split(".")[0] in excludes:
            continue
        if any(m.startswith(p) for p in skip_parts_mod):
            continue
        seen.add(m)
        args.append("--include-module=%s" % m)
    for m in sorted(excludes):
        args.append("--nofollow-import-to=%s" % m)
    if stage:
        args.append("--include-data-dir=%s=." % stage)
        logger.log("Nuitka 资源文件：%d 个（随包放在 exe 同目录）" % data_count)
    args.append(str(entry_abs))
    _run_stream(args, logger, cwd=str(src_copy), timeout=BUILD_TIMEOUT, label="Nuitka 打包",
                cancel_event=cancel_event, extra_env=_py_env_extra(py))
    logger.log("步骤 4/6：输出产物到 %s" % out_dir)
    return _copy_nuitka_output(nk_out, work, cfg, out_dir, name, logger)


def _write_driver(path: Path, args: list[str]):
    code = "from PyInstaller.__main__ import run\nrun(%r)\n" % (args,)
    path.write_text(code, encoding="utf-8")


def _version_tuple(ver: str) -> tuple[int, int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", ver or "")[:4]]
    while len(nums) < 4:
        nums.append(0)
    return nums[0], nums[1], nums[2], nums[3]


def _write_version_file(work: Path, cfg: BuildConfig, name: str) -> Path | None:
    """生成 Windows exe 版本资源（右键属性→详细信息）；全空时返回 None。"""
    author = cfg.author.strip()
    version = cfg.version.strip()
    date = cfg.release_date.strip()
    desc = cfg.description.strip()
    copyright_ = cfg.copyright.strip()
    if not any((author, version, date, desc, copyright_)):
        return None
    date = date or time.strftime("%Y-%m-%d")
    version = version or "1.0.0"
    tup = _version_tuple(version)
    if not copyright_ and author:
        copyright_ = "© %s %s" % (date[:4], author)
    comments = "发布日期：%s" % date
    q = lambda s: json.dumps(s, ensure_ascii=True)  # noqa: E731  # 纯 ASCII 转义，避开编码差异
    content = """# PyPacker generated version resource
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=%s,
    prodvers=%s,
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '080404b0',
          [StringStruct('CompanyName', %s),
           StringStruct('FileDescription', %s),
           StringStruct('FileVersion', %s),
           StringStruct('InternalName', %s),
           StringStruct('LegalCopyright', %s),
           StringStruct('OriginalFilename', %s),
           StringStruct('ProductName', %s),
           StringStruct('ProductVersion', %s),
           StringStruct('Comments', %s)])
      ]
    ),
    VarFileInfo([VarStruct('Translation', [0x0804, 1200])])
  ]
)
""" % (
        tup, tup, q(author), q(desc or name), q(version), q(name), q(copyright_),
        q(name + (".exe" if IS_WIN else "")), q(name), q(version), q(comments),
    )
    path = work / "version_info.txt"
    path.write_text(content, encoding="utf-8")
    return path


def _move_or_copy_file(src: Path, dest: Path, logger: BuildLogger | None = None):
    last_exc: OSError | None = None
    for _ in range(3):
        try:
            os.replace(str(src), str(dest))
            if logger:
                logger.log("产物已同盘移动：%s" % dest)
            return
        except OSError as exc:
            last_exc = exc
            time.sleep(0.5)  # 杀软可能短暂占用刚生成的 exe，稍等重试
    if logger:
        logger.log("同盘移动不可用（%s），改为复制：%s" % (last_exc, dest))
    shutil.copy2(str(src), str(dest))


def _copy_outputs(work_dist: Path, cfg: BuildConfig, out_dir: Path, name: str, logger: BuildLogger) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    if cfg.onefile:
        src = work_dist / (APP_NAME + ".exe" if IS_WIN else APP_NAME)
        dest = out_dir / (name + (".exe" if IS_WIN else ""))
        _move_or_copy_file(src, dest, logger)
        return dest
    src_dir = work_dist / APP_NAME
    dest_dir = out_dir / name
    keep_dir = None
    kept: list[tuple[str, Path]] = []

    def _restore_kept() -> list[str]:
        failed: list[str] = []
        if kept:
            try:
                os.makedirs(dest_dir, exist_ok=True)
            except OSError as exc:
                return ["%s（无法创建输出目录：%s）" % (nm, exc) for nm, _ in kept]
        for nm, tp in list(kept):
            dst = dest_dir / nm
            if dst.exists():
                failed.append(nm + "（目标已存在）")
                continue
            try:
                shutil.move(str(tp), str(dst))
                kept.remove((nm, tp))
            except OSError as exc:
                failed.append("%s（%s）" % (nm, exc))
        return failed

    if dest_dir.exists():
        # 保留 exe 同目录里已有运行期数据（data/、释放的配置等），只替换 _internal 与旧 exe；任何移动失败都中止，不删原目录
        keep_dir = work_dist.parent / "keep_old"
        keep_dir.mkdir(parents=True, exist_ok=True)
        exe_names = {(APP_NAME + ".exe" if IS_WIN else APP_NAME).lower(),
                     (name + (".exe" if IS_WIN else "")).lower()}
        failed_move: list[str] = []
        try:
            for ent in list(dest_dir.iterdir()):
                if ent.name.lower() == "_internal" or ent.name.lower() in exe_names:
                    continue
                target = keep_dir / ent.name
                try:
                    shutil.move(str(ent), str(target))
                    kept.append((ent.name, target))
                except OSError as exc:
                    failed_move.append("%s（%s）" % (ent.name, exc))
        except BaseException:
            _restore_kept()
            raise
        if failed_move:
            _restore_kept()
            if not kept:
                shutil.rmtree(str(keep_dir), ignore_errors=True)
            raise BuildError("输出目录中的文件无法移动，已中止（未删除原输出目录）：%s" % "、".join(failed_move[:5]))
        if kept:
            logger.log("保留输出目录中已有数据/文件：%s%s" % (
                "、".join(n for n, _ in kept[:8]), "..." if len(kept) > 8 else ""))
        shutil.rmtree(str(dest_dir), ignore_errors=True)
        if dest_dir.exists():
            _restore_kept()
            if not kept:
                shutil.rmtree(str(keep_dir), ignore_errors=True)
            raise BuildError("输出目录被占用或无法清理（旧 exe 可能仍在运行）：%s" % dest_dir)
    try:
        try:
            os.replace(str(src_dir), str(dest_dir))
        except OSError:
            shutil.copytree(str(src_dir), str(dest_dir), dirs_exist_ok=True)
        old_exe = dest_dir / (APP_NAME + ".exe" if IS_WIN else APP_NAME)
        new_exe = dest_dir / (name + (".exe" if IS_WIN else ""))
        if old_exe.exists():
            old_exe.replace(new_exe)
        if cfg.zip_onedir:
            zpath = out_dir / (name + ".zip")
            if zpath.exists():
                zpath.unlink()
            logger.log("生成目录版压缩包：%s" % zpath)
            with zipfile.ZipFile(str(zpath), "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(dest_dir.rglob("*")):
                    if p.is_file():
                        arc = name + "/" + p.relative_to(dest_dir).as_posix()
                        zf.write(str(p), arc)
    except BaseException as exc:
        failed_try = _restore_kept()
        remains = failed_try or [n for n, _ in kept]
        if isinstance(exc, Exception):
            msg = "复制产物/生成 zip 失败：%s" % exc
            if remains:
                msg += "；保留文件未能全部移回，仍在 %s：%s" % (keep_dir, "、".join(remains[:5]))
            else:
                msg += "；已还原输出目录中原有文件"
            raise BuildError(msg)
        raise
    if kept:
        failed_restore = _restore_kept()
        if failed_restore:
            raise BuildError("保留文件未能移回输出目录（仍在 %s）：%s" % (keep_dir, "、".join(failed_restore[:5])))
    if keep_dir is not None:
        shutil.rmtree(str(keep_dir), ignore_errors=True)
    return new_exe


def _selfcheck(exe_path: Path, windowed: bool, timeout: float, logger: BuildLogger,
               cancel_event=None) -> tuple[bool, str]:
    crash_dir = Path(tempfile.mkdtemp(prefix="pp_crash_"))
    run_cwd = Path(tempfile.mkdtemp(prefix="pp_cwd_"))
    env = os.environ.copy()
    for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE",
              "TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH"):
        env.pop(k, None)
    env["PYPACKER_CRASH_DIR"] = str(crash_dir)
    env["PYPACKER_NO_POPUP"] = "1"
    out_text = ""
    rc: int | None = None
    cancelled = False
    out_path = run_cwd / "_selfcheck_out.txt"

    def _is_cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    try:
        if _is_cancelled():
            cancelled = True
        elif windowed:
            proc = subprocess.Popen(
                [str(exe_path)], cwd=str(run_cwd), env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_no_window(),
            )
            deadline = time.time() + timeout
            while time.time() < deadline:
                if _is_cancelled():
                    cancelled = True
                    _kill_tree(proc)
                    break
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
            if cancelled:
                rc = None
            elif proc.poll() is None:
                _kill_tree(proc)
                rc = None
            else:
                rc = proc.returncode
        else:
            with open(out_path, "w", encoding="utf-8", errors="replace") as fo:
                proc = subprocess.Popen(
                    [str(exe_path)], cwd=str(run_cwd), env=env, stdout=fo,
                    stderr=subprocess.STDOUT, creationflags=_no_window(),
                )
                deadline = time.time() + timeout
                while proc.poll() is None:
                    if _is_cancelled():
                        cancelled = True
                        _kill_tree(proc)
                        break
                    if time.time() > deadline:
                        _kill_tree(proc)
                        rc = None
                        break
                    time.sleep(0.1)
                if not cancelled and proc.poll() is not None:
                    rc = proc.returncode
            if out_path.exists():
                try:
                    out_text = out_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    out_text = ""
    except OSError as exc:
        shutil.rmtree(str(crash_dir), ignore_errors=True)
        shutil.rmtree(str(run_cwd), ignore_errors=True)
        return False, "无法启动生成的 exe：%s" % exc

    crash_files = sorted(crash_dir.glob("*.log"))
    crash_text = ""
    if crash_files:
        try:
            crash_text = crash_files[-1].read_text(encoding="utf-8", errors="replace")
        except OSError:
            crash_text = ""
    shutil.rmtree(str(crash_dir), ignore_errors=True)
    shutil.rmtree(str(run_cwd), ignore_errors=True)

    if cancelled:
        raise BuildCancelled("已取消打包")
    if crash_text:
        lines = [x.strip() for x in crash_text.splitlines() if x.strip()]
        tail = " | ".join(lines[-2:]) if lines else "未知异常"
        return False, "程序发生未捕获异常：" + tail
    if rc is None:
        return True, "已启动并在运行（%g 秒内未退出，未捕获到崩溃）" % timeout
    if rc == 0:
        return True, "程序正常退出（退出码 0）"
    combined = out_text or ""
    for line in combined.splitlines():
        if "No module named" in line or "ModuleNotFoundError" in line or "ImportError" in line:
            return False, "缺库：" + line.strip()
    if "Traceback" in combined:
        lines = [x.strip() for x in combined.splitlines() if x.strip()]
        return False, "启动报错：" + " | ".join(lines[-3:])
    if windowed:
        return False, "窗口程序异常退出（退出码 %s）" % rc
    return True, "程序启动后退出（退出码 %s，可能是无参数时的正常提示）" % rc


def _summarize_pyi_warnings(lines: list[str]) -> list[str]:
    """把 PyInstaller 警告归类：无害项聚合计数，需关注项保留原文。"""
    benign_keys = (
        ("Assuming this is not an Anaconda", "Anaconda 环境提示"),
        ("Running PyInstaller as admin", "管理员运行 PyInstaller 提示"),
        ("hook-torch: failed to collect MKL DLLs", "torch 未包含 MKL"),
        ("could not find translations with base name", "Qt 翻译文件缺失"),
        ("Ignoring /usr/", "跨平台 ctypes 路径"),
        ("Ignoring /System/Library/", "跨平台 ctypes 路径"),
        ("Hidden import \"pycparser.", "pycparser 自动生成的解析表缺失（运行时生成）"),
    )
    counts: dict[str, int] = {}
    lib_missing: set[str] = set()
    hidden_missing: set[str] = set()
    sub_failed: list[str] = []
    other: list[str] = []
    for raw in lines:
        text = re.sub(r"^\d+\s+", "", raw.strip())
        if "WARNING:" not in text and "ERROR:" not in text:
            continue
        msg = text.split("WARNING:", 1)[-1].split("ERROR:", 1)[-1].strip()
        matched = False
        for key, label in benign_keys:
            if key in msg:
                counts[label] = counts.get(label, 0) + 1
                matched = True
                break
        if matched:
            continue
        if msg.startswith("Library not found: could not resolve"):
            m = re.search(r"resolve '([^']+)'", msg)
            if m:
                lib_missing.add(m.group(1))
            continue
        if msg.startswith("Hidden import ") and "not found" in msg:
            m = re.search(r"Hidden import ['\"]([^'\"]+)['\"]", msg)
            if m:
                hidden_missing.add(m.group(1))
            continue
        if msg.startswith("Failed to collect submodules for"):
            m = re.search(r"for '([^']+)'", msg)
            sub_failed.append(m.group(1) if m else msg[:60])
            continue
        other.append(text[:220])
    summary: list[str] = []
    for label, n in counts.items():
        summary.append("%s：%d 条（可忽略）" % (label, n))
    sysroot = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    sys_names: set[str] = set()
    for n in lib_missing:
        cand = sysroot / "System32" / n
        if cand.is_file() or n.lower() in {
            "comdlg32.dll", "comctl32.dll", "imm32.dll", "userenv.dll", "netapi32.dll",
            "advapi32.dll", "kernel32.dll", "user32.dll", "gdi32.dll", "shell32.dll",
            "ole32.dll", "oleaut32.dll", "ws2_32.dll", "winmm.dll", "crypt32.dll",
            "bcrypt.dll", "dwmapi.dll", "uxtheme.dll", "shlwapi.dll", "rpcrt4.dll",
            "secur32.dll", "ntdll.dll", "mpr.dll", "winspool.drv", "setupapi.dll",
            "version.dll", "iphlpapi.dll", "dnsapi.dll", "winhttp.dll", "wininet.dll",
            "wtsapi32.dll", "propsys.dll", "cfgmgr32.dll", "psapi.dll", "dbghelp.dll",
        }:
            sys_names.add(n)
    lib_missing -= sys_names
    if sys_names:
        counts["Windows 系统 DLL（目标机自带）"] = len(sys_names)
    critical_names = {n for n in lib_missing
                      if n.lower().startswith(("tcl", "tk", "vcruntime", "msvcp", "python3", "ucrtbase"))}
    other_libs = lib_missing - critical_names
    if critical_names:
        names = "、".join(sorted(critical_names)[:5]) + ("..." if len(critical_names) > 5 else "")
        summary.append("需关注：关键运行时库缺失 %d 个（%s）——会导致对应程序启动时报找不到 DLL，"
                       "请检查构建环境 PATH 是否包含所选 Python 的 Library\\bin" % (len(critical_names), names))
    if other_libs:
        names = "、".join(sorted(other_libs)[:5]) + ("..." if len(other_libs) > 5 else "")
        summary.append("其他缺失依赖库：%d 个（%s），可能来自未使用的可选组件；若运行报缺 DLL 请看构建日志" % (
            len(other_libs), names))
    if hidden_missing:
        roots = sorted({".".join(n.split(".")[:2]) for n in hidden_missing})
        summary.append("全量收集的可选子模块未找到：%d 个（%s 等），源于未安装/已移除的可选子模块，可忽略" % (
            len(hidden_missing), "、".join(roots[:4])))
    if sub_failed:
        summary.append("全量收集跳过的可选子模块：%d 个（%s），缺可选依赖，可忽略" % (
            len(sub_failed), "、".join(sorted(set(sub_failed))[:5])))
    for text in other[:8]:
        summary.append("需关注：" + text)
    if len(other) > 8:
        summary.append("另有 %d 条未归类警告，详见构建日志" % (len(other) - 8))
    return summary


def build(cfg: BuildConfig, on_log=None, cancel_event=None) -> BuildResult:
    """完整打包流程。不抛异常，失败信息放在 BuildResult.error；cancel_event 置位时尽快停止并清理。"""
    logger = BuildLogger(on_log)
    result = BuildResult()
    started = time.time()
    work: Path | None = None

    def _check_cancel():
        if cancel_event is not None and cancel_event.is_set():
            raise BuildCancelled("已取消打包")

    try:
        _check_cancel()
        # 1. 参数与项目检查
        project = Path(cfg.project_dir).expanduser().resolve()
        if not project.is_dir():
            raise BuildError("项目目录不存在：%s" % cfg.project_dir)
        cfg.project_dir = str(project)
        entry = cfg.entry.strip() or detect_entry(str(project))
        if not entry:
            raise BuildError("无法自动识别入口文件，请在“入口文件”里指定（可选项：%s）"
                             % "、".join(list_entries(str(project))[:8]))
        entry = entry.replace("\\", "/").strip()
        if entry.startswith("./"):
            entry = entry[2:]
        entry_abs = (project / entry).resolve()
        if not entry_abs.is_file() or project not in entry_abs.parents:
            raise BuildError("入口文件不存在或不在项目目录内：%s" % entry)
        raw_name = (cfg.name.strip() or project.name)
        if raw_name.lower().endswith(".exe"):
            raw_name = raw_name[:-4]
        name = raw_name.strip() or "app"
        if re.search(r'[<>:"/\\|?*]', name) or name.endswith((".", " ")):
            raise BuildError("输出名称包含 Windows 文件名非法字符（<>:\"/\\|?*）或以点/空格结尾：%s" % name)
        if name.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL"} | {
                "COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}:
            raise BuildError("输出名称是 Windows 保留设备名，请换一个：%s" % name)
        if cfg.icon and not Path(cfg.icon).is_file():
            raise BuildError("图标文件不存在：%s" % cfg.icon)
        out_dir = Path(cfg.output_dir).expanduser() if cfg.output_dir.strip() else (project / "dist_packer")
        out_dir = out_dir.resolve()
        if not cfg.onefile:
            dest_resolved = (out_dir / name).resolve()
            if dest_resolved == project or dest_resolved in project.parents:
                raise BuildError("输出目录与名称会覆盖项目目录或其上级目录，请更换输出目录或名称：%s" % dest_resolved)
        result.output_dir = str(out_dir)
        excludes = {x.strip() for x in cfg.excludes if x.strip()}
        extra_hidden = [x.strip() for x in cfg.extra_hidden if x.strip()]
        data_mode = (cfg.data_mode or "none").strip().lower()
        if data_mode not in ("none", "release", "nocopy"):
            raise BuildError("数据文件处理方式只能是 none / release / nocopy，当前：%s" % cfg.data_mode)
        scan_strings = (cfg.scan_strings or "dotted").strip().lower()
        if scan_strings not in ("off", "dotted", "any"):
            raise BuildError("字符串动态扫描只能是 off / dotted / any，当前：%s" % cfg.scan_strings)
        engine = (cfg.engine or "pyinstaller").strip().lower()
        if engine not in ("pyinstaller", "nuitka"):
            raise BuildError("打包引擎只能是 pyinstaller / nuitka，当前：%s" % cfg.engine)
        result.engine = engine
        if cfg.make_installer:
            try:
                from packer_installer import _clean_rel_patterns
            except Exception:
                _clean_rel_patterns = None
            if _clean_rel_patterns is not None:
                try:
                    cfg.installer_keep_dirs = _clean_rel_patterns(
                        list(cfg.installer_keep_dirs), "安装时额外保留目录", allow_glob=False)
                    cfg.installer_keep_files = _clean_rel_patterns(
                        list(cfg.installer_keep_files), "安装时额外保留文件", allow_glob=True)
                except Exception as exc:
                    raise BuildError(str(exc))
            d = (cfg.installer_default_dir or "").strip().strip('"')
            if d:
                expanded = os.path.expandvars(os.path.expanduser(d))
                if not os.path.isabs(expanded):
                    raise BuildError("安装默认目录必须是绝对路径（如 D:\\Apps\\my-web）或留空：%s" % cfg.installer_default_dir)
                cfg.installer_default_dir = d
            else:
                cfg.installer_default_dir = ""
        # 宽松模式（any）尽量宽：不受历次收紧规则影响（全文件字符串 + GUI 全量 + 关自动裁剪 + warn 不过滤）
        loose = scan_strings == "any"
        effective_collect_gui = bool(cfg.collect_all_gui) or loose
        effective_auto_trim = bool(cfg.auto_trim) and not loose
        config_extra = [x.strip() for x in cfg.config_files if x.strip()]
        extra_collect = [x.strip() for x in cfg.extra_collect if x.strip()]
        hook_dirs: list[str] = []
        for d in cfg.hook_dirs:
            d = d.strip()
            if not d:
                continue
            p = Path(d).expanduser().resolve()
            if not p.is_dir():
                raise BuildError("自定义 hook 目录不存在：%s" % d)
            hook_dirs.append(str(p))
        extra_runtime_hooks: list[str] = []
        for h in cfg.extra_runtime_hooks:
            h = h.strip()
            if not h:
                continue
            p = Path(h).expanduser().resolve()
            if not p.is_file():
                raise BuildError("额外 runtime hook 文件不存在：%s" % h)
            extra_runtime_hooks.append(str(p))

        logger.log("项目目录：%s" % project)
        logger.log("入口文件：%s" % entry)
        logger.log("输出名称：%s（%s / %s）" % (name, "单文件" if cfg.onefile else "目录版", "无控制台" if cfg.windowed else "控制台"))
        logger.log("打包引擎：%s" % ("Nuitka" if engine == "nuitka" else "PyInstaller"))

        # 外置数据目录：如 data/（含 .db/.secret.key）运行时用目录联接指向 exe 旁，实现数据持久且无需改业务代码
        redir_input = [x.strip() for x in cfg.redirect_dirs if x.strip()]
        redirect_auto = False
        if any(x.lower() in ("off", "none", "关闭") for x in redir_input):
            redirect_dirs: list[str] = []
        elif redir_input:
            redirect_dirs = []
            for x in redir_input:
                rel = x.replace("\\", "/").strip("/")
                if not rel or "/" in rel or rel.startswith(".") or ":" in rel:
                    raise BuildError("外置数据目录只能是项目根下的目录名：%s" % x)
                if not (project / rel).is_dir():
                    raise BuildError("外置数据目录不存在：%s" % x)
                redirect_dirs.append(rel)
        else:
            redirect_dirs = detect_redirect_dirs(project)
            redirect_auto = bool(redirect_dirs)
        if redirect_dirs and cfg.onefile:
            if redirect_auto:
                msg = ("检测到疑似运行期数据目录（%s），但当前是单文件模式：不安全，已忽略外置（原目录会随包携带）。"
                       "需要持久化请改用目录版（--mode onedir），或显式 --redirect-dir %s"
                       % ("、".join(redirect_dirs), redirect_dirs[0]))
                result.warnings.append(msg)
                logger.log("警告：" + msg)
                redirect_dirs = []
            else:
                raise BuildError(
                    "指定的外置数据目录（%s）不支持单文件模式：单文件退出清理会误删数据。"
                    "请改用目录版（--mode onedir），或加 --redirect-dir off 关闭外置" % "、".join(redirect_dirs))
        if redirect_dirs:
            logger.log("外置数据目录（运行时重定向到 exe 旁，包内不携带原数据）：%s" % "、".join(redirect_dirs))
            logger.log("提示：原 %s 目录内容不会打进包；部署时把原目录拷到 exe 旁即可迁移数据" % "、".join(redirect_dirs))
            if data_mode != "none":
                logger.log("已启用外置数据目录，忽略数据文件处理选项（%s），按不处理执行" % data_mode)
                data_mode = "none"

        if engine == "nuitka":
            if data_mode != "none":
                raise BuildError("Nuitka 引擎暂不支持数据文件处理（release/nocopy），请保持“数据文件处理=不处理”或改用 PyInstaller 引擎")
            if redirect_dirs:
                raise BuildError("Nuitka 引擎不支持外置数据目录（Web/数据库服务类项目请改用 PyInstaller 引擎，或加 --redirect-dir off 关闭外置）")
            if hook_dirs:
                raise BuildError("Nuitka 引擎不支持 PyInstaller hook 目录，请改用 PyInstaller 引擎")
            if extra_runtime_hooks:
                raise BuildError("Nuitka 引擎暂不支持额外 runtime hook，请改用 PyInstaller 引擎")
        skip_top = {d.lower() for d in redirect_dirs}
        skip_paths: list[tuple[str, ...]] = []
        try:
            rel_out = out_dir.relative_to(project)
        except ValueError:
            rel_out = None
        if rel_out is not None:
            if not rel_out.parts:
                raise BuildError("输出目录不能是项目目录本身：%s" % out_dir)
            ent_low = tuple(p.lower() for p in Path(entry).parts)
            pref_low = tuple(p.lower() for p in rel_out.parts)
            if ent_low[:len(pref_low)] == pref_low:
                raise BuildError("入口文件位于被跳过的输出目录内：%s（输出目录 %s）" % (entry, out_dir))
            if len(rel_out.parts) == 1:
                skip_top.add(rel_out.parts[0].lower())
            else:
                skip_paths.append(tuple(rel_out.parts))

        # 2. 解析 Python 解释器
        logger.log("步骤 1/6：检查 Python 环境")
        base_py = cfg.python_exe.strip() or auto_python(str(project))
        if not base_py or not os.path.isfile(base_py):
            raise BuildError("未找到可用的 Python 解释器，请在“Python 解释器”里手动指定")
        base_ver = _python_version(base_py)
        if not base_ver:
            raise BuildError("所选解释器无法运行：%s" % base_py)
        if not base_ver.startswith("3."):
            raise BuildError("需要 Python 3.x，当前：%s" % base_ver)
        logger.log("基础解释器：%s（Python %s）" % (base_py, base_ver))

        # 3. 准备纯英文构建目录并复制项目
        work = Path(tempfile.mkdtemp(prefix="pp_", dir=_work_root(logger, str(out_dir))))
        result.work_dir = str(work)
        src_copy = work / "src"
        shutil.copytree(str(project), str(src_copy), ignore=_ignore_copy_with_skip(project, skip_top, skip_paths))
        logger.log("构建目录：%s" % work)

        # 4. venv / PyInstaller
        if cfg.clean_venv:
            py = _prepare_venv(base_py, work, cfg, logger, cancel_event=cancel_event)
        else:
            py = base_py
        py_ver = _python_version(py) or base_ver
        result.python_exe = py
        result.python_version = py_ver
        if engine == "nuitka":
            pyi_ver = _ensure_nuitka(py, cfg, logger, cancel_event=cancel_event)
        else:
            pyi_ver = _ensure_pyinstaller(py, cfg, logger, cancel_event=cancel_event)
        if cfg.installer_exe and engine == "nuitka":
            _ensure_pyinstaller(py, cfg, logger, cancel_event=cancel_event)
        result.pyinstaller_version = pyi_ver

        # 5. 扫描项目代码与依赖
        logger.log("步骤 2/6：扫描项目模块与依赖")
        py_files, all_rel = _walk_project(src_copy, scan_only=True)
        local_mods, local_tops = scan_local_modules(str(src_copy), entry)
        info = scan_imports([p for p, _ in py_files])
        env_info = _env_info(py, logger)
        top_map: dict[str, list[str]] = env_info.get("top_map") or {}
        dists: dict[str, dict] = env_info.get("dists") or {}
        stdlib: set[str] = set(env_info.get("stdlib") or [])
        logger.log("本地模块 %d 个，项目文件 %d 个" % (len(local_mods), len(all_rel)))

        used_names = set(info["imports"]) | set(info["dyn_const"])
        used_tops = {n.split(".")[0] for n in used_names}
        # 字符串常量里能匹配本地模块或已装包名的，当作动态导入候选（scan_strings 控制严格程度）
        if scan_strings != "off":
            cand_strings = (info.get("all_strings") or info["strings"]) if loose else info["strings"]
            for s in cand_strings:
                if scan_strings == "dotted" and "." not in s:
                    continue  # 只认带点模块路径，避免 "torch" 这类版本名/普通词被误收
                root = s.split(".")[0]
                if not _valid_top(root):
                    continue
                if root in local_tops or root in top_map:
                    used_tops.add(root)
                    used_names.add(s)
        if loose:
            logger.log("宽松模式（任意词）：扫描全部文件字符串（候选 %d 个）；自动全量收集 GUI 框架；关闭自动裁剪；放宽 warn 补全过滤"
                       % len(info.get("all_strings") or info["strings"]))
        elif scan_strings == "off":
            logger.log("字符串动态扫描模式：关闭（严格）")
        # 录制依赖
        recorded: list[str] = []
        if cfg.use_recorded:
            recorded = load_recorded(str(project))
            if recorded:
                logger.log("已加载录制依赖 %d 个模块" % len(recorded))
                for m in recorded:
                    used_tops.add(m.split(".")[0])
                    used_names.add(m)

        # 自动裁剪：大库的可选子包未被项目使用时排除，避免连坐拉入无关依赖（如 onnxruntime.transformers -> torch）
        if effective_auto_trim and "onnxruntime" in top_map:
            trimmed: list[str] = []
            used_extra = set(extra_hidden) | set(extra_collect)
            for sub in ("onnxruntime.transformers", "onnxruntime.quantization", "onnxruntime.tools"):
                if sub in excludes:
                    continue
                used_direct = any(n == sub or n.startswith(sub + ".") for n in used_names)
                used_explicit = any(n == sub or n.startswith(sub + ".") or sub.startswith(n + ".")
                                    for n in used_extra)
                if not (used_direct or used_explicit):
                    excludes.add(sub)
                    trimmed.append(sub)
            if trimmed:
                logger.log("自动排除未使用的可选子模块：%s" % "、".join(trimmed))

        # hidden imports：本地全部模块 + 动态常量 + 字符串候选 + 录制 + 用户附加
        hidden: list[str] = []
        hidden_set: set[str] = set()

        def _add_hidden(m: str):
            m = m.strip()
            if m and _is_dotted(m) and m not in hidden_set and m.split(".")[0] not in excludes:
                hidden_set.add(m)
                hidden.append(m)

        for m in sorted(local_mods):
            _add_hidden(m)
        for m in sorted(info["dyn_const"]):
            if m.split(".")[0] in local_tops:
                _add_hidden(m)
        third_candidates = {m for m in used_names if m.split(".")[0] not in local_tops and m.split(".")[0] not in stdlib}
        if third_candidates:
            for m in sorted(find_spec_many(py, sorted(third_candidates))):
                _add_hidden(m)
        for m in extra_hidden:
            _add_hidden(m)

        # 缺失导入提示（构建前）
        imported_roots = {n.split(".")[0] for n in info["imports"]} | {n.split(".")[0] for n in info["dyn_const"]}
        third_roots = sorted(r for r in imported_roots if r not in local_tops and r not in stdlib)
        if third_roots:
            resolvable = set(find_spec_many(py, third_roots))
            for r in third_roots:
                if r not in resolvable:
                    msg = "构建前检查：工程导入了 %s，但所选 Python 环境（%s）里找不到它" % (r, py)
                    result.warnings.append(msg)
                    logger.log("警告：" + msg)
        if info["dyn_unknown"]:
            result.dynamic_unknown = info["dyn_unknown"]
            msg = "检测到 %d 处无法静态确定的动态导入（%s），可用“录制依赖”补齐" % (
                len(info["dyn_unknown"]), "、".join(info["dyn_unknown"][:3]))
            result.warnings.append(msg)
            logger.log("警告：" + msg)
        if any(n.split(".")[0] == "multiprocessing" for n in info["imports"] | info["dyn_const"]):
            try:
                entry_text = (src_copy / entry).read_text(encoding="utf-8", errors="replace")
            except OSError:
                entry_text = ""
            if "freeze_support" not in entry_text:
                msg = ("工程使用了 multiprocessing，但入口文件未调用 freeze_support()；"
                       "冻结后 spawn 子进程可能异常，建议在 if __name__ == \"__main__\": 下先调用 multiprocessing.freeze_support()")
                result.warnings.append(msg)
                logger.log("警告：" + msg)

        # collect-all + metadata：只针对工程实际用到的第三方顶层包
        collect_tops: list[str] = []
        copy_metadata: set[str] = set()
        gui_hooked: list[str] = []

        def _add_metadata(top: str):
            for dname in top_map.get(top, []):
                norm = str(dname).lower().replace("_", "-")
                if norm in dists and not norm.startswith("pyinstaller"):
                    copy_metadata.add(norm)

        if cfg.collect_all:
            for top in sorted(used_tops):
                if not _valid_top(top):
                    continue
                if top in excludes or top in stdlib or top in local_tops:
                    continue
                if top not in top_map:
                    continue
                if top in GUI_HOOK_TOPS and not effective_collect_gui:
                    gui_hooked.append(top)
                    _add_metadata(top)
                    continue
                collect_tops.append(top)
                _add_metadata(top)
        else:
            # 不全量时也尽量带 metadata（importlib.metadata 读取版本号会用到）
            for top in sorted(used_tops):
                if top in top_map and top not in local_tops:
                    _add_metadata(top)
        result.collected = collect_tops
        if collect_tops:
            logger.log("全量收集第三方包：%s" % "、".join(collect_tops))
        if gui_hooked:
            logger.log("GUI 框架按内置 hook 收集（未全量，体积更小）：%s" % "、".join(gui_hooked))

        # runtime hook：数据文件处理 / 子进程修复 / PyTorch 兼容
        all_data_files = project_data_files(str(src_copy))
        referenced_res: list[str] = []
        if data_mode == "none" and not redirect_dirs and all_data_files:
            py_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p, _ in py_files)
            for rel in all_data_files:
                if "/" in rel:
                    continue  # 子目录资源通常由包内 __file__ 定位，不按运行目录判断
                if rel in py_text:
                    referenced_res.append(rel)
            if referenced_res:
                msg = ("检测到代码引用了资源文件 %s，但数据文件处理=不处理；若程序按相对路径读取，exe 启动会找不到文件（自检会失败），"
                       "建议把“数据文件处理”设为 release（释放到 exe 同目录）或 nocopy" % "、".join(referenced_res[:5]))
                result.warnings.append(msg)
                logger.log("警告：" + msg)
        data_files = all_data_files if data_mode != "none" else []
        config_files = pick_config_files(str(src_copy), data_files, config_extra) if data_mode == "nocopy" else []
        fingerprint = data_fingerprint(str(src_copy), data_files) if data_mode != "none" else ""
        if data_mode == "release":
            logger.log("数据文件处理：释放到 exe 同目录（%d 个文件）" % len(data_files))
        elif data_mode == "nocopy":
            if config_files:
                preview = "、".join(config_files[:8]) + ("..." if len(config_files) > 8 else "")
                logger.log("数据文件处理：无复制（重定向配置文件 %d 个：%s）" % (len(config_files), preview))
            else:
                logger.log("数据文件处理：无复制（只读资源从包内读取，无需重定向配置文件）")
        if data_mode != "none" and not data_files:
            msg = "已选择数据文件处理（%s），但项目里没有检测到非代码资源文件" % data_mode
            result.warnings.append(msg)
            logger.log("警告：" + msg)
        if cfg.torch_compat:
            logger.log("PyTorch 兼容模式：开（环境变量 + Proactor 事件循环策略）")
        if cfg.fix_subprocess and cfg.windowed:
            logger.log("窗口程序子进程修复：开（subprocess 自动加 CREATE_NO_WINDOW）")
        if extra_collect:
            logger.log("额外全量收集包：%s" % "、".join(extra_collect))
        if hook_dirs:
            logger.log("自定义 hook 目录：%s" % "、".join(hook_dirs))
        if extra_runtime_hooks:
            logger.log("额外 runtime hook：%s" % "、".join(extra_runtime_hooks))
        if engine == "nuitka":
            result.pyi_warning_summary = []
            logger.log("步骤 3/6：调用 Nuitka 打包")
            _check_cancel()
            exe_path = _build_nuitka(
                py, src_copy, entry, work, cfg, out_dir, name, logger,
                used_tops=used_tops, hidden=hidden, local_mods=local_mods,
                collect_tops=collect_tops, extra_collect=extra_collect, excludes=excludes,
                cancel_event=cancel_event,
            )
        else:
            hook_file = _write_runtime_hook(
                work, cfg.windowed, data_mode, data_files, config_files, fingerprint,
                cfg.fix_subprocess, cfg.torch_compat, redirect_dirs,
            )

            # exe 版本资源（作者/版本/日期/说明/版权，写入右键属性）
            version_file = _write_version_file(work, cfg, name)
            if version_file:
                logger.log("写入 exe 软件信息：作者=%s，版本=%s，日期=%s%s" % (
                    cfg.author.strip() or "（空）", cfg.version.strip() or "1.0.0",
                    cfg.release_date.strip() or time.strftime("%Y-%m-%d"),
                    "，说明/版权已设" if (cfg.description.strip() or cfg.copyright.strip()) else ""))

            # 6. 调用 PyInstaller（必要时自动补 hidden-import 重打一遍）
            pyi_log_level = (cfg.pyi_log_level or "WARN").strip().upper()
            if pyi_log_level not in ("DEBUG", "INFO", "WARN", "ERROR"):
                pyi_log_level = "WARN"
            if pyi_log_level == "ERROR":
                msg = "PyInstaller 日志级别为 ERROR，警告摘要可能不完整（排查建议用 WARN/INFO）"
                result.warnings.append(msg)
                logger.log("提示：" + msg)
            pyi_lines: list[str] = []

            def _run_pyinstaller(round_no: int):
                args = [
                    "--noconfirm", "--clean", "--log-level", pyi_log_level, "--noupx",
                    "--name", APP_NAME,
                    "--distpath", str(work / "dist"),
                    "--workpath", str(work / "pyi"),
                    "--specpath", str(work / "spec"),
                    "--paths", str(src_copy),
                    "--paths", str((src_copy / entry).parent),
                    "--add-data", "%s%s." % (src_copy, os.pathsep),
                    "--runtime-hook", str(hook_file),
                    "--onefile" if cfg.onefile else "--onedir",
                    "--windowed" if cfg.windowed else "--console",
                ]
                for m in copy_metadata:
                    args += ["--copy-metadata", m]
                for t in collect_tops:
                    args += ["--collect-all", t]
                for t in extra_collect:
                    args += ["--collect-all", t]
                for d in hook_dirs:
                    args += ["--additional-hooks-dir", d]
                for h in extra_runtime_hooks:
                    args += ["--runtime-hook", h]
                for m in hidden:
                    args += ["--hidden-import", m]
                for m in sorted(excludes):
                    args += ["--exclude-module", m]
                if cfg.icon:
                    args += ["--icon", str(Path(cfg.icon).resolve())]
                if version_file:
                    args += ["--version-file", str(version_file)]
                args.append(str(src_copy / entry))
                driver = work / ("driver_%d.py" % round_no)
                _write_driver(driver, args)
                logger.log("调用 PyInstaller（第 %d 遍，日志级别 %s）" % (round_no, pyi_log_level))
                if round_no == 2:
                    pyi_lines.clear()
                _check_cancel()
                _run_stream([py, str(driver)], logger, cwd=str(work), timeout=BUILD_TIMEOUT,
                            label="PyInstaller 打包", collect=pyi_lines,
                            cancel_event=cancel_event, extra_env=_py_env_extra(py))

            logger.log("步骤 3/6：调用 PyInstaller 打包")
            _run_pyinstaller(1)

            # 解析 warn 文件：只补“真实可用且值得补”的缺失模块，避免无意义重打
            warn_map = parse_warn_files(work / "pyi")
            if warn_map:
                candidates = sorted(
                    n for n in warn_map
                    if n not in hidden_set and n.split(".")[0] not in excludes
                    and n.split(".")[0] not in stdlib and not n.startswith("_frozen_")
                )
                py2_skip = [] if loose else [n for n in candidates if PY2_NAME_RE.search(n)]
                py2_skip_set = set(py2_skip)
                candidates = [n for n in candidates if n not in py2_skip_set]
                limit = 2000 if loose else 400
                resolvable = find_spec_many(py, candidates[:limit]) if candidates else []
                collect_tops_set = set(collect_tops)
                weak_skip: list[str] = []
                picked: list[str] = []
                for n in resolvable:
                    if n in hidden_set:
                        continue
                    flags = warn_map.get(n, set())
                    weak = bool(flags) and flags <= WEAK_WARN_FLAGS
                    top = n.split(".")[0]
                    if (not loose) and weak and (top in collect_tops_set or top not in used_tops):
                        weak_skip.append(n)
                        continue
                    picked.append(n)
                import_ok = import_check_many(py, picked) if picked else []
                import_ok_set = set(import_ok)
                import_failed = [n for n in picked if n not in import_ok_set]
                skip_bits = []
                if py2_skip:
                    skip_bits.append("Python2 兼容模块 %d 个" % len(py2_skip))
                if weak_skip:
                    skip_bits.append("已全量收集包内的条件/可选导入 %d 个" % len(weak_skip))
                if import_failed:
                    skip_bits.append("环境内导入失败 %d 个" % len(import_failed))
                if skip_bits:
                    logger.log("warn 文件共 %d 条缺失模块，过滤跳过：%s" % (len(warn_map), "；".join(skip_bits)))
                new_hidden = [n for n in import_ok if n not in hidden_set]
                if new_hidden:
                    logger.log("warn 补全 %d 个确实缺失的模块，自动重打第 2 遍：%s" % (
                        len(new_hidden), "、".join(new_hidden[:10]) + ("..." if len(new_hidden) > 10 else "")))
                    for n in new_hidden:
                        _add_hidden(n)
                    result.hidden_added = new_hidden
                    _run_pyinstaller(2)
            result.pyi_warning_summary = _summarize_pyi_warnings(pyi_lines)
            for summary_line in result.pyi_warning_summary:
                logger.log("PyInstaller 警告摘要：" + summary_line)

            # 7. 复制产物 + 自检
            _check_cancel()
            logger.log("步骤 4/6：输出产物到 %s" % out_dir)
            exe_path = _copy_outputs(work / "dist", cfg, out_dir, name, logger)
        result.exe_path = str(exe_path)
        if exe_path.exists():
            if cfg.onefile and exe_path.is_file():
                result.size_bytes = exe_path.stat().st_size
            else:
                result.size_bytes = sum(p.stat().st_size for p in exe_path.parent.rglob("*") if p.is_file())

        _check_cancel()
        if cfg.selfcheck:
            # 只有单文件需要为解压放大超时；目录版启动快，不按总体积放大
            size_mb = result.size_bytes / 1024 / 1024
            eff_timeout = max(float(cfg.selfcheck_timeout), 8.0 + (size_mb * 0.5 if cfg.onefile else 0.0))
            logger.log("步骤 5/6：冒烟自检（启动生成的 exe，最多 %.0f 秒%s）" % (
                eff_timeout, "；按体积自动放宽" if cfg.onefile else ""))
            ok_sc, msg_sc = _selfcheck(exe_path, cfg.windowed, max(1.0, eff_timeout), logger,
                                       cancel_event=cancel_event)
            result.selfcheck_ok = ok_sc
            result.selfcheck_msg = msg_sc
            logger.log("自检%s：%s" % ("通过" if ok_sc else "失败", msg_sc))
        else:
            logger.log("步骤 5/6：已跳过冒烟自检")

        if cfg.selfcheck and result.selfcheck_ok is False:
            result.ok = False
            hint = ""
            if data_mode == "none" and referenced_res:
                if engine == "nuitka":
                    hint = "（提示：代码引用的资源 %s 未随程序运行目录提供；Nuitka 引擎不支持数据文件处理，请改用 PyInstaller 引擎）" % "、".join(referenced_res[:3])
                else:
                    hint = "（提示：代码引用的资源 %s 未随程序运行目录提供，请把“数据文件处理”设为 release 或 nocopy 后重打）" % "、".join(referenced_res[:3])
            result.error = "打包完成但自检失败：%s%s" % (result.selfcheck_msg, hint)
        else:
            result.ok = True

        # 可选：生成纯 Python 一键安装包（不改业务代码；只装程序，保留 data/与配置）
        if cfg.make_installer:
            if result.ok:
                _check_cancel()
                logger.log("生成安装程序（Python 版）…")
                try:
                    from packer_installer import InstallerCancelled, make_installer
                    try:
                        inst_dir = make_installer(
                            app_name=name,
                            app_version=cfg.version.strip() or "1.0.0",
                            author=cfg.author.strip(),
                            onefile=cfg.onefile,
                            engine=engine,
                            out_dir=out_dir,
                            exe_path=exe_path,
                            work=work,
                            redirect_dirs=redirect_dirs,
                            windowed=cfg.windowed,
                            keep_dirs=list(cfg.installer_keep_dirs),
                            keep_files=list(cfg.installer_keep_files),
                            default_install_dir=cfg.installer_default_dir.strip(),
                            logger=logger,
                            cancel_event=cancel_event,
                        )
                    except InstallerCancelled:
                        shutil.rmtree(str(out_dir / (name + "-installer.tmp")), ignore_errors=True)
                        raise BuildCancelled("已取消打包")
                    result.installer_dir = str(inst_dir)
                    logger.log("安装程序已生成：%s" % inst_dir)
                except BuildCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001
                    shutil.rmtree(str(out_dir / (name + "-installer.tmp")), ignore_errors=True)
                    if work is not None:
                        shutil.rmtree(str(work), ignore_errors=True)
                        result.work_dir = ""
                    result.ok = False
                    result.error = "打包成功但生成安装程序失败：%s" % exc
                    logger.log("生成安装程序失败：%s" % exc)
            else:
                logger.log("自检未通过，跳过安装程序生成")

        # 可选：生成独立安装程序 Setup.exe（内嵌 Tkinter 向导/卸载器/payload，目标机无需 Python）
        if cfg.installer_exe:
            if result.ok:
                _check_cancel()
                logger.log("生成独立安装程序（Setup.exe）…")
                try:
                    from packer_installer import InstallerCancelled
                    from packer_setup import make_installer_exe

                    def _run_setup_build(cmd, label):
                        _run_stream(cmd, logger, cwd=str(work) if work else str(out_dir),
                                    timeout=BUILD_TIMEOUT, label=label,
                                    cancel_event=cancel_event, extra_env=_py_env_extra(py))

                    icon_abs = str(Path(cfg.icon).expanduser().resolve()) if cfg.icon else ""
                    try:
                        setup_path = make_installer_exe(
                            app_name=name,
                            app_version=cfg.version.strip() or "1.0.0",
                            author=cfg.author.strip(),
                            onefile=cfg.onefile,
                            engine=engine,
                            out_dir=out_dir,
                            exe_path=exe_path,
                            work=work,
                            redirect_dirs=redirect_dirs,
                            windowed=cfg.windowed,
                            keep_dirs=list(cfg.installer_keep_dirs),
                            keep_files=list(cfg.installer_keep_files),
                            default_install_dir=cfg.installer_default_dir.strip(),
                            py_exe=py,
                            run_build=_run_setup_build,
                            icon=icon_abs,
                            logger=logger,
                            cancel_event=cancel_event,
                        )
                    except InstallerCancelled:
                        raise BuildCancelled("已取消打包")
                    result.installer_exe_path = str(setup_path)
                    logger.log("独立安装程序已生成：%s" % setup_path)
                except BuildCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001
                    if work is not None:
                        shutil.rmtree(str(work), ignore_errors=True)
                        result.work_dir = ""
                    result.ok = False
                    result.error = "打包成功但生成独立安装程序失败：%s" % exc
                    logger.log("生成独立安装程序失败：%s" % exc)
            else:
                logger.log("自检未通过，跳过独立安装程序生成")

        # 可选：生成 PowerShell 选目录安装脚本（纯文本，目标机无需 Python，无额外 exe 安装壳）
        if cfg.installer_script:
            if result.ok:
                _check_cancel()
                logger.log("生成 PowerShell 选目录安装脚本…")
                try:
                    from packer_script_installer import make_script_installer
                    try:
                        script_dir = make_script_installer(
                            app_name=name,
                            app_version=cfg.version.strip() or "1.0.0",
                            author=cfg.author.strip(),
                            onefile=cfg.onefile,
                            engine=engine,
                            out_dir=out_dir,
                            exe_path=exe_path,
                            work=work,
                            redirect_dirs=redirect_dirs,
                            windowed=cfg.windowed,
                            keep_dirs=list(cfg.installer_keep_dirs),
                            keep_files=list(cfg.installer_keep_files),
                            default_install_dir=cfg.installer_default_dir.strip(),
                            logger=logger,
                            cancel_event=cancel_event,
                        )
                    except InstallerCancelled:
                        shutil.rmtree(str(out_dir / (name + "-安装.tmp")), ignore_errors=True)
                        raise BuildCancelled("已取消打包")
                    result.installer_script_dir = str(script_dir)
                    logger.log("安装脚本已生成：%s" % script_dir)
                except BuildCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001
                    shutil.rmtree(str(out_dir / (name + "-安装.tmp")), ignore_errors=True)
                    if work is not None:
                        shutil.rmtree(str(work), ignore_errors=True)
                        result.work_dir = ""
                    result.ok = False
                    result.error = "打包成功但生成安装脚本失败：%s" % exc
                    logger.log("生成安装脚本失败：%s" % exc)
            else:
                logger.log("自检未通过，跳过安装脚本生成")

        # 完成：结论与报告一并写入构建日志
        result.duration = time.time() - started
        log_path = out_dir / (name + ".build.log")
        result.log_path = str(log_path)
        logger.log("步骤 6/6：完成，用时 %.1f 秒" % (time.time() - started))
        logger.log("")
        for rep_line in format_report(result).splitlines():
            logger.log(rep_line, echo=False)
        result.build_log = logger.text()
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            log_path.write_text(result.build_log, encoding="utf-8")
        except OSError:
            result.log_path = ""
    except BuildCancelled:
        result.ok = False
        result.error = "已取消打包"
        logger.log("已取消打包")
        if work is not None:
            shutil.rmtree(str(work), ignore_errors=True)
            result.work_dir = ""
        result.duration = time.time() - started
        logger.log("")
        for rep_line in format_report(result).splitlines():
            logger.log(rep_line, echo=False)
        result.build_log = logger.text()
    except BuildError as exc:
        result.ok = False
        result.error = str(exc)
        logger.log("失败：" + str(exc))
        result.duration = time.time() - started
        logger.log("")
        for rep_line in format_report(result).splitlines():
            logger.log(rep_line, echo=False)
        result.build_log = logger.text()
        _save_fail_log(result, logger)
    except Exception as exc:  # noqa: BLE001
        result.ok = False
        result.error = "内部错误：%s: %s" % (type(exc).__name__, exc)
        logger.log("内部错误：%r" % exc)
        result.duration = time.time() - started
        for rep_line in format_report(result).splitlines():
            logger.log(rep_line, echo=False)
        result.build_log = logger.text()
        _save_fail_log(result, logger)
    finally:
        result.duration = time.time() - started
    if work is not None and result.ok:
        shutil.rmtree(str(work), ignore_errors=True)
        result.work_dir = ""
    return result


def _save_fail_log(result: BuildResult, logger: BuildLogger):
    """失败时也尽量把日志写到输出目录，方便排查。"""
    try:
        if result.output_dir:
            p = Path(result.output_dir) / "pypacker_failed.build.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(logger.text(), encoding="utf-8")
            result.log_path = str(p)
    except OSError:
        pass


def format_report(result: BuildResult) -> str:
    lines = []
    if result.ok:
        lines.append("打包成功")
    else:
        lines.append("打包失败：" + (result.error or "未知原因"))
    if result.exe_path:
        lines.append("产物：%s" % result.exe_path)
    if result.installer_dir:
        lines.append("安装程序：%s" % result.installer_dir)
    if result.installer_exe_path:
        lines.append("独立安装程序：%s" % result.installer_exe_path)
    if result.installer_script_dir:
        lines.append("安装脚本：%s" % result.installer_script_dir)
    if result.size_bytes:
        mb = result.size_bytes / 1024 / 1024
        lines.append("体积：%.1f MB" % mb)
    if result.selfcheck_ok is not None:
        lines.append("自检：%s（%s）" % ("通过" if result.selfcheck_ok else "失败", result.selfcheck_msg))
    if result.python_version:
        eng_name = "Nuitka" if result.engine == "nuitka" else "PyInstaller"
        lines.append("构建环境：Python %s / %s %s" % (result.python_version, eng_name, result.pyinstaller_version))
        lines.append("解释器：%s" % result.python_exe)
    if result.collected:
        lines.append("全量收集：%s" % "、".join(result.collected))
    if result.hidden_added:
        lines.append("warn 自动补全模块：%s" % "、".join(result.hidden_added[:30]))
    if result.pyi_warning_summary:
        lines.append("PyInstaller 警告摘要：")
        for w in result.pyi_warning_summary:
            lines.append("  - " + w)
    if result.warnings:
        lines.append("警告：")
        for w in result.warnings:
            lines.append("  - " + w)
    if result.log_path:
        lines.append("构建日志：%s" % result.log_path)
    if not result.ok and result.work_dir:
        lines.append("构建临时目录（已保留，排查后可删）：%s" % result.work_dir)
    if result.duration:
        lines.append("用时：%.1f 秒" % result.duration)
    return "\n".join(lines)
