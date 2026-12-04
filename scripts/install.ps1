<#
.SYNOPSIS
    Installs the agy-pulse Antigravity plugin on Windows using a plugin-local .venv and an NTFS junction.
.DESCRIPTION
    - Creates a plugin-local Python virtual environment at <repo>\.venv (never modifies global Python).
    - Installs pinned dependencies from requirements.txt into .venv.
    - Creates an NTFS directory junction at ~/.gemini/config/plugins/agy-pulse (no Administrator rights required).
    - Initializes the local SQLite telemetry database at ~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db.
    - Never modifies global Antigravity configuration or removes existing plugins/skills.
#>
[CmdletBinding()]
param(
    [switch]$DryRun,
    [string]$TargetDir = (Join-Path $HOME ".gemini\config\plugins\agy-pulse"),
    [string]$PythonExe = "python"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$ReqFile = Join-Path $RepoRoot "requirements.txt"
$PluginsParent = Split-Path -Parent $TargetDir

function Write-Step([string]$Message) {
    Write-Host "[agy-pulse] $Message"
}

Write-Step "Repo root : $RepoRoot"
Write-Step "Venv path : $VenvDir"
Write-Step "Junction  : $TargetDir -> $RepoRoot"
if ($DryRun) {
    Write-Step "Mode      : DRY RUN (no filesystem changes will be made)"
}

# 1. Verify Python is available
$pythonCmd = Get-Command $PythonExe -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw "Python executable '$PythonExe' not found in PATH."
}
Write-Step "Using Python: $($pythonCmd.Source)"

# 2. Create plugin-local .venv
if (-not (Test-Path $VenvPython)) {
    if ($DryRun) {
        Write-Step "[DryRun] Would create plugin-local venv: $PythonExe -m venv `"$VenvDir`""
    } else {
        Write-Step "Creating plugin-local virtual environment..."
        & $PythonExe -m venv $VenvDir
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create virtual environment at $VenvDir (exit code $LASTEXITCODE)."
        }
    }
} else {
    Write-Step "Plugin-local .venv already exists."
}

# 3. Install pinned requirements into .venv
if (-not (Test-Path $ReqFile)) {
    throw "requirements.txt not found at $ReqFile"
}
if ($DryRun) {
    Write-Step "[DryRun] Would install pinned requirements into .venv: `"$VenvPython`" -m pip install -r `"$ReqFile`""
} else {
    Write-Step "Installing pinned dependencies into .venv..."
    & $VenvPython -m pip install --disable-pip-version-check -r $ReqFile
    if ($LASTEXITCODE -ne 0) {
        throw "pip install failed with exit code $LASTEXITCODE."
    }
}

# 4. Create NTFS Junction (no admin required)
if ($DryRun) {
    Write-Step "[DryRun] Would ensure parent directory exists: $PluginsParent"
    Write-Step "[DryRun] Would create NTFS Junction: $TargetDir -> $RepoRoot"
} else {
    if (-not (Test-Path $PluginsParent)) {
        New-Item -ItemType Directory -Path $PluginsParent -Force | Out-Null
    }
    if (Test-Path $TargetDir) {
        $item = Get-Item -LiteralPath $TargetDir -Force
        $isReparse = [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
        if ($isReparse) {
            $existingTarget = ($item.Target | Select-Object -First 1)
            if ($existingTarget -and ((Resolve-Path $existingTarget).Path -ieq $RepoRoot)) {
                Write-Step "NTFS Junction already points to $RepoRoot."
            } else {
                Write-Step "Updating existing NTFS Junction at $TargetDir..."
                [System.IO.Directory]::Delete($TargetDir)
                New-Item -ItemType Junction -Path $TargetDir -Target $RepoRoot | Out-Null
            }
        } else {
            throw "Target path '$TargetDir' already exists as a regular directory. Move or remove it manually before installing."
        }
    } else {
        Write-Step "Creating NTFS Junction at $TargetDir..."
        New-Item -ItemType Junction -Path $TargetDir -Target $RepoRoot | Out-Null
    }
}

# 5. Initialize SQLite telemetry database
if ($DryRun) {
    Write-Step "[DryRun] Would initialize telemetry.db via core.db.init_db()"
} else {
    Write-Step "Initializing local telemetry database..."
    $env:PYTHONPATH = $RepoRoot
    & $VenvPython -c "from core import db, paths; p = paths.get_db_path(); db.init_db(p); print(p)"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to initialize telemetry database (exit code $LASTEXITCODE)."
    }
}

Write-Step "Installation complete. Reload Antigravity Plugins Manager to enable agy-pulse."
exit 0
