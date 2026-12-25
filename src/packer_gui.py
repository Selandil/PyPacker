"""PyPacker 图形界面（Tkinter）：选项目目录、设置选项、打包与录制依赖。"""
from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import packer_core as core


class PackerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PyPacker — Python 项目打包器")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(1020, max(700, sw - 40))
        h = min(1040, max(480, sh - 90))
        self.geometry("%dx%d" % (w, h))
        self.minsize(min(920, w), min(760, h))

        self._alive = True
        self._q: "queue.Queue" = queue.Queue()
        self._building = False
        self._build_cancel = None
        self._rec_proc = None
        self._rec_out = ""
        self._rec_py = ""
        self._py_versions: dict[str, str] = {}
        self._loaded_project = ""
        self._scan_saved = None

        self._make_vars()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_id = self.after(100, self._poll_queue)

    # ------------------------------------------------------------ 变量与界面
    def _make_vars(self):
        self.var_project = tk.StringVar()
        self.var_entry = tk.StringVar()
        self.var_name = tk.StringVar()
        self.var_python = tk.StringVar()
        self.var_mode = tk.StringVar(value="onefile")
        self.var_windowed = tk.BooleanVar(value=False)
        self.var_icon = tk.StringVar()
        self.var_output = tk.StringVar()
        self.var_collect_all = tk.BooleanVar(value=True)
        self.var_clean_venv = tk.BooleanVar(value=False)
        self.var_auto_install = tk.BooleanVar(value=True)
        self.var_selfcheck = tk.BooleanVar(value=True)
        self.var_timeout = tk.StringVar(value="8")
        self.var_pip_index = tk.StringVar()
        self.var_hidden = tk.StringVar()
        self.var_excludes = tk.StringVar()
        self.var_zip = tk.BooleanVar(value=False)
        self.var_make_installer = tk.BooleanVar(value=False)
        self.var_installer_exe = tk.BooleanVar(value=False)
        self.var_installer_script = tk.BooleanVar(value=False)
        self.var_installer_default_dir = tk.StringVar()
        self.var_installer_keep_dirs = tk.StringVar()
        self.var_installer_keep_files = tk.StringVar()
        self.var_data_mode = tk.StringVar(value="不处理")
        self.var_config_files = tk.StringVar()
        self.var_torch_compat = tk.BooleanVar(value=False)
        self.var_fix_subprocess = tk.BooleanVar(value=True)
        self.var_collect_all_gui = tk.BooleanVar(value=False)
        self.var_auto_trim = tk.BooleanVar(value=True)
        self.var_scan_strings = tk.StringVar(value="仅带点（标准）")
        self.var_engine = tk.StringVar(value="PyInstaller（默认）")
        self.var_extra_collect = tk.StringVar()
        self.var_hook_dirs = tk.StringVar()
        self.var_extra_runtime_hooks = tk.StringVar()
        self.var_redirect_dirs = tk.StringVar()
        self.var_author = tk.StringVar()
        self.var_version = tk.StringVar(value="1.0.0")
        self.var_release_date = tk.StringVar(value=time.strftime("%Y-%m-%d"))
        self.var_description = tk.StringVar()
        self.var_copyright = tk.StringVar()
        self.var_status = tk.StringVar(value="就绪")
        self.var_recorded = tk.StringVar(value="已录制：0 个模块")

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista" if "vista" in style.theme_names() else "clam")
        except Exception:
            pass
        style.configure("Accent.TButton", font=("Microsoft YaHei UI", 10, "bold"))

        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)

        main = ttk.LabelFrame(root, text="打包设置", padding=10)
        main.grid(row=0, column=0, sticky="ew")
        main.columnconfigure(1, weight=1)

        r = 0
        ttk.Label(main, text="项目目录").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        self.e_project = ttk.Entry(main, textvariable=self.var_project)
        self.e_project.grid(row=r, column=1, sticky="ew", pady=4)
        self.e_project.bind("<FocusOut>", lambda e: self._on_project_focus())
        self.e_project.bind("<Return>", lambda e: self._on_project_focus())
        ttk.Button(main, text="浏览…", command=self._choose_project, width=8).grid(row=r, column=2, padx=(6, 0), pady=4)

        r += 1
        ttk.Label(main, text="入口文件").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        self.cb_entry = ttk.Combobox(main, textvariable=self.var_entry, values=[], height=16)
        self.cb_entry.grid(row=r, column=1, sticky="ew", pady=4)
        ttk.Button(main, text="自动识别", command=self._auto_entry, width=8).grid(row=r, column=2, padx=(6, 0), pady=4)

        r += 1
        ttk.Label(main, text="输出名称").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        f_name = ttk.Frame(main)
        f_name.grid(row=r, column=1, sticky="ew", pady=4)
        f_name.columnconfigure(0, weight=1)
        ttk.Entry(f_name, textvariable=self.var_name).grid(row=0, column=0, sticky="ew")
        ttk.Label(f_name, text="  .exe（窗口版/控制台版同名）").grid(row=0, column=1, sticky="w")
        ttk.Label(main, text="").grid(row=r, column=2)

        r += 1
        ttk.Label(main, text="Python 解释器").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        f_py = ttk.Frame(main)
        f_py.grid(row=r, column=1, columnspan=2, sticky="ew", pady=4)
        f_py.columnconfigure(0, weight=1)
        self.cb_python = ttk.Combobox(f_py, textvariable=self.var_python, values=[])
        self.cb_python.grid(row=0, column=0, sticky="ew")
        self.cb_python.bind("<<ComboboxSelected>>", lambda e: self._update_py_label())
        self.lbl_pyver = ttk.Label(f_py, text="", foreground="#0a6")
        self.lbl_pyver.grid(row=0, column=1, padx=(6, 6))
        ttk.Button(f_py, text="刷新", command=self._refresh_pythons, width=6).grid(row=0, column=2)
        ttk.Button(f_py, text="浏览…", command=self._choose_python, width=8).grid(row=0, column=3, padx=(6, 0))

        r += 1
        ttk.Label(main, text="产物形态").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        f_mode = ttk.Frame(main)
        f_mode.grid(row=r, column=1, columnspan=2, sticky="w", pady=4)
        ttk.Radiobutton(f_mode, text="单文件 exe", variable=self.var_mode, value="onefile").pack(side="left")
        ttk.Radiobutton(f_mode, text="目录版（启动更快）", variable=self.var_mode, value="onedir").pack(side="left", padx=(10, 0))
        ttk.Checkbutton(f_mode, text="同时打 zip", variable=self.var_zip).pack(side="left", padx=(10, 0))
        ttk.Checkbutton(f_mode, text="同时生成安装程序", variable=self.var_make_installer).pack(side="left", padx=(12, 0))
        ttk.Button(f_mode, text="安装选项…", command=self._open_installer_options, width=10).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(f_mode, text="控制台程序", variable=self.var_windowed, value=False).pack(side="left", padx=(12, 0))
        ttk.Radiobutton(f_mode, text="窗口程序（无控制台）", variable=self.var_windowed, value=True).pack(side="left", padx=(12, 0))

        r += 1
        ttk.Label(main, text="图标 (.ico)").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(main, textvariable=self.var_icon).grid(row=r, column=1, sticky="ew", pady=4)
        ttk.Button(main, text="浏览…", command=self._choose_icon, width=8).grid(row=r, column=2, padx=(6, 0), pady=4)

        r += 1
        ttk.Label(main, text="输出目录").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(main, textvariable=self.var_output).grid(row=r, column=1, sticky="ew", pady=4)
        ttk.Button(main, text="浏览…", command=self._choose_output, width=8).grid(row=r, column=2, padx=(6, 0), pady=4)

        sw = ttk.LabelFrame(root, text="软件信息（写入 exe 右键“属性→详细信息”，可留空）", padding=10)
        sw.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        f1 = ttk.Frame(sw)
        f1.grid(row=0, column=0, sticky="ew", pady=2)
        ttk.Label(f1, text="作者/单位").pack(side="left")
        ttk.Entry(f1, textvariable=self.var_author, width=24).pack(side="left", padx=(6, 14))
        ttk.Label(f1, text="版本").pack(side="left")
        ttk.Entry(f1, textvariable=self.var_version, width=12).pack(side="left", padx=(6, 14))
        ttk.Label(f1, text="版本日期").pack(side="left")
        ttk.Entry(f1, textvariable=self.var_release_date, width=14).pack(side="left", padx=(6, 0))
        f2 = ttk.Frame(sw)
        f2.grid(row=1, column=0, sticky="ew", pady=2)
        ttk.Label(f2, text="软件说明").pack(side="left")
        ttk.Entry(f2, textvariable=self.var_description, width=44).pack(side="left", padx=(6, 14))
        ttk.Label(f2, text="版权").pack(side="left")
        ttk.Entry(f2, textvariable=self.var_copyright).pack(side="left", padx=(6, 0), fill="x", expand=True)

        adv = ttk.LabelFrame(root, text="高级选项（一般不用改）", padding=10)
        adv.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        adv.columnconfigure(1, weight=1)
        f_chk = ttk.Frame(adv)
        f_chk.grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f_chk, text="全量收集第三方依赖（推荐）", variable=self.var_collect_all).pack(side="left")
        ttk.Checkbutton(f_chk, text="干净 venv 按 requirements.txt 安装", variable=self.var_clean_venv).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(f_chk, text="允许自动 pip 安装 PyInstaller", variable=self.var_auto_install).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(f_chk, text="打包后冒烟自检", variable=self.var_selfcheck).pack(side="left", padx=(12, 0))
        ttk.Label(f_chk, text="超时(秒)").pack(side="left", padx=(6, 2))
        ttk.Entry(f_chk, textvariable=self.var_timeout, width=5).pack(side="left")

        f_extra = ttk.Frame(adv)
        f_extra.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 2))
        ttk.Checkbutton(f_extra, text="PyTorch 兼容模式", variable=self.var_torch_compat).pack(side="left")
        ttk.Checkbutton(f_extra, text="窗口程序隐藏子进程黑框", variable=self.var_fix_subprocess).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(f_extra, text="GUI 框架也全量收集", variable=self.var_collect_all_gui).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(f_extra, text="自动裁剪未用可选子模块", variable=self.var_auto_trim).pack(side="left", padx=(12, 0))
        ttk.Label(f_extra, text="数据文件处理").pack(side="left", padx=(12, 4))
        self.cb_data_mode = ttk.Combobox(
            f_extra, textvariable=self.var_data_mode, state="readonly", width=24,
            values=["不处理", "释放到 exe 同目录", "无复制（只读+配置重定向）"],
        )
        self.cb_data_mode.pack(side="left")

        ttk.Label(adv, text="pip 镜像地址").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_pip_index).grid(row=2, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="留空用系统 pip 配置", foreground="#888").grid(row=2, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="附加 hidden-import").grid(row=3, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_hidden).grid(row=3, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，如 win32api,pkg.sub", foreground="#888").grid(row=3, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="排除模块").grid(row=4, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_excludes).grid(row=4, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，如 matplotlib,tests", foreground="#888").grid(row=4, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="额外全量收集包").grid(row=5, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_extra_collect).grid(row=5, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，如 mediapipe,tensorflow", foreground="#888").grid(row=5, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="自定义 hook 目录").grid(row=6, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_hook_dirs).grid(row=6, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，放 hook-xxx.py 的目录", foreground="#888").grid(row=6, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="额外 runtime hook").grid(row=7, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_extra_runtime_hooks).grid(row=7, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，启动时执行的 .py 文件", foreground="#888").grid(row=7, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="外置数据目录").grid(row=8, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_redirect_dirs).grid(row=8, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="留空自动识别 data 目录；off 关闭（Web 服务数据库会放在 exe 旁）", foreground="#888").grid(row=8, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="无复制时重定向配置").grid(row=9, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Entry(adv, textvariable=self.var_config_files).grid(row=9, column=1, sticky="ew", pady=3)
        ttk.Label(adv, text="逗号分隔，可留空自动识别 json/ini/yaml 等", foreground="#888").grid(row=9, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="字符串动态扫描").grid(row=10, column=0, sticky="e", padx=(0, 6), pady=3)
        self.cb_scan = ttk.Combobox(adv, textvariable=self.var_scan_strings, state="readonly",
                                    values=["仅带点（标准）", "任意词（放宽）", "关闭（严格）"])
        self.cb_scan.grid(row=10, column=1, sticky="w", pady=3)
        self.cb_scan.bind("<<ComboboxSelected>>", self._on_scan_mode)
        ttk.Label(adv, text="漏库改「放宽」(自动全开收集)；体积大改「严格」或自动裁剪", foreground="#888").grid(
            row=10, column=2, sticky="w", padx=(6, 0))

        ttk.Label(adv, text="打包引擎").grid(row=11, column=0, sticky="e", padx=(0, 6), pady=3)
        ttk.Combobox(adv, textvariable=self.var_engine, state="readonly",
                     values=["PyInstaller（默认）", "Nuitka（本机小工具，需 C 编译器）"]).grid(
            row=11, column=1, sticky="w", pady=3)
        ttk.Label(adv, text="Nuitka 仅用于本机小工具（不支持数据文件处理/外置目录/Web 服务）", foreground="#888").grid(
            row=11, column=2, sticky="w", padx=(6, 0))

        f_btn = ttk.Frame(root)
        f_btn.grid(row=3, column=0, sticky="ew", pady=(10, 4))
        self.btn_build = ttk.Button(f_btn, text="开始打包", style="Accent.TButton", command=self._start_build)
        self.btn_build.pack(side="left", ipadx=10, ipady=2)
        self.btn_stop = ttk.Button(f_btn, text="停止打包", command=self._stop_build, state="disabled")
        self.btn_stop.pack(side="left", padx=(6, 0))
        self.btn_record = ttk.Button(f_btn, text="录制依赖（运行一遍程序）", command=self._toggle_record)
        self.btn_record.pack(side="left", padx=(8, 0))
        ttk.Button(f_btn, text="清除录制", command=self._clear_record).pack(side="left", padx=(6, 0))
        ttk.Button(f_btn, text="清空日志", command=self._clear_log).pack(side="left", padx=(6, 0))
        ttk.Button(f_btn, text="打开输出目录", command=self._open_output).pack(side="left", padx=(6, 0))
        ttk.Label(f_btn, textvariable=self.var_recorded, foreground="#06c").pack(side="right")

        f_prog = ttk.Frame(root)
        f_prog.grid(row=4, column=0, sticky="ew", pady=(2, 4))
        f_prog.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(f_prog, mode="indeterminate")
        self.progress.grid(row=0, column=0, sticky="ew")
        ttk.Label(f_prog, textvariable=self.var_status, width=46, anchor="e").grid(row=0, column=1, padx=(8, 0))

        log_frame = ttk.LabelFrame(root, text="构建日志", padding=6)
        log_frame.grid(row=5, column=0, sticky="nsew")
        root.rowconfigure(5, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.txt_log = ScrolledText(log_frame, height=16, state="disabled", wrap="word",
                                    font=("Consolas", 9), background="#fafafa")
        self.txt_log.grid(row=0, column=0, sticky="nsew")

        self._refresh_pythons()

    # ------------------------------------------------------------ 项目/解释器
    def _choose_project(self):
        init = self.var_project.get() or os.path.expanduser("~")
        d = filedialog.askdirectory(title="选择项目目录", initialdir=init if os.path.isdir(init) else None)
        if d:
            self.var_project.set(os.path.normpath(d))
            self._on_project_focus()

    def _on_project_focus(self):
        project = self.var_project.get().strip()
        if not project or project == self._loaded_project or not os.path.isdir(project):
            return
        self._loaded_project = project
        entries = core.list_entries(project)
        self.cb_entry["values"] = entries
        entry = core.detect_entry(project)
        if entry:
            self.var_entry.set(entry)
        elif entries:
            self.var_entry.set(entries[0])
        self.var_name.set(os.path.basename(os.path.normpath(project)))
        self.var_output.set(os.path.join(project, "dist_packer"))
        self._refresh_pythons()
        try:
            self.var_windowed.set(core.guess_windowed(project, self.var_entry.get()))
            self.var_torch_compat.set(core.project_uses_torch(project))
        except Exception:
            pass
        self._update_recorded_label()

    def _auto_entry(self):
        project = self.var_project.get().strip()
        if not os.path.isdir(project):
            messagebox.showinfo("提示", "请先选择项目目录")
            return
        entry = core.detect_entry(project)
        if entry:
            self.cb_entry["values"] = core.list_entries(project)
            self.var_entry.set(entry)
            self.var_status.set("已识别入口：" + entry)
        else:
            messagebox.showinfo("提示", "无法自动识别入口文件，请从下拉列表里手动选择。")

    def _refresh_pythons(self):
        project = self.var_project.get().strip()
        cands = core.find_pythons(project if os.path.isdir(project) else "")
        self._py_versions = {c["path"]: c["version"] for c in cands}
        values = [c["path"] for c in cands]
        current = self.var_python.get().strip()
        if current and os.path.isfile(current):
            # 切换项目目录时保留用户已选的有效解释器，不重置
            if current not in values:
                values = [current] + values
            self.cb_python["values"] = values
        else:
            self.cb_python["values"] = values
            chosen = core.auto_python(project if os.path.isdir(project) else "")
            self.var_python.set(chosen)
        self._update_py_label()

    def _update_py_label(self):
        py = self.var_python.get().strip()
        ver = self._py_versions.get(py)
        if not ver and py and os.path.isfile(py):
            ver = core._python_version(py)  # noqa: SLF001
        self.lbl_pyver.configure(text=("Python " + ver) if ver else "未检测到")

    def _choose_python(self):
        init = self.var_python.get() or ""
        f = filedialog.askopenfilename(
            title="选择 python.exe", initialdir=os.path.dirname(init) if init and os.path.isdir(os.path.dirname(init)) else None,
            filetypes=[("Python 解释器", "python*.exe"), ("所有文件", "*.*")],
        )
        if f:
            f = os.path.normpath(f)
            self.var_python.set(f)
            self._py_versions.setdefault(f, core._python_version(f))  # noqa: SLF001
            self._update_py_label()

    # ------------------------------------------------------------ 其它选择
    def _open_installer_options(self):
        """安装程序可选参数：默认安装目录 / 额外保留目录 / 额外保留文件。"""
        top = tk.Toplevel(self)
        top.title("安装程序选项")
        top.resizable(False, False)
        try:
            top.transient(self)
        except Exception:
            pass
        frm = ttk.Frame(top, padding=14)
        frm.pack(fill="both", expand=True)
        rows = [
            ("安装默认目录", self.var_installer_default_dir,
             "留空=%LOCALAPPDATA%\\Programs\\<名称>；可填 D:\\Apps\\<名称>（必须是绝对路径）"),
            ("安装保留目录", self.var_installer_keep_dirs,
             "逗号分隔；自动含 data/instance/外置数据目录；如 uploads,logs,config/cache"),
            ("安装保留文件", self.var_installer_keep_files,
             "逗号分隔，支持通配 * ? []；如 _internal\\src\\config.py,*.ini,data\\*.db"),
        ]
        for i, (label, var, hint) in enumerate(rows):
            ttk.Label(frm, text=label).grid(row=i * 2, column=0, sticky="e", padx=(0, 6), pady=(6, 0))
            ttk.Entry(frm, textvariable=var, width=64).grid(row=i * 2, column=1, sticky="ew", pady=(6, 0))
            ttk.Label(frm, text=hint, foreground="#888").grid(row=i * 2 + 1, column=1, sticky="w", pady=(2, 0))
        ttk.Checkbutton(frm, text="同时生成独立安装程序 Setup.exe（目标机无需 Python）",
                        variable=self.var_installer_exe).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Checkbutton(frm, text="同时生成 PowerShell 选目录安装脚本（纯文本，推荐低误报）",
                        variable=self.var_installer_script).grid(row=7, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(frm, text="说明：勾选「同时生成安装程序」生成纯 Python 安装包目录；Setup.exe 需冻结向导/卸载器；PowerShell 脚本无额外 exe 壳；规则见 README 第 19.4 节",
                  foreground="#888", wraplength=520).grid(row=8, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(frm, text="关闭", command=top.destroy).grid(row=9, column=1, sticky="e", pady=(10, 0))
        top.update_idletasks()
        try:
            x = self.winfo_rootx() + max(40, (self.winfo_width() - top.winfo_reqwidth()) // 2)
            y = self.winfo_rooty() + max(40, (self.winfo_height() - top.winfo_reqheight()) // 2)
            top.geometry("+%d+%d" % (x, y))
        except Exception:
            pass

    def _choose_icon(self):
        f = filedialog.askopenfilename(title="选择 .ico 图标", filetypes=[("图标文件", "*.ico"), ("所有文件", "*.*")])
        if f:
            self.var_icon.set(os.path.normpath(f))

    def _choose_output(self):
        init = self.var_output.get() or self.var_project.get()
        d = filedialog.askdirectory(title="选择输出目录", initialdir=init if os.path.isdir(init) else None)
        if d:
            self.var_output.set(os.path.normpath(d))

    # ------------------------------------------------------------ 日志/队列
    def _append_log(self, text: str):
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", text + "\n")
        # 控制日志长度
        line_count = int(self.txt_log.index("end-1c").split(".")[0])
        if line_count > 2000:
            self.txt_log.delete("1.0", "500.0")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _poll_queue(self):
        if not self._alive:
            return
        try:
            while True:
                item = self._q.get_nowait()
                if isinstance(item, str):
                    self._append_log(item)
                    if item.strip():
                        self.var_status.set(item.split("] ", 1)[-1][:60])
                elif isinstance(item, tuple):
                    kind = item[0]
                    if kind == "__build_done__":
                        self._finish_build(item[1])
                    elif kind == "__record_done__":
                        self._finish_record(item[1], item[2])
        except queue.Empty:
            pass
        if self._alive:
            self._poll_id = self.after(100, self._poll_queue)

    # ------------------------------------------------------------ 打包
    def _collect_config(self) -> core.BuildConfig | None:
        project = self.var_project.get().strip()
        if not os.path.isdir(project):
            messagebox.showwarning("提示", "请先选择存在的项目目录")
            return None
        try:
            timeout = float(self.var_timeout.get().strip() or "8")
            if timeout <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "自检超时请填写大于 0 的数字")
            return None
        split = lambda s: [x.strip() for x in (s or "").replace("、", ",").split(",") if x.strip()]  # noqa: E731
        data_mode = {"不处理": "none", "释放到 exe 同目录": "release", "无复制（只读+配置重定向）": "nocopy"}.get(
            self.var_data_mode.get(), "none")
        return core.BuildConfig(
            project_dir=project,
            entry=self.var_entry.get().strip(),
            name=self.var_name.get().strip(),
            onefile=(self.var_mode.get() != "onedir"),
            windowed=bool(self.var_windowed.get()),
            icon=self.var_icon.get().strip(),
            output_dir=self.var_output.get().strip(),
            python_exe=self.var_python.get().strip(),
            clean_venv=bool(self.var_clean_venv.get()),
            pip_index=self.var_pip_index.get().strip(),
            collect_all=bool(self.var_collect_all.get()),
            selfcheck=bool(self.var_selfcheck.get()),
            selfcheck_timeout=timeout,
            extra_hidden=split(self.var_hidden.get()),
            excludes=split(self.var_excludes.get()),
            allow_pip_install=bool(self.var_auto_install.get()),
            use_recorded=True,
            zip_onedir=bool(self.var_zip.get()),
            make_installer=bool(self.var_make_installer.get()),
            installer_exe=bool(self.var_installer_exe.get()),
            installer_script=bool(self.var_installer_script.get()),
            installer_keep_dirs=split(self.var_installer_keep_dirs.get()),
            installer_keep_files=split(self.var_installer_keep_files.get()),
            installer_default_dir=self.var_installer_default_dir.get().strip(),
            data_mode=data_mode,
            config_files=split(self.var_config_files.get()),
            torch_compat=bool(self.var_torch_compat.get()),
            fix_subprocess=bool(self.var_fix_subprocess.get()),
            collect_all_gui=bool(self.var_collect_all_gui.get()),
            auto_trim=bool(self.var_auto_trim.get()),
            scan_strings={"仅带点（标准）": "dotted", "任意词（放宽）": "any", "关闭（严格）": "off"}.get(
                self.var_scan_strings.get().strip(), "dotted"),
            author=self.var_author.get().strip(),
            version=self.var_version.get().strip(),
            release_date=self.var_release_date.get().strip(),
            description=self.var_description.get().strip(),
            copyright=self.var_copyright.get().strip(),
            extra_collect=split(self.var_extra_collect.get()),
            hook_dirs=split(self.var_hook_dirs.get()),
            extra_runtime_hooks=split(self.var_extra_runtime_hooks.get()),
            redirect_dirs=split(self.var_redirect_dirs.get()),
            engine={"PyInstaller（默认）": "pyinstaller",
                    "Nuitka（本机小工具，需 C 编译器）": "nuitka"}.get(
                self.var_engine.get().strip(), "pyinstaller"),
        )

    def _start_build(self):
        if self._building:
            return
        cfg = self._collect_config()
        if cfg is None:
            return
        if self._rec_proc is not None:
            messagebox.showinfo("提示", "正在录制依赖，请先关闭录制")
            return
        self._building = True
        cancel_event = threading.Event()
        self._build_cancel = cancel_event
        self.btn_build.configure(state="disabled")
        self.btn_stop.configure(state="normal", text="停止打包")
        self.btn_record.configure(state="disabled")
        self.progress.start(12)
        self.var_status.set("正在打包，请稍候 …")
        self._append_log("")
        self._append_log("========== 开始打包 %s ==========" % cfg.name)
        threading.Thread(target=self._build_worker, args=(cfg, cancel_event), daemon=True).start()

    def _stop_build(self):
        if not self._building or self._build_cancel is None:
            return
        self._build_cancel.set()
        self.btn_stop.configure(state="disabled", text="正在停止…")
        self.var_status.set("正在停止打包 …")
        self._append_log("用户请求停止打包，正在中止子进程 …")

    def _build_worker(self, cfg: core.BuildConfig, cancel_event=None):
        try:
            result = core.build(cfg, on_log=lambda line: self._q.put(line), cancel_event=cancel_event)
        except Exception as exc:  # noqa: BLE001
            result = core.BuildResult(ok=False, error="内部错误：%s: %s" % (type(exc).__name__, exc),
                                      build_log=traceback.format_exc())
        self._q.put(("__build_done__", result))

    def _finish_build(self, result: core.BuildResult):
        self._building = False
        self._build_cancel = None
        self.progress.stop()
        self.btn_build.configure(state="normal")
        self.btn_stop.configure(state="disabled", text="停止打包")
        self.btn_record.configure(state="normal")
        report = core.format_report(result)
        self._append_log("")
        self._append_log(report)
        if result.ok:
            self.var_status.set("打包成功")
            summary = "打包成功！\n\n%s\n\n是否打开输出文件夹？" % report
            if messagebox.askyesno("打包成功", summary):
                self._open_output(result.output_dir)
        elif result.error == "已取消打包":
            self.var_status.set("已停止")
            messagebox.showinfo("已停止", "已停止打包并清理本次临时构建目录。")
        else:
            self.var_status.set("打包失败")
            msg = result.error or "未知原因"
            messagebox.showerror("打包失败", msg[:1200])
        self._update_recorded_label()

    # ------------------------------------------------------------ 录制依赖
    def _update_recorded_label(self):
        project = self.var_project.get().strip()
        n = len(core.load_recorded(project)) if os.path.isdir(project) else 0
        self.var_recorded.set("已录制：%d 个模块" % n)

    def _toggle_record(self):
        if self._rec_proc is not None:
            # 停止录制
            try:
                core.record_stop(self._rec_proc)
            except Exception:
                pass
            self.btn_record.configure(state="disabled")
            self.var_status.set("正在保存录制结果 …")
            return
        if self._building:
            messagebox.showinfo("提示", "正在打包，请等待完成")
            return
        project = self.var_project.get().strip()
        if not os.path.isdir(project):
            messagebox.showwarning("提示", "请先选择项目目录")
            return
        entry = self.var_entry.get().strip() or core.detect_entry(project)
        if not entry:
            messagebox.showwarning("提示", "请先指定入口文件")
            return
        py = self.var_python.get().strip() or core.auto_python(project)
        if not py or not os.path.isfile(py):
            messagebox.showwarning("提示", "请先指定可用的 Python 解释器")
            return
        if not messagebox.askokcancel(
            "录制依赖",
            "将用所选 Python 运行一次你的程序。\n\n"
            "请在弹出的程序里把各个功能点都操作一遍，然后正常关闭程序窗口；\n"
            "程序关闭后会自动保存录到的导入模块，下次打包自动带上。\n\n"
            "（也可以随时点“停止录制”结束）",
        ):
            return
        try:
            proc, out_file = core.record_start(py, project, entry)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("录制失败", str(exc))
            return
        self._rec_proc = proc
        self._rec_out = out_file
        self._rec_py = py
        self.btn_build.configure(state="disabled")
        self.btn_record.configure(text="停止录制并保存")
        self.var_status.set("正在录制：请操作弹出的程序，完成后关闭它")
        self._append_log("开始录制依赖：%s（%s）" % (entry, py))
        threading.Thread(target=self._record_worker, args=(proc, py, project, out_file), daemon=True).start()

    def _record_worker(self, proc, py, project, out_file):
        try:
            proc.wait()
            mods = core.record_finish(py, project, out_file)
            self._q.put(("__record_done__", mods, ""))
        except Exception as exc:  # noqa: BLE001
            self._q.put(("__record_done__", [], str(exc)))

    def _finish_record(self, mods: list, error: str):
        self._rec_proc = None
        self._rec_out = ""
        self.btn_build.configure(state="normal")
        self.btn_record.configure(text="录制依赖（运行一遍程序）", state="normal")
        self._update_recorded_label()
        if error:
            self.var_status.set("录制失败")
            messagebox.showerror("录制失败", error)
            return
        self.var_status.set("录制完成：%d 个模块" % len(mods))
        self._append_log("录制完成：%d 个模块 %s" % (len(mods), "、".join(mods[:15])))
        messagebox.showinfo(
            "录制完成",
            "已记录 %d 个需要纳入打包的模块。\n\n下次打包该项目时会自动带入，可用“清除录制”重置。" % len(mods),
        )

    def _clear_record(self):
        project = self.var_project.get().strip()
        if os.path.isdir(project):
            core.clear_recorded(project)
            self._update_recorded_label()
            self.var_status.set("已清除录制依赖")

    # ------------------------------------------------------------ 杂项
    def _on_scan_mode(self, _event=None):
        if self.var_scan_strings.get().startswith("任意词"):
            if self._scan_saved is None:
                self._scan_saved = (bool(self.var_auto_trim.get()), bool(self.var_collect_all_gui.get()))
            self.var_auto_trim.set(False)
            self.var_collect_all_gui.set(True)
        elif self._scan_saved is not None:
            self.var_auto_trim.set(self._scan_saved[0])
            self.var_collect_all_gui.set(self._scan_saved[1])
            self._scan_saved = None

    def _open_output(self, path: str = ""):
        out = (path or self.var_output.get()).strip()
        if out and os.path.isdir(out):
            try:
                os.startfile(out)  # type: ignore[attr-defined]
            except Exception:
                pass
        else:
            messagebox.showinfo("提示", "输出目录还不存在，先打包一次吧")

    def _on_close(self):
        if self._rec_proc is not None:
            try:
                core.record_stop(self._rec_proc)
            except Exception:
                pass
        if self._building:
            if not messagebox.askyesno("提示", "正在打包，确定退出吗？（将请求停止本次打包）"):
                return
            if self._build_cancel is not None:
                self._build_cancel.set()
        self._alive = False
        try:
            self.after_cancel(self._poll_id)
        except Exception:
            pass
        self.destroy()

    def report_callback_exception(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        self._append_log(text)
        messagebox.showerror("界面错误", "%s: %s" % (exc.__name__, val))


def main():
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = PackerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
