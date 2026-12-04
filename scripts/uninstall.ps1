<#
.SYNOPSIS
    Uninstalls the agy-pulse NTFS junction while preserving telemetry data and settings.
.DESCRIPTION
    Removes ONLY the NTFS junction at ~/.gemini/config/plugins/agy-pulse.
    Preserves ~/.gemini/antigravity/plugin_data/agy-pulse/ (telemetry.db, settings.json)
    and the local repository directory.
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [string]$TargetDir = (Join-Path $HOME ".gemini\config\plugins\agy-pulse")
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$DataDir = Join-Path $HOME ".gemini\antigravity\plugin_data\agy-pulse"

function Write-Step([string]$Message) {
    Write-Host "[agy-pulse] $Message"
}

Write-Step "Junction target : $TargetDir"
Write-Step "Preserved data  : $DataDir"
if ($DryRun) {
    Write-Step "Mode            : DRY RUN (no filesystem changes will be made)"
}

if (-not (Test-Path $TargetDir)) {
    Write-Step "Junction does not exist at $TargetDir. Nothing to remove."
    exit 0
}

$item = Get-Item -LiteralPath $TargetDir -Force
$isReparse = [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)

if (-not $isReparse) {
    throw "Refusing to remove '$TargetDir' because it is not an NTFS junction/reparse point."
}

if ($DryRun) {
    Write-Step "[DryRun] Would remove NTFS Junction: $TargetDir"
    Write-Step "[DryRun] Would preserve plugin data directory: $DataDir"
} else {
    [System.IO.Directory]::Delete($TargetDir)
    Write-Step "Removed NTFS Junction: $TargetDir"
    Write-Step "Preserved telemetry data at: $DataDir"
}

exit 0
