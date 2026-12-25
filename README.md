# PyPacker — Python 项目打包器（Windows exe）

把整个 Python 项目目录打包成可独立运行的 Windows exe，重点解决「**打包后缺库**」这个老问题。
提供 **Tkinter 图形界面** 与 **命令行**（共用同一套核心）；打包器本体也能打成 exe，放到任意 Windows 电脑上再用它打包其他项目。

- 运行环境：Windows + Python 3.12（自带 Tkinter）；构建目标时需要 PyInstaller 6.x（可用 pip 安装）
- 打包器本体**只用标准库**，源码零依赖直接跑
- 打包后的 exe 不依赖目标机器的 Python

当前版本 **v1.9.3**：修复 PowerShell 安装脚本选择保留数据卸载后遗留空 `_internal` 子目录的问题（默认卸载清理空目录，只保留 data 与保留配置）；v1.9.2：修复 PowerShell 卸载脚本在「程序正在运行/卸载失败」退出后仍自删 `卸载.bat` 的问题（仅卸载成功返回 0 才自删）；v1.9.1：修复 PowerShell 选目录安装脚本：选父文件夹自动安装到其下 `<名称>` 子文件夹（选 `D:\` → `D:\<名称>`，已有安装目录仍直接升级）；卸载弹窗默认改为「是：保留数据」，默认卸载不再删除 `data` 保留目录；v1.9.0 新增**PowerShell 选目录安装脚本**（GUI 安装选项勾选 / CLI `--installer-script`）：纯文本 `安装.bat + install.ps1 + 卸载.bat + uninstall.ps1 + payload\`，双击弹出 Windows 文件夹选择框选安装目录，目标机无需 Python、无额外 Setup.exe 壳（低误报，推荐首选）；v1.8.0 新增**独立图形安装程序**（GUI「安装选项…」勾选 / CLI `--installer-exe`）：PyPacker 在本机直接用所选 Python+PyInstaller 把 Tkinter 安装向导与卸载器冻成单个 `<名称>-Setup.exe`（内嵌 payload 与 Uninstall.exe），目标机**无需 Python**，支持选安装目录/快捷方式/备份/进度/完成页与静默安装；v1.7.5 支持 PyInstaller / Nuitka 双打包引擎，提供 Tkinter GUI 与命令行；内置全量依赖收集、动态导入补全、录制依赖、打包后自检、运行时崩溃日志、数据目录外置与 Web 服务单实例保护；支持用打包后的 exe 内置 Python 直接运行包内 `.py` 工具；支持生成纯 Python 一键安装包（不改业务代码，升级保留数据与配置），并可自定义安装默认目录、额外保留目录与额外保留文件/通配；v1.7.2 修复安装/卸载安全与边界问题（卸载归属校验、--purge-data 联接清理与未知文件 --force-purge、安装目录保护与 --force-dir、参数前置校验等）；v1.7.3 复查收尾（卸载失败保留清单可重试、其他应用目录保护、purge 未知文件/联接剪枝、`_internal/*` 拒绝、GUI 窄屏修复）；v1.7.4 支持长路径（>260 字符）安装包/复制（`\\?\` 前缀）并扩展外置数据目录识别（backups/attachments + 顶层 json）；v1.7.5 窗口程序（GUI）不再被自动单实例服务互斥弹窗拦截，关闭到托盘后再次双击图标可由应用自身唤醒已有窗口（控制台服务仍互斥，`PYPACKER_SERVICE_MUTEX=1` 可强制）。

历史要点：
- v1.5.3：高级选项可选「字符串动态扫描（仅带点/任意词/关闭）」与「自动裁剪未用可选子模块」
- v1.5.2：字符串候选不再误收普通词/版本号；自动排除未使用的可选子模块（避免误拖无关大库）
- v1.5.1：自动入口优先 `serve.py`；外置数据目录启用时忽略冲突的数据文件处理选项
- v1.5：自动外置 `data/` 目录、`src/` 布局按源码加载保持 `__file__` 路径
- v1.4：`--extra-collect`、`--hook-dir`、`--runtime-hook`、multiprocessing 提醒
- v1.3：exe 软件信息（作者/版本/日期）；v1.2：日志摘要、warn 过滤、GUI 框架精简收集
- v1.1：数据文件 release/nocopy、PyTorch 兼容模式、窗口子进程黑框修复；v1.0：同环境 + 全量收集 + 自检

---

## 目录

1. [核心：为什么不会「缺库」](#1-核心为什么不会缺库)
2. [快速开始](#2-快速开始)
3. [图形界面逐项说明](#3-图形界面逐项说明)
4. [高级选项详解（重点）](#4-高级选项详解重点)
5. [三档收集规则：标准 / 放宽 / 收紧](#5-三档收集规则标准--放宽--收紧)
6. [录制依赖详解](#6-录制依赖详解)
7. [命令行完整参考](#7-命令行完整参考)
8. [打包过程、日志与自检](#8-打包过程日志与自检)
9. [数据文件与 Web 服务打包](#9-数据文件与-web-服务打包)
10. [运行时钩子与扩展](#10-运行时钩子与扩展)
11. [exe 软件信息](#11-exe-软件信息)
12. [常见问题 FAQ](#12-常见问题-faq)
13. [环境变量](#13-环境变量)
14. [目录结构](#14-目录结构)
15. [修改指南](#15-修改指南)
16. [限制与已知问题](#16-限制与已知问题)
17. [Nuitka 打包引擎（本机小工具）](#17-nuitka-打包引擎本机小工具)
18. [网站附带 .py 工具使用教程](#18-网站附带-py-工具使用教程)
19. [一键安装程序（纯 Python 版）](#19-一键安装程序纯-python-版)
20. [独立安装程序 Setup.exe（目标机无需 Python）](#20-独立安装程序-setupexe目标机无需-python)
21. [PowerShell 选目录安装脚本（纯文本，推荐低误报）](#21-powershell-选目录安装脚本纯文本推荐低误报)

---

## 1. 核心：为什么不会「缺库」

1. **同环境构建**：默认用项目自己的 `.venv`/`venv` 或自动探测到的系统 Python 3.12（可手选）；也可选「干净 venv + requirements.txt」。
2. **默认全量收集**：项目实际用到的每个第三方顶层包自动 `--collect-all`（子模块+数据+二进制）并 `--copy-metadata`；**PyQt5/PyQt6/PySide2/PySide6 例外**：默认用 PyInstaller 内置 hook 按需收集（体积小、日志干净），可勾「GUI 框架也全量收集」恢复。
3. **项目模块全打包**：项目里所有 `.py` 自动 hidden-import（本地 `.py` 全带）；所有非代码资源按原相对路径打进包，`Path(__file__).parent / "assets" / "x"` 可读。
4. **动态导入补全**：AST 扫描 `import_module(...)`/`__import__(...)` 字面量参数；再按「字符串动态扫描」档位扫描字符串候选；第一遍打包后解析 PyInstaller `warn-*.txt`，把本环境确实可导入的缺失模块补上重打第 2 遍（标准模式会过滤 Python2 兼容、已全量收集包的 condition/optional 候选）。
   - 依赖/入口扫描会自动跳过 `samples/ examples/ tests/ test/ benchmarks/ docs/ doc/ demo/ demos/` 这些非运行目录（资源文件仍打包）；避免整目录打包时示例代码（如本目录 `samples/torch_compat` 的 `import torch`）把无关大库拉进来
5. **录制依赖**（可选）：挂 import 钩子把程序真跑一遍，记录实际导入的模块，后续打包自动带上（覆盖懒加载/插件式导入；不能保证 100%，见第 6 节）。
6. **打包后冒烟自检**：在干净环境启动生成的 exe 若干秒，启动即崩/缺库会在构建结果里报出；单文件模式超时按体积自动放宽（`max(设置值, 8 + 0.5×MB)` 秒）。
7. **运行时崩溃留痕**：目标 exe 内置钩子，未捕获异常写 `%LOCALAPPDATA%\PyPacker\crashlogs\`，窗口程序还会弹窗提示。
8. **数据文件处理**：`不处理` / `release`（释放到 exe 同目录+切工作目录）/ `nocopy`（无复制、只读用包内、配置文件读写重定向）。
9. **Web 服务自动适配**：自动外置 `data/` 到 exe 旁（目录联接，不改业务代码）；`src/` 布局按源码加载保持 `__file__` 层级；`manage/`等入口自动识别。
10. **PyTorch 兼容模式**：torch 导入前设置 `KMP_DUPLICATE_LIB_OK=TRUE`、`OMP_NUM_THREADS=1` 等环境变量并启用 Proactor 事件循环。
11. **窗口程序子进程黑框修复**：windowed 下自动给 `subprocess.Popen` 加 `CREATE_NO_WINDOW`。
12. **exe 软件信息**：写入 Windows 版本资源（作者/版本/日期/说明/版权）。
13. **可调严格程度**：漏库可切「最大宽松」，体积大可「严格」+「自动裁剪」，详见第 5 节。
14. **运行时自带 VC 运行库**：产物里会带 `vcruntime140.dll`、`vcruntime140_1.dll`、`msvcp140.dll` 等（windows VC 运行库）和 `python312.dll`、第三方包 DLL，解决 Server 2016 缺运行库问题；Windows 系统 DLL 不打包（见 FAQ）。

---

## 2. 快速开始

### 2.1 源码方式运行 GUI

```bat
run.bat
```

在「打包设置」里选项目目录（自动填入口、输出名称、输出目录、Python 解释器、猜测控制台/窗口程序），按需改选项，点「开始打包」。

### 2.2 命令行最常用

```bat
python src\packer_cli.py env  D:\你的项目              :: 看检测到的 Python、入口、是否窗口程序、资源数
python src\packer_cli.py build D:\你的项目              :: 默认单文件+控制台，输出到 <项目>\dist_packer
python src\packer_cli.py build D:\你的项目 --ui windowed
python src\packer_cli.py build D:\你的项目 --mode onedir --zip-onedir
python src\packer_cli.py record D:\你的项目             :: 录制依赖（运行一遍程序，关闭窗口后保存）
```

### 2.3 把打包器自身打成 exe

```bat
build_self.bat
```

产物在 `dist\`：
- `PyPacker.exe`：图形界面版（双击打开）
- `PyPackerCLI.exe`：命令行版，用法 `PyPackerCLI.exe build D:\你的项目 ...`

用另一个 PyPacker 打包打包器自身时：项目目录建议选 `src`（入口选 `packer_gui.py` 或 `packer_cli.py`），`_internal/src/config.py` 这类源码加载兼容也已处理；不要把 `samples/` 一起打（`samples/torch_compat` 真的会 import torch）。

### 2.4 把打包器分发到其他 Windows 电脑

把源码目录复制到目标电脑后，执行 `pip install "pyinstaller>=6,<8"` 再运行 `build_self.bat`；也可以直接运行 `run.bat` 或 `python src\packer_gui.py`（只需 Python 3.12 自带标准库）。

### 2.5 使用打包后文件夹里的 .py 工具

打包网站/项目时，项目里除主入口外的 `.py` 工具（如 `tools/`、根目录维护脚本等）会按原相对路径复制到输出目录的 `_internal\` 下。v1.6.3 起可直接用打包好的 exe 内置的 Python 和依赖运行它们，目标机不用另装 Python 或第三方库：

```bat
:: 先正常启动过一次网站，让 exe 旁的 data\ 与数据库初始化（_internal\data 会联接过去）
cd D:\deploy\my-web-app\_internal
..\my-web-app.exe --pypacker-run-py tools\my_tool.py --help
..\my-web-app.exe --pypacker-run-py tools\my_tool.py --dry-run
```

- 在 `_internal` 目录下执行时，相对路径与源码项目根一致（`tools\...`、`src\...` 都能直接写）；`_internal\data` 是运行时目录联接，指向 exe 旁的正式 `data\`，工具操作的就是线上数据
- 脚本也可传绝对路径；若脚本在 `_internal` 之外，直接给路径即可
- 需要 v1.6.3+ 重新打包且使用 **PyInstaller 引擎**（Nuitka 引擎不注入此钩子）；命令行工具请用**控制台**模式打包，窗口版无控制台看不到输出
- 目标机有 Python 且装齐依赖时，传统方式 `cd _internal && python tools\my_tool.py ...` 同样可用；没有 Python 的服务器用上面的 `--pypacker-run-py` 方式

---

## 3. 图形界面逐项说明

### 3.1 打包设置

| 项 | 说明 |
|---|---|
| 项目目录 | 整个项目根目录（不是单个 .py）。选完自动识别入口、输出名称、输出目录、解释器 |
| 入口文件 | 程序启动的 `.py`（相对项目目录）。可手动改；点「自动识别」重新猜。自动规则：优先 `main.py/app.py/serve.py` 等常见名，其次唯一带 `if __name__ == "__main__"` 的文件 |
| 输出名称 | 生成的 exe 名（不含 .exe）。修改后输出目录不自动变 |
| Python 解释器 | 默认自动选：项目 `.venv/venv` → 环境变量 `PYPACKER_PYTHON` → 系统常见路径的 3.12。可下拉/「刷新」/「浏览…」手选；**切换项目目录时保留当前已选的有效解释器，不重置**。旁边显示版本 |
| 产物形态 | **单文件 exe**：一个 exe，首次启动解压到临时目录（大项目启动慢、可能误报）；**目录版**：exe + `_internal` 文件夹，启动快、便于排查，推荐分发/服务类程序用；「目录版同时打 zip」额外打压缩包；勾选「同时生成安装程序」额外生成 `<输出>/<名称>-installer/` 纯 Python 一键安装包（详见第 19 节） |
| 控制台/窗口 | **控制台程序**：有黑窗口（能看到 print/日志/横幅）；**窗口程序（无控制台）**：GUI 程序、无黑窗，适合双击给最终用户 |
| 图标 (.ico) | 仅支持 `.ico` 文件（不引入图片库） |
| 输出目录 | 默认 `<项目>\dist_packer`；目录版会在其下生成 `<输出名称>\` 文件夹 |

### 3.2 软件信息

写入 exe 右键「属性 → 详细信息」，可全部留空（留空时不生成版本资源，仅 CLI 全空时如此；GUI 版本/日期有默认值会写入）：

| 字段 | 说明 |
|---|---|
| 作者/单位 | 写入 PE 的 `CompanyName`；版权留空时自动生成 `© 年份 作者` |
| 版本 | `FileVersion`/`ProductVersion`，数字部分写 `filevers`（如 `1.2.3` → `(1,2,3,0)`） |
| 版本日期 | 默认当天，写 `Comments = 发布日期：YYYY-MM-DD` |
| 软件说明 | `FileDescription`，留空用输出名称 |
| 版权 | `LegalCopyright` |

### 3.3 按钮与日志区

| 控件 | 作用 |
|---|---|
| 开始打包 | 后台线程执行打包；构建期间禁用按钮，下方进度条滚动、日志实时输出 |
| 停止打包 | 构建期间可点；立即终止 PyInstaller/Nuitka 等子进程树、清理本次临时目录，状态变「已停止」，不会留下半成品（未打包时禁用） |
| 录制依赖（运行一遍程序） | 启动你的项目并记录实际 import 的模块；录制中按钮变「停止录制并保存」，也可以直接关闭被启动的程序窗口结束 |
| 清除录制 | 删掉该项目的录制记录（按项目路径哈希存 `%LOCALAPPDATA%\PyPacker\recorded\`） |
| 清空日志 | 只清界面日志框，不影响 `*.build.log` 文件 |
| 打开输出目录 | 打包成功后可用；会先弹成功摘要，问你是否打开输出文件夹 |
| 已录制：N 个模块 | 右上角显示当前项目已录制数量 |

打包结束会弹窗显示成功/失败摘要；失败时附构建日志路径。输出目录同盘通常直接移动产物（快），跨盘则复制。

---

## 4. 高级选项详解（重点）

「高级选项」默认折叠显示在界面中部，一般不用改；遇到问题时按下表调整。

| 选项 | 默认 | 含义与何时改 |
|---|---|---|
| **全量收集第三方依赖（推荐）** | 勾 | 对用到的每个第三方顶层包加 `--collect-all`（子模块+包内数据+二进制）并附 metadata。**平时保持勾上**，这是防缺库的核心 |
| **干净 venv 按 requirements.txt 安装** | 不勾 | 新建临时干净 venv（`%LOCALAPPDATA%\PyPacker\venv` 附近）并按项目 `requirements.txt` 安装后再打包。想让打包不受本机环境干扰时用；没 requirements 或装库慢/失败时不要勾 |
| **允许自动 pip 安装 PyInstaller** | 勾 | 所选 Python 里没有 PyInstaller 时自动从 pip 镜像安装 `pyinstaller>=6,<8`；不想自动装就取消，自己先装 |
| **打包后冒烟自检** | 勾 | 打包后启动一次生成的 exe，检测启动即崩溃/缺库；超时默认 8 秒（单文件按体积自动放宽为 `8+0.5×MB`；目录版固定用设定值）。服务器项目端口被占时可能退出码 1，注意看提示 |
| **PyTorch 兼容模式** | 遇 torch 自动勾 | 仅对 torch 项目需要：运行时设 `KMP_DUPLICATE_LIB_OK=TRUE`、`OMP_NUM_THREADS=1`、`TORCH_SHOW_CPP_STACKTRACES=0`、`TORCH_USE_CUDA_DSA=0`、`CUDA_DEVICE_ORDER=PCI_BUS_ID`（不覆盖已有值）+ Proactor 事件循环。普通项目不用勾 |
| **窗口程序隐藏子进程黑框** | 勾 | windowed 模式下目标程序调用 `subprocess` 会自动加 `CREATE_NO_WINDOW`；若你的程序自己需要弹控制台，取消勾选 |
| **GUI 框架也全量收集** | 不勾 | 默认 PyQt5/6/PySide2/6 按 PyInstaller 内置 hook 收集（体积小）；怀疑 Qt 插件/模块漏收时勾上（体积会明显增大） |
| **自动裁剪未用可选子模块** | 勾 | 项目未引用 `onnxruntime.transformers/quantization/tools` 时自动加 `--exclude-module`，防止 onnxruntime 可选子包连坐把 torch/matplotlib 等拉进来。**放宽模式会自动忽略此项**；确实需要这些子模块时取消勾选（或 `--no-auto-trim`） |
| **数据文件处理** | 不处理 | 目标程序按相对路径读自身资源时用：`不处理` / `释放到 exe 同目录（release）` / `无复制（只读+配置重定向，nocopy）`。详见第 9 节 |
| **pip 镜像地址** | 空 | 留空用系统 pip 配置；可填私有 PyPI 镜像地址（如 `http://pypi.example.com/simple`），自动装 PyInstaller 或干净 venv 装 requirements 时使用 |
| **附加 hidden-import** | 空 | 逗号分隔，强制带上的模块（如 `win32api,pkg.sub`）。漏库又不想整体放宽时用 |
| **排除模块** | 空 | 逗号分隔，强制排除的模块（如 `matplotlib,tests`）。体积太大、确定不用某重库时用 |
| **额外全量收集包** | 空 | 逗号分隔，对额外包做 `--collect-all`（比如动态导入、字符串没扫到的 `mediapipe,tensorflow`）；比 hidden-import 更全（带数据/二进制） |
| **自定义 hook 目录** | 空 | 逗号分隔目录，里面放 `hook-包名.py`（PyInstaller hook：可 add datas/binaries/hiddenimports）；复杂库需要专用 hook 时用 |
| **额外 runtime hook** | 空 | 逗号分隔 `.py` 文件，目标 exe 启动时执行（在所有业务代码前），用于打补丁/设环境变量 |
| **外置数据目录** | 空（自动） | 留空自动识别项目根下 `data`/`instance` 中带强特征的运行期数据（`secret.key`/`master.json`、`-wal/-journal`，或 `.db` 且带 `backup`/`uploads` 子目录）并外置到 exe 旁（仅目录版；运行时用目录联接实现，包内不携带原数据）；只有样例 `.db` 不会自动识别，可手动填目录名；填 `off` 关闭。Web/Flask 项目按第 9 节操作即可 |
| **无复制时重定向配置** | 空 | `nocopy` 模式额外指定要重定向读写的配置文件（逗号分隔，可用 `*` 通配）；留空自动识别 json/ini/cfg/conf/yaml/yml/toml |
| **字符串动态扫描** | 仅带点（标准） | 见第 5 节：`仅带点（标准）` / `任意词（放宽，最大宽松）` / `关闭（严格）` |
| **打包引擎** | PyInstaller（默认） | `PyInstaller（默认）` 或 `Nuitka（本机小工具，需 C 编译器）`。Nuitka 适合本机小工具（启动较快、源码编译保护），不支持数据文件处理/外置数据目录/hook 目录/额外 runtime hook；Web 服务、大库项目继续用 PyInstaller（详见第 17 节） |
| **安装程序选项**（「安装选项…」弹窗） | 空 | 「产物形态」旁点「安装选项…」打开弹窗，可勾选「同时生成独立安装程序 Setup.exe（目标机无需 Python）」或「同时生成 PowerShell 选目录安装脚本（纯文本，推荐低误报）」，并配置安装默认目录、安装保留目录、安装保留文件/通配；详见第 19.4、20、21 节 |

> 多个输入框都支持中文顿号、英文逗号分隔（`split` 同时识别 `,` 和 `、`）。

---

## 5. 三档收集规则：标准 / 放宽 / 收紧

打包器历史上针对实际案例收紧过几处规则（避免把本机环境里的多余库拖进来）。现在把它们做成可调，原则是：**漏库就放宽，体积太大就收紧**。

### 5.1 三档对比

| | 关闭（严格） | 仅带点（标准，默认） | 任意词（放宽） |
|---|---|---|---|
| 字符串扫描范围 | 不扫字符串 | 含动态 import 调用的文件里、且带点模块路径 | **扫描项目全部 `.py` 所有字符串**（含单段包名） |
| GUI 框架收集 | 按开关（默认内置 hook 精简） | 按开关 | **自动全量收集**（忽略开关） |
| 自动裁剪 onnxruntime 可选子模块 | 按开关 | 按开关 | **自动关闭**（不排除） |
| warn 补全过滤 | 过滤 Python2/弱候选，候选上限 400 | 同左 | **不过滤弱候选与 Python2**，候选上限 2000 |
| 适用 | 体积优先 | 日常推荐 | **复杂项目、怀疑隐藏库没被静态扫到、不成功就放宽** |

选「任意词（放宽）」时界面会把「自动裁剪」勾去掉、「GUI 框架全量」勾上，构建日志会打印：
`宽松模式（任意词）：扫描全部文件字符串；自动全量收集 GUI 框架；关闭自动裁剪；放宽 warn 补全过滤`

### 5.2 漏库时怎么放宽（按建议顺序）

1. 先看构建日志/崩溃日志报的模块名；能在界面「附加 hidden-import」填上就填（最小改动）
2. 仍漏：把「字符串动态扫描」改 **任意词（放宽）**（会自动关裁剪、全开 GUI 收集、全文件扫描）
3. 再把模块名填「额外全量收集包」（缺的是包内数据/二进制时 hidden-import 不够）
4. 图像处理/科学计算/云 SDK 等大库需要专用 hook 时，填「自定义 hook 目录」或「额外 runtime hook」
5. 运行时才动态导入的：点「录制依赖」把功能都点一遍再重打

注意：如果构建环境是很杂的 base 环境（含 torch/numpy 等很多库），「任意词（放宽）」可能把源码里提到过的库名（比如注释外的版本探测字符串 `"torch"`）也收进去，体积变大；最好用项目自己的干净 venv 打包，或只在确实漏库时临时切放宽。

### 5.3 体积过大时怎么收紧

1. 「字符串动态扫描」改 `仅带点（标准）` 或 `关闭（严格）`
2. 勾选「自动裁剪未用可选子模块」
3. 取消「GUI 框架也全量收集」
4. 用「排除模块」去掉确定不用的重库（如 `torch,matplotlib,IPython,tests`）
5. 用「干净 venv + requirements.txt」避免把开发环境里的其他库带进来
6. 本来就是目录版/单文件：大项目优先目录版（免解压、体积直观）

---

## 6. 录制依赖详解

### 6.1 用法

GUI：
1. 选好项目目录和入口 → 点「录制依赖（运行一遍程序）」
2. 程序被启动后，**像真实用户一样把各个功能都点一遍**（登录、各页面、导入导出、打开文件、特殊按钮……）
3. 关闭被启动的程序，或回到界面点「停止录制并保存」
4. 右上角显示「已录制：N 个模块」，下次打包自动带上；点「清除录制」可删掉

CLI：

```bat
python src\packer_cli.py record D:\你的项目
python src\packer_cli.py clear-record D:\你的项目
python src\packer_cli.py build D:\你的项目 --no-recorded   :: 本次不用录制记录
```

### 6.2 原理与边界

- 启动项目时注入 `sys.meta_path` 记录器 + `sys.addaudithook("import")`，记录所有实际发生的 import 模块名
- 过滤掉标准库，只保留本环境能 import 到的第三方模块；存到 `%LOCALAPPDATA%\PyPacker\recorded\<项目路径哈希>.txt`（每项目独立，按绝对路径算哈希）
- 打包时加载记录，把模块所属顶层包加入全量收集

**能覆盖**：懒加载、`importlib.import_module(变量)`、插件扫描、只在某按钮/某分支触发的库——只要录制时走过了那个分支。

**不能保证 100% 不漏，它覆盖不到的**：
- 录制时没点到的功能/页面/异常分支
- 依运行环境才走的分支（有无外设/GPU、环境变量、配置文件开关）
- 从外部目录动态加载的插件（不在构建环境 site-packages）
- 运行时才需要的数据文件（包内数据靠 collect-all，项目自身数据靠数据文件处理/外置目录）
- `ctypes.WinDLL(绝对路径)` 直接加载的 DLL（录制只记 Python import）
- 运行时下载/生成的模型或组件

所以它是与静态扫描、全量收集、自检、崩溃日志互补的兜底，不是万能；配合「漏库放宽」更稳。

---

## 7. 命令行完整参考

### 7.1 子命令

```bat
python src\packer_cli.py build <项目目录> [选项]   打包
python src\packer_cli.py record <项目目录> [选项]  录制依赖
python src\packer_cli.py env [项目目录]            查看解释器/入口/资源数/录制数
python src\packer_cli.py clear-record <项目目录>   清除录制记录
```

`record` 选项：`--entry`、`--python`。
`build` 默认值：控制台、单文件、自动入口、输出 `<项目>\dist_packer`、全量收集开、自动装 PyInstaller 开、自检开超时 8 秒、标准扫描、自动裁剪开。

### 7.2 build 参数表

**基础**
| 参数 | 说明 |
|---|---|
| `--entry x.py` | 入口，相对项目目录；默认自动识别 |
| `--name 名称` | 输出 exe 名（默认项目目录名） |
| `--mode onefile\|onedir` | 单文件（默认）/ 目录版 |
| `--ui console\|windowed` | 控制台（默认）/ 窗口程序（无控制台） |
| `--icon x.ico` | 图标（仅 .ico） |
| `--output DIR` | 输出目录（默认 `<项目>\dist_packer`） |
| `--python path\python.exe` | 指定解释器（默认自动探测） |
| `--clean-venv` | 新建干净 venv 并按 requirements.txt 安装 |
| `--pip-index URL` | pip 镜像地址 |
| `--no-auto-install` | 缺 PyInstaller 时不自动安装 |
| `--no-selfcheck` / `--selfcheck-timeout 8` | 关自检 / 自检等待秒数 |
| `--zip-onedir` | 目录版同时打 zip |
| `--pyi-log-level DEBUG\|INFO\|WARN\|ERROR` | PyInstaller 日志级别，默认 `WARN`（排查改 `INFO`） |

**收集规则**
| 参数 | 说明 |
|---|---|
| `--no-collect-all` | 关闭第三方包全量收集（不推荐） |
| `--collect-all-gui` | GUI 框架也全量收集（默认按内置 hook 精简） |
| `--scan-strings off\|dotted\|any` | 字符串动态扫描：`dotted` 仅带点（默认）/ `any` 最大宽松 / `off` 严格 |
| `--engine pyinstaller\|nuitka` | 打包引擎：`pyinstaller`（默认）/ `nuitka`（本机小工具，需要 C 编译器；Nuitka 会自动使用/下载 MinGW64） |
| `--installer` | 打包成功后同时生成纯 Python 一键安装包目录 `<输出>/<名称>-installer/`（安装.bat + install.py + uninstall.py + payload；不改业务代码，保留 data 与现场配置） |
| `--installer-exe` | 打包成功后生成独立图形安装程序 `<输出>/<名称>-Setup.exe`（Tkinter 安装向导 + 内嵌 payload 与 Uninstall.exe，目标机无需 Python） |
| `--installer-script` | 打包成功后生成 PowerShell 选目录安装脚本目录 `<输出>/<名称>-安装/`（纯文本 `安装.bat/install.ps1/卸载.bat/uninstall.ps1/payload\`，目标机无需 Python、无额外 exe 安装壳） |
| `--installer-keep-dirs` | 安装包额外保留目录，逗号分隔（相对于安装目录，如 `uploads,logs,agent/config`；自动包含 `data`/`instance`/外置数据目录） |
| `--installer-keep-files` | 安装包额外保留文件/通配，逗号分隔（如 `_internal/src/config.py,*.ini,data/*.db`；留空用内置规则） |
| `--installer-default-dir` | 安装程序默认安装目录（如 `D:\Apps\my-web`；留空按用户 `%LOCALAPPDATA%\Programs\<名称>`） |
| `--auto-trim` / `--no-auto-trim` | 自动排除未使用的 onnxruntime 可选子模块，默认开 |
| `--hidden-import a,b` | 附加 hidden-import |
| `--exclude-module a,b` | 排除模块 |
| `--extra-collect pkg1,pkg2` | 额外全量收集包 |
| `--hook-dir DIR[,DIR]` | 自定义 hook 目录 |
| `--runtime-hook FILE[,FILE]` | 额外 runtime hook 文件 |
| `--no-recorded` | 本次不使用录制依赖记录 |

**数据与运行时**
| 参数 | 说明 |
|---|---|
| `--data-mode none\|release\|nocopy` | 数据文件处理，默认 none |
| `--config-files a.json,b*.ini` | nocopy 时额外重定向的配置文件 |
| `--redirect-dir data[,dir2]` | 外置数据目录；留空自动识别，`off` 关闭；仅目录版 |
| `--torch-compat` | PyTorch 兼容运行时设置 |
| `--fix-subprocess` / `--no-fix-subprocess` | 窗口程序隐藏子进程黑框，默认开 |

**exe 软件信息**
| 参数 | 说明 |
|---|---|
| `--author 张三` | 作者/单位（CompanyName，并作为默认版权） |
| `--version 1.2.3` | 版本号（FileVersion/ProductVersion） |
| `--release-date 2026-12-20` | 版本日期（默认当天，写 Comments） |
| `--description 说明` | 文件描述 |
| `--copyright © 2026 张三` | 版权 |

### 7.3 常用示例

```bat
:: 普通控制台程序
python src\packer_cli.py build samples\hello_cli

:: Tkinter 窗口程序（无控制台）
python src\packer_cli.py build samples\tk_window --ui windowed

:: 第三方库样例（全量收集 openpyxl）；故意排除可验证自检报缺库
python src\packer_cli.py build samples\third_party
python src\packer_cli.py build samples\third_party --exclude-module openpyxl --name tp_missing

:: 动态导入 + 录制依赖
python src\packer_cli.py record samples\dynamic_pkg
python src\packer_cli.py build samples\dynamic_pkg

:: 数据文件：释放到 exe 同目录 / 无复制+配置重定向
python src\packer_cli.py build samples\rel_data --data-mode release
python src\packer_cli.py build samples\rel_data --data-mode nocopy

:: PyTorch 兼容 / 窗口子进程修复 / 多进程
python src\packer_cli.py build samples\torch_compat --torch-compat
python src\packer_cli.py build samples\win_subproc --ui windowed
python src\packer_cli.py build samples\mp_spawn

:: 复杂库样例（需 matplotlib/opencv-python/openpyxl）
python src\packer_cli.py build samples\complex_libs

:: 写软件信息
python src\packer_cli.py build samples\hello_cli --name hello_meta ^
  --author 张三 --version 1.2.3 --release-date 2026-12-20 ^
  --description "演示工具" --copyright "© 2026 张三"

:: Web 服务（Flask + waitress）：目录版 + 控制台 + 自动外置 data
python src\packer_cli.py build D:\my-web-app ^
  --entry src/serve.py --mode onedir --ui console --name ar_server

:: 漏库时放宽
python src\packer_cli.py build D:\项目 --scan-strings any

:: 额外全量收集 + 自定义 hook + 额外 runtime hook
python src\packer_cli.py build D:\项目 --extra-collect mediapipe --hook-dir D:\hooks --runtime-hook D:\rth.py
```

---

## 8. 打包过程、日志与自检

构建日志固定 6 步（同时写 `<输出目录>\<名称>.build.log`）：

| 步骤 | 内容/日志关注点 |
|---|---|
| 项目/入口/输出/外置数据目录 | 确认入口是否正确（Web 项目应为 `src/serve.py`）；`外置数据目录…` 或 `已启用外置数据目录，忽略…` |
| 步骤 1/6 检查 Python 环境 | 基础解释器与版本、构建目录（英文临时目录）、PyInstaller 版本 |
| 步骤 2/6 扫描项目模块与依赖 | 本地模块数/文件数；`自动排除未使用的可选子模块`（如有）；动态导入警告；`全量收集第三方包：…`（**检查是否多收了奇怪库**）；数据文件处理、PyTorch 兼容、额外选项 |
| 步骤 3/6 调用 PyInstaller 打包 | 第 1 遍；如需 warn 补全会有「调用 PyInstaller（第 2 遍）」及 `warn 补全 N 个确实缺失的模块…`；PyInstaller 警告摘要（按类聚合：可忽略/需关注） |
| 步骤 4/6 输出产物 | 移动或复制到输出目录 |
| 步骤 5/6 冒烟自检 | 启动 exe 检测；见下 |
| 步骤 6/6 完成 | 用时、成功/失败报告 |

**常见日志提示含义**
- `警告：检测到 N 处无法静态确定的动态导入（serve.py:63）`：代码里有变量参数的 `import_module`/`__import__`（如打印依赖版本），若对应包已静态导入/全量收集可忽略；否则用录制依赖或 hidden-import
- `警告：检测到代码引用了资源文件 xxx，但数据文件处理=不处理…`：见第 9 节
- `警告：工程使用了 multiprocessing，但入口文件未调用 freeze_support()`：多进程 spawn 入口需 `if __name__ == "__main__":` 下第一行 `multiprocessing.freeze_support()`（参考 `samples/mp_spawn`）
- `宽松模式（任意词）：…`：当前处于最大放宽档
- `PyInstaller 警告摘要：可忽略 … / 需关注 …`：无害警告聚合（Anaconda 提示、可选子模块、MKL、ctypes 跨平台路径、pycparser 生成表等）；仍单列的“需关注”通常是某个库的可选依赖缺失，一般不影响主功能
- `warn 文件共 N 条缺失模块，过滤跳过：…`：说明补全只过滤掉不可用/弱候选；强需求候选会重打第 2 遍

**自检判定**
- 控制台程序：退出码 0 → 通过；退出码 1 且无崩溃输出 → 记「程序启动后退出（可能是无参数时的正常提示）」；启动期 Python 异常（如 `ModuleNotFoundError`）→ 失败并显示末尾错误
- 窗口程序：运行满超时仍未崩溃 → 通过（提示“已启动并在运行”）；提前退出码非 0 且无崩溃日志 → 失败
- 超时：默认用设定值；单文件按 `max(设定值, 8+0.5×MB)` 自动放宽；目录版不放大
- 服务器类程序自检会在本机端口试启动几秒；若端口被旧服务占用，可能退出码 1，先停旧服务或看日志区分

---

## 9. 数据文件与 Web 服务打包

### 9.1 目标程序怎么读文件，决定用哪种选项

| 程序行为 | 推荐选项 | 启动后行为 |
|---|---|---|
| 用 `sys._MEIPASS`/`__file__` 兼容写法读包内资源 | 不处理 | 只需把资源随项目打包（默认会自动打进包） |

> 目录版重新打包会替换 `_internal` 与 exe，但会**保留** exe 同目录下已有的其他文件/目录（如 `data/`、release 释放的配置）并恢复回来；release 模式升级时也不会覆盖用户已改的配置类文件（json/ini/cfg/conf/yaml/yml/toml）。仍建议部署前备份重要数据库。若数据/文件被占用导致无法移动，构建会在删除原目录前中止并报错，不会静默删除。`--zip-onedir` 生成的 zip 只含新 exe 与 `_internal`，不含 exe 旁保留的 `data/` 等数据。
| 相对路径读配置/模型（`open("config.json")`、`torch.load("x.pth")`）且要写回/放同目录 | **释放到 exe 同目录（release）** | 把非代码资源释放到 exe 旁（按指纹+大小跳过已最新文件），chdir 到 exe 目录；exe 目录不可写时回退 `%LOCALAPPDATA%\PyPacker\data\<名称>` |
| 不想复制资源、只读数据用包内；配置要可写 | **无复制（nocopy）** | chdir 到 `_MEIPASS`；配置/ini/json 等读写重定向到 `%APPDATA%\PyPacker\userdata\<名称>`（首次写从包内复制默认值）；可用「无复制时重定向配置」追加通配 |
| Web 服务把数据库/上传放项目根 `data/`（如网站/后台服务） | 外置数据目录留空自动识别（数据文件处理保持不处理） | 打包时自动排除 `data/`（不把真实数据/密钥打进包）；运行时用目录联接把包内 `data` 指向 **exe 同目录 `data/`**，持久保存 |

> 自动识别的条件较保守：`data/` 或 `instance/` 里要有 `secret.key`/`master.json`、数据库 `.db-wal/.db-journal`，或同时有 `.db` 与 `backup`/`uploads` 子目录；只有样例 `.db` 时不会自动外置（需要时手动填「外置数据目录」）。单文件模式下自动识别只会给警告并忽略外置；显式指定 `--redirect-dir data` 在单文件模式会直接报错。

注意：
- release/nocopy 与「外置数据目录」同时设置时，新版会自动忽略 release/nocopy（日志提示），避免把 `run.bat`/`tools` 等源码脚本释放到 exe 旁
- 单文件模式与「外置数据目录」：自动识别时只给警告并忽略外置（原目录随包携带，写入不持久）；显式指定 `--redirect-dir data` 会明确报错，请改用目录版
- 发布服务器/对外分发的 Web 后端：把原来项目的 `data\` 整个目录拷到 exe 同目录（覆盖首次启动自动建的空库），即可迁移账号/记录

### 9.2 Flask/Waitress 等 Web 后端打包

以 Flask 等 Web 后端为例：

1. GUI 选项目目录（原项目），入口自动/手动选 `src/serve.py`；产物形态选「目录版」（建议同时打 zip）；程序类型选「控制台程序」；数据文件处理选「不处理」；外置数据目录留空（自动识别 `data`）
2. 得到 `dist_packer\<名称>\<名称>.exe` + `_internal\` + `data\`
3. 拷贝到部署目录（普通用户可写，如 `D:\deploy\my-web-app\`），放好旧 `data\`，直接运行 exe（黑窗口显示地址）
4. **改配置不用重打**：`src/` 布局兼容让部署机可直接编辑 `_internal\src\config.py`（端口 `PORT`、共享目录 `SHARE_ROOT`、`SITE_URL` 等），重启 exe 生效
5. 单文件模式对自动识别的外置数据目录只警告并忽略（原目录随包携带），显式 `--redirect-dir data` 才报错；如项目没 `data/` 目录但依赖源码 `tools/*.py` 之类的旧 `run.bat`：**打包后只运行 exe，不要运行被释放/复制的旧 run.bat**

`src/` 布局兼容原理：包内存在 `src/<模块>.py` 时，顶层模块优先从包内源码文件加载（`_prefer_bundled_sources`），使 `Path(__file__).resolve().parent.parent` 仍指向包根，Flask 的模板/静态、`schema.sql`、`config.__file__` mtime 都正常。它只接管**顶层 `.py` 模块**，且会跳过标准库/内置模块名与包根已有同名模块；`src/` 下带 `__init__.py` 的包内模块仍由冻结模块加载。环境变量 `PYPACKER_NO_SRC_PREFERENCE=1` 可关闭。运行时还会把 `src/` 下的非代码资源（如 `src/web`）映射到包根 `_MEIPASS/<同名>`，兼容按 `_MEIPASS/web` 找页面的项目；使用外置数据目录的控制台服务程序自动启用单实例互斥（窗口程序默认不抢占，交给应用自身单实例逻辑唤醒，详见 FAQ Q13.7）。

---

## 10. 运行时钩子与扩展

打包器会给目标 exe 自动注入运行时钩子（模板 `src/runtime_hook_pypacker.py`），功能：
- 窗口程序崩溃/未捕获异常：写 `%LOCALAPPDATA%\PyPacker\crashlogs\`，弹窗显示摘要（设 `PYPACKER_NO_POPUP=1` 不弹窗；`PYPACKER_CRASH_DIR` 可改日志目录）
- 数据文件 release/nocopy 处理；外置数据目录目录联接；src 源码优先加载
- PyTorch 兼容环境变量 + Proactor 策略（勾选时）
- windowed 子进程 `CREATE_NO_WINDOW`（勾选时）
- 外部额外 runtime hook 会排在打包器钩子之后执行

需要给第三方库补数据/二进制/隐藏导入时，用「自定义 hook 目录」放 PyInstaller hook，例如 `hook-myocr.py`：

```python
from PyInstaller.utils.hooks import collect_all
datas, binaries, hiddenimports = collect_all("myocr")
```

`--runtime-hook` 额外钩子文件示例（在业务代码前设置环境变量）：

```python
import os
os.environ.setdefault("MY_LIB_HOME", r"C:\data\mylib")
```

---

## 11. exe 软件信息

在 GUI「软件信息」填写或 CLI 传 `--author/--version/--release-date/--description/--copyright`。写入 Windows 版本资源后：右键 exe →「属性 → 详细信息」可见作者/单位与版本、文件说明、版权、发布日期（在注释里）。

```bat
python src\packer_cli.py build samples\hello_cli --name hello_meta ^
  --author "张三" --version 1.2.3 --release-date 2026-12-20 ^
  --description "示例桌面工具" --copyright "© 2026 张三"
```

命令行 5 个参数全空时不写版本资源（旧行为）；GUI 默认带版本 1.0.0 与当天日期。中文以 ASCII 转义写入资源，不受系统编码影响。

---

## 12. 常见问题 FAQ

**Q1：打包成功但运行缺库 / 报 `ModuleNotFoundError`？**
看日志或 `%LOCALAPPDATA%\PyPacker\crashlogs` 的模块名：先把模块填「附加 hidden-import」；缺数据/二进制用「额外全量收集包」；还不确定就把「字符串动态扫描」改 **任意词（放宽）**；再点「录制依赖」跑一遍；必要时自定义 hook/runtime hook。

**Q2：打包后体积特别大 / 构建特别慢？**
看日志「全量收集第三方包」是否多了不用的库：清理构建 venv（用干净 venv 或项目 venv）、排除模块（如确定不用 torch/matplotlib/tests）、字符串扫描保持 `仅带点（标准）`、勾选「自动裁剪未用可选子模块」、取消「GUI 框架也全量收集」。目录版比单文件启动快也更便于排查。

**Q3：依赖库日志出现 torch，但项目没用到 torch？**
v1.5.2 起已处理：普通字符串（如 `md.version("torch")`）不当依赖；未使用的 onnxruntime 可选子模块自动排除。若确实需要这些子模块：取消「自动裁剪」或 `--no-auto-trim`；「任意词（放宽）」也会自动关闭裁剪。

**Q4：自检失败「窗口程序异常退出（退出码 1）」？**
常见原因：① 按相对路径读配置/模型资源但数据文件处理=不处理 → 改 release/nocopy（新版构建时会预警）；② 程序自身初始化失败（如未找到所需设备/配置而主动 exit(1)）；③ 窗口程序没有任何输出，只能看是否有崩溃日志或临时自己用控制台模式打一次看 print。日志写 `%LOCALAPPDATA%\PyPacker\crashlogs`。

**Q5：自检失败提示「端口已被占用」/启动后退出？**
目标程序若是服务器（Flask/waitress），先停掉正在运行的旧服务；或改输出目录 `_internal\src\config.py` 的端口后重启；或构建时 `--no-selfcheck`。

**Q6：目标程序双击没反应 / 弹窗闪退？**
看 `%LOCALAPPDATA%\PyPacker\crashlogs`；确认入口选对（Web 项目选 `src/serve.py`，不是只创建 Flask app 的 `src/app.py`）；窗口程序看不到 print 输出，排查时可临时用 `--ui console` 打一版。

**Q7：服务器无管理员权限、缺 `vcruntime140_1.dll`、装不了 Python？**
打包产物自带 Python 与 VC 运行库 DLL（`_internal` 下可看到 `vcruntime140.dll`/`vcruntime140_1.dll`/`msvcp140.dll` 等），直接发目录版即可，不再依赖服务器上的 Python 安装或系统 VC 运行库。但 Windows 系统 DLL（kernel32/user32/ws2_32 等）不打包（目标 Windows 自带），外部组件（浏览器/ffmpeg/驱动）仍需单独提供。

**Q8：打包后修改 `_internal/src/config.py` 有用吗？**
`src/` 布局的项目（入口在 `src` 下、顶层导入）有效，因为模块从包内源码加载；其它普通单文件/目录项目里的 `.py` 已被编译进 PYZ，改 `.py` 不生效，需要重打包。

**Q9：离线环境 / 没装 PyInstaller？**
打包器本体零第三方依赖可直接跑，构建目标时需要目标 Python 里装 PyInstaller 6.x；可填「pip 镜像地址」或提前 `pip install "pyinstaller>=6,<8"`；缺的时候默认自动装，不想自动装取消勾选/`--no-auto-install`。

**Q10：程序用了 `multiprocessing` 冻结后反复启动/卡住？**
入口 `if __name__ == "__main__":` 下第一行加 `multiprocessing.freeze_support()`；构建时漏写会给出警告。

**Q11：`run.bat` 报找不到 `tools\freeport.py` / 打包目录里为什么有 run.bat？**
打包后只运行 exe；`run.bat` 是源码启动脚本，旧版 release 模式会把它当普通资源释放到 exe 旁，新版启用外置数据目录后会自动忽略 release，不再释放。端口占用时关掉旧服务或改配置端口即可。

**Q12：录制依赖录完还是缺库？**
录制的只是本次运行实际 import 的模块；把功能都点一遍，必要时换宽松扫描/额外全量收集/hidden-import；ctypes 直接加载的 DLL 与外部数据不会被录制。

**Q13：单文件和目录版怎么选？**
给人双击使用的小工具：单文件方便（首次启动解压慢）；大项目、服务类程序、需要排查问题：**目录版 + zip** 更稳更快；Web 服务必须目录版（外置数据目录）。首次运行 SmartScreen 提示“未知发布者”点仍要运行（无签名）。

**Q13.5：窗口/GUI 程序报 `ImportError: DLL load failed while importing _tkinter: 找不到指定的模块`？**
构建日志里的 PyInstaller 警告会提示缺 `tcl86t.dll`/`tk86t.dll`（之前被误归类为可忽略，现已标为「需关注：关键运行时库缺失」）。v1.6.2 起构建子进程会把所选 Python 的 `Library\bin`（conda 的 tcl/tk DLL 所在）放到 PATH 最前，即使从 PyCharm/精简终端启动也能正确收集；重新打包即可。

**Q13.6：桌面程序报 `找不到界面文件：...\_internal\web\index.html`，但 src/web 明明在？**
程序按 `_MEIPASS/web` 找资源，而 src 布局原先把文件放在 `_MEIPASS/src/web`。v1.6.2 起运行时会把 `_MEIPASS/src/` 下的非代码资源（web、templates、static 等）映射到 `_MEIPASS/<同名>`（目录用联接/复制兜底），不用改项目代码。

**Q13.7：Web 服务第一次能打开，网页端报错/后续闪退？**
常见原因是同一目录重复启动了多个服务实例：端口检查与绑定之间有空档，两个实例同时初始化 SQLite WAL 会报 `database is locked`/`unable to open database file`，后台通知线程也可能报 OperationalError。v1.6.2 起使用外置数据目录的服务程序在启动最早期会获取按 exe 目录命名的单实例互斥体：已有实例时弹出/打印「服务已在运行」并退出，不再抢端口和写库。

**v1.7.5 起**：控制台服务程序（`--ui console`）仍保持上述互斥保护；**窗口程序（`--ui windowed`）不再在入口前抢占互斥体**——这类程序常关闭主窗口后常驻托盘，再次双击图标需要由应用自身的单实例逻辑（如 QLocalServer/自定义 IPC）唤醒已有窗口；若被 PyPacker 入口前弹窗拦截，窗口就永远无法恢复。确实需要窗口程序也强制互斥时，可启动前设置环境变量 `PYPACKER_SERVICE_MUTEX=1`（详见第 13 节）。

**Q14：打包目录/项目路径含中文可以吗？**
可以；构建时自动用英文临时目录（优先 `PYPACKER_WORK` 或输出同盘 `<盘>:\PyPackerWork`，再回退 `%LOCALAPPDATA%\PyPacker\work` / `%TEMP%\PyPackerWork`），避开中文路径构建问题。

---

## 13. 环境变量

| 变量 | 作用 |
|---|---|
| `PYPACKER_PYTHON` | 指定默认 Python 解释器（自动探测时优先） |
| `PYPACKER_WORK` | 指定构建临时目录（英文路径） |
| `PYPACKER_NO_SRC_PREFERENCE=1` | 关闭 `src/` 布局源码优先加载 |
| `PYPACKER_CRASH_DIR` | 覆盖目标 exe 崩溃日志目录 |
| `PYPACKER_NO_POPUP=1` | 窗口程序崩溃时不弹提示框（仍写日志） |
| `PYPACKER_SERVICE_MUTEX=1` | 窗口程序也强制启用外置数据目录的服务单实例互斥（默认不启用；窗口托盘程序需由应用自身唤醒已有窗口） |

打包器状态目录：`%LOCALAPPDATA%\PyPacker\`（`recorded/` 录制记录、`crashlogs/` 崩溃日志、`data/` release 回退数据、`userdata/` nocopy 配置；`%APPDATA%\PyPacker\userdata\<名称>` 用于 nocopy 配置）。

---

## 14. 目录结构

```
PyPacker/
├── README.md                 本文件（完整使用说明）
├── LICENSE                   MIT 许可证
├── requirements.txt          PyInstaller 版本要求
├── run.bat                   双击启动 GUI（源码方式）
├── build_self.bat            把打包器自身打成 dist\PyPacker.exe 与 PyPackerCLI.exe
├── src/
│   ├── packer_core.py        核心：扫描/收集/调 PyInstaller 或 Nuitka/自检/录制（仅标准库）
│   ├── packer_cli.py         命令行（build / record / env / clear-record）
│   ├── packer_gui.py         Tkinter 图形界面
│   ├── packer_installer.py   纯 Python 一键安装包生成（install.py/uninstall.py 模板、payload 收集）
│   ├── packer_setup.py       独立 Setup.exe/Uninstall.exe 生成（Tkinter 向导/卸载器模板 + PyInstaller 冻结）
│   ├── packer_script_installer.py  PowerShell 选目录安装脚本生成（install.ps1/uninstall.ps1/安装.bat 等模板）
│   └── runtime_hook_pypacker.py  注入目标 exe 的运行时钩子模板
├── samples/
│   ├── hello_cli/            控制台最小样例
│   ├── tk_window/            Tkinter 窗口样例
│   ├── dynamic_pkg/          动态导入+资源样例
│   ├── third_party/          openpyxl 第三方库样例
│   ├── rel_data/             数据释放/无复制样例
│   ├── torch_compat/         PyTorch 兼容环境变量样例
│   ├── win_subproc/          窗口程序子进程黑框修复样例
│   ├── mp_spawn/             multiprocessing spawn 样例
│   └── complex_libs/         matplotlib+opencv+openpyxl 复杂库样例
└── verify.md                 逐项验证步骤（含预期输出）
```

---

## 15. 修改指南

| 想改什么 | 打开 | 改哪里 |
|---|---|---|
| 默认单文件还是目录版 | src/packer_gui.py | `var_mode = tk.StringVar(value="onefile")` |
| 自检默认等待秒数 | src/packer_gui.py | `var_timeout = tk.StringVar(value="8")` |
| 全部收集开关默认值 | src/packer_gui.py | `var_collect_all = tk.BooleanVar(value=True)` |
| PyInstaller 版本范围 | src/packer_core.py | `PYINSTALLER_SPEC = "pyinstaller>=6,<8"` |
| 复制项目时跳过的目录 | src/packer_core.py | `SKIP_DIRS` 集合 |
| 自动识别入口的优先级 | src/packer_core.py | `ENTRY_PRIORITY` 元组、`detect_entry()` |
| 哪些导入算窗口程序 | src/packer_core.py | `GUI_IMPORT_ROOTS` 集合 |
| 哪些 GUI 框架默认精简收集 | src/packer_core.py | `GUI_HOOK_TOPS` 集合 |
| 数据释放/重定向的配置文件范围 | src/packer_core.py | `CONFIG_EXTS`、`pick_config_files()` |
| 数据文件指纹（换版本时更新数据） | src/packer_core.py | `data_fingerprint()` |
| 外置数据目录自动识别/重定向 | src/packer_core.py、src/runtime_hook_pypacker.py | `detect_redirect_dirs()`、`_redirect_dirs()` |
| src 布局源码优先加载 | src/runtime_hook_pypacker.py | `_prefer_bundled_sources()`（`PYPACKER_NO_SRC_PREFERENCE=1` 关闭） |
| src 资源映射到包根 / 服务单实例互斥 | src/runtime_hook_pypacker.py | `_expose_src_assets()`、`_acquire_single_instance()` |
| 自动裁剪的可选子模块清单 | src/packer_core.py | `build()` 里 `onnxruntime.transformers/quantization/tools` 判断 |
| 字符串动态扫描严格程度/宽松模式语义 | src/packer_core.py | `BuildConfig.scan_strings`、`loose`、`effective_collect_gui`/`effective_auto_trim` |
| Nuitka 引擎参数/入口前导代码注入 | src/packer_core.py | `_build_nuitka()`、`_nuitka_preamble()`、`_inject_python_preamble()`、`_prepare_nuitka_data()`、`_copy_nuitka_output()` |
| 打包引擎默认值/选项 | src/packer_gui.py、src/packer_cli.py、src/packer_core.py | `var_engine`、`--engine`、`BuildConfig.engine` |
| 安装程序生成/安装脚本模板 | src/packer_installer.py、src/packer_core.py | `make_installer()`、`INSTALL_PY_TEMPLATE`、`UNINSTALL_PY_TEMPLATE`、`BuildConfig.make_installer` |
| 独立 Setup.exe/Uninstall.exe 生成 | src/packer_setup.py、src/packer_core.py | `make_installer_exe()`、`SETUP_EXE_TEMPLATE`、`UNINSTALL_EXE_TEMPLATE`、`BuildConfig.installer_exe` |
| PowerShell 选目录安装脚本 | src/packer_script_installer.py、src/packer_core.py | `make_script_installer()`、`INSTALL_PS1_TEMPLATE`、`UNINSTALL_PS1_TEMPLATE`、`BuildConfig.installer_script` |
| GUI 安装程序勾选/CLI 参数 | src/packer_gui.py、src/packer_cli.py | `var_make_installer`、`var_installer_exe`、`var_installer_script`、`--installer`、`--installer-exe`、`--installer-script`、`--installer-keep-dirs`、`--installer-keep-files`、`--installer-default-dir` |
| warn 补全的过滤规则/上限 | src/packer_core.py | `WEAK_WARN_FLAGS`、`PY2_NAME_RE`、`import_check_many()`、`candidates[:limit]` |
| 自检超时自动放宽公式 | src/packer_core.py | `build()` 里 `eff_timeout = max(...)` |
| 无害警告归类表 | src/packer_core.py | `_summarize_pyi_warnings()` |
| exe 版本信息字段/模板 | src/packer_core.py | `_write_version_file()`、`_version_tuple()` |
| 自定义 hook / 额外 runtime hook / 额外全量收集 | src/packer_core.py | `BuildConfig.hook_dirs`、`extra_runtime_hooks`、`extra_collect` |
| PyTorch 兼容模式设置的环境变量 | src/runtime_hook_pypacker.py | `_apply_torch_compat()` 的 `defaults` |
| 子进程修复行为 | src/runtime_hook_pypacker.py | `_fix_subprocess()` |
| 无复制配置存放位置 | src/runtime_hook_pypacker.py | `_setup_nocopy()` 的 `user_root` |
| 崩溃日志位置/弹窗文案 | src/runtime_hook_pypacker.py | `_crash_dir()`、`_hook()` 里的 `MessageBoxW` 文本 |
| 构建临时目录位置 | src/packer_core.py | `_work_root()`（可用环境变量 `PYPACKER_WORK`） |
| 录制依赖存放位置 | src/packer_core.py | `_state_dir()`（`%LOCALAPPDATA%\PyPacker\recorded`） |

修改后验证：`python -m py_compile src\*.py`，再按 `verify.md` 跑相关样例。

---

## 16. 限制与已知问题

- 需要 Windows；PyInstaller 6.x 不支持交叉编译（Windows 上打 Windows exe）
- 无法解决 CPU 指令集限制（如老 Core 2 Duo 缺 AVX2 导致 onnxruntime/新版 numpy 无法运行）
- 窗口程序（`--ui windowed`）没有控制台，`print/input` 不可见；排查用控制台模式或崩溃日志
- 单文件模式每次启动解压到临时目录（大项目首次启动慢、占用临时空间），且不支持外置数据目录
- 无代码签名证书，首次运行可能出现 SmartScreen “未知发布者”
- 运行时下载/外部安装的组件（模型权重、浏览器、ffmpeg、Java、驱动）不会自动打包
- 录制依赖只能覆盖实际走过的代码路径；ctypes 直接加载 DLL、动态数据与未触发功能不在录制范围
- 「任意词（放宽）」在全文件字符串里匹配已装包名，环境很杂时可能多收包；漏库场景临时用，日常用标准档 + 干净 venv

---

## 17. Nuitka 打包引擎（本机小工具）

v1.6.0 起可在高级选项「打包引擎」选择 **Nuitka（本机小工具，需 C 编译器）**，或 CLI 加 `--engine nuitka`。适合本机制作小工具（纯标准库、Tkinter、少量第三方库），不适合直接迁移 Web 服务/大库项目。

### 17.1 编译器与环境

- Nuitka 需要 C 编译器。在 Windows 上可安装 MSVC Build Tools，或让 Nuitka 自动下载 **WinLibs MinGW64**（缓存位置 `%LOCALAPPDATA%\Nuitka\Nuitka\Cache\downloads\gcc\x86_64\...`）；首次使用 Nuitka 时只要有网会自动下载（`--assume-yes-for-downloads`），离线电脑需提前装 MinGW64 或 MSVC。
- PyPacker 调用 Nuitka 时固定加 `--mingw64`：本机同时存在 MSVC 14.3，但 MSVC 在中文 Windows 默认代码页 936 下编译含中文软件信息的 `build_definitions.h` 会报 `C2001`/`C4819`；MinGW64 没有该问题。
- **Tcl/Tk 隔离**：打包子进程会清除宿主环境变量 `TCL_LIBRARY/TK_LIBRARY/TCLLIBPATH`，Nuitka 走 tk-inter 时还会按所选解释器自动加 `--tcl-library-dir/--tk-library-dir`（指向所选 Python 自带的 `tcl8.6`/`tk8.6` 目录）。否则宿主环境若指向 tcl9.0（例如某些终端/PyCharm 配置），会把 Tcl 9 数据配到 8.6 的 `_tkinter` 上，运行时报 `Tcl wasn't installed properly`。
- Nuitka 自身通过 pip 安装到构建解释器（受「允许自动 pip 安装」控制），要求 `nuitka>=2.4`。

### 17.2 支持/不支持的功能

| 功能 | Nuitka 引擎 |
|---|---|
| 单文件 / 目录版、控制台 / 窗口程序、图标 | 支持 |
| 软件信息（作者/版本/说明/版权） | 支持（写 Windows 版本资源；Nuitka 没有 Comments 日期字段） |
| 项目资源文件（assets 等非 `.py` 文件） | 支持：自动收集并放到 exe 同目录（`__file__` 相对读取可用） |
| 第三方包 / 动态导入 / 附加 hidden-import / 排除模块 / 额外全量收集 | 支持：分别映射为 `--include-package`、`--include-module`、`--nofollow-import-to` |
| Tkinter / PyQt5 / PyQt6 / PySide2 / PySide6 | 自动启用对应 Nuitka 插件（`tk-inter`、`pyqt5` 等） |
| 运行时崩溃日志/弹窗、PyTorch 兼容模式、窗口子进程黑框修复、`multiprocessing` 警告 | 支持：入口注入前导代码实现（与 PyInstaller 钩子等价的核心功能） |
| 字符串动态扫描 / 自动裁剪 / 录制依赖 | 支持：同样参与依赖收集与 `--include-module` 下发 |
| **数据文件处理 release / nocopy** | **不支持**，构建时明确报错；请保持「不处理」，需要时改用 PyInstaller 引擎 |
| **外置数据目录（Web `data/`）** | **不支持**，目录版构建时明确报错（单文件自动识别会警告并忽略外置，原目录随包携带）；网站/数据库服务请用 PyInstaller |
| **PyInstaller hook 目录 / 额外 runtime hook 文件** | **不支持**，构建时明确报错；改用 PyInstaller 或改用 `--hidden-import` |
| 自打包后的 PyPacker 调 Nuitka/PyInstaller | 支持：`runtime_hook_pypacker.py` 以 `.py.txt` 数据副本随 Nuitka 包携带，供 `_hook_template()` 读取 |

### 17.3 实测参考（本机，MinGW64 + ccache 第二次起很快）

| 样例/项目 | 引擎与形态 | 用时 | 体积 | 结果 |
|---|---|---|---|---|
| `samples/hello_cli`（单文件+软件信息） | Nuitka onefile | 约 16 秒 | 3.9 MB | 运行输出正常，自检通过 |
| `samples/tk_window`（窗口） | Nuitka onedir + tk-inter | 约 13 秒 | 21.0 MB | 窗口启动 3 秒退出，自检通过 |
| `samples/dynamic_pkg`（动态导入+资源） | Nuitka onedir | 约 9 秒 | 13.4 MB | 空目录运行读取 `assets/message.txt` 并加载 beta 插件成功 |
| `samples/third_party`（openpyxl） | Nuitka onedir | 约 142 秒 | 96.2 MB | 运行正常；Nuitka 对大第三方库编译慢、体积大，PyInstaller 更合适 |
| PyPacker 命令行自身（`src` 打包） | Nuitka onedir | 约 25 秒 | 33.7 MB | 能继续 `build` 其他样例（PyInstaller 引擎）通过 |
| 含 `data/secret.key` 项目 | Nuitka 目录版 | — | — | 明确报错：Nuitka 引擎不支持外置数据目录 |

### 17.4 命令示例

```bat
:: 小工具单文件（Nuitka）
python src\packer_cli.py build D:\me\tool --engine nuitka --name MyTool --ui windowed

:: 小工具目录版（启动更快）
python src\packer_cli.py build D:\me\tool --engine nuitka --mode onedir --name MyTool

:: 带软件信息
python src\packer_cli.py build samples\hello_cli --engine nuitka --name nk_hello ^
  --author "测试作者" --version 1.2.3 --description "Nuitka演示"

:: 用 Nuitka 打包 PyPacker 命令行自身
python src\packer_cli.py build src --entry packer_cli.py --engine nuitka --mode onedir --name nk_packer
```

### 17.5 什么时候选 Nuitka、什么时候继续 PyInstaller

- **选 Nuitka**：纯标准库/Tkinter 小工具、想更快启动、想避免 PyInstaller 字节码容易被反编译、本机有编译器且不介意首次构建下载/编译
- **继续 PyInstaller**：Web/Flask/大第三方库项目（构建快、hooks 成熟、数据文件与外置数据目录已适配）、没有 C 编译器的电脑

## 18. 网站附带 .py 工具使用教程

打包 Web 服务（Flask 等）时，项目里除了入口 `run.bat`/`src/serve.py` 之外，通常还有一些维护工具，例如 `tools\import_xlsx.py`、`tools\freeport.py`、`adduser.py`、`admin.py`、`src\selftest.py`。这些 `.py` 文件会随项目复制到输出目录的 `_internal\` 下，但网站 exe 的入口固定是 `serve.py`，**不能直接双击这些工具**。v1.6.3 起有两种使用方式。

### 18.1 打包后的目录结构

以目录版（onedir）输出为例：

```
D:\deploy\my-web\
├── my-web.exe                 网站主程序
├── data\                      正式数据（数据库、上传文件、secret.key、备份等）
└── _internal\
    ├── src\                    网站源码与配置（src\config.py 可直接改端口/数据路径）
    ├── tools\                  维护工具（import_xlsx.py、freeport.py 等）
    ├── adduser.py / admin.py    根目录工具脚本
    ├── data -> ..\data         运行时自动创建的目录联接（指向 exe 旁的 data\）
    └── ...                      运行库与资源
```

注意：

- 网站必须用**目录版（onedir）+ 控制台（console）+ PyInstaller 引擎**打包，并且使用 v1.6.3 及以上版本的 PyPacker。单文件（onefile）没有稳定的 `_internal` 目录，Nuitka 引擎不提供本文的运行钩子，窗口（windowed）模式没有控制台输出。
- 部署或移动目录后，**先正常启动一次网站 exe**，让它初始化 `data\` 并创建 `_internal\data` 目录联接；之后工具读写的才是 exe 旁的正式数据。
- 迁移已有数据时：先关闭网站，把原项目的 `data\` 整个复制到 exe 同目录，再启动一次 exe 验证，最后跑工具。

### 18.2 方式一：用网站 exe 内置 Python 运行（推荐，目标机不需要装 Python）

命令格式：

```bat
<网站 exe 的路径> --pypacker-run-py <工具脚本路径> [工具参数...]
```

推荐先进入输出目录的 `_internal` 文件夹（这个目录等价于源码项目的根目录，`tools\...`、`src\...` 等相对路径都能原样使用）：

```bat
cd /d D:\deploy\my-web\_internal

:: 1) 先看帮助
..\my-web.exe --pypacker-run-py tools\import_xlsx.py --help

:: 2) 只读/试运行（强烈建议先 dry-run）
..\my-web.exe --pypacker-run-py tools\import_xlsx.py ^
  --file D:\data\demo.xlsx --map tools\import_map.json --dry-run

:: 3) 确认真没问题后再真正执行
..\my-web.exe --pypacker-run-py tools\import_xlsx.py ^
  --file D:\data\demo.xlsx --map tools\import_map.json

:: 根目录工具（脚本在 _internal 下）
..\my-web.exe --pypacker-run-py adduser.py --list
..\my-web.exe --pypacker-run-py admin.py stats

:: 仅查看端口占用、不杀进程
..\my-web.exe --pypacker-run-py tools\freeport.py --no-kill
```

说明：

- `--pypacker-run-py` 会把后面的参数原样交给工具脚本，脚本里的 `if __name__ == "__main__":`、`argparse`、退出码都与 `python tools\xxx.py ...` 一致
- 脚本路径可以是相对路径（在当前目录、`_internal`、`_internal\src` 中查找）或绝对路径；找不到时会提示「找不到脚本」
- 运行环境：使用网站 exe 已收集的 Python 和第三方库（如 openpyxl、werkzeug、Flask 等），所以目标机**不用安装 Python**；工具的依赖在打包网站时会被一起扫描收集
- 数据目录：运行时钩子已经先把 `_internal\data` 联接指向 exe 旁的 `data\`，工具里的 `config.BASE_DIR / "data"` 会落到正式数据；工具改的是线上库
- 修改 `_internal\src\config.py`（如数据库路径、端口）对工具同样生效，不用重打网站
- 建议在**停止网站服务**时做批量写入类工具（导入、清空、重建、vacuum 等）；先 `--dry-run`/备份 `data\` 再操作。`seed_demo` 这类会删库重建的工具不要在有正式数据的目录上跑
- 把整个输出目录复制到新位置/新电脑时，`_internal\data` 联接可能还指向旧路径：**在新位置启动一次网站 exe** 即可自动按新路径重建联接

### 18.3 方式二：目标机有 Python 时直接运行

如果部署机器已经装了对应 Python 3.12 和 `requirements.txt` 里的依赖，也可以传统方式运行（效果一样）：

```bat
cd /d D:\deploy\my-web\_internal
python tools\import_xlsx.py --help
python adduser.py --list
```

同样要先启动过一次网站 exe 让 `_internal\data` 联接存在；工具使用的也是 `_internal` 下的源码与配置。

### 18.4 常见问题排查

| 现象 | 原因/处理 |
|---|---|
| 提示「找不到脚本」 | 确认在 `_internal` 目录下执行，路径写 `tools\xxx.py`；或直接传脚本绝对路径 |
| 提示 `ModuleNotFoundError` | 工具导入了打包时未收集的库：先在源码环境跑通该工具，再在打包器里用「额外全量收集包」/`--extra-collect` 加上对应包后重打网站 |
| `unable to open database file` / `no such table` | 网站还没正常启动过一次（`data\` 或数据库未初始化），或 `_internal\data` 联接未创建；先启动一次网站 exe；确认 exe 目录可写 |
| 运行后没有任何输出/窗口一闪而过 | 网站 exe 是窗口（windowed）模式；请用「控制台」模式重新打包，或单独打一个控制台 exe |
| 工具改的数据不对 | 检查执行目录是否为 `_internal`、`_internal\src\config.py` 的路径配置，以及 `_internal\data` 联接指向；确保不是拿源码目录里的一份旧数据在跑 |
| 工具执行报错退出 | 控制台会显示完整 traceback，同时崩溃日志在 `%LOCALAPPDATA%\PyPacker\crashlogs`；按提示修复或加依赖后重打 |
| 端口被占用导致工具/网站起不来 | 先关掉旧的 `my-web.exe` 窗口，或用 `--pypacker-run-py tools\freeport.py` 查看/清理端口占用 |

### 18.5 限制

- 仅 PyInstaller 引擎支持 `--pypacker-run-py`；Nuitka 引擎不支持
- 工具脚本必须在打包时被带进 `_internal`（项目目录里的 `.py` 一般都会随项目复制；如果是运行时临时生成在别处的脚本，请用绝对路径并把依赖装好）
- 工具自身启动的外部程序（PowerShell 脚本、浏览器、共享盘等）仍需目标机具备对应组件
- 不推荐把每个工具分别打成独立 exe：每个都会重复携带整套依赖，且各自的数据目录容易指错；优先使用本节的 `--pypacker-run-py` 方式

## 19. 一键安装程序（纯 Python 版）

v1.7.0 起，PyPacker 可以在正常打包成功后**额外生成一个纯 Python 的一键安装包目录**：不用改业务代码、不需要 Inno Setup 等第三方工具；安装器只负责复制程序文件、建快捷方式、注册卸载项，并保证升级不覆盖数据与现场配置。

### 19.1 如何生成

- GUI：在「产物形态」一行勾选 **同时生成安装程序**，正常点「开始打包」
- CLI：加 `--installer`
  ```bat
  :: Web 服务：目录版 + 控制台
  python src\packer_cli.py build D:\你的网站 --entry src\serve.py --mode onedir --ui console --name my-web --installer

  :: 单文件小工具也可以
  python src\packer_cli.py build D:\你的工具 --name my-tool --installer
  ```
- 打包日志/报告会多出一行：`安装程序：<输出目录>\<名称>-installer\`
- PyInstaller（单文件/目录版）与 Nuitka（单文件/目录版）产物都支持；自检失败的构建不会生成安装程序（日志会写「自检未通过，跳过安装程序生成」）。
- 安装包生成失败会让本次构建失败并给出原因（不会留下半成品安装目录）。

### 19.2 安装包目录结构

生成在打包输出目录下：`<输出目录>\<名称>-installer\`

```
<名称>-installer\
├── 安装.bat              双击一键安装（调用 install.py）
├── install.py            安装/覆盖升级脚本（仅标准库）
├── uninstall.py          卸载脚本（仅标准库）
├── uninstall.bat         手动卸载入口
├── 使用说明.txt          给使用者看的简要说明
├── .pypacker_installer   安装包标记（用于判断可安全重生成）
└── payload\              程序本体（从本次干净构建产物复制，不含运行期 data）
```

- **payload 不包含运行期数据**：
  - PyInstaller 目录版只收 `exe + _internal`，且跳过 `_internal\data` 等目录联接/符号链接（外置数据目录不会被打进安装包）；
  - 单文件版只收 exe；
  - Nuitka 目录版取干净构建目录并跳过日志/缓存/链接与外部数据目录。

### 19.3 使用安装程序（安装 / 升级 / 卸载）

把整个 `<名称>-installer\` 文件夹复制到目标电脑，双击 **`安装.bat`** 即可：

```bat
:: 默认安装到 %LOCALAPPDATA%\Programs\<名称>（普通用户可写，不需要管理员）
安装.bat

:: 服务器/自定义目录（建议可写目录，如 D:\Apps\my-web）
安装.bat --dir D:\Apps\my-web

:: 升级前备份已有数据目录（在安装目录旁生成 <名称>-data-backup-<时间>.zip）
安装.bat --dir D:\Apps\my-web --backup-data

:: 其他可选参数
安装.bat --no-shortcut --no-launch --no-kill

:: 目标目录非空但不是已有安装时（谨慎）
安装.bat --dir D:\Apps\my-web --force-dir
```

安装器做的事：

1. 升级时检测到旧程序在运行会尝试关闭（`--no-kill` 可禁止）；
2. 复制 payload 到安装目录；已存在的 `data\` 等运行数据目录不会覆盖；
3. 保护现场配置：已有 `_internal\src\config.py`（或 exe 旁 `config.*`、`*.db`、`*.key` 等配置/数据文件）不覆盖；若新默认值不同，另存为 `xxx.new` 供对比合并；
4. 创建开始菜单快捷方式、桌面快捷方式、卸载快捷方式；
5. 在 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\<AppId>` 注册卸载项（Windows「设置 → 应用」可见）；
6. 写 `.pypacker_install.json` 安装清单；默认安装完成后启动程序（`--no-launch` 可关闭）。

卸载：

- 在 Windows「设置 → 应用」中卸载，或运行**安装目录**下的 `uninstall.bat` / `python uninstall.py`；
  （卸载脚本会校验 `.pypacker_install.json` 与安装目录，**在安装包目录直接运行会被拒绝**，不会误删安装包或他人的快捷方式/卸载项）
- **默认保留 `data\`（以及现场配置）**，只删除程序文件、自己创建的快捷方式、注册表项；
- 加 `--purge-data` 会连同数据目录、现场配置、运行时目录联接（junction/symlink）一起删除；
- 若安装目录里还有无法归类的未知文件，`--purge-data` 默认保留并提示，卸载脚本与清单也保留；确认后在同一目录运行 `python uninstall.py --purge-data --force-purge` 强制清除（谨慎使用）。

### 19.4 安装包可配置参数（保留目录 / 保留文件 / 默认安装目录）

v1.7.1 起安装包生成支持自定义保护规则；GUI 在「产物形态」旁点 **安装选项…** 弹窗填写三个字段，CLI 对应：

| 参数 | GUI 字段 | 作用 | 示例 |
|---|---|---|---|
| `--installer-keep-dirs` | 安装保留目录 | **额外**保留目录，逗号分隔；相对安装目录，支持子目录；自动包含 `data`、`instance` 与外置数据目录；不会打进 payload、升级不覆盖、`--backup-data` 会备份、卸载默认保留、`--purge-data` 才删除 | `uploads,logs,config/cache` |
| `--installer-keep-files` | 安装保留文件 | **额外**保留文件/通配，逗号分隔；相对路径，支持 `* ? []`；已存在不覆盖（新默认另存 `*.new`）；卸载默认保留、`--purge-data` 才删除；内置规则仍生效 | `_internal/assets/message.txt,*.secret,data/*.db` |
| `--installer-default-dir` | 安装默认目录 | 安装程序默认安装路径；支持 `%LOCALAPPDATA%` 等环境变量与 `~`；留空使用 `%LOCALAPPDATA%\Programs\<名称>` | `D:\Apps\my-web` |

```bat
python src\packer_cli.py build D:\你的项目 --mode onedir --ui console --name my-web ^
  --installer ^
  --installer-keep-dirs "uploads,logs,config/cache" ^
  --installer-keep-files "_internal\assets\message.txt,*.secret,data\*.db" ^
  --installer-default-dir "D:\Apps\my-web"
```

- 匹配规则：保留目录按目录前缀匹配（不区分大小写；`config` 匹配 `config/...`，`config/cache` 只匹配该子目录）；保留文件按相对路径/通配匹配
- 校验：保留目录/文件会做路径归一化（`./foo` → `foo`），不能是 `.`、绝对路径、含 `..`，不能是/匹配整个 `_internal`；默认安装目录必须是绝对路径（纯 Python 安装包与 Setup.exe 支持 `%LOCALAPPDATA%` 等环境变量与 `~`，引号会去掉；PowerShell 脚本模式请填绝对路径），留空按用户；`--installer` 时在打包开始前校验，`--installer-exe`/`--installer-script` 独立使用时在生成阶段校验，不合法会失败并提示
- 不要安装到磁盘根目录（如 `D:\`）或系统目录（`Windows`/`Program Files`）：磁盘根目录在卸载递归清理时风险很大；PowerShell 脚本的文件夹对话框会自动在所选位置下创建 `<名称>` 子目录，建议选 `D:\Apps` 这类父目录
- 安装目录保护：不能是安装包目录本身/子目录/上级目录；目标目录非空且不是已有安装（无清单）时会拒绝安装，确认无误可加 `--force-dir`；安装到已有安装则按升级保留数据/配置
- 自动/内置保护仍生效：即使不填，`data`、`instance`、外置数据目录默认保留；`_internal\src\config.py` 以及 exe 旁 `config.*` / `*.db` / `*.sqlite` / `*.key` 等默认保留
- 保留目录只影响安装/升级/卸载时的文件处理，不会改变程序代码；需要读写这些目录的业务逻辑照旧

### 19.5 数据与配置保护规则

| 场景 | 行为 |
|---|---|
| 外置数据目录（如 `data\`） | 不打进 payload；安装/升级不触碰已有 `data\`；卸载默认保留，`--purge-data` 才删 |
| 现场改过 `_internal\src\config.py` | 升级时保留原文件，新版本默认配置另存为 `config.py.new` |
| exe 旁 `config.ini`、`*.json`、`*.db`、`secret.key` 等 | 规则同上：已有文件保留，新的默认值另存 `*.new` |
| 升级前想留一份数据快照 | `安装.bat --backup-data`（备份到安装目录父目录的 `<名称>-data-backup-<时间>.zip`） |
| 卸载默认 | 删除程序文件/自己创建的快捷方式/卸载项，保留 `data\` 与现场配置；本轮记录的 `.new` 备份文件一并清理 |
| 卸载加 `--purge-data` | 删除数据目录、现场配置、运行时联接与可归类文件；未知文件默认保留并提示，加 `--force-purge` 才一并删除，删除干净后安装目录与卸载脚本自清 |

> 说明：`payload` 来自本次干净构建，安装/升级只覆盖程序文件；即使误操作，也可先用 `--backup-data` 留备份。

### 19.6 Web 服务示例（含附带 .py 工具）

```bat
:: 1. 打 Web 服务 + 安装包
python src\packer_cli.py build D:\你的网站 --entry src\serve.py --mode onedir --ui console --name my-web --installer

:: 2. 把 <输出>\my-web-installer 复制到服务器，双击安装（或指定可写目录）
安装.bat --dir D:\Apps\my-web

:: 3. 需要迁移旧数据：关闭程序后把旧 data\ 复制到 D:\Apps\my-web\data\
:: 4. 启动一次程序；之后附带 .py 工具按第 18 节方式运行：
cd /d D:\Apps\my-web\_internal
..\my-web.exe --pypacker-run-py tools\my_tool.py --help
```

### 19.7 注意与限制

- 安装器（`install.py`/`uninstall.py`）需要目标机有 **Python 3.12**（`python` 命令可用）；被安装的程序本身仍是独立 exe，运行不依赖目标机 Python。
- 默认按用户安装到 `%LOCALAPPDATA%\Programs\<名称>`；如果装到 `Program Files` 等只读目录，普通用户运行时写 `data\` 会失败，请装到可写目录或给数据目录授权。
- 快捷方式依赖 Windows 自带 PowerShell；创建失败会提示但不影响程序文件安装。
- 升级时若新版本给 `_internal\src\config.py` 增加了新配置项，需要手动对比 `config.py.new` 合并。
- 安装包目录会额外占用一份程序体积（payload）；可直接把安装包文件夹压缩后传递。若以后需要单文件 `Setup.exe`，可再用 Inno Setup 或把 `install.py` 冻结为 exe（本功能不强制）。
- Nuitka 引擎也支持生成安装包，但 Nuitka 本身不支持外置数据目录/数据文件处理，Web 类项目请用 PyInstaller。
- `--force-dir` 只用于确认目标目录可安全使用；`--force-purge` 会删除安装目录内无法归类的文件，务必确认目录没有其他程序文件。
- `uninstall.py` 只在安装目录（存在 `.pypacker_install.json` 且记录路径一致）生效；在安装包目录或复制到别处直接运行会被拒绝。

## 20. 独立安装程序 Setup.exe（目标机无需 Python）

v1.8.0 起，PyPacker 可以把安装向导和卸载器也用本机的 Python+PyInstaller 冻成单个 exe，适合**只分发文本代码、目标机没有 Python** 的场景：整个过程不需要 Inno Setup/NSIS 等外部安装工具，分发的仍是纯文本源码；`Setup.exe` 在打包机上生成。

### 20.1 生成方式

- GUI：点「产物形态」旁 **安装选项…**，勾选 **同时生成独立安装程序 Setup.exe（目标机无需 Python）**，然后正常打包
- CLI：加 `--installer-exe`
  ```bat
  python src\packer_cli.py build D:\你的网站 --entry src\serve.py --mode onedir --ui console --name my-web --installer-exe
  ```
- 可同时加 `--installer`（同时生成纯 Python 安装包目录）与 `--installer-keep-dirs / --installer-keep-files / --installer-default-dir`（保护规则对 Setup.exe 同样生效）
- 输出：`<输出目录>\<名称>-Setup.exe` 单个文件；报告里显示「独立安装程序：…」
- 构建机要求：所选 Python 有 Tkinter 与 PyInstaller（PyInstaller 现有逻辑会确保/从 pip 镜像安装；Nuitka 引擎下也会额外确保 PyInstaller 用于冻结安装器）；目标机不需要任何 Python 环境
- 构建会额外花约 10~30 秒（先冻结 `Uninstall.exe`，再把 `payload.zip` 与它一起冻结进 `Setup.exe`）

### 20.2 安装向导（双击 Setup.exe）

- 欢迎/应用名/版本显示
- **安装目录**：默认 `%LOCALAPPDATA%\Programs\<名称>` 或打包时配置的默认目录；可输入或点「浏览…」选择任意文件夹；检测到已有安装会带出上次安装目录（读 HKCU 卸载项）并提示升级保留数据
- 选项：创建开始菜单和桌面快捷方式、安装完成后启动程序、升级前备份已有数据目录
- 进度条 + 当前文件状态（后台线程复制，不卡界面）
- 完成页：启动程序 / 打开安装目录 / 完成
- 目标目录保护：不能是 Setup.exe 所在目录或其上级；目标目录已有其他应用或非空且不是已有安装时弹窗二次确认；取消则不改动
- 数据/配置保护规则与第 19 节一致：payload 不含 `data\`；已有 `_internal\src\config.py`、exe 旁配置/数据库/密钥等保留，新默认另存 `.new`；`--installer-keep-dirs/keep-files` 参数同样生效
- 安装后目录包含：应用 exe、`_internal\`、`data\`（如已有则保留）、`uninstall.exe`、`.pypacker_install.json`；快捷方式与 HKCU 卸载项（UninstallString 指向 `uninstall.exe`）

### 20.3 卸载程序 Uninstall.exe

- 独立 exe，随安装写入安装目录，**不需要 Python**；Windows「设置 → 应用」卸载项直接指向它
- 窗口显示应用名/版本/安装路径；默认**保留** `data\` 与现场配置，只删程序文件、自己创建的快捷方式、HKCU 卸载项
- 可勾选「同时删除数据目录与现场配置（不可恢复）」；有无法归类的未知文件时保留并提示，可运行 `uninstall.exe --silent --purge-data --force-purge` 强制清除
- 校验安装清单存在且 `install_dir` 一致，防止在错误目录运行；运行中的 exe 会先尝试关闭，自身删除通过退出后延时命令完成

### 20.4 静默/命令行模式（便于测试与批量部署）

```bat
:: 静默安装（不打开窗口）
my-web-Setup.exe --silent --dir D:\Apps\my-web --no-shortcut --no-launch

:: 升级并备份数据
my-web-Setup.exe --silent --dir D:\Apps\my-web --backup-data --no-launch

:: 允许安装到非空/其他应用目录（谨慎）
my-web-Setup.exe --silent --dir D:\Apps\my-web --force-dir --no-launch

:: 静默卸载
D:\Apps\my-web\uninstall.exe --silent

:: 静默卸载并删除数据（未知文件需加 --force-purge）
D:\Apps\my-web\uninstall.exe --silent --purge-data --force-purge
```

Setup.exe 命令行参数：`--silent`、`--dir <目录>`、`--no-shortcut`、`--no-launch`、`--backup-data`、`--force-dir`；传入 `--dir` 或 `--silent` 时按命令行模式执行，无参数时打开图形向导。

### 20.5 注意与限制

- 仅支持 Windows；Setup.exe 与 Uninstall.exe 由 PyInstaller onefile 冻结，首次启动会先解压自身到临时目录（约几秒），体积 = Tkinter 运行时 + 压缩后的 payload（通常比应用目录小，如 23.7MB 目录应用约 32MB Setup.exe）
- 构建机需要 Tkinter（标准 Python 3.12 自带）和 PyInstaller；目标机不需要 Python，也不需要管理员权限（默认按用户安装到可写目录）
- 安装目录选到只读位置（如 `Program Files`）时普通用户运行可能写不了 `data\`，请装到可写目录或给数据目录授权
- 应用为窗口程序时安装完成后自动启动不带控制台；控制台服务程序会新开控制台窗口
- 卸载默认保留数据与现场配置；彻底删除请勾选删除数据或 `--silent --purge-data`（未知文件加 `--force-purge`）
- 第 19 节的纯 Python 安装包目录仍保留；推荐无 Python 目标机用本节 Setup.exe

## 21. PowerShell 选目录安装脚本（纯文本，推荐低误报）

v1.9.0 起新增的轻量安装方式：**只需要让用户在文件夹窗口里选安装目录**，不需要 Setup.exe/Tkinter 安装向导，也不额外生成任何 exe 安装壳。全部安装/卸载逻辑是 Windows 自带的 PowerShell 文本脚本，目标机不需要 Python，安全软件不会把“安装器 exe 壳”当可疑自解压程序（仍取决于安全软件对 PowerShell 脚本的策略）。

### 21.1 生成方式

- GUI：点「产物形态」旁 **安装选项…**，勾选 **同时生成 PowerShell 选目录安装脚本（纯文本，推荐低误报）**
- CLI：加 `--installer-script`
  ```bat
  python src\packer_cli.py build D:\你的项目 --mode onedir --ui console --name my-web --installer-script
  ```
- 可同时使用 `--installer-keep-dirs / --installer-keep-files / --installer-default-dir`（保留规则同样生效）
- 输出：`<输出目录>\<名称>-安装\`
  ```
  <名称>-安装\
  ├── 安装.bat          双击打开文件夹选择框并安装
  ├── install.ps1       PowerShell 安装脚本（UTF-8 BOM，兼容 Windows PowerShell 5.1）
  ├── 卸载.bat          双击卸载
  ├── uninstall.ps1     PowerShell 卸载脚本
  ├── 使用说明.txt
  └── payload\          应用 exe + _internal（不含 data）
  ```
- 生成很快（只复制 payload + 写文本脚本），不调用 PyInstaller；代码包里仍是纯文本源码。

### 21.2 使用

双击 `安装.bat`：

1. 弹出 Windows 标准文件夹选择框（`FolderBrowserDialog`），选择**安装位置（父文件夹）**；默认定位到默认/上次安装目录的上一级
2. 程序自动安装到所选目录下的 `<名称>` 子文件夹：例如选 `D:\` → 安装到 `D:\<名称>`；选 `D:\Apps` → 安装到 `D:\Apps\<名称>`；如果所选目录本身就是已有同应用安装目录（含同应用清单）或目录名已经是 `<名称>`，则直接安装/升级到该目录
3. 选定后复制 `payload` 到目标目录：
   - 已有 `data\` 等保留目录不覆盖；已有 `_internal\src\config.py`、exe 旁配置/数据库/密钥等保留，新默认另存 `.new`
   - 写入 `.pypacker_install.json`
   - 创建开始菜单/桌面快捷方式（默认创建，可用 `-NoShortcut` 关闭）和 HKCU 卸载项（UninstallString 调用 PowerShell 卸载脚本）
   - 完成后可自动启动程序（可用 `-NoLaunch` 关闭）
4. 升级：再次运行新版 `安装.bat` 选择同一安装位置即可，自动按升级保留数据/配置；参数 `-BackupData` 可在升级前备份数据目录

支持命令行参数（便于测试/静默部署）：

```bat
安装.bat -Dir "D:\Apps\my-web" -NoShortcut -NoLaunch
安装.bat -Dir "D:\Apps\my-web" -BackupData -NoLaunch

:: 等价直接调 PowerShell：
powershell -NoProfile -STA -ExecutionPolicy Bypass -File install.ps1 -Dir "D:\Apps\my-web" -NoShortcut -NoLaunch
```

卸载：

```bat
:: 双击 卸载.bat（弹窗默认按钮是「是：保留 data 数据目录与现场配置」；只有明确选「否」或传 -PurgeData 才删数据；取消=退出）
:: 静默：
powershell -NoProfile -STA -ExecutionPolicy Bypass -File uninstall.ps1 -Silent
powershell -NoProfile -STA -ExecutionPolicy Bypass -File uninstall.ps1 -Silent -PurgeData
powershell -NoProfile -STA -ExecutionPolicy Bypass -File uninstall.ps1 -Silent -PurgeData -ForcePurge
```

- 默认保留 `data\` 与现场配置；卸载默认删除程序文件、快捷方式、HKCU 卸载项与卸载脚本（脚本自身尽量清理）；安装清单里若出现保留目录内文件默认也会跳过
- 默认卸载（保留数据）会在删除程序文件后清理 `_internal` 等空子目录，只保留 `data\` 与保留配置/保留文件所在目录，不留空的程序目录树
- 有无法归类的未知文件时保留并提示，`-ForcePurge` 才强删
- 不自动 `taskkill` 正在运行的程序：检测到程序在运行会提示先关闭，避免可疑行为
- 卸载失败或提示程序正在运行时退出码为 1，`卸载.bat`/`uninstall.ps1` 会保留，关闭程序后可重试；只有卸载成功（退出码 0）`卸载.bat` 才自删并尝试移除空目录

### 21.3 注意与限制

- 目标机需要 Windows PowerShell 5.1（Win10/11、Server 2016 自带）；如果安全策略禁止执行 PowerShell 脚本（如禁止 `-ExecutionPolicy Bypass`、脚本审计拦截），需要 IT 放行，或退化为纯 `.bat` 手动输入目录
- 脚本是纯文本、无 exe 壳，通常比 PyInstaller Setup.exe 误报低；但仍建议先用 hello 样例在安全软件上测试一次
- 不需要管理员权限；默认安装到可写目录；`.bat` 会 `chcp 65001`，`.ps1` 带 UTF-8 BOM 以兼容 PowerShell 5.1 中文
- 与第 19/20 节可组合生成（同一输出目录下分别生成 `-installer\`、`-Setup.exe`、`-安装\`）
- 推荐无 Python 目标机优先用本节方式；需要单个 Setup.exe 安装向导时再用第 20 节
- 默认目录建议填绝对路径（PowerShell 脚本模式暂不展开 `%LOCALAPPDATA%`/`~`）
- PowerShell 5.1 的 `Get-ChildItem -Recurse` 与 `Compress-Archive` 不支持超过 260 字符的长路径；项目数据含深层附件路径时，安装/备份可能失败（安装失败会报错退出，备份失败会打印警告但不影响安装），需要长路径支持请用第 19 节纯 Python 安装包或第 20 节 Setup.exe
- `-BackupData` 使用 `Compress-Archive`，数据目录超过 2GB 或含极深路径时可能失败，建议重要数据手动备份
- 用 `-Dir` 指定精确安装目录时不要填磁盘根目录（`D:\`）或系统目录；卸载会按清单/保留规则清理安装目录内文件
- 升级时保留的大文件（如 `.db` 数据库）若与新默认不同，会整文件比较并另存 `*.new`，请预留磁盘空间

