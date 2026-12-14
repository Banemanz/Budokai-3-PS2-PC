param(
    [ValidateSet('build','fast','conservative','play','smoke','inspect','diagnose')][string]$Mode = 'build',
    [string]$Iso = ''
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
$Native = Join-Path $Root 'upstream\ps2-native-recomp'
$Decomp = Join-Path $Root 'upstream\Budokai3Decomp'
$Portable = Join-Path $Native 'tools\portable'
$Python = Join-Path $Portable 'python\python.exe'
$IsBuild = $Mode -in @('build','fast','conservative')
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072

function Get-Source([string]$Owner,[string]$Name,[string]$Marker) {
    $parent = Join-Path $Root 'upstream'
    $dest = Join-Path $parent $Name
    if (Test-Path -LiteralPath (Join-Path $dest $Marker) -PathType Leaf) { return }
    if (Test-Path -LiteralPath $dest) { throw "Incomplete source folder: $dest. Move it aside and retry." }
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    $scratch = Join-Path $parent ('.fetch-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $scratch | Out-Null
    try {
        $url = "https://codeload.github.com/$Owner/$Name/zip/refs/heads/main"
        $zip = Join-Path $scratch 'source.zip'
        Write-Host "Downloading $Owner/$Name ..."
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
        $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
        Expand-Archive -LiteralPath $zip -DestinationPath $scratch
        $source = Join-Path $scratch "$Name-main"
        if (-not (Test-Path -LiteralPath (Join-Path $source $Marker) -PathType Leaf)) { throw "Unexpected layout in $Name archive" }
        @{url=$url;zip_sha256=$hash} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $source '.b3-source.json') -Encoding ASCII
        Move-Item -LiteralPath $source -Destination $dest
    } finally { Remove-Item -LiteralPath $scratch -Recurse -Force -ErrorAction SilentlyContinue }
}
try {
    if ($Iso) { $Iso = (Resolve-Path -LiteralPath $Iso).ProviderPath }
    if ($IsBuild) {
        $isoCandidates = @(Get-ChildItem -LiteralPath $Root -File | Where-Object {$_.Extension -eq '.iso'})
        if (-not $Iso -and $isoCandidates.Count -eq 0) {
            throw 'Place your original USA Budokai 3 ISO beside Build.cmd or drag the ISO onto Build.cmd.'
        }
        Get-Source 'exoteric33' 'ps2-native-recomp' 'scripts\port.sh'
        Get-Source 'manumastro' 'Budokai3Decomp' 'config\SLUS_209.98.yaml'
        if (-not (Test-Path -LiteralPath (Join-Path $Native 'scripts\portable.ps1'))) { throw 'Upstream portable tool setup not found.' }
        # Run upstream in a separate PowerShell so its exit/strict-mode settings cannot affect this script.
        & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Native 'scripts\portable.ps1')
        if ($LASTEXITCODE -ne 0) { throw 'Portable compiler setup failed; see console output.' }
    }
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'Portable Python missing. Run Build.cmd first.' }
    $action = $Mode
    $extra = @()
    if ($IsBuild) {
        $action = 'build'
        $extra += '--play'
        if ($Mode -eq 'fast') {$extra += '--fast'}
        if ($Mode -eq 'conservative') {$extra += @('--named-only','--raw-analysis')}
    }
    if ($Iso) {$extra += @('--iso',$Iso)}
    & $Python -X utf8 (Join-Path $PSScriptRoot 'b3.py') $action @extra
    if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
    exit 0
} catch { Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red; exit 1 }
