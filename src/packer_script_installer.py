# PyPacker 纯文本安装脚本生成：PowerShell 文件夹选择框 + 安装/卸载脚本 + payload（目标机无需 Python，无额外 exe 壳）。
from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from pathlib import Path

from packer_installer import InstallerCancelled, _clean_rel_patterns, fill_payload


def _ps_str(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _ps_array(values: list[str]) -> str:
    return "@(" + ", ".join(_ps_str(v) for v in values) + ")"


def _render(template: str, mapping: dict[str, str]) -> str:
    return re.sub(r"__[A-Z][A-Z0-9_]*__", lambda m: mapping.get(m.group(0), m.group(0)), template)


def _bat_install() -> str:
    return """@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
if not defined PYPACKER_NO_PAUSE pause
exit /b %RC%
"""


def _bat_uninstall() -> str:
    return """@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1" -FromBat %*
set "RC=%ERRORLEVEL%"
echo.
if not defined PYPACKER_NO_PAUSE pause
if not "%RC%"=="0" exit /b %RC%
cd /d "%TEMP%"
(goto) 2>nul & del "%~f0" & rmdir "%~dp0" 2>nul & cd /d "%TEMP%"
"""


def make_script_installer(*, app_name: str, app_version: str, author: str, onefile: bool, engine: str,
                          out_dir: Path, exe_path: Path, work: Path | None, redirect_dirs: list[str],
                          windowed: bool, keep_dirs: list[str] | None = None,
                          keep_files: list[str] | None = None, default_install_dir: str = "",
                          logger=None, cancel_event=None) -> Path:
    """生成 <out_dir>/<name>-安装/（安装.bat、install.ps1、卸载.bat、uninstall.ps1、payload/）。"""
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

    final_dir = out_dir / (name + "-安装")
    if final_dir.exists():
        # 只允许覆盖我们生成过的安装脚本目录
        if not ((final_dir / "install.ps1").is_file() and (final_dir / "payload").is_dir()):
            raise RuntimeError("输出目录中已存在同名文件夹且不是 PyPacker 安装脚本目录：%s" % final_dir)
        shutil.rmtree(str(final_dir), ignore_errors=True)
        if final_dir.exists():
            raise RuntimeError("旧的安装脚本目录无法清理（可能被占用）：%s" % final_dir)
    staging = out_dir / (name + "-安装.tmp")
    if staging.exists():
        shutil.rmtree(str(staging), ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        payload = staging / "payload"
        if logger:
            logger.log("收集安装脚本 payload（%s）…" % ("单文件" if onefile else "目录版"))
        fill_payload(payload, onefile=onefile, engine=engine, out_dir=out_dir, name=name,
                     exe_path=exe_path, work=work, keep_dirs_all=keep_dirs_all,
                     cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            raise InstallerCancelled()
        mapping = {
            "__APP_NAME__": _ps_str(name),
            "__APP_VERSION__": _ps_str(app_version),
            "__APP_EXE__": _ps_str(exe_name),
            "__APP_PUBLISHER__": _ps_str(publisher),
            "__APP_ID__": _ps_str(app_id),
            "__KEEP_DIRS__": _ps_array(keep_dirs_all),
            "__EXTRA_KEEP_FILES__": _ps_array(user_keep_files),
            "__DEFAULT_INSTALL_DIR__": _ps_str(default_dir),
        }
        (staging / "install.ps1").write_text(
            _render(INSTALL_PS1_TEMPLATE, mapping),
            encoding="utf-8-sig", newline="\r\n",
        )
        (staging / "uninstall.ps1").write_text(
            _render(UNINSTALL_PS1_TEMPLATE, mapping),
            encoding="utf-8-sig", newline="\r\n",
        )
        (staging / "安装.bat").write_text(_bat_install().replace("\r\n", "\n").replace("\n", "\r\n"),
                                          encoding="utf-8", newline="")
        (staging / "卸载.bat").write_text(_bat_uninstall().replace("\r\n", "\n").replace("\n", "\r\n"),
                                          encoding="utf-8", newline="")
        (staging / "使用说明.txt").write_text(
            f"""{name} {app_version} — PowerShell 选目录安装包（纯文本，目标机无需 Python）
============================================================

1. 双击「安装.bat」：弹出 Windows 文件夹选择框，选择安装位置（父文件夹）；
   程序会自动安装到所选文件夹下的「{name}」子文件夹（例如选 D:\\ 会装到 D:\\{name}；
   选到 D:\\Apps 会装到 D:\\Apps\\{name}；如果所选目录本身就是已有安装目录则直接升级）。
   默认安装目录：{default_dir or ('%LOCALAPPDATA%\\Programs\\' + name)}
   也可以命令行指定精确安装目录：安装.bat -Dir "D:\\Apps\\{name}" [-NoShortcut] [-NoLaunch] [-BackupData]
2. 升级：再次运行新版「安装.bat」并选择同一安装位置即可；已有 data 数据目录与现场配置保留，
   新默认配置另存为 *.new；勾选/参数 -BackupData 可在升级前备份数据目录。
3. 卸载：Windows「设置 → 应用」或安装目录下的「卸载.bat」；默认保留 data 与现场配置，
   卸载弹窗默认按钮为「是：保留数据」，只有明确选择删除或加 -PurgeData 才会删除数据。
4. 保留目录：{'、'.join(keep_dirs_all)}
   额外保留文件：{'、'.join(user_keep_files) if user_keep_files else '（无，使用内置规则）'}

说明：安装/卸载脚本只是 Windows PowerShell 文本脚本，不需要 Python；
不需要额外 exe 安装器（避免杀软对安装器壳的误报）。
""",
            encoding="utf-8", newline="\n",
        )
        staging.rename(final_dir)
        return final_dir
    except BaseException:
        shutil.rmtree(str(staging), ignore_errors=True)
        raise


INSTALL_PS1_TEMPLATE = r'''# __APP_NAME__ 安装脚本（PowerShell 5.1，纯文本；目标机无需 Python）
param(
    [string]$Dir = "",
    [switch]$NoShortcut,
    [switch]$NoLaunch,
    [switch]$BackupData
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$APP_NAME = __APP_NAME__
$APP_VERSION = __APP_VERSION__
$APP_EXE = __APP_EXE__
$APP_PUBLISHER = __APP_PUBLISHER__
$APP_ID = __APP_ID__
$KEEP_DIRS = __KEEP_DIRS__
$EXTRA_KEEP_FILES = __EXTRA_KEEP_FILES__
$DEFAULT_INSTALL_DIR = __DEFAULT_INSTALL_DIR__
$MANIFEST_NAME = ".pypacker_install.json"
$CONFIG_EXTS = @(".ini", ".cfg", ".conf", ".json", ".yaml", ".yml", ".toml", ".env",
                 ".db", ".sqlite", ".sqlite3", ".key", ".pem")

function Get-LongPath([string]$p) {
    $full = [System.IO.Path]::GetFullPath($p)
    if ($full.StartsWith("\\?\")) { return $full }
    if ($full.StartsWith("\\")) { return "\\?\UNC\" + $full.Substring(2) }
    return "\\?\" + $full
}

function Test-MatchPath([string]$Path, $Patterns) {
    if (-not $Patterns -or $Patterns.Count -eq 0) { return $false }
    $low = ($Path -replace "\\", "/").Trim("/").ToLowerInvariant()
    foreach ($raw in $Patterns) {
        if (-not $raw) { continue }
        $pat = ($raw -replace "\\", "/").Trim("/").ToLowerInvariant()
        if (-not $pat) { continue }
        if ($low -eq $pat -or $low.StartsWith($pat + "/")) { return $true }
        try {
            if ($low -like $pat -or $low -like ($pat.TrimEnd("/") + "/*")) { return $true }
        } catch { }
    }
    return $false
}

function Test-PreserveRel([string]$rel) {
    if ($rel -eq "_internal/src/config.py") { return $true }
    if (Test-MatchPath $rel $EXTRA_KEEP_FILES) { return $true }
    if ($rel.ToLowerInvariant().StartsWith("_internal/")) { return $false }
    $ext = [System.IO.Path]::GetExtension($rel).ToLowerInvariant()
    return ($CONFIG_EXTS -contains $ext)
}

function Show-Msg([string]$text, [string]$title = $APP_NAME) {
    Add-Type -AssemblyName System.Windows.Forms | Out-Null
    [System.Windows.Forms.MessageBox]::Show($text, $title,
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Information) | Out-Null
}

function Confirm-Box([string]$text, [string]$title) {
    Add-Type -AssemblyName System.Windows.Forms | Out-Null
    $r = [System.Windows.Forms.MessageBox]::Show($text, $title,
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Question)
    return ($r -eq [System.Windows.Forms.DialogResult]::Yes)
}

function Get-DefaultDir {
    if ($DEFAULT_INSTALL_DIR) { return $DEFAULT_INSTALL_DIR }
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = [Environment]::GetFolderPath("UserProfile") }
    return (Join-Path $base ("Programs\" + $APP_NAME))
}

function Get-ExistingInstallDir {
    try {
        $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$APP_ID"
        if (Test-Path -LiteralPath $key) {
            $p = (Get-ItemProperty -LiteralPath $key -ErrorAction Stop).InstallLocation
            if ($p -and (Test-Path -LiteralPath (Join-Path $p $MANIFEST_NAME))) { return $p }
        }
    } catch { }
    return $null
}

function Select-InstallDir {
    Add-Type -AssemblyName System.Windows.Forms | Out-Null
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = "选择安装位置（将在其中创建 " + $APP_NAME + " 文件夹）"
    $dlg.ShowNewFolderButton = $true
    $init = Get-ExistingInstallDir
    if (-not $init) { $init = Get-DefaultDir }
    # 对话框选的是父目录；默认定位到安装目录的上一级
    $base = $init
    if ($init) {
        $parent = Split-Path -Parent $init
        if ($parent -and (Test-Path -LiteralPath $parent)) { $base = $parent }
    }
    if ($base -and (Test-Path -LiteralPath $base)) { $dlg.SelectedPath = $base }
    else {
        $p = $base
        while ($p -and -not (Test-Path -LiteralPath $p)) { $p = Split-Path -Parent $p }
        if ($p) { $dlg.SelectedPath = $p } else { $dlg.SelectedPath = [Environment]::GetFolderPath("MyDocuments") }
    }
    $res = $dlg.ShowDialog()
    if ($res -eq [System.Windows.Forms.DialogResult]::OK) { return $dlg.SelectedPath }
    return $null
}

function Ensure-Dir([string]$path) {
    if (-not [System.IO.Directory]::Exists((Get-LongPath $path))) {
        [System.IO.Directory]::CreateDirectory((Get-LongPath $path)) | Out-Null
    }
}

function Copy-FileLong([string]$src, [string]$dst) {
    Ensure-Dir (Split-Path -Parent $dst)
    [System.IO.File]::Copy((Get-LongPath $src), (Get-LongPath $dst), $true)
}

function Create-Lnk([string]$lnkPath, [string]$target, [string]$cwd = "") {
    try {
        $parent = Split-Path -Parent $lnkPath
        if ($parent -and -not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        $ws = New-Object -ComObject WScript.Shell
        $sc = $ws.CreateShortcut($lnkPath)
        $sc.TargetPath = $target
        if ($cwd) { $sc.WorkingDirectory = $cwd }
        $sc.Save()
    } catch { Write-Host ("警告：创建快捷方式失败：" + $lnkPath) }
}

function Backup-Data([string]$installDir) {
    $existing = @()
    foreach ($n in $KEEP_DIRS) {
        $d = Join-Path $installDir $n
        if (Test-Path -LiteralPath $d -PathType Container) { $existing += $d }
    }
    if ($existing.Count -eq 0) { Write-Host "没有可备份的数据目录"; return }
    $ts = Get-Date -Format "yyyyMMdd-HHmmss"
    $zip = Join-Path (Split-Path -Parent $installDir) ($APP_NAME + "-data-backup-" + $ts + ".zip")
    try {
        if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
        Compress-Archive -Path $existing -DestinationPath $zip -CompressionLevel Optimal -Force
    } catch {
        Write-Host ("警告：备份数据失败：" + $_.Exception.Message)
        return
    }
    Write-Host ("已备份数据：" + $zip)
}

function Find-Running {
    $base = [System.IO.Path]::GetFileNameWithoutExtension($APP_EXE)
    try {
        return @(Get-Process -Name $base -ErrorAction SilentlyContinue).Count -gt 0
    } catch { return $false }
}

try {
    $scriptDir = $PSScriptRoot
    $payload = Join-Path $scriptDir "payload"
    if (-not (Test-Path -LiteralPath (Join-Path $payload $APP_EXE))) {
        throw "安装包不完整，缺少 payload\$APP_EXE"
    }
    $targetText = $Dir
    $fromDialog = $false
    if (-not $targetText) {
        $picked = Select-InstallDir
        if (-not $picked) { Write-Host "已取消安装"; exit 0 }
        $targetText = $picked
        $fromDialog = $true
    }
    $installDir = [System.IO.Path]::GetFullPath($targetText.Trim().Trim('"'))
    if ($fromDialog) {
        # 对话框选的是父目录：如果该目录本身是已有同应用安装目录，或名字已经是 APP_NAME，则直接用；否则安装到其下 APP_NAME 子目录
        $trimmed = $installDir.TrimEnd("\")
        $leaf = ""
        if ($trimmed -notmatch '^[A-Za-z]:$') { $leaf = Split-Path -Leaf $trimmed }
        $sameHere = $false
        $mfHere = Join-Path $installDir $MANIFEST_NAME
        if (Test-Path -LiteralPath $mfHere -PathType Leaf) {
            try {
                $jm = Get-Content -LiteralPath $mfHere -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($jm.app -eq $APP_NAME) { $sameHere = $true }
            } catch { }
        }
        if ((-not $sameHere) -and ($leaf -ine $APP_NAME)) {
            if ($trimmed -match '^[A-Za-z]:$') { $installDir = $trimmed + "\" + $APP_NAME }
            else { $installDir = Join-Path $trimmed $APP_NAME }
        }
    }
    $scriptFull = [System.IO.Path]::GetFullPath($scriptDir).TrimEnd("\")
    $installTrim = $installDir.TrimEnd("\")
    if ($installTrim -ieq $scriptFull -or $scriptFull.StartsWith($installTrim + "\")) {
        throw "安装目录不能是安装脚本所在目录或其上级目录：$installDir"
    }
    $manifestPath = Join-Path $installDir $MANIFEST_NAME
    $forceDir = $false
    if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
        try {
            $old = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($old.app -and ($old.app -ne $APP_NAME)) {
                if (-not (Confirm-Box ("目标目录已安装其他应用（" + $old.app + "）：`n" + $installDir + "`n`n继续将覆盖其安装清单，是否继续？") "目录已有其他应用")) {
                    Write-Host "已取消安装"; exit 0
                }
                $forceDir = $true
            }
        } catch { }
    } elseif (Test-Path -LiteralPath $installDir -PathType Container) {
        $nonempty = @(Get-ChildItem -LiteralPath $installDir -Force -ErrorAction SilentlyContinue).Count -gt 0
        if ($nonempty) {
            if (-not (Confirm-Box ("目标目录非空且不是已有安装：`n" + $installDir + "`n`n确定仍要安装到该目录吗？") "目录非空")) {
                Write-Host "已取消安装"; exit 0
            }
            $forceDir = $true
        }
    }
    if (Find-Running) {
        throw "程序 $APP_EXE 正在运行，请先关闭后重试。"
    }
    Ensure-Dir $installDir
    Write-Host ("安装目录：" + $installDir)
    if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
        Write-Host "检测到已有安装，按升级方式保留数据与配置"
    }
    if ($BackupData) { Backup-Data $installDir }

    $srcFiles = @(Get-ChildItem -LiteralPath $payload -Recurse -File -Force)
    $total = $srcFiles.Count
    $idx = 0
    $installed = New-Object System.Collections.ArrayList
    $preserved = New-Object System.Collections.ArrayList
    $preservedNew = New-Object System.Collections.ArrayList
    $payloadFull = [System.IO.Path]::GetFullPath($payload).TrimEnd("\")
    foreach ($f in $srcFiles) {
        $idx++
        $rel = $f.FullName.Substring($payloadFull.Length).TrimStart("\", "/").Replace("\", "/")
        if (Test-MatchPath $rel $KEEP_DIRS) { continue }
        $dst = Join-Path $installDir ($rel -replace "/", "\")
        if (Test-Path -LiteralPath $dst -PathType Container) {
            throw "目标路径是目录，无法覆盖：$dst"
        }
        if ((Test-Path -LiteralPath $dst -PathType Leaf) -and (Test-PreserveRel $rel)) {
            [void]$preserved.Add($rel)
            $same = $false
            try {
                $a = [System.IO.File]::ReadAllBytes((Get-LongPath $f.FullName))
                $b = [System.IO.File]::ReadAllBytes((Get-LongPath $dst))
                $same = ($a.Length -eq $b.Length) -and ([System.Convert]::ToBase64String($a) -eq [System.Convert]::ToBase64String($b))
            } catch { $same = $false }
            if (-not $same) {
                $newp = $dst + ".new"
                Copy-FileLong $f.FullName $newp
                [void]$preservedNew.Add($rel + ".new")
                Write-Host ("保留现有配置：" + $rel + "（新默认另存为 " + (Split-Path -Leaf $newp) + "）")
            } else {
                Write-Host ("保留现有配置：" + $rel)
            }
            continue
        }
        Copy-FileLong $f.FullName $dst
        [void]$installed.Add($rel)
        Write-Host ("[" + $idx + "/" + $total + "] 安装：" + $rel)
    }
    foreach ($nm in @("uninstall.ps1", "卸载.bat")) {
        $s = Join-Path $scriptDir $nm
        if (Test-Path -LiteralPath $s -PathType Leaf) {
            Copy-FileLong $s (Join-Path $installDir $nm)
            [void]$installed.Add($nm)
        }
    }
    $manifest = [ordered]@{
        app = $APP_NAME
        version = $APP_VERSION
        installed_at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
        install_dir = $installDir
        exe = $APP_EXE
        files = @($installed | Sort-Object -Unique)
        preserved = @($preserved)
        preserved_new = @($preservedNew | Sort-Object -Unique)
    }
    $json = $manifest | ConvertTo-Json -Depth 5
    [System.IO.File]::WriteAllText((Get-LongPath $manifestPath), $json, (New-Object System.Text.UTF8Encoding($false)))

    if (-not $NoShortcut) {
        $sm = Join-Path ([Environment]::GetFolderPath("Programs")) $APP_NAME
        $exePath = Join-Path $installDir $APP_EXE
        $unbat = Join-Path $installDir "卸载.bat"
        Create-Lnk (Join-Path $sm ($APP_NAME + ".lnk")) $exePath $installDir
        if (Test-Path -LiteralPath $unbat) { Create-Lnk (Join-Path $sm ("卸载 " + $APP_NAME + ".lnk")) $unbat $installDir }
        Create-Lnk (Join-Path ([Environment]::GetFolderPath("Desktop")) ($APP_NAME + ".lnk")) $exePath $installDir
    }
    try {
        $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$APP_ID"
        New-Item -Path $key -Force | Out-Null
        New-ItemProperty -Path $key -Name DisplayName -Value $APP_NAME -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $key -Name DisplayVersion -Value $APP_VERSION -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $key -Name Publisher -Value $APP_PUBLISHER -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $key -Name InstallLocation -Value $installDir -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $key -Name DisplayIcon -Value (Join-Path $installDir $APP_EXE) -PropertyType String -Force | Out-Null
        $unIns = 'powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "' + (Join-Path $installDir "uninstall.ps1") + '"'
        New-ItemProperty -Path $key -Name UninstallString -Value $unIns -PropertyType String -Force | Out-Null
        New-ItemProperty -Path $key -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
        New-ItemProperty -Path $key -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null
    } catch { Write-Host ("警告：写入卸载注册表失败：" + $_.Exception.Message) }

    Write-Host ("安装/升级完成：" + $installDir + "（写入/更新 " + $installed.Count + " 个文件，保留配置 " + $preserved.Count + " 个）")
    if (-not $NoLaunch) {
        try {
            Start-Process -FilePath (Join-Path $installDir $APP_EXE) -WorkingDirectory $installDir | Out-Null
            Write-Host ("已启动：" + $APP_EXE)
        } catch { Write-Host ("暂未自动启动：" + $_.Exception.Message) }
    }
    exit 0
} catch {
    Write-Host ("安装失败：" + $_.Exception.Message)
    try { Show-Msg ("安装失败：`n" + $_.Exception.Message) "安装失败" } catch { }
    exit 1
}
'''

UNINSTALL_PS1_TEMPLATE = r'''# __APP_NAME__ 卸载脚本（PowerShell 5.1，纯文本；目标机无需 Python）
param(
    [switch]$Silent,
    [switch]$PurgeData,
    [switch]$ForcePurge,
    [switch]$FromBat
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$APP_NAME = __APP_NAME__
$APP_VERSION = __APP_VERSION__
$APP_EXE = __APP_EXE__
$APP_ID = __APP_ID__
$KEEP_DIRS = __KEEP_DIRS__
$EXTRA_KEEP_FILES = __EXTRA_KEEP_FILES__
$MANIFEST_NAME = ".pypacker_install.json"
$CONFIG_EXTS = @(".ini", ".cfg", ".conf", ".json", ".yaml", ".yml", ".toml", ".env",
                 ".db", ".sqlite", ".sqlite3", ".key", ".pem")

function Get-LongPath([string]$p) {
    $full = [System.IO.Path]::GetFullPath($p)
    if ($full.StartsWith("\\?\")) { return $full }
    if ($full.StartsWith("\\")) { return "\\?\UNC\" + $full.Substring(2) }
    return "\\?\" + $full
}

function Test-MatchPath([string]$Path, $Patterns) {
    if (-not $Patterns -or $Patterns.Count -eq 0) { return $false }
    $low = ($Path -replace "\\", "/").Trim("/").ToLowerInvariant()
    foreach ($raw in $Patterns) {
        if (-not $raw) { continue }
        $pat = ($raw -replace "\\", "/").Trim("/").ToLowerInvariant()
        if (-not $pat) { continue }
        if ($low -eq $pat -or $low.StartsWith($pat + "/")) { return $true }
        try {
            if ($low -like $pat -or $low -like ($pat.TrimEnd("/") + "/*")) { return $true }
        } catch { }
    }
    return $false
}

function Test-KeptFile([string]$rel) {
    if ($rel -eq "_internal/src/config.py") { return $true }
    if (Test-MatchPath $rel $EXTRA_KEEP_FILES) { return $true }
    if ($rel.ToLowerInvariant().StartsWith("_internal/")) { return $false }
    $ext = [System.IO.Path]::GetExtension($rel).ToLowerInvariant()
    return ($CONFIG_EXTS -contains $ext)
}

function Test-Inside([string]$path, [string]$root) {
    try {
        $p = [System.IO.Path]::GetFullPath($path).TrimEnd("\").ToLowerInvariant()
        $r = [System.IO.Path]::GetFullPath($root).TrimEnd("\").ToLowerInvariant()
        return ($p -eq $r -or $p.StartsWith($r + "\"))
    } catch { return $false }
}

function Test-Link([string]$path) {
    try {
        $attr = [System.IO.File]::GetAttributes((Get-LongPath $path))
        return (($attr -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
    } catch { return $false }
}

function Remove-Any([string]$path) {
    try {
        if (-not [System.IO.File]::Exists((Get-LongPath $path)) -and -not [System.IO.Directory]::Exists((Get-LongPath $path))) { return $false }
        if (Test-Link $path) {
            $attr = [System.IO.File]::GetAttributes((Get-LongPath $path))
            if (($attr -band [System.IO.FileAttributes]::Directory) -ne 0) { [System.IO.Directory]::Delete((Get-LongPath $path), $false) }
            else { [System.IO.File]::Delete((Get-LongPath $path)) }
        } elseif ([System.IO.Directory]::Exists((Get-LongPath $path))) {
            [System.IO.Directory]::Delete((Get-LongPath $path), $true)
        } else {
            [System.IO.File]::Delete((Get-LongPath $path))
        }
        return $true
    } catch { return $false }
}

function Remove-EmptyDirs([string]$root) {
    try {
        $dirs = @(Get-ChildItem -LiteralPath $root -Recurse -Directory -Force -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending)
        foreach ($d in $dirs) {
            if (Test-Link $d.FullName) { continue }
            try {
                if (@(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue).Count -eq 0) {
                    [System.IO.Directory]::Delete($d.FullName)
                }
            } catch { }
        }
    } catch { }
}

function Show-Msg([string]$text, [string]$title = $APP_NAME, [string]$icon = "Information") {
    Add-Type -AssemblyName System.Windows.Forms | Out-Null
    $ic = [System.Windows.Forms.MessageBoxIcon]::Information
    if ($icon -eq "Error") { $ic = [System.Windows.Forms.MessageBoxIcon]::Error }
    elseif ($icon -eq "Warning") { $ic = [System.Windows.Forms.MessageBoxIcon]::Warning }
    [System.Windows.Forms.MessageBox]::Show($text, $title,
        [System.Windows.Forms.MessageBoxButtons]::OK, $ic) | Out-Null
}

try {
    $installDir = $PSScriptRoot
    $manifestPath = Join-Path $installDir $MANIFEST_NAME
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        Write-Host ("错误：当前目录不是安装目录（缺少 " + $MANIFEST_NAME + "）：" + $installDir)
        if (-not $Silent) { Show-Msg ("当前目录不是安装目录（缺少 " + $MANIFEST_NAME + "）：`n" + $installDir) "卸载失败" "Error" }
        exit 1
    }
    try {
        $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Write-Host "错误：安装清单损坏"; exit 1
    }
    $recorded = [string]$manifest.install_dir
    if ($recorded -and ([System.IO.Path]::GetFullPath($recorded).TrimEnd("\").ToLowerInvariant() -ne [System.IO.Path]::GetFullPath($installDir).TrimEnd("\").ToLowerInvariant())) {
        Write-Host ("错误：安装清单记录的安装目录与本目录不一致：" + $recorded)
        exit 1
    }
    $purge = [bool]$PurgeData
    if ((-not $Silent) -and (-not $PurgeData)) {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $msg = "确定要卸载 " + $APP_NAME + " 吗？`n`n是否保留 data 数据目录与现场配置？`n是：保留数据与配置（推荐，默认按钮）`n否：同时删除数据目录与配置（不可恢复）`n取消：退出卸载"
        $r = [System.Windows.Forms.MessageBox]::Show($msg, "卸载 " + $APP_NAME,
            [System.Windows.Forms.MessageBoxButtons]::YesNoCancel,
            [System.Windows.Forms.MessageBoxIcon]::Question,
            [System.Windows.Forms.MessageBoxDefaultButton]::Button1)
        if ($r -eq [System.Windows.Forms.DialogResult]::Cancel) { exit 0 }
        if ($r -eq [System.Windows.Forms.DialogResult]::No) { $purge = $true }
    }
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension($APP_EXE)
    if (@(Get-Process -Name $baseName -ErrorAction SilentlyContinue).Count -gt 0) {
        $m = "程序 " + $APP_EXE + " 正在运行，请先关闭后再卸载。"
        Write-Host $m
        if (-not $Silent) { Show-Msg $m "无法卸载" "Warning" }
        exit 1
    }

    $selfNames = @("uninstall.ps1", "卸载.bat", $MANIFEST_NAME)
    $removed = 0
    $failed = 0
    $files = @()
    if ($manifest.files) { $files += @($manifest.files) }
    foreach ($rel in $files) {
        $relStr = ([string]$rel).Replace("\", "/")
        if (($selfNames -contains $relStr) -or (Test-KeptFile $relStr) -or (Test-MatchPath $relStr $KEEP_DIRS)) { continue }
        $p = Join-Path $installDir ($relStr -replace "/", "\")
        if (-not (Test-Inside $p $installDir)) { continue }
        if (Remove-Any $p) { $removed++ } elseif (Test-Path -LiteralPath $p) { $failed++ }
    }
    if ($manifest.preserved_new) {
        foreach ($rel in @($manifest.preserved_new)) {
            $p = Join-Path $installDir (([string]$rel) -replace "/", "\")
            if (Test-Inside $p $installDir) {
                if (Remove-Any $p) { $removed++ } elseif (Test-Path -LiteralPath $p) { $failed++ }
            }
        }
    }
    try {
        $sm = Join-Path ([Environment]::GetFolderPath("Programs")) $APP_NAME
        foreach ($nm in @(($APP_NAME + ".lnk"), ("卸载 " + $APP_NAME + ".lnk"))) {
            $lp = Join-Path $sm $nm
            if ([System.IO.File]::Exists($lp)) { [System.IO.File]::Delete($lp) }
        }
        try { if ([System.IO.Directory]::Exists($sm) -and @(Get-ChildItem -LiteralPath $sm -Force).Count -eq 0) { [System.IO.Directory]::Delete($sm) } } catch { }
        $dl = Join-Path ([Environment]::GetFolderPath("Desktop")) ($APP_NAME + ".lnk")
        if ([System.IO.File]::Exists($dl)) { [System.IO.File]::Delete($dl) }
    } catch { }
    try {
        $key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$APP_ID"
        if (Test-Path -LiteralPath $key) { Remove-Item -LiteralPath $key -Recurse -Force }
    } catch { }

    $warning = ""
    if ($purge) {
        foreach ($n in $KEEP_DIRS) {
            $d = Join-Path $installDir $n
            if (Test-Inside $d $installDir) {
                if (Remove-Any $d) { Write-Host ("已删除数据目录：" + $d) }
            }
        }
        foreach ($rel in $files + @($manifest.preserved) + @($manifest.preserved_new)) {
            if (-not $rel) { continue }
            $relStr = ([string]$rel).Replace("\", "/")
            if ($selfNames -contains $relStr) { continue }
            $p = Join-Path $installDir ($relStr -replace "/", "\")
            if (Test-Inside $p $installDir) {
                if (Remove-Any $p) { $removed++ }
            }
        }
        $leftovers = @()
        foreach ($item in @(Get-ChildItem -LiteralPath $installDir -Recurse -Force -ErrorAction SilentlyContinue)) {
            $rel = $item.FullName.Substring(([System.IO.Path]::GetFullPath($installDir).TrimEnd("\")).Length).TrimStart("\", "/").Replace("\", "/")
            if ($selfNames -contains $rel) { continue }
            if ($item.PSIsContainer) {
                if (Test-Link $item.FullName) { [void](Remove-Any $item.FullName) }
            } else {
                $leftovers += $item.FullName
            }
        }
        if ($leftovers.Count -gt 0 -and -not $ForcePurge) {
            $warning = "保留 " + $leftovers.Count + " 个未知文件未删除（可运行 uninstall.ps1 -Silent -PurgeData -ForcePurge 强制清除）"
        } else {
            foreach ($lf in $leftovers) {
                if (Remove-Any $lf) { $removed++ } else { $failed++ }
            }
        }
    } else {
        $kept = @()
        foreach ($n in $KEEP_DIRS) { if (Test-Path -LiteralPath (Join-Path $installDir $n) -PathType Container) { $kept += $n } }
        if ($kept.Count -gt 0) { Write-Host ("已保留数据目录：" + ($kept -join "、")) }
    }
    if ($warning) {
        Write-Host $warning
        if (-not $Silent) { Show-Msg $warning "卸载提示" "Warning" }
        exit 1
    }
    if ($failed -gt 0) {
        $m = "有 " + $failed + " 个文件未能删除（可能被占用）；已保留安装清单与卸载脚本"
        Write-Host $m
        if (-not $Silent) { Show-Msg $m "卸载提示" "Warning" }
        exit 1
    }
    try { Remove-Any $manifestPath | Out-Null } catch { }
    if ($purge) {
        # 清掉空目录后再尝试删除卸载脚本与安装目录
        try {
            $emptyDirs = @(Get-ChildItem -LiteralPath $installDir -Recurse -Directory -Force -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending)
            foreach ($d in $emptyDirs) {
                if (Test-Link $d.FullName) { continue }
                try {
                    if (@(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue).Count -eq 0) {
                        [System.IO.Directory]::Delete($d.FullName)
                    }
                } catch { }
            }
        } catch { }
        foreach ($nm in @("uninstall.ps1", "卸载.bat")) {
            if ($nm -eq "卸载.bat" -and $FromBat) { continue }
            Remove-Any (Join-Path $installDir $nm) | Out-Null
        }
        try {
            if ([System.IO.Directory]::Exists($installDir) -and @(Get-ChildItem -LiteralPath $installDir -Force -ErrorAction SilentlyContinue).Count -eq 0) {
                [System.IO.Directory]::Delete($installDir)
            }
        } catch { }
    } else {
        foreach ($nm in @("uninstall.ps1", "卸载.bat")) {
            if ($nm -eq "卸载.bat" -and $FromBat) { continue }
            Remove-Any (Join-Path $installDir $nm) | Out-Null
        }
        # 默认卸载保留 data/配置，但清理程序目录留下的空子文件夹
        Remove-EmptyDirs $installDir
    }
    Write-Host ("卸载完成：删除 " + $removed + " 个文件")
    if (-not $Silent) { Show-Msg ("卸载完成：删除 " + $removed + " 个文件") "卸载完成" }
    exit 0
} catch {
    Write-Host ("卸载失败：" + $_.Exception.Message)
    if (-not $Silent) { try { Show-Msg ("卸载失败：`n" + $_.Exception.Message) "卸载失败" "Error" } catch { } }
    exit 1
}
'''
