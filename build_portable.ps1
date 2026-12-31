# 一键构建 War3Py Studio 完整绿色软件包与 ZIP 分发包
param(
    [switch]$SkipExeBuild,
    [switch]$AllowSkipDefender
)
$ErrorActionPreference = 'Stop'

$StudioDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LocalToolsDir = Join-Path $StudioDir 'tools'
$ParentToolsDir = Split-Path -Parent $StudioDir
$ToolsDir = if (Test-Path -LiteralPath (Join-Path $LocalToolsDir 'templates')) { $LocalToolsDir } else { $ParentToolsDir }
$WorkspaceDir = if ($ToolsDir -eq $LocalToolsDir) { $StudioDir } else { Split-Path -Parent $ParentToolsDir }

$AppName = 'PY作图小助手'
$InitContent = Get-Content -LiteralPath (Join-Path $StudioDir 'war3py_studio\__init__.py') -Raw -Encoding UTF8
$VerMatch = [regex]::Match($InitContent, '__version__\s*=\s*["'']([^"'']+)["'']')
$AppVersion = if ($VerMatch.Success) { "v$($VerMatch.Groups[1].Value)" } else { 'v1.6.0' }

# 打包前自动关闭已打开的 PY作图小助手 窗口，避免文件被占用
$running = Get-Process -Name $AppName -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "[0/4] Closing running $AppName.exe..."
    $running | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

$ExePath = Join-Path $StudioDir "dist\$AppName.exe"
if ((-not $SkipExeBuild) -or (-not (Test-Path -LiteralPath $ExePath))) {
    Write-Host "[1/4] Building $AppName.exe ($AppVersion)..."
    & python (Join-Path $StudioDir 'build_exe.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
} else {
    Write-Host "[1/4] Using existing exe (-SkipExeBuild): $ExePath"
}

if (-not (Test-Path -LiteralPath $ExePath)) {
    throw "Built exe missing: $ExePath"
}

# 同步刷新根目录本地快捷可执行文件并回写 version.json 的 exe_sha256
$ExeHash = (Get-FileHash -LiteralPath $ExePath -Algorithm SHA256).Hash.ToLowerInvariant()
Copy-Item -LiteralPath $ExePath -Destination (Join-Path $StudioDir "$AppName.exe") -Force
$VersionJsonPath = Join-Path $StudioDir 'version.json'
if (Test-Path -LiteralPath $VersionJsonPath) {
    $verStr = $AppVersion.TrimStart('v')
    $pyOk = $false
    try {
        python -c "import json, sys; p, v, h = sys.argv[1:4]; d = json.loads(open(p, 'r', encoding='utf-8').read()); d['version'] = v; d['exe_sha256'] = h; open(p, 'w', encoding='utf-8', newline='\n').write(json.dumps(d, ensure_ascii=False, indent=4) + '\n')" "$VersionJsonPath" "$verStr" "$ExeHash"
        if ($LASTEXITCODE -eq 0) { $pyOk = $true }
    } catch {}
    if (-not $pyOk) {
        $verObj = Get-Content -LiteralPath $VersionJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $verObj.version = $verStr
        $verObj.exe_sha256 = $ExeHash
        $verJson = ($verObj | ConvertTo-Json -Depth 4) + "`n"
        [System.IO.File]::WriteAllText($VersionJsonPath, $verJson, (New-Object System.Text.UTF8Encoding($false)))
    }
    Write-Host "      Updated version.json (version=$verStr, sha256=$ExeHash)"
}

$ReleaseRoot = Join-Path $WorkspaceDir 'release_app'
$PortableDir = Join-Path $ReleaseRoot 'War3PyStudio_Portable'
$ZipPath = Join-Path $ReleaseRoot "War3PyStudio_${AppVersion}_Portable.zip"

Write-Host "[2/4] Preparing portable folder: $PortableDir"
# 如果旧绿色包里已有 saver\ 持久化记录，先备份并在构建后自动还原（若上次构建中途失败且备份已存在而 saver 为空，则保留备份）
$TempSaverBackup = Join-Path $ReleaseRoot '_saver_backup_tmp'
$existingSaverItems = @(Get-ChildItem -LiteralPath "$PortableDir\saver" -Force -ErrorAction SilentlyContinue)
if ($existingSaverItems.Count -gt 0) {
    if (Test-Path -LiteralPath $TempSaverBackup) { Remove-Item -LiteralPath $TempSaverBackup -Recurse -Force }
    Copy-Item -LiteralPath "$PortableDir\saver" -Destination $TempSaverBackup -Recurse -Force
}

if (Test-Path $PortableDir) { Remove-Item $PortableDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$PortableDir\tools", "$PortableDir\saver" | Out-Null

# 注意：发布 ZIP 必须保持 saver\ 为空（不混入个人本地 workspaces.toml），压缩完成后再还原本地便携目录的 saver\

# 复制主程序与版本校验文件
Copy-Item -LiteralPath $ExePath -Destination "$PortableDir\$AppName.exe"
if (Test-Path -LiteralPath $VersionJsonPath) {
    Copy-Item -LiteralPath $VersionJsonPath -Destination "$PortableDir\version.json"
}

# 复制全部内置纯净工具链（自研签名 32 位 runtime_sdk + 工程模板 + 32位 Python 3.14；已彻底踢除 YDWE / pakcrate / tiara / x64_renderer）
foreach ($tool in @('runtime_sdk', 'templates', 'python314-32')) {
    $src = Join-Path $ToolsDir $tool
    if (Test-Path -LiteralPath $src) {
        Write-Host "      Copying tools\$tool ..."
        Copy-Item -LiteralPath $src -Destination "$PortableDir\tools\$tool" -Recurse -Force
    }
}
# 确保绝不带入退役的 x64_renderer 目录
if (Test-Path -LiteralPath "$PortableDir\tools\runtime_sdk\x64_renderer") {
    Remove-Item -LiteralPath "$PortableDir\tools\runtime_sdk\x64_renderer" -Recurse -Force
}
# 清理 runtime_sdk 临时目录、debug_pkgs（含注入器与 .pdb）、全部 __pycache__/*.pyc（防本机路径泄露）、.gitkeep 与 distlib 可执行桩
# 注意：Windows PowerShell 5.1 中 Get-ChildItem -LiteralPath 与 -Include 混用会忽略 -Include 匹配全目录，必须统一用 Where-Object 精确按扩展名过滤！
Get-ChildItem -LiteralPath "$PortableDir\tools\runtime_sdk" -Directory -Filter '.publish-*' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\runtime_sdk" -Recurse -File -Filter '.gitkeep' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\templates" -Directory -Recurse -Filter 'debug_pkgs' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\templates" -Directory -Recurse -Filter 'pydevd_attach_to_process' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\templates" -Directory -Recurse -Filter '__pycache__' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\templates" -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Extension -in @('.pyc', '.pyo', '.pdb')
} | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\python314-32" -Directory -Recurse -Filter '__pycache__' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\python314-32" -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Extension -in @('.pyc', '.pyo', '.pdb')
} | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath "$PortableDir\tools\python314-32" -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Extension -eq '.exe' -and $_.FullName -like '*\distlib\*'
} | Remove-Item -Force -ErrorAction SilentlyContinue

