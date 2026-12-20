#requires -Version 5.1
<#
.SYNOPSIS
Install tkll on Windows x64. With no arguments, use the latest GitHub release.
.EXAMPLE
.\scripts\install-cli.ps1 -Release v0.0.3
.EXAMPLE
.\scripts\install-cli.ps1 -Local target\release\tkll.exe -BinDir .\bin
.EXAMPLE
.\scripts\install-cli.ps1 -Uninstall
#>
[CmdletBinding(DefaultParameterSetName='Download', PositionalBinding=$false)]
param(
    [Parameter(ParameterSetName='Download')]
    [ValidatePattern('^v[0-9]+\.[0-9]+\.[0-9]+$')]
    [string] $Release,
    [Parameter(Mandatory, ParameterSetName='Local')]
    [string] $Local,
    [Parameter(Mandatory, ParameterSetName='Remove')]
    [switch] $Uninstall,
    [string] $BinDir = (Join-Path $HOME '.local\bin')
)
$ErrorActionPreference = 'Stop'
$repo = 'billstark001/tekelili'
$directory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BinDir)
$dest = Join-Path $directory 'tkll.exe'
$existing = Get-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue
if ($existing -and ($existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
    throw "Refusing to replace $dest"
}
if ($Uninstall) {
    if ($existing) { Remove-Item -LiteralPath $dest }
    return
}

# Keep the candidate on the same volume. Publish only after all checks succeed.
[IO.Directory]::CreateDirectory($directory) | Out-Null
$work = Join-Path $directory ('.tkll.' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $candidate = Join-Path $work 'tkll.exe'
    if ($Local) {
        $source = Get-Item -LiteralPath $Local
        if ($source.PSIsContainer) { throw 'Expected a local executable' }
        [IO.File]::Copy($source.FullName, $candidate)
    } else {
        if (($env:PROCESSOR_ARCHITEW6432, $env:PROCESSOR_ARCHITECTURE) -notcontains 'AMD64') {
            throw 'The Windows release requires x64'
        }
        if (!$Release) {
            $Release = gh release view -R $repo --json tagName --jq .tagName
            if ($LASTEXITCODE -ne 0 -or !$Release) { throw 'Cannot resolve the latest release' }
        }
        if ($Release -cnotmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid release tag' }
        $name = "tkll-$Release-windows-x64.zip"
        gh release download $Release -R $repo -D $work -p SHA256SUMS -p $name
        if ($LASTEXITCODE -ne 0) { throw "Cannot download $name" }
        $entries = @(Get-Content -LiteralPath (Join-Path $work 'SHA256SUMS') |
            Where-Object { ($_ -split '\s+', 2)[1] -ceq $name })
        if ($entries.Count -ne 1 -or $entries[0] -cnotmatch '^([0-9a-f]{64})\s+') {
            throw "Expected one checksum for $name"
        }
        $zip = Join-Path $work $name
        if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $Matches[1]) {
            throw "SHA-256 mismatch for $name"
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead($zip)
        try {
            if ($archive.Entries.Count -ne 1 -or $archive.Entries[0].FullName -cne 'tkll.exe') {
                throw 'Expected a single tkll.exe entry'
            }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.Entries[0], $candidate)
        } finally { $archive.Dispose() }
    }
    $version = & $candidate --version
    if ($LASTEXITCODE -ne 0 -or $version -isnot [string] -or $version -cnotmatch '^tkll [0-9]+\.[0-9]+\.[0-9]+$') {
        throw 'Unexpected CLI version'
    }
    if ($Release -and $version -cne "tkll $($Release.Substring(1))") { throw "Unexpected $version" }
    # The image may briefly remain mapped after --version exits. Retry only
    # sharing violations, never delete the old binary to make room.
    for ($attempt = 0; ; $attempt++) {
        try {
            if ($existing) {
                [IO.File]::Replace($candidate, $dest, (Join-Path $work 'previous.exe'))
            } else {
                [IO.File]::Move($candidate, $dest)
            }
            break
        } catch [IO.IOException] {
            if (($_.Exception.HResult -band 0xffff) -ne 32 -or $attempt -ge 15) { throw }
            Start-Sleep -Milliseconds 100
        }
    }
    Write-Output "Installed $version at $dest"
    if (($env:PATH -split ';') -notcontains $directory) {
        Write-Output "To use tkll, add this directory to PATH: $directory"
    }
} finally {
    # All downloads and the backup are direct children of our staging directory.
    Get-ChildItem -LiteralPath $work -File -Force | Remove-Item -Force
    Remove-Item -LiteralPath $work
}
