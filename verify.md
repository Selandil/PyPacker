# 验证步骤（Windows）

以下命令在仓库根目录执行，Python 3.12，已装 PyInstaller 6.x（`pip install "pyinstaller>=6,<8"`）。

## 1. 基本样例

```bat
python src\packer_cli.py env samples\hello_cli
python src\packer_cli.py build samples\hello_cli --name hello_cli
dist_packer\hello_cli.exe
```

预期：打包成功、自检通过；exe 输出问候语。

## 2. 窗口程序

```bat
python src\packer_cli.py build samples\tk_window --ui windowed --name tk_demo
```

预期：生成窗口版 exe，自检通过。

## 3. 动态导入 + 资源文件

```bat
python src\packer_cli.py build samples\dynamic_pkg --name dyn_demo
```

预期：exe 同目录/单文件内资源可用，运行输出读取 `assets/message.txt` 与 `beta` 插件内容。

## 4. 第三方库与缺库自检

```bat
python src\packer_cli.py build samples\third_party --name tp_demo
python src\packer_cli.py build samples\third_party --name tp_neg --exclude-module openpyxl
```

预期：第一个成功运行；第二个自检失败并提示缺 `openpyxl`。

## 5. Nuitka 引擎（可选，需要 C 编译器）

```bat
python src\packer_cli.py build samples\hello_cli --engine nuitka --name nk_hello
python src\packer_cli.py build samples\dynamic_pkg --engine nuitka --mode onedir --name nk_dyn
```

预期：首次运行 Nuitka 自动下载 MinGW64（或使用已装 MSVC）；两个样例均构建并自检通过。Nuitka 不支持数据文件处理 release/nocopy 与外置数据目录，Web 服务请用 PyInstaller。

## 6. 自打包

```bat
build_self.bat
```

预期：`dist\PyPacker.exe`（GUI）与 `dist\PyPackerCLI.exe` 生成；可用它们继续打包样例。

## 7. 打包后运行 .py 工具（v1.6.3）

```bat
python src\packer_cli.py build samples\dynamic_pkg --mode onedir --ui console --name dyn_demo
cd dist_packer\dyn_demo\_internal
..\dyn_demo.exe --pypacker-run-py main.py
```

预期：与直接运行 exe 一样输出资源文件内容与 `beta` 插件内容；不存在的脚本会提示「找不到脚本」。

## 8. 安装程序自定义参数（v1.7.1）

```bat
python src\packer_cli.py build samples\dynamic_pkg --mode onedir --ui console --name cfgapp ^
  --output <临时目录>\out --installer ^
  --installer-keep-dirs "uploads,config/cache" ^
  --installer-keep-files "_internal/assets/message.txt,*.secret" ^
  --installer-default-dir "<临时目录>\default_app"
```

预期：生成的 `install.py` 中 `KEEP_DIRS=['config/cache','data','instance','uploads']`、`EXTRA_KEEP_FILES=['_internal/assets/message.txt','*.secret']`、`DEFAULT_INSTALL_DIR` 为指定目录；不带 `--dir` 安装到默认目录；升级保留 `uploads`、`config/cache`、`data` 与修改过的 `message.txt` 并生成 `message.txt.new`；`--backup-data` zip 含三个目录；卸载默认保留、`--purge-data` 全清；`--installer-keep-dirs "../evil"` 构建失败并提示相对路径限制。

## 9. 安装/卸载安全边界（v1.7.2）

1. 在安装包目录（`<名称>-installer`）直接运行 `python uninstall.py` / `python uninstall.py --purge-data`：应退出码 1，提示缺少 `.pypacker_install.json`，安装包 payload 完好
2. 安装到安装包目录的上级目录，或安装到含其他文件的非空目录：应被拒绝并保留原文件（确认后可用 `--force-dir`）
3. 安装后创建 `data` 与 `_internal/data` 目录联接，运行 `uninstall.py --purge-data`：联接与数据目录均被清理、无残留；若安装目录含未知文件，默认保留并提示，再运行 `uninstall.py --purge-data --force-purge` 后完全清空
4. `--installer-keep-dirs "../evil"`、`--installer-keep-dirs "./"`、`--installer-default-dir "relative\path"` 应在步骤 1 之前构建失败；只传 `--installer-*` 但未加 `--installer` 时打印提示且不生成安装程序
5. GUI：点「安装选项…」弹窗可见三个字段并正确写入 BuildConfig

## 10. 复查收尾（v1.7.3）

