# 一键构建 War3Py Studio 完整绿色软件包与 ZIP 分发包
$ErrorActionPreference = 'Stop'

$StudioDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LocalToolsDir = Join-Path $StudioDir 'tools'
$ParentToolsDir = Split-Path -Parent $StudioDir
$ToolsDir = if (Test-Path -LiteralPath (Join-Path $LocalToolsDir 'templates')) { $LocalToolsDir } else { $ParentToolsDir }
$WorkspaceDir = if ($ToolsDir -eq $LocalToolsDir) { $StudioDir } else { Split-Path -Parent $ParentToolsDir }

$AppName = 'PY作图小助手'
$InitContent = Get-Content -LiteralPath (Join-Path $StudioDir 'war3py_studio\__init__.py') -Raw -Encoding UTF8
$VerMatch = [regex]::Match($InitContent, '__version__\s*=\s*["'']([^"'']+)["'']')
$AppVersion = if ($VerMatch.Success) { "v$($VerMatch.Groups[1].Value)" } else { 'v1.5.020' }

# 打包前自动关闭已打开的 PY作图小助手 窗口，避免文件被占用
$running = Get-Process -Name $AppName -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "[0/4] Closing running $AppName.exe..."
    $running | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

$ExePath = Join-Path $StudioDir "dist\$AppName.exe"
if (-not (Test-Path $ExePath)) {
    Write-Host "[1/4] Building $AppName.exe..."
    cmd /c "`"$StudioDir\build_exe.bat`""
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
} else {
    Write-Host "[1/4] Using built exe: $ExePath"
}

$ReleaseRoot = Join-Path $WorkspaceDir 'release_app'
$PortableDir = Join-Path $ReleaseRoot 'War3PyStudio_Portable'
$ZipPath = Join-Path $ReleaseRoot "War3PyStudio_${AppVersion}_Portable.zip"

Write-Host "[2/4] Preparing portable folder: $PortableDir"
# 如果旧绿色包里已有 saver\ 持久化记录，先备份并在构建后自动还原
$TempSaverBackup = Join-Path $ReleaseRoot '_saver_backup_tmp'
if (Test-Path $TempSaverBackup) { Remove-Item $TempSaverBackup -Recurse -Force }
if (Test-Path "$PortableDir\saver") {
    Copy-Item -LiteralPath "$PortableDir\saver" -Destination $TempSaverBackup -Recurse -Force
}

if (Test-Path $PortableDir) { Remove-Item $PortableDir -Recurse -Force }
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
New-Item -ItemType Directory -Force -Path "$PortableDir\tools", "$PortableDir\saver" | Out-Null

if (Test-Path $TempSaverBackup) {
    Copy-Item -LiteralPath "$TempSaverBackup\*" -Destination "$PortableDir\saver" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $TempSaverBackup -Recurse -Force
}

# 复制主程序与版本校验文件
Copy-Item -LiteralPath $ExePath -Destination "$PortableDir\$AppName.exe"
if (Test-Path (Join-Path $StudioDir 'version.json')) {
    Copy-Item -LiteralPath (Join-Path $StudioDir 'version.json') -Destination "$PortableDir\version.json"
}

# 复制全部内置工具链（编辑用自带 YDWE，打包用自研高速 w3pack，已移除旧版 w3x2lni，启动测试用系统注册表 KKWE）
foreach ($tool in @('ydwe', 'pakcrate', 'templates', 'python314-32')) {
    $src = Join-Path $ToolsDir $tool
    if (Test-Path $src) {
        Write-Host "      Copying tools\$tool ..."
        Copy-Item -LiteralPath $src -Destination "$PortableDir\tools\$tool" -Recurse -Force
    }
}
# 精简复制 w3pack（仅拷贝可执行文件与 1.27a 静态元数据，不带 Rust 编译缓存 target/）
$w3packExe = Join-Path $ToolsDir 'w3pack\w3pack.exe'
if (Test-Path $w3packExe) {
    Write-Host "      Copying tools\w3pack (exe + 1.27a metadata) ..."
    New-Item -ItemType Directory -Force -Path "$PortableDir\tools\w3pack\data" | Out-Null
    Copy-Item -LiteralPath $w3packExe -Destination "$PortableDir\tools\w3pack\w3pack.exe" -Force
    Copy-Item -Path (Join-Path $ToolsDir 'w3pack\data\*.json') -Destination "$PortableDir\tools\w3pack\data\" -Force
}

# 生成双击创建桌面与开始菜单快捷方式的脚本
$shortcutBat = @(
    '@echo off'
    'chcp 65001 >nul'
    'setlocal'
    'set "APP_DIR=%~dp0"'
    "powershell -NoProfile -ExecutionPolicy Bypass -Command `"`$ws=New-Object -ComObject WScript.Shell; `$exe=(Get-ChildItem -LiteralPath '%APP_DIR%' -Filter '*.exe' | Select-Object -First 1).FullName; foreach(`$dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { `$lnk=`$ws.CreateShortcut((Join-Path `$dir 'PY作图小助手.lnk')); `$lnk.TargetPath=`$exe; `$lnk.WorkingDirectory='%APP_DIR%'; `$lnk.IconLocation=```"`$exe,0```"; `$lnk.Description='PY作图小助手 $AppVersion'; `$lnk.Save() }`""
    'echo [OK] Desktop and Start Menu shortcuts created.'
    'pause'
    'endlocal'
) -join "`r`n"
[System.IO.File]::WriteAllText("$PortableDir\创建桌面快捷方式.bat", $shortcutBat + "`r`n", [System.Text.Encoding]::UTF8)

# 同步最新版使用说明与 CLI 文档
foreach ($doc in @('使用说明.txt', 'CLI使用说明.txt')) {
    $docSrc = Join-Path $StudioDir $doc
    if (Test-Path -LiteralPath $docSrc) {
        Copy-Item -LiteralPath $docSrc -Destination (Join-Path $PortableDir $doc) -Force
    }
}

Write-Host "[3/4] Compressing portable package -> $ZipPath ..."
Compress-Archive -Path $PortableDir -DestinationPath $ZipPath -CompressionLevel Optimal -Force

$dirSize = [math]::Round(((Get-ChildItem $PortableDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 2)
$zipSize = [math]::Round(((Get-Item $ZipPath).Length / 1MB), 2)
Write-Host "[4/4] Done! Portable folder: ${dirSize} MB | ZIP archive: ${zipSize} MB"
