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