- `--installer-keep-files "_internal/*"` 在步骤 1 前失败
- 同目录已有其他应用清单（app 名不同）时安装被拒绝；`--force-dir` 可覆盖
- 安装目录放未知 `backup.db` 并建指向外部目录的 junction：`--purge-data` 保留未知文件与外目标文件、移除联接并保留卸载脚本；再 `--purge-data --force-purge` 清空目录且外部目标完好
- 只读文件导致默认卸载失败时保留卸载脚本/清单，去除只读后可重试成功

## 11. 长路径与外置数据识别（v1.7.4）

- `data/` 含 `backups`/`attachments` 且顶层有 json 时，`detect_redirect_dirs` 识别为外置数据目录
- 含 154 字符相对路径附件的 `_internal` 复制到 361 字符目标路径成功（Windows `\\?\` 长路径）
- 安装包 payload 复制与 `install.py` 安装复制支持长路径，失败提示包含具体相对路径

## 12. 窗口程序单实例互斥例外（v1.7.5）

1. v1.7.5 打包带外置 `data/` 的窗口程序（目录版 + `--ui windowed`）且应用自身有单实例唤醒逻辑：关闭主窗口到托盘后再次启动，第二进程快速退出码 0、无标题 `PyPacker` 弹窗、原主窗口恢复
2. 控制台 Web 服务（`--ui console` + 外置数据目录）重复启动仍被单实例互斥拦截
3. 启动窗口程序前设 `PYPACKER_SERVICE_MUTEX=1` → 重复启动重新被互斥拦截
4. README 第 13 节环境变量表与 FAQ Q13.7 已说明该行为与开关

## 13. 独立安装程序 Setup.exe（v1.8.0）

1. `--installer-exe` 打包 `samples\dynamic_pkg`：生成 `<out>\dyn-Setup.exe`，日志含 payload 压缩、冻结卸载程序、冻结安装向导、独立安装程序已生成
2. 无 Python PATH 下 `dyn-Setup.exe --silent --dir <inst> --no-shortcut --no-launch` 安装成功、应用可运行；升级保留 data 与修改的保留文件（生成 `.new`）与备份 zip
3. 默认安装创建快捷方式与 HKCU 卸载项；`uninstall.exe --silent` 默认保留数据/配置；`uninstall.exe --silent --purge-data` 后目录清空（卸载器自删）
4. Setup.exe 无参数出现安装窗口；uninstall.exe 出现卸载窗口
5. GUI「安装选项…」弹窗可勾选生成独立安装程序，配置透传正确

## 14. PowerShell 选目录安装脚本（v1.9.0）

1. `--installer-script` 打包 `samples\dynamic_pkg`：输出 `<out>\dyn-安装\`（安装.bat、install.ps1、卸载.bat、uninstall.ps1、使用说明.txt、payload\）；install.ps1 为 UTF-8 BOM
2. 无 Python PATH 下 `powershell -NoProfile -STA -ExecutionPolicy Bypass -File install.ps1 -Dir <inst> -NoShortcut -NoLaunch` 安装成功、应用可运行；升级保留 uploads 与修改的 message.txt(.new) 与备份 zip
3. 默认安装创建开始菜单/桌面快捷方式与 HKCU 卸载项；`卸载.bat -Silent` 默认保留数据并清理；`uninstall.ps1 -Silent -PurgeData`（或 bat）后安装目录删除
4. 无参数运行 install.ps1/安装.bat 出现系统「浏览文件夹」窗口
5. GUI「安装选项…」勾选 PowerShell 选目录安装脚本后 `_collect_config().installer_script == True`

## 15. PowerShell 安装脚本选目录/卸载保留修复（v1.9.1）

1. 文件夹对话框选父目录（如 `D:\` 或 `D:\Apps`）→ 自动安装到 `<所选>\<名称>`；选择已有同应用安装目录 → 直接升级
2. 非静默卸载弹窗默认按钮为「是：保留数据」，仅明确选「否」或传 `-PurgeData` 才删除数据
3. 安装后创建 `data\keep1.txt`，`uninstall.ps1 -Silent` 默认保留 data 与保留文件

## 16. 卸载失败保留卸载脚本（v1.9.2）

- 程序运行中执行 `卸载.bat -Silent` 返回 1，`卸载.bat`/`uninstall.ps1` 保留；关闭程序后重试成功返回 0 并自删；保留 data 时不再返回 145

## 17. 保留数据卸载清理空目录（v1.9.3）

- 默认卸载（保留数据）后仅剩 data 与保留配置/文件及必要父目录，`_internal` 空子目录不残留，返回码 0
