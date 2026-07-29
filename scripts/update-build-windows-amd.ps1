[CmdletBinding()]
param(
    [switch]$SkipUpdate,
    [switch]$SkipSetup,
    [string]$ModelsDirectory,
    [ValidateSet("Auto", "FastForward", "Rebase")]
    [string]$UpdateMode = "Auto"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $repoRoot
try {
    $env:TEMP = Join-Path $repoRoot "tmp\build-temp"
    $env:TMP = $env:TEMP
    $env:CARGO_HOME = Join-Path $repoRoot "tmp\cargo-home"
    New-Item -ItemType Directory -Path $env:TEMP, $env:CARGO_HOME -Force | Out-Null

    $localToolDirectories = @(
        (Join-Path $repoRoot "tmp\build-tools\bin"),
        (Join-Path $repoRoot "tmp\build-tools\node_modules\.bin"),
        (Join-Path $env:USERPROFILE ".cargo\bin")
    ) | Where-Object { Test-Path $_ }
    if ($localToolDirectories.Count -gt 0) {
        $env:Path = ($localToolDirectories -join [IO.Path]::PathSeparator) +
            [IO.Path]::PathSeparator + $env:Path
    }

    if (-not $ModelsDirectory) {
        $ModelsDirectory = Join-Path $repoRoot "data\models"
    }
    New-Item -ItemType Directory -Path $ModelsDirectory -Force | Out-Null
    $env:VOICEBOX_MODELS_DIR = $ModelsDirectory
    [Environment]::SetEnvironmentVariable(
        "VOICEBOX_MODELS_DIR",
        $ModelsDirectory,
        [EnvironmentVariableTarget]::User
    )
    Write-Host "Model cache: $ModelsDirectory"

    $requiredCommands = @("git", "just", "bun", "rustc")
    $missingCommands = @(
        $requiredCommands | Where-Object {
            -not (Get-Command $_ -ErrorAction SilentlyContinue)
        }
    )
    if ($missingCommands.Count -gt 0) {
        throw "Missing build tools: $($missingCommands -join ', '). Install the prerequisites listed in CONTRIBUTING.md."
    }

    $amdGpu = Get-CimInstance Win32_VideoController |
        Where-Object { $_.Name -match "AMD|Radeon" } |
        Select-Object -First 1
    if (-not $amdGpu) {
        throw "No AMD Radeon GPU was detected."
    }
    Write-Host "AMD GPU: $($amdGpu.Name)"

    if (-not $SkipUpdate) {
        $workingTreeChanges = @(& git status --porcelain --untracked-files=normal)
        if ($LASTEXITCODE -ne 0) {
            throw "git status failed with exit code $LASTEXITCODE"
        }
        if ($workingTreeChanges.Count -gt 0) {
            throw "The working tree has local changes. Commit them or use -SkipUpdate before building."
        }

        & git fetch origin main
        if ($LASTEXITCODE -ne 0) {
            throw "git fetch failed with exit code $LASTEXITCODE"
        }

        $currentBranch = (& git branch --show-current).Trim()
        if (-not $currentBranch) {
            throw "Detached HEAD is not supported by the automatic update path."
        }

        $effectiveMode = $UpdateMode
        if ($effectiveMode -eq "Auto") {
            $effectiveMode = if ($currentBranch -eq "main") { "FastForward" } else { "Rebase" }
        }

        if ($effectiveMode -eq "FastForward") {
            Write-Host "Fast-forwarding $currentBranch to origin/main..."
            & git merge --ff-only origin/main
        } else {
            Write-Host "Rebasing $currentBranch onto origin/main..."
            & git rebase origin/main
        }
        if ($LASTEXITCODE -ne 0) {
            throw "Git $effectiveMode update failed with exit code $LASTEXITCODE"
        }
    }

    if (-not $SkipSetup) {
        & just setup
        if ($LASTEXITCODE -ne 0) {
            throw "just setup failed with exit code $LASTEXITCODE"
        }
    }

    & just verify-rocm
    if ($LASTEXITCODE -ne 0) {
        throw "ROCm verification failed with exit code $LASTEXITCODE"
    }

    & just build-local-rocm
    if ($LASTEXITCODE -ne 0) {
        throw "AMD build failed with exit code $LASTEXITCODE"
    }

    $releaseDir = Join-Path $repoRoot "tauri\src-tauri\target\release"
    $installers = @(
        Get-ChildItem (Join-Path $releaseDir "bundle") -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Extension -in @(".msi", ".exe") }
    )

    Write-Host ""
    Write-Host "Voicebox AMD build completed."
    Write-Host "Portable app: $(Join-Path $releaseDir 'voicebox.exe')"
    foreach ($installer in $installers) {
        Write-Host "Installer: $($installer.FullName)"
    }
} finally {
    Pop-Location
}
