[CmdletBinding()]
param(
    [switch]$Start
)

$ErrorActionPreference = 'Stop'

$repoRoot = $PSScriptRoot
$frontendRoot = Join-Path $repoRoot 'frontend'
$python = Join-Path (Join-Path (Join-Path $repoRoot '.venv') 'Scripts') 'python.exe'
$nodeModules = Join-Path $frontendRoot 'node_modules'
$hiddenLock = Join-Path $nodeModules '.package-lock.json'
$viteCmd = Join-Path $nodeModules '.bin\vite.cmd'
$packageJson = Join-Path $frontendRoot 'package.json'
$packageLock = Join-Path $frontendRoot 'package-lock.json'

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)] [string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory
    )

    $previousLocation = Get-Location
    try {
        if ($WorkingDirectory) {
            Set-Location -LiteralPath $WorkingDirectory
        }

        $global:LASTEXITCODE = 0
        if ($Arguments.Count -gt 0) {
            & $FilePath @Arguments
        }
        else {
            & $FilePath
        }

        $exitCode = $global:LASTEXITCODE
        if ($exitCode -ne 0) {
            $displayArgs = if ($Arguments.Count -gt 0) { ' ' + ($Arguments -join ' ') } else { '' }
            throw "Command failed with exit code ${exitCode}: ${FilePath}${displayArgs}"
        }
    }
    finally {
        Set-Location -LiteralPath $previousLocation.Path
    }
}

function Test-NpmInstallNeeded {
    if (-not (Test-Path -LiteralPath $nodeModules -PathType Container)) { return $true }
    if (-not (Test-Path -LiteralPath $hiddenLock -PathType Leaf)) { return $true }
    if (-not (Test-Path -LiteralPath $viteCmd -PathType Leaf)) { return $true }

    $installedAt = (Get-Item -LiteralPath $hiddenLock).LastWriteTimeUtc
    foreach ($manifest in @($packageJson, $packageLock)) {
        if (-not (Test-Path -LiteralPath $manifest -PathType Leaf)) { return $true }
        if ((Get-Item -LiteralPath $manifest).LastWriteTimeUtc -gt $installedAt) { return $true }
    }
    return $false
}

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Missing $python. Create the virtual environment and install its dependencies first."
}

$npmCommand = Get-Command npm -CommandType Application -ErrorAction Stop | Select-Object -First 1
$npm = $npmCommand.Source

Write-Host '==> Building flood overlay'
Invoke-NativeChecked -FilePath $python -Arguments @('-B', 'scripts/build_flood_overlay.py') -WorkingDirectory $repoRoot

Write-Host '==> Building routing graph'
Invoke-NativeChecked -FilePath $python -Arguments @('-B', 'scripts/build_routing_graph.py') -WorkingDirectory $repoRoot

if (Test-NpmInstallNeeded) {
    Write-Host '==> Installing frontend dependencies'
    Invoke-NativeChecked -FilePath $npm -Arguments @('install') -WorkingDirectory $frontendRoot
}
else {
    Write-Host '==> Frontend dependencies are up to date; skipping npm install'
}

Write-Host '==> Preparing browser data'
Invoke-NativeChecked -FilePath $npm -Arguments @('run', 'prepare:data') -WorkingDirectory $frontendRoot

if ($Start) {
    Write-Host '==> Starting dashboard with npm run dev (press Ctrl+C to stop)'
    Invoke-NativeChecked -FilePath $npm -Arguments @('run', 'dev') -WorkingDirectory $frontendRoot
}
else {
    Write-Host 'Setup complete. Next: cd frontend; npm run dev'
}
