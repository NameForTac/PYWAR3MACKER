# 一键构建 War3Py Studio 完整绿色软件包与 ZIP 分发包
$ErrorActionPreference = 'Stop'

$StudioDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ToolsDir = Split-Path -Parent $StudioDir
$WorkspaceDir = Split-Path -Parent $ToolsDir

$AppName = 'PY作图小助手'
$AppVersion = 'v1.5.000'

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
    'powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws=New-Object -ComObject WScript.Shell; $exe=(Get-ChildItem -LiteralPath ''%APP_DIR%'' -Filter ''*.exe'' | Select-Object -First 1).FullName; foreach($dir in @([Environment]::GetFolderPath(''Desktop''), [Environment]::GetFolderPath(''Programs''))) { $lnk=$ws.CreateShortcut((Join-Path $dir ''PY作图小助手.lnk'')); $lnk.TargetPath=$exe; $lnk.WorkingDirectory=''%APP_DIR%''; $lnk.IconLocation=\"$exe,0\"; $lnk.Description=''PY作图小助手 v1.5.000''; $lnk.Save() }"'
    'echo [OK] Desktop and Start Menu shortcuts created.'
    'pause'
    'endlocal'
) -join "`r`n"
[System.IO.File]::WriteAllText("$PortableDir\创建桌面快捷方式.bat", $shortcutBat + "`r`n", [System.Text.Encoding]::UTF8)

# 写入绿色版说明
$readmeTxt = @"
============================================================
  PY作图小助手 $AppVersion — 魔兽3 Python 作图工具箱（完整绿色版）
============================================================

【开箱即用说明】
1. 本软件为完整绿色便携版，已内置 YDWE (MemoryHack)、自研高速 w3pack 打包内核、PakCrate 与 32 位 Python 3.14.3，无需额外安装 Python。
2. 强烈建议将本文件夹解压到【纯英文、无空格】的路径下（例如 D:\War3PyStudio\）。
3. 双击 $AppName.exe 即可直接启动桌面界面（无黑框）。
4. 如需在桌面和开始菜单添加图标，双击运行「创建桌面快捷方式.bat」即可。

【首次使用 3 步走】
1. 打开软件后，点击「新建空白项目」或选择已有地图开发区。
2. 若未自动检测到魔兽 1.27a 目录，按弹窗提示选择即可。
3. 点击「用 YDWE 编辑地图」或「▶ KKWE 智能启动测试」开始作图！
"@
[System.IO.File]::WriteAllText("$PortableDir\使用说明.txt", $readmeTxt, [System.Text.Encoding]::UTF8)

Write-Host "[3/4] Compressing portable package -> $ZipPath ..."
Compress-Archive -Path $PortableDir -DestinationPath $ZipPath -CompressionLevel Optimal -Force

$dirSize = [math]::Round(((Get-ChildItem $PortableDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 2)
$zipSize = [math]::Round(((Get-Item $ZipPath).Length / 1MB), 2)
Write-Host "[4/4] Done! Portable folder: ${dirSize} MB | ZIP archive: ${zipSize} MB"