# 校验自研签名 Runtime SDK 清单完整性（require_binaries=True + verify_hashes=True）
python -c "import sys; sys.path.insert(0, sys.argv[1]); from war3py_studio.core.runtime_sdk_manifest import validate_runtime_sdk_manifest; r = validate_runtime_sdk_manifest(sys.argv[2], require_binaries=True, verify_hashes=True); sys.exit(0 if r.ok else (print('SDK_MANIFEST_ERR:', '; '.join(r.errors)) or 1))" "$StudioDir" "$PortableDir\tools\runtime_sdk\abi_manifest.json"
if ($LASTEXITCODE -ne 0) {
    throw "Runtime SDK manifest integrity check failed in portable bundle."
}

# 校验自研签名 Runtime SDK、工程模板与 32 位 Python 3.14 必备文件与零旧黑盒/注入器/YDWE 红线
foreach ($req in @(
    'tools\runtime_sdk\abi_manifest.json',
    'tools\runtime_sdk\bin\mmr_engine.dll',
    'tools\runtime_sdk\bin\mmr_boot.tga',
    'tools\runtime_sdk\bin\callback',
    'tools\runtime_sdk\bin\mmr_shader_cook.exe',
    'tools\runtime_sdk\sdk\python\mmr_render.py',
    'tools\runtime_sdk\sdk\lua\mmr_render.lua',
    'tools\templates\project_base\bootstrap.py',
    'tools\templates\project_base\utils\vfx_system_client.py',
    'tools\templates\project_base\assets\vfx\fireball_explosion.mmrfx',
    'tools\templates\defense_rpg\src\gameplay\wave_spawner.py',
    'tools\python314-32\python.exe',
    'tools\python314-32\python314.dll'
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $PortableDir $req))) {
        throw "Required portable artifact missing from bundle: $req"
    }
}
$forbiddenHits = Get-ChildItem -LiteralPath $PortableDir -Recurse -Force -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -in @('ydwe', 'YDWE.exe', 'x64_renderer', 'mmr_renderer_64.exe', 'war3_imgui.dll', 'war3_anim_hook.dll', 'pakcrate', 'pakcrate-runner.exe', 'packer_deps.dll', '_pakcrate.pyd', 'tiara.ai', 'tiara.blp') -or
    $_.Name -like 'inject_dll_*.exe' -or $_.Name -like 'attach_*.dll' -or $_.Name -like 'run_code_on_dllmain_*.dll'
}
if ($forbiddenHits) {
    $names = ($forbiddenHits | ForEach-Object { $_.FullName }) -join '; '
    throw "Forbidden legacy or injector artifact leaked into portable bundle: $names"
}
# 文本级红线门禁：确保模板 JASS 不再残留 tiara.ai 引导调用
$jassScanDirs = @("$PortableDir\tools\templates") | Where-Object { Test-Path -LiteralPath $_ }
$tiaraTextHits = @()
foreach ($scanDir in $jassScanDirs) {
    $hits = Get-ChildItem -LiteralPath $scanDir -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -eq '.j' } | Select-String -Pattern '"tiara\.ai"' -ErrorAction SilentlyContinue
    if ($hits) { $tiaraTextHits += $hits }
}
if ($tiaraTextHits.Count -gt 0) {
    $locs = ($tiaraTextHits | ForEach-Object { "$($_.Path):$($_.LineNumber)" }) -join '; '
    throw "Forbidden tiara.ai JASS reference leaked into portable bundle: $locs"
}
# 模板硬编码个人开发路径门禁
$tplPathHits = Get-ChildItem -LiteralPath "$PortableDir\tools\templates" -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in @('.py', '.md', '.toml') } | Select-String -Pattern 'D:/PY项目0001|D:\\PY项目0001|C:\\Users\\Aa123123' -ErrorAction SilentlyContinue
if ($tplPathHits) {
    $locs = ($tplPathHits | ForEach-Object { "$($_.Path):$($_.LineNumber)" }) -join '; '
    throw "Hardcoded local dev path leaked into templates: $locs"
}

