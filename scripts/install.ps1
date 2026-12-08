<#
.SYNOPSIS
    Installs the agy-pulse Antigravity plugin on Windows using a plugin-local .venv and a managed plugin directory.
.DESCRIPTION
    - Creates a plugin-local Python virtual environment at <repo>\.venv (never modifies global Python).
    - Installs pinned dependencies from requirements.txt into .venv.
    - Installs runtime plugin files into a real directory at ~/.gemini/config/plugins/agy-pulse
      (required on Windows because Antigravity's directory scanner skips top-level NTFS junctions)
      and links <TargetDir>\.venv -> <repo>\.venv via NTFS junction (no Administrator rights required).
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
$MarkerFile = Join-Path $TargetDir ".agy-pulse-managed"

$RuntimeFiles = @(
    "plugin.json",
    "hooks.json",
    "mcp_config.json",
    "requirements.txt",
    "README.md"
)
$RuntimeDirs = @(
    "assets",
    "bridge",
    "core",
    "hooks",
    "mcp",
    "scripts",
    "sidecars",
    "skills",
    "ui"
)

function Write-Step([string]$Message) {
    Write-Host "[agy-pulse] $Message"
}

Write-Step "Repo root : $RepoRoot"
Write-Step "Venv path : $VenvDir"
Write-Step "Target    : $TargetDir (managed sync + .venv NTFS Junction)"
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

# 4. Sync runtime files into real plugin directory + link .venv via NTFS Junction
if ($DryRun) {
    Write-Step "[DryRun] Would ensure parent directory exists: $PluginsParent"
    Write-Step "[DryRun] Would sync runtime plugin files to real directory: $TargetDir"
    Write-Step "[DryRun] Would link .venv via NTFS Junction: $TargetDir\.venv -> $VenvDir"
} else {
    if (-not (Test-Path $PluginsParent)) {
        New-Item -ItemType Directory -Path $PluginsParent -Force | Out-Null
    }
    if (Test-Path $TargetDir) {
        $item = Get-Item -LiteralPath $TargetDir -Force
        $isReparse = [bool]($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
        if ($isReparse) {
            Write-Step "Replacing top-level NTFS Junction with managed real directory (required for Windows plugin discovery)..."
            [System.IO.Directory]::Delete($TargetDir)
            New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
        } elseif (-not (Test-Path $MarkerFile)) {
            throw "Target path '$TargetDir' already exists and is not managed by agy-pulse. Move or remove it manually before installing."
        }
    } else {
        Write-Step "Creating managed plugin directory at $TargetDir..."
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
    }

    foreach ($file in $RuntimeFiles) {
        $src = Join-Path $RepoRoot $file
        if (Test-Path $src) {
            Copy-Item -LiteralPath $src -Destination (Join-Path $TargetDir $file) -Force
        }
    }

    foreach ($dir in $RuntimeDirs) {
        $srcDir = Join-Path $RepoRoot $dir
        $dstDir = Join-Path $TargetDir $dir
        if (Test-Path $srcDir) {
            & robocopy $srcDir $dstDir /MIR /XD "__pycache__" ".pytest_cache" "node_modules" /XF "*.pyc" "*.pyo" /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
            if ($LASTEXITCODE -ge 8) {
                throw "robocopy failed syncing '$dir' (exit code $LASTEXITCODE)."
            }
        }
    }

    $TargetVenv = Join-Path $TargetDir ".venv"
    if (Test-Path $TargetVenv) {
        $vItem = Get-Item -LiteralPath $TargetVenv -Force
        if ([bool]($vItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
            [System.IO.Directory]::Delete($TargetVenv)
        } else {
            throw "Unexpected non-junction .venv inside '$TargetDir'."
        }
    }
    New-Item -ItemType Junction -Path $TargetVenv -Target $VenvDir | Out-Null

    [System.IO.File]::WriteAllText($MarkerFile, "source=$RepoRoot`n", [System.Text.UTF8Encoding]::new($false))
    Write-Step "Synced runtime files and linked .venv Junction -> $VenvDir"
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

Write-Step "Installation complete. Open customization://agy-pulse in Antigravity to verify."
exit 0
