<#
.SYNOPSIS
    Uninstalls the agy-pulse plugin directory while preserving telemetry data and settings.
.DESCRIPTION
    Removes ONLY the managed agy-pulse install directory (or legacy NTFS junction) at
    ~/.gemini/config/plugins/agy-pulse. Safely unlinks any internal .venv junction first
    so the source repository's .venv is never affected.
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
$MarkerFile = Join-Path $TargetDir ".agy-pulse-managed"

function Write-Step([string]$Message) {
    Write-Host "[agy-pulse] $Message"
}

Write-Step "Install target  : $TargetDir"
Write-Step "Preserved data  : $DataDir"
if ($DryRun) {
    Write-Step "Mode            : DRY RUN (no filesystem changes will be made)"
}

if (-not (Test-Path $TargetDir)) {
    Write-Step "Plugin directory does not exist at $TargetDir. Nothing to remove."
    exit 0
}

$item = Get-Item -LiteralPath $TargetDir -Force
$isReparse = [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
$isManaged = Test-Path $MarkerFile

if (-not $isReparse -and -not $isManaged) {
    throw "Refusing to remove '$TargetDir' because it is neither an NTFS junction nor an agy-pulse managed install."
}

if ($DryRun) {
    Write-Step "[DryRun] Would remove installed plugin at: $TargetDir"
    Write-Step "[DryRun] Would preserve plugin data directory: $DataDir"
} else {
    if ($isReparse) {
        [System.IO.Directory]::Delete($TargetDir)
    } else {
        $targetVenv = Join-Path $TargetDir ".venv"
        if (Test-Path $targetVenv) {
            $vItem = Get-Item -LiteralPath $targetVenv -Force
            if ([bool]($vItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                [System.IO.Directory]::Delete($targetVenv)
            }
        }
        Remove-Item -LiteralPath $TargetDir -Recurse -Force
    }
    Write-Step "Removed installed plugin at: $TargetDir"
    Write-Step "Preserved telemetry data at: $DataDir"
}

exit 0
