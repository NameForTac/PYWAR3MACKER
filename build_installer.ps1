[CmdletBinding()]
param(
    [switch]$SkipPortableBuild,
    [switch]$NoSign,
    [switch]$AllowSkipDefender,
    [string]$CertSubject = 'CN=MMR',
    [string]$TimestampUrl = 'http://timestamp.digicert.com'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$release = Join-Path $PSScriptRoot 'release_app'
$portable = Join-Path $release 'War3PyStudio_Portable'
$exe = Join-Path $portable 'PY作图小助手.exe'
$manifest = Join-Path $portable 'version.json'
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Find-InstallerTool([string[]]$Paths) {
    foreach ($candidate in $Paths) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return $candidate
        }
    }
}

function Get-ReleaseHash([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-ReleaseAsset([string]$Path, [string]$BaseUrl) {
    $file = Get-Item -LiteralPath $Path
    return [ordered]@{
        file = $file.Name
        sha256 = Get-ReleaseHash $Path
        size_bytes = $file.Length
        urls = @("$BaseUrl/$($file.Name)")
    }
}

function Write-ReleaseIndex(
    [string]$SetupPath, [string]$PortableZip, [string]$OutputPath,
    [string]$AbiPath = (Join-Path $PSScriptRoot 'tools\runtime_sdk\abi_manifest.json'),
    [string]$PackagePath = (Join-Path $PSScriptRoot '..\outputs\sdk_releases\sdk_packages.json')
) {
    $baseUrl = "https://github.com/NameForTac/PYWAR3MACKER/releases/download/v$version"
    $app = [ordered]@{
        version = $version
        changelog = ''
        installer = Get-ReleaseAsset $SetupPath $baseUrl
    }
    if ($info.PSObject.Properties['changelog']) { $app['changelog'] = [string]$info.changelog }
    if (Test-Path -LiteralPath $PortableZip -PathType Leaf) {
        $app['portable'] = Get-ReleaseAsset $PortableZip $baseUrl
    }
    $abi = [IO.File]::ReadAllText($AbiPath) | ConvertFrom-Json
    $sdk = [ordered]@{
        sdk_version = [string]$abi.sdk_version
        abi_version = [int]$abi.abi_version
        min_studio_abi = [int]$abi.min_studio_abi
        available = $false
    }
    if (Test-Path -LiteralPath $PackagePath -PathType Leaf) {
        $rawPkg = [IO.File]::ReadAllText($PackagePath) | ConvertFrom-Json
        $pkg = $rawPkg
        if ($rawPkg.PSObject.Properties['sdk_packages'] -and $rawPkg.sdk_packages) {
            $entries = @($rawPkg.sdk_packages)
            $matched = @($entries | Where-Object {
                $_.PSObject.Properties['sdk_version'] -and [string]$_.sdk_version -eq $sdk.sdk_version
            })
            $pkg = if ($matched.Count -gt 0) { $matched[0] } elseif ($entries.Count -gt 0) { $entries[0] } else { $null }
        }
        $pkgSha = if ($null -ne $pkg -and $pkg.PSObject.Properties['archive_sha256']) { [string]$pkg.archive_sha256 } else { '' }
        if ($null -eq $pkg -or
            ($pkg.PSObject.Properties['sdk_version'] -and [string]$pkg.sdk_version -ne $sdk.sdk_version) -or
            $pkgSha -notmatch '^[a-fA-F0-9]{64}$') {
            throw 'SDK package version or SHA-256 is invalid'
        }
        $archiveName = "War3PyStudio_SDK_v$($sdk.sdk_version).zip"
        if ($pkg.PSObject.Properties['archive_url'] -and $pkg.archive_url) {
            $archiveName = [IO.Path]::GetFileName(([string]$pkg.archive_url -split '[?#]')[0])
        }
        if ($archiveName -notmatch '^[a-zA-Z0-9_.+-]+\.zip$') { throw 'Invalid SDK archive filename' }
        $sdk['file'] = $archiveName
        $sdk['sha256'] = $pkgSha.ToLowerInvariant()
        $sdk['size_bytes'] = 0
        if ($pkg.PSObject.Properties['archive_size_bytes']) {
            $sdk['size_bytes'] = [long]$pkg.archive_size_bytes
        }
        $sdk['urls'] = @("$baseUrl/$archiveName")
        $sdk['available'] = $true
    }
    $index = [ordered]@{
        schema_version = 1
        channel = 'stable'
        generated_at_utc = [DateTime]::UtcNow.ToString('o')
        app = $app
        sdk = $sdk
    }
    $pending = Join-Path $work 'latest.json'
    [IO.File]::WriteAllText($pending, ($index | ConvertTo-Json -Depth 12), $utf8)
    Move-Item -LiteralPath $pending -Destination $OutputPath -Force
}

function Set-ReleaseSignature([string]$Path) {
    $servers = @($TimestampUrl, 'http://timestamp.digicert.com', 'http://timestamp.sectigo.com',
                 'http://ts.ssl.com') | Select-Object -Unique
    foreach ($server in $servers) {
        & $signTool sign /sha1 $cert.Thumbprint /fd SHA256 /tr $server /td SHA256 $Path
        if ($LASTEXITCODE -eq 0) {
            $sig = Get-AuthenticodeSignature -LiteralPath $Path
            if ($sig.Status -notin @('NotSigned', 'HashMismatch') -and
                $null -ne $sig.SignerCertificate -and
                $null -ne $sig.TimeStamperCertificate -and
                $sig.SignerCertificate.Thumbprint -eq $cert.Thumbprint) {
                return
            }
        }
        Write-Warning "Signing or timestamp verification failed with $server"
    }
    throw "No verified RFC3161 signature for $Path"
}

function Test-ReleaseDefender([string]$Path) {
    $platform = Join-Path $env:ProgramData 'Microsoft\Windows Defender\Platform'
    $paths = @(Get-ChildItem -Path "$platform\*\MpCmdRun.exe" -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -ExpandProperty FullName)
    $scanner = Find-InstallerTool ($paths + "$env:ProgramFiles\Windows Defender\MpCmdRun.exe")
    if (-not $scanner) {
        if ($AllowSkipDefender) { Write-Warning 'Defender unavailable, scan skipped'; return }
        throw 'MpCmdRun.exe not found'
    }
    $temp = [IO.Path]::GetTempPath()
    if ($temp -match '[^\x00-\x7F]') {
        $temp = (New-Object -ComObject Scripting.FileSystemObject).GetFolder($temp).ShortPath
    }
    if ($temp -match '[^\x00-\x7F]') { throw 'Defender requires an ASCII TEMP directory' }
    $copy = Join-Path $temp ("War3PyScan_" + [guid]::NewGuid().ToString('N') + '.exe')
    try {
        [IO.File]::Copy($Path, $copy)
        if ((Get-ReleaseHash $copy) -ne (Get-ReleaseHash $Path)) { throw 'Scan copy mismatch' }
        $report = & $scanner -Scan -ScanType 3 -File $copy -DisableRemediation
        $code = $LASTEXITCODE
        $summary = $report -join [Environment]::NewLine
        Write-Host $summary
        if ($code -ne 0 -or $summary -notmatch '(?i)found no threats|no threats found|\b0 threats?\b|未发现.*威胁|没有发现.*威胁|未检测到.*威胁') {
            throw "Defender did not confirm zero threats (exit $code)"
        }
    } finally {
        Remove-Item -LiteralPath $copy -Force -ErrorAction SilentlyContinue
    }
}

$iscc = Find-InstallerTool @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
)
if (-not $iscc) { throw 'Inno Setup 6 ISCC.exe not found' }
if (-not $SkipPortableBuild) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'build_portable.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'Portable build failed' }
}
$info = [IO.File]::ReadAllText($manifest) | ConvertFrom-Json
$version = [string]$info.version
if ($version -notmatch '^\d+(\.\d+){1,3}([-+][A-Za-z0-9.-]+)?$') { throw 'Invalid version' }
if (-not $NoSign) {
    $kits = @("${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe",
              "$env:ProgramFiles\Windows Kits\10\bin\*\x64\signtool.exe")
    $signTool = Get-ChildItem -Path $kits -File -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
    if (-not $signTool) { throw 'Windows SDK signtool.exe not found' }
    $cert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert |
        Where-Object { $_.HasPrivateKey -and $_.Subject -eq $CertSubject -and
                       $_.NotBefore -le (Get-Date) -and $_.NotAfter -gt (Get-Date) } |
        Sort-Object NotAfter -Descending | Select-Object -First 1
    if (-not $cert) { throw "No valid code signing certificate for $CertSubject" }
    Set-ReleaseSignature $exe
}
$info | Add-Member -Force -NotePropertyName exe_sha256 -NotePropertyValue (Get-ReleaseHash $exe)
$info.PSObject.Properties.Remove('installer_file')
$info.PSObject.Properties.Remove('installer_sha256')
[IO.File]::WriteAllText($manifest, ($info | ConvertTo-Json -Depth 32), $utf8)
$name = "War3PyStudio_v$($version)_Setup.exe"
$setup = Join-Path $release $name
$work = Join-Path $release ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $candidate = Join-Path $work $name
    & $iscc "/DMyAppVersion=$version" "/DSourceDir=$portable" "/DOutputDir=$work" (Join-Path $PSScriptRoot 'installer\War3PyStudio.iss')
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $candidate)) { throw 'ISCC build failed' }
    if (-not $NoSign) { Set-ReleaseSignature $candidate }
    $hash = Get-ReleaseHash $candidate
    Test-ReleaseDefender $candidate
    if ($hash -ne (Get-ReleaseHash $candidate)) { throw 'Installer changed during scan' }
    Move-Item -LiteralPath $candidate -Destination $setup -Force
    [IO.File]::WriteAllText("$setup.sha256", "$hash  $name" + [Environment]::NewLine, [Text.Encoding]::ASCII)
    $info | Add-Member -Force -NotePropertyName installer_file -NotePropertyValue $name
    $info | Add-Member -Force -NotePropertyName installer_sha256 -NotePropertyValue $hash
    [IO.File]::WriteAllText($manifest, ($info | ConvertTo-Json -Depth 32) + "`n", $utf8)
    Copy-Item -LiteralPath $exe -Destination $release -Force
    Copy-Item -LiteralPath $manifest -Destination $release -Force
    Copy-Item -LiteralPath $exe -Destination (Join-Path $PSScriptRoot 'PY作图小助手.exe') -Force
    Copy-Item -LiteralPath $manifest -Destination (Join-Path $PSScriptRoot 'version.json') -Force
    $zipPath = Join-Path $release "War3PyStudio_v$($version)_Portable.zip"
    Write-ReleaseIndex $setup $zipPath (Join-Path $release 'latest.json')
    Write-Host "Installer ready: $setup ($hash)"
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
