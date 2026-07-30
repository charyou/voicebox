[CmdletBinding()]
param(
    [string]$VenvPath = "backend\venv-rocm714",
    [ValidateSet("Auto", "gfx1201", "gfx1200", "gfx1100", "gfx1101", "gfx1102", "all")]
    [string]$GfxTarget = "Auto",
    [ValidateSet("2.12", "2.11")]
    [string]$TorchLine = "2.12",
    [switch]$SkipBackendDependencies,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$amdIndex = "https://repo.amd.com/rocm/whl-multi-arch/"

function Resolve-GfxTarget {
    param([string]$RequestedTarget, [string]$GpuName)

    if ($RequestedTarget -ne "Auto") {
        return $RequestedTarget
    }

    switch -Regex ($GpuName) {
        "RX 90(70|70 XT|70 GRE)|R9700|R9600" { return "gfx1201" }
        "RX 9060" { return "gfx1200" }
        "RX 79(00|00 XT|00 XTX|00 GRE)|W7900|W7800" { return "gfx1100" }
        "RX 7(700|700 XT|800 XT)|W7700" { return "gfx1101" }
        "RX 7600" { return "gfx1102" }
        default { return "all" }
    }
}

Push-Location $repoRoot
try {
    $gpu = Get-CimInstance Win32_VideoController |
        Where-Object { $_.Name -match "AMD|Radeon" } |
        Select-Object -First 1
    if (-not $gpu) {
        throw "No AMD Radeon GPU was detected."
    }

    $resolvedTarget = Resolve-GfxTarget -RequestedTarget $GfxTarget -GpuName $gpu.Name
    Write-Host "AMD GPU: $($gpu.Name)"
    Write-Host "ROCm architecture package: device-$resolvedTarget"
    if ($resolvedTarget -eq "all") {
        Write-Warning "GPU architecture was not mapped safely; installing device-all. Use -GfxTarget for a smaller explicit install."
    }
    if ($DryRun) {
        Write-Host "Dry run: would create/update $VenvPath with ROCm 7.14 and Torch line $TorchLine."
        return
    }

    $python312 = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $python312) {
        throw "ROCm on Windows requires CPython 3.12. Install it before continuing."
    }

    if (-not (Test-Path -LiteralPath $VenvPath)) {
        & $python312.Trim() -m venv $VenvPath
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create $VenvPath."
        }
    }

    $venvPython = Join-Path $VenvPath "Scripts\python.exe"
    & $venvPython -m pip install --upgrade pip

    $rocmExtra = if ($resolvedTarget -eq "all") { "device-all" } else { "device-$resolvedTarget" }
    $torchExtra = $rocmExtra
    $torchPins = if ($TorchLine -eq "2.12") {
        @(
            "torch[$torchExtra]==2.12.0+rocm7.14.0",
            "torchaudio==2.11.0+rocm7.14.0",
            "torchvision==0.27.0+rocm7.14.0"
        )
    } else {
        @(
            "torch[$torchExtra]==2.11.0+rocm7.14.0",
            "torchaudio==2.11.0+rocm7.14.0",
            "torchvision==0.26.0+rocm7.14.0"
        )
    }

    # ROCm and PyTorch both publish architecture-specific code-object wheels.
    # Installing only rocm[device-*] lets torch enumerate the GPU but fails at
    # the first kernel launch with hipErrorInvalidImage.
    & $venvPython -m pip install --index-url $amdIndex "rocm[libraries,$rocmExtra]==7.14.0" @torchPins
    if ($LASTEXITCODE -ne 0) {
        throw "ROCm 7.14 / PyTorch installation failed."
    }

    if (-not $SkipBackendDependencies) {
        & $venvPython -m pip install -r backend\requirements.txt
        & $venvPython -m pip install --no-deps chatterbox-tts hume-tada
        & $venvPython -m pip install pyinstaller ruff pytest pytest-asyncio
        if ($LASTEXITCODE -ne 0) {
            throw "Backend dependency installation failed."
        }

        # Reassert the tested ROCm pins because generic backend dependencies
        # include unqualified torch/torchaudio requirements.
        & $venvPython -m pip install --index-url $amdIndex --upgrade --force-reinstall --no-deps @torchPins
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to restore the requested ROCm PyTorch pins."
        }
    }

    & $venvPython -c "import torch, torchaudio, torchvision; assert torch.version.hip; assert torch.cuda.is_available(); x=torch.randn((1024,1024),device='cuda',dtype=torch.float16); y=x@x; torch.cuda.synchronize(); print(f'OK torch={torch.__version__} torchaudio={torchaudio.__version__} torchvision={torchvision.__version__} HIP={torch.version.hip} GPU={torch.cuda.get_device_name(0)} result={y[0,0].item():.3f}')"
    if ($LASTEXITCODE -ne 0) {
        throw "ROCm validation failed. Keep backend\venv as the reference environment."
    }

    Write-Host ""
    Write-Host "Isolated ROCm 7.14 environment is ready: $venvPython"
    Write-Host "It has not replaced backend\venv or passed the TTS runtime gate yet."
} finally {
    Pop-Location
}
