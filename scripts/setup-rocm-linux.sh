#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
venv_path="backend/venv-rocm714"
gfx_target="${VOICEBOX_ROCM_GFX:-auto}"
torch_line="${VOICEBOX_ROCM_TORCH_LINE:-2.12}"
skip_backend_dependencies=0
dry_run=0
amd_index="https://repo.amd.com/rocm/whl-multi-arch/"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --venv)
            venv_path="$2"
            shift 2
            ;;
        --gfx)
            gfx_target="$2"
            shift 2
            ;;
        --torch-line)
            torch_line="$2"
            shift 2
            ;;
        --skip-backend-dependencies)
            skip_backend_dependencies=1
            shift
            ;;
        --dry-run)
            dry_run=1
            shift
            ;;
        *)
            echo "Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

if [[ "$torch_line" != "2.12" && "$torch_line" != "2.11" ]]; then
    echo "--torch-line must be 2.12 or 2.11" >&2
    exit 2
fi

if [[ "$gfx_target" == "auto" ]]; then
    gfx_target=""
    if command -v rocminfo >/dev/null 2>&1; then
        gfx_target="$(rocminfo 2>/dev/null | grep -Eo 'gfx(1201|1200|1100|1101|1102|1103|1030|1150|1151|1152|1153)' | head -n 1 || true)"
    fi
    if [[ -z "$gfx_target" ]] && command -v lspci >/dev/null 2>&1; then
        gpu_name="$(lspci | grep -Ei 'VGA|Display' | grep -Ei 'AMD|Radeon' | head -n 1 || true)"
        case "$gpu_name" in
            *9070*|*R9700*|*R9600*) gfx_target="gfx1201" ;;
            *9060*) gfx_target="gfx1200" ;;
            *7900*|*W7900*|*W7800*) gfx_target="gfx1100" ;;
            *7800*|*7700*|*W7700*) gfx_target="gfx1101" ;;
            *7600*) gfx_target="gfx1102" ;;
        esac
    fi
    gfx_target="${gfx_target:-all}"
fi

case "$gfx_target" in
    gfx1201|gfx1200|gfx1100|gfx1101|gfx1102|gfx1103|gfx1030|gfx1150|gfx1151|gfx1152|gfx1153|all) ;;
    *)
        echo "Unsupported/unknown gfx target: $gfx_target" >&2
        exit 2
        ;;
esac

echo "ROCm architecture package: device-$gfx_target"
if [[ "$gfx_target" == "all" ]]; then
    echo "Warning: architecture was not detected safely; device-all is larger. Use --gfx for a narrower install." >&2
fi
if [[ "$dry_run" -eq 1 ]]; then
    echo "Dry run: would create/update $venv_path with ROCm 7.14 and Torch line $torch_line."
    exit 0
fi

cd "$repo_root"
if [[ ! -d "$venv_path" ]]; then
    python3 -m venv "$venv_path"
fi
venv_python="$venv_path/bin/python"
"$venv_python" -m pip install --upgrade pip

if [[ "$torch_line" == "2.12" ]]; then
    torch_pins=(
        "torch[device-$gfx_target]==2.12.0+rocm7.14.0"
        "torchaudio==2.11.0+rocm7.14.0"
        "torchvision==0.27.0+rocm7.14.0"
    )
else
    torch_pins=(
        "torch[device-$gfx_target]==2.11.0+rocm7.14.0"
        "torchaudio==2.11.0+rocm7.14.0"
        "torchvision==0.26.0+rocm7.14.0"
    )
fi

# ROCm and PyTorch both need their architecture-specific code-object wheels.
# Without torch[device-*], enumeration succeeds but kernel launch can fail with
# hipErrorInvalidImage.
"$venv_python" -m pip install \
    --index-url "$amd_index" \
    "rocm[libraries,device-$gfx_target]==7.14.0" \
    "${torch_pins[@]}"

if [[ "$skip_backend_dependencies" -eq 0 ]]; then
    "$venv_python" -m pip install -r backend/requirements.txt
    "$venv_python" -m pip install --no-deps chatterbox-tts hume-tada
    "$venv_python" -m pip install pyinstaller ruff pytest pytest-asyncio
    "$venv_python" -m pip install \
        --index-url "$amd_index" \
        --upgrade --force-reinstall --no-deps \
        "${torch_pins[@]}"
fi

"$venv_python" -c \
    "import torch, torchaudio, torchvision; assert torch.version.hip; assert torch.cuda.is_available(); x=torch.randn((1024,1024),device='cuda',dtype=torch.float16); y=x@x; torch.cuda.synchronize(); print(f'OK torch={torch.__version__} torchaudio={torchaudio.__version__} torchvision={torchvision.__version__} HIP={torch.version.hip} GPU={torch.cuda.get_device_name(0)} result={y[0,0].item():.3f}')"

echo "Isolated ROCm 7.14 environment is ready: $venv_python"
echo "It has not replaced the reference environment or passed the TTS runtime gate yet."
