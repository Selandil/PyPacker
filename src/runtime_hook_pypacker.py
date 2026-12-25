"""PyPacker 运行时钩子：崩溃日志、数据文件处理、子进程黑框修复、PyTorch 兼容。
由打包器注入到目标程序入口前执行；带 __PYPACKER_*__ 标记的行会被打包器替换。
"""
import fnmatch
import io
import os
import shutil
import sys
import time
import traceback

_IS_WINDOWED = True  # __PYPACKER_WINDOWED__
_DATA_MODE = "none"  # __PYPACKER_DATA__
_DATA_FILES = []  # __PYPACKER_DATA_FILES__
_CONFIG_FILES = []  # __PYPACKER_CONFIG_FILES__
_DATA_FINGERPRINT = ""  # __PYPACKER_FINGERPRINT__
_FIX_SUBPROCESS = False  # __PYPACKER_SUBPROCESS__
_TORCH_COMPAT = False  # __PYPACKER_TORCH__
_REDIRECT_DIRS = []  # __PYPACKER_REDIRECT__


def _crash_dir():
    d = os.environ.get("PYPACKER_CRASH_DIR")
    if not d:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or os.path.expanduser("~")
        d = os.path.join(base, "PyPacker", "crashlogs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.environ.get("TEMP") or "."
    return d


def _write_crash(exc_type, exc, tb):
    try:
        name = os.path.splitext(os.path.basename(sys.executable))[0]
        path = os.path.join(
            _crash_dir(),
            "%s_%s_%d.log" % (name, time.strftime("%Y%m%d_%H%M%S"), os.getpid()),
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write("程序：%s\n" % sys.executable)
            f.write("时间：%s\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            f.write("参数：%r\n\n" % (sys.argv,))
            traceback.print_exception(exc_type, exc, tb, file=f)
        return path
    except Exception:
        return ""


def _hook(exc_type, exc, tb):
    path = _write_crash(exc_type, exc, tb)
    try:
        sys.__excepthook__(exc_type, exc, tb)
    except Exception:
        pass
    if _IS_WINDOWED and not os.environ.get("PYPACKER_NO_POPUP") and os.name == "nt":
        try:
            import ctypes

            msg = "程序发生错误：%s: %s\n\n崩溃日志：%s" % (exc_type.__name__, exc, path)
            ctypes.windll.user32.MessageBoxW(0, msg, "程序错误", 0x10)
        except Exception:
            pass


# ---------------------------------------------------------------- PyTorch 兼容


def _apply_torch_compat():
    # 必须在目标程序 import torch 之前设置；不覆盖用户已有环境变量
    defaults = {
        "KMP_DUPLICATE_LIB_OK": "TRUE",
        "OMP_NUM_THREADS": "1",
        "TORCH_SHOW_CPP_STACKTRACES": "0",
        "TORCH_USE_CUDA_DSA": "0",
        "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
    try:
        import asyncio

        policy = getattr(asyncio, "WindowsProactorEventLoopPolicy", None)
        if policy is not None:
            asyncio.set_event_loop_policy(policy())
    except Exception:
        pass


# ---------------------------------------------------------------- 窗口子进程修复


def _fix_subprocess():
    if os.name != "nt" or not _IS_WINDOWED:
        return
    try:
        import subprocess

        orig = subprocess.Popen
        if getattr(orig, "_pypacker_no_window", False):
            return

        class _NoWindowPopen(orig):
            _pypacker_no_window = True

            def __init__(self, *args, **kwargs):
                if not kwargs.get("creationflags") and kwargs.get("startupinfo") is None:
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                super().__init__(*args, **kwargs)

        subprocess.Popen = _NoWindowPopen
    except Exception:
        pass


# ---------------------------------------------------------------- 数据文件处理


def _write_test(directory):
    try:
        os.makedirs(directory, exist_ok=True)
        probe = os.path.join(directory, ".pypacker_write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def _release_data():
    """把包内数据文件释放到 exe 同目录，然后切换工作目录到那里。"""
    if not hasattr(sys, "_MEIPASS"):
        return
    src_dir = sys._MEIPASS
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    target = exe_dir
    if not _write_test(target):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or os.path.expanduser("~")
        stem = os.path.splitext(os.path.basename(sys.executable))[0]
        target = os.path.join(base, "PyPacker", "data", stem)
        try:
            os.makedirs(target, exist_ok=True)
        except OSError:
            return
    marker = os.path.join(target, ".pypacker_data")
    fp = _DATA_FINGERPRINT or "1"
    try:
        with open(marker, "r", encoding="utf-8") as f:
            marker_fp = f.read().strip()
    except OSError:
        marker_fp = ""
    # 同一版本只补缺失文件；新版本可按大小更新默认数据，但配置类文件永不覆盖用户已改文件
    cfg_exts = (".json", ".ini", ".cfg", ".conf", ".yaml", ".yml", ".toml")
    upgrade = bool(marker_fp) and marker_fp != fp
    for rel in _DATA_FILES:
        rel_os = rel.replace("/", os.sep)
        src = os.path.join(src_dir, rel_os)
        dst = os.path.join(target, rel_os)
        if not os.path.isfile(src):
            continue
        try:
            exists = os.path.isfile(dst)
            if exists and not upgrade:
                continue
            if exists and rel_os.lower().endswith(cfg_exts):
                continue
            if exists and os.path.getsize(dst) == os.path.getsize(src):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".pypacker_tmp"
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
        except OSError:
            pass
    try:
        with open(marker, "w", encoding="utf-8") as f:
            f.write(fp)
    except OSError:
        pass
    try:
        os.chdir(target)
    except OSError:
        pass


def _setup_nocopy():
    """不释放数据文件：chdir 到 _MEIPASS；配置类文件读写重定向到用户目录。"""
    if not hasattr(sys, "_MEIPASS"):
        return
    meipass = sys._MEIPASS
    stem = os.path.splitext(os.path.basename(sys.executable))[0]
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    user_root = os.path.join(base, "PyPacker", "userdata", stem)
    patterns = [c.replace("\\", "/").lstrip("./") for c in _CONFIG_FILES if c]

    def _is_config(rel):
        base_name = rel.rsplit("/", 1)[-1]
        for pat in patterns:
            if rel == pat or base_name == pat or fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(base_name, pat):
                return True
        return False

    def _redirect(file, mode):
        if not isinstance(file, (str, os.PathLike)):
            return None
        path = os.fspath(file)
        if not isinstance(path, str) or not path or os.path.isabs(path):
            return None
        norm = os.path.normpath(path)
        if norm == ".." or norm.startswith(".." + os.sep) or os.path.isabs(norm):
            return None
        rel = norm.replace("\\", "/")
        if rel.startswith("./"):
            rel = rel[2:]
        if not _is_config(rel):
            return None
        rel_os = rel.replace("/", os.sep)
        root_abs = os.path.abspath(user_root)
        user_path = os.path.abspath(os.path.join(user_root, rel_os))
        try:
            if os.path.commonpath([user_path, root_abs]) != root_abs:
                return None
        except ValueError:
            return None
        default_path = os.path.join(meipass, rel_os)
        writing = any(ch in mode for ch in "wax+")
        if writing:
            os.makedirs(os.path.dirname(user_path), exist_ok=True)
            if not os.path.exists(user_path) and os.path.isfile(default_path):
                shutil.copyfile(default_path, user_path)
            return user_path
        if os.path.isfile(user_path):
            return user_path
        return default_path if os.path.isfile(default_path) else None

    def _wrap(orig):
        def _patched(file, mode="r", *args, **kwargs):
            try:
                target = _redirect(file, mode)
                if target is not None:
                    return orig(target, mode, *args, **kwargs)
            except Exception:
                pass
            return orig(file, mode, *args, **kwargs)

        return _patched

    import builtins

    orig_builtin_open = builtins.open
    orig_io_open = io.open
    builtins.open = _wrap(orig_builtin_open)
    io.open = _wrap(orig_io_open)
    try:
        os.chdir(meipass)
    except OSError:
        pass


def _handle_data():
    try:
        if _DATA_MODE == "release":
            _release_data()
        elif _DATA_MODE == "nocopy":
            _setup_nocopy()
    except Exception:
        pass


# ---------------------------------------------------------------- 外置数据目录重定向


def _make_junction(target: str, link: str) -> bool:
    try:
        import _winapi

        create = getattr(_winapi, "CreateJunction", None)
        if create:
            create(target, link)
            return True
    except Exception:
        pass
    try:
        import subprocess

        r = subprocess.run(
            ["cmd", "/c", "mklink", "/J", link, target],
            capture_output=True, creationflags=0x08000000,
        )
        return r.returncode == 0
    except Exception:
        return False


def _redirect_dirs():
    """把包内的指定目录（如 data）用目录联接指向 exe 旁的同名目录，实现数据持久化且不用改业务代码。"""
    if not _REDIRECT_DIRS or not getattr(sys, "frozen", False):
        return
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        return
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    exe_stem = os.path.splitext(os.path.basename(sys.executable))[0]
    for raw in _REDIRECT_DIRS:
        rel = str(raw).replace("\\", "/").strip("/")
        parts = [p for p in rel.split("/") if p]
        if not parts or any(p in (".", "..") for p in parts):
            continue
        link = os.path.join(bundle, *parts)
        target = os.path.join(exe_dir, *parts)
        try:
            try:
                os.makedirs(target, exist_ok=True)
            except OSError:
                local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
                target = os.path.join(local, "PyPacker", "data", exe_stem, *parts)
                os.makedirs(target, exist_ok=True)
            if os.path.lexists(link):
                if getattr(os.path, "isjunction", lambda p: False)(link):
                    try:
                        if os.path.normcase(os.path.realpath(link)) == os.path.normcase(os.path.realpath(target)):
                            continue
                    except Exception:
                        pass
                    os.rmdir(link)
                elif os.path.isdir(link):
                    shutil.rmtree(link, ignore_errors=True)
                else:
                    try:
                        os.remove(link)
                    except OSError:
                        pass
            if not _make_junction(target, link):
                os.makedirs(link, exist_ok=True)
        except Exception:
            pass


# ---------------------------------------------------------------- 兼容 src/ 布局：顶层模块优先从包内源码加载


def _expose_src_assets():
    """把包内 src/ 下的资源（web/templates/static 等非 .py 文件）也映射到包根，兼容按 _MEIPASS/资源目录 读取的老项目。"""
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        return
    src_dir = os.path.join(bundle, "src")
    if not os.path.isdir(src_dir):
        return
    try:
        names = os.listdir(src_dir)
    except OSError:
        return
    for name in names:
        low = name.lower()
        if low == "__pycache__" or low.endswith((".py", ".pyc", ".pyo", ".pyd")):
            continue
        src_path = os.path.join(src_dir, name)
        dst_path = os.path.join(bundle, name)
        try:
            if os.path.lexists(dst_path):
                continue
            if os.path.isdir(src_path):
                if not _make_junction(src_path, dst_path):
                    shutil.copytree(src_path, dst_path)
            elif os.path.isfile(src_path):
                shutil.copy2(src_path, dst_path)
        except Exception:
            continue


def _prefer_bundled_sources():
    """包内存在 src/<name>.py 时，顶层模块从源码文件加载，使 __file__ 保持 src/ 层级（依赖 __file__ 定位资源的老项目无需改代码）。"""
    try:
        _expose_src_assets()
    except Exception:
        pass
    if os.environ.get("PYPACKER_NO_SRC_PREFERENCE"):
        return
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        return
    src_dir = os.path.join(bundle, "src")
    if not os.path.isdir(src_dir):
        return
    try:
        import importlib.util

        stdlib = getattr(sys, "stdlib_module_names", ())
        builtin = sys.builtin_module_names
        root_dir = bundle

        class _SrcFinder:
            @staticmethod
            def find_spec(fullname, path=None, target=None):
                if "." in fullname:
                    return None
                if fullname in stdlib or fullname in builtin:
                    return None
                # 包根已有同名模块/包时不抢占（避免 src/utils.py 与根 utils.py/utils 包歧义）
                if os.path.isfile(os.path.join(root_dir, fullname + ".py")):
                    return None
                if os.path.isfile(os.path.join(root_dir, fullname, "__init__.py")):
                    return None
                fp = os.path.join(src_dir, fullname + ".py")
                if os.path.isfile(fp):
                    return importlib.util.spec_from_file_location(fullname, fp)
                return None

        sys.meta_path.insert(0, _SrcFinder())
    except Exception:
        pass


def _acquire_single_instance():
    """外置数据目录的服务类程序（Web/数据库）：同一 exe 目录只允许一个实例，避免并发写库/端口竞争。

    窗口程序（GUI）不在这里拦截：桌面程序关闭主窗口后常驻托盘，再次双击图标需要由程序自身单实例逻辑
    （如 QLocalServer/自定义 IPC）唤醒已有窗口；若在入口前弹窗退出，用户将无法恢复已隐藏的窗口。
    确需在窗口程序上强制互斥时，可设置环境变量 PYPACKER_SERVICE_MUTEX=1。
    """
    if os.name != "nt" or not _REDIRECT_DIRS or not getattr(sys, "frozen", False):
        return
    if _IS_WINDOWED and os.environ.get("PYPACKER_SERVICE_MUTEX") != "1":
        return
    try:
        import ctypes
        import hashlib

        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        key = hashlib.sha1(os.path.normcase(exe_dir).encode("utf-8", "ignore")).hexdigest()[:16]
        name = "Local\\PyPackerSvc_" + key
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        handle = k32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        if not handle:
            return
        if err == 183:  # ERROR_ALREADY_EXISTS
            msg = "服务已在运行（同一目录的实例已启动）。\n请直接使用已打开的窗口/浏览器页面，不要重复启动。"
            try:
                if os.name == "nt" and not os.environ.get("PYPACKER_NO_POPUP"):
                    ctypes.windll.user32.MessageBoxW(0, msg, "PyPacker", 0x40)
            except Exception:
                pass
            try:
                print(msg)
                sys.stdout.flush()
            except Exception:
                pass
            try:
                os._exit(0)
            except Exception:
                sys.exit(0)
        # 模块级变量保持句柄存活；进程退出时系统自动释放
        global _SINGLE_INSTANCE_HANDLE
        _SINGLE_INSTANCE_HANDLE = handle
    except Exception:
        pass


_SINGLE_INSTANCE_HANDLE = None


def _maybe_run_bundled_script():
    """允许用打包后的 exe 直接运行包内/包旁的 .py 工具（不用目标机另装 Python 和依赖）。

    用法：exe --pypacker-run-py <脚本.py> [脚本参数...]
    建议在 _internal 目录下运行：..\\应用.exe --pypacker-run-py tools\\import_xlsx.py --help
    """
    argv = sys.argv[1:]
    flag = "--pypacker-run-py"
    if flag not in argv:
        return
    idx = argv.index(flag)
    if idx + 1 >= len(argv):
        try:
            print("用法：exe --pypacker-run-py <脚本.py> [脚本参数...]")
        except Exception:
            pass
        raise SystemExit(2)
    raw = argv[idx + 1]
    rest = argv[idx + 2:]
    bundle = getattr(sys, "_MEIPASS", "") or ""
    script = ""
    if os.path.isabs(raw) and os.path.isfile(raw):
        script = raw
    else:
        cands = [os.path.join(os.getcwd(), raw)]
        if bundle:
            cands += [os.path.join(bundle, raw), os.path.join(bundle, "src", raw)]
        for c in cands:
            if os.path.isfile(c):
                script = c
                break
    if not script or not os.path.isfile(script):
        try:
            print("找不到脚本：%s" % raw)
            print("提示：先在输出目录的 _internal 文件夹下执行，或传入脚本绝对路径。")
        except Exception:
            pass
        raise SystemExit(2)
    script = os.path.abspath(script)
    sd = os.path.dirname(script)
    add_paths = [sd]
    if bundle:
        add_paths += [os.path.join(bundle, "src"), bundle]
    for pth in add_paths:
        if pth and os.path.isdir(pth) and pth not in sys.path:
            sys.path.insert(0, pth)
    sys.argv = [script] + rest
    try:
        import runpy
        runpy.run_path(script, run_name="__main__")
    finally:
        pass
    raise SystemExit(0)


# ---------------------------------------------------------------- 入口执行顺序

if _TORCH_COMPAT:
    try:
        _apply_torch_compat()
    except Exception:
        pass
if _FIX_SUBPROCESS:
    _fix_subprocess()
_acquire_single_instance()
_redirect_dirs()
_prefer_bundled_sources()
_handle_data()

sys.excepthook = _hook

try:
    import threading

    def _thread_hook(args):
        _write_crash(args.exc_type, args.exc_value, args.exc_traceback)

    threading.excepthook = _thread_hook
except Exception:
    pass

_maybe_run_bundled_script()