# 精简复制 w3pack（仅拷贝可执行文件与 1.27a 静态元数据，不带 Rust 编译缓存 target/）
$w3packExe = Join-Path $ToolsDir 'w3pack\w3pack.exe'
if (Test-Path -LiteralPath $w3packExe) {
    Write-Host "      Copying tools\w3pack (exe + 1.27a metadata) ..."
    New-Item -ItemType Directory -Force -Path "$PortableDir\tools\w3pack\data" | Out-Null
    Copy-Item -LiteralPath $w3packExe -Destination "$PortableDir\tools\w3pack\w3pack.exe" -Force
    Copy-Item -Path (Join-Path $ToolsDir 'w3pack\data\*.json') -Destination "$PortableDir\tools\w3pack\data\" -Force
    Get-ChildItem -LiteralPath (Join-Path $ToolsDir 'w3pack') -Filter '*.json' -File -ErrorAction SilentlyContinue | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path "$PortableDir\tools\w3pack" $_.Name) -Force
    }
}

# 生成双击创建桌面与开始菜单快捷方式的脚本（绝对 System32 PowerShell 路径 + 环境变量传参 + 单引号拼接，防 CWE-427 与 cmd 引号剥离）
$shortcutBat = @(
    '@echo off'
    'chcp 65001 >nul'
    'setlocal'
    'set "WAR3PY_APP_DIR=%~dp0"'
    "set `"WAR3PY_APP_VER=$AppVersion`""
    "`"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`" -NoProfile -ExecutionPolicy Bypass -Command `"`$appDir=`$env:WAR3PY_APP_DIR; `$exe=Join-Path `$appDir '$AppName.exe'; if (-not (Test-Path -LiteralPath `$exe)) { throw 'Missing $AppName.exe' }; `$ws=New-Object -ComObject WScript.Shell; foreach(`$dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { `$lnk=`$ws.CreateShortcut((Join-Path `$dir '$AppName.lnk')); `$lnk.TargetPath=`$exe; `$lnk.WorkingDirectory=`$appDir; `$lnk.IconLocation=(`$exe + ',0'); `$lnk.Description=('$AppName ' + `$env:WAR3PY_APP_VER); `$lnk.Save() }`""
    'echo [OK] Desktop and Start Menu shortcuts created.'
    'pause'
    'endlocal'
) -join "`r`n"
[System.IO.File]::WriteAllText("$PortableDir\创建桌面快捷方式.bat", $shortcutBat + "`r`n", [System.Text.Encoding]::UTF8)

# 同步最新版使用说明、CLI 文档与开源合规声明
foreach ($doc in @('使用说明.txt', 'CLI使用说明.txt', 'THIRD_PARTY_NOTICES.md', 'LICENSE')) {
    $docSrc = Join-Path $StudioDir $doc
    if (Test-Path -LiteralPath $docSrc) {
        Copy-Item -LiteralPath $docSrc -Destination (Join-Path $PortableDir $doc) -Force
    }
}

Write-Host "[3/4] Compressing portable package (atomic temp .zip + integrity verify) -> $ZipPath ..."
$ZipTmpPath = Join-Path $ReleaseRoot ".tmp_War3PyStudio_${AppVersion}_Portable.zip"
if (Test-Path -LiteralPath $ZipTmpPath) { Remove-Item -LiteralPath $ZipTmpPath -Force }
Compress-Archive -Path $PortableDir -DestinationPath $ZipTmpPath -CompressionLevel Optimal -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zchk = [System.IO.Compression.ZipFile]::OpenRead($ZipTmpPath)
$zEntryCount = $zchk.Entries.Count
$zchk.Dispose()
if ($zEntryCount -lt 10) { throw "Portable ZIP verification failed (entries=$zEntryCount)" }
Get-ChildItem -LiteralPath $ReleaseRoot -Filter 'War3PyStudio_*_Portable.zip*' -ErrorAction SilentlyContinue | Where-Object { $_.FullName -ne $ZipTmpPath } | Remove-Item -Force -ErrorAction SilentlyContinue
Move-Item -LiteralPath $ZipTmpPath -Destination $ZipPath -Force
$ZipHash = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText("${ZipPath}.sha256", "$ZipHash  $(Split-Path -Leaf $ZipPath)`n", (New-Object System.Text.UTF8Encoding($false)))

# Windows Defender 零威胁实扫门禁（拷贝至纯 ASCII 临时路径规避 MpCmdRun 代码页跳过中文路径问题；缺失时 Fail-Closed）
$MpCmd = Join-Path $env:ProgramFiles 'Windows Defender\MpCmdRun.exe'
if (-not (Test-Path -LiteralPath $MpCmd)) {
    if ($AllowSkipDefender) {
        Write-Host "[3.5/4] WARN: MpCmdRun.exe missing, skipped due to -AllowSkipDefender."
    } else {
        throw "Windows Defender MpCmdRun.exe not found at $MpCmd (Fail-Closed; pass -AllowSkipDefender for local offline dev only)."
    }
} else {
    Write-Host "[3.5/4] Scanning EXE & portable ZIP with Windows Defender (ASCII copy) ..."
    $scanTemp = Join-Path $env:TEMP ("war3py_defscan_" + $PID)
    New-Item -ItemType Directory -Force -Path $scanTemp | Out-Null
    try {
        foreach ($pair in @(
            @{ Src = $ExePath; Dst = (Join-Path $scanTemp 'War3PyStudio.exe') },
            @{ Src = $ZipPath; Dst = (Join-Path $scanTemp 'War3PyStudio_Portable.zip') }
        )) {
            Copy-Item -LiteralPath $pair.Src -Destination $pair.Dst -Force
            $scanOut = & $MpCmd -Scan -ScanType 3 -DisableRemediation -File $pair.Dst 2>&1 | Out-String
            $scanExit = $LASTEXITCODE
            if ($scanExit -ne 0 -or ($scanOut -match 'was skipped') -or (-not ($scanOut -match 'found no threats'))) {
                throw "Windows Defender scan failed for $($pair.Src) (exit=$scanExit): $scanOut"
            }
        }
        Write-Host "      Windows Defender: 0 threats (EXE + ZIP verified)"
    } finally {
        Remove-Item -LiteralPath $scanTemp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# 压缩完成后，再把本地便携目录原有的 saver\ 持久化配置还原回目录（不影响纯净发布 ZIP）
if (Test-Path -LiteralPath $TempSaverBackup) {
    Get-ChildItem -LiteralPath $TempSaverBackup -Force -ErrorAction SilentlyContinue | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination "$PortableDir\saver" -Recurse -Force
    }
    Remove-Item -LiteralPath $TempSaverBackup -Recurse -Force
}

$dirSize = [math]::Round(((Get-ChildItem $PortableDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 2)
$zipSize = [math]::Round(((Get-Item $ZipPath).Length / 1MB), 2)
Write-Host "[4/4] Done! Portable folder: ${dirSize} MB | ZIP archive: ${zipSize} MB"
