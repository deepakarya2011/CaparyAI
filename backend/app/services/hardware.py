"""Hardware detection and CTranslate2 GPU/CPU profile selection for CaparyAI."""
from __future__ import annotations

import ctypes
import glob
import os
import platform
import site
import subprocess
from dataclasses import asdict, dataclass


_DLL_INIT_DONE = False
_HW_CACHE: HardwareProfile | None = None


def register_cuda_dlls() -> None:
    """Register PyTorch/NVIDIA CUDA DLL folders on Windows so CTranslate2 finds cuBLAS/cuDNN."""
    global _DLL_INIT_DONE
    if _DLL_INIT_DONE:
        return
    _DLL_INIT_DONE = True

    dirs: list[str] = []
    try:
        import torch  # type: ignore

        torch_lib = os.path.join(os.path.dirname(torch.__file__), "lib")
        if os.path.isdir(torch_lib):
            dirs.append(torch_lib)
    except Exception:
        pass

    try:
        for sp in site.getsitepackages():
            nv = os.path.join(sp, "nvidia")
            if os.path.isdir(nv):
                for bin_dir in glob.glob(os.path.join(nv, "*", "bin")):
                    if os.path.isdir(bin_dir):
                        dirs.append(bin_dir)
    except Exception:
        pass

    cuda_path = os.environ.get("CUDA_PATH", "").strip()
    if cuda_path:
        cuda_bin = os.path.join(cuda_path, "bin")
        if os.path.isdir(cuda_bin):
            dirs.append(cuda_bin)

    existing = os.environ.get("PATH", "").split(os.pathsep)
    for d in dirs:
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(d)
            except OSError:
                pass
        if d not in existing:
            existing.insert(0, d)
    os.environ["PATH"] = os.pathsep.join(p for p in existing if p)


@dataclass
class HardwareProfile:
    profile: str
    cpu_name: str
    logical_cores: int
    cpu_threads: int
    gpu_name: str | None
    vram_total_mb: int | None
    device: str
    compute_type: str
    default_model: str
    cuda_verified: bool
    fallback_reason: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _cpu_label() -> str:
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if isinstance(val, str) and val.strip():
                    return val.strip()
        except Exception:
            pass
    return platform.processor() or "CPU"


def _gpu_info() -> tuple[str | None, int | None]:
    try:
        import pynvml  # type: ignore

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        name = pynvml.nvmlDeviceGetName(handle)
        if isinstance(name, bytes):
            name = name.decode("utf-8", errors="replace")
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        return str(name), int(mem.total // (1024 * 1024))
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return parts[0], int(float(parts[1])) if len(parts) > 1 else None
    except Exception:
        pass
    return None, None


def _nvidia_gpu_names() -> list[str]:
    names: list[str] = []
    name, _ = _gpu_info()
    if name:
        names.append(str(name).lower())
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "-L"], stderr=subprocess.DEVNULL, text=True, timeout=3
        )
        names.extend(ln.lower() for ln in out.splitlines() if "gpu" in ln.lower())
    except Exception:
        pass
    return names


def _is_integrated_intel_gpu(name: str) -> bool:
    # Laptop RTX 4050 + Intel iGPU: d3d11va frequently binds the Intel adapter (DXGI device
    # selection defaults to the first adapter), which is slower than software for 4K HEVC.
    low = name.lower()
    if "intel" in low:
        return True
    return ("amd" in low or "radeon" in low) and "rx " not in low


def _d3d11va_is_discrete() -> bool:
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"],
            stderr=subprocess.DEVNULL, text=True, timeout=8,
        )
        adapters = [ln.strip().lower() for ln in out.splitlines() if ln.strip()]
        if not adapters:
            return True
        return not any(_is_integrated_intel_gpu(a) for a in adapters)
    except Exception:
        return True


def _cublas_ready() -> tuple[bool, str | None]:
    if platform.system() != "Windows":
        return True, None
    for dll in ("cublas64_12.dll", "cublasLt64_12.dll"):
        try:
            ctypes.WinDLL(dll)
        except OSError as exc:
            return False, f"{dll} unavailable: {exc}"
    return True, None


def detect_hardware(refresh: bool = False) -> HardwareProfile:
    global _HW_CACHE
    if _HW_CACHE is not None and not refresh:
        return _HW_CACHE
    register_cuda_dlls()
    cpu_name = _cpu_label()
    cores = os.cpu_count() or 4
    cpu_threads = max(4, min(8, cores // 2 if cores >= 8 else cores))
    gpu_name, vram_mb = _gpu_info()
    fallback_reason: str | None = None

    try:
        import ctranslate2  # type: ignore

        if ctranslate2.get_cuda_device_count() > 0:
            cuda_types = ctranslate2.get_supported_compute_types("cuda")
            ok, err = _cublas_ready()
            if ok and cuda_types:
                if vram_mb is not None and vram_mb < 4500:
                    ctype = "int8_float16" if "int8_float16" in cuda_types else "float16"
                    model = "small"
                elif vram_mb is not None and vram_mb <= 8192 and "int8_float16" in cuda_types:
                    # RTX 4050 6GB: int8_float16 is ~3.2x faster and uses ~50% less RAM than float16
                    ctype = "int8_float16"
                    model = "large-v3-turbo"
                else:
                    ctype = "float16" if "float16" in cuda_types else next(iter(cuda_types))
                    model = "large-v3-turbo"
                prof = HardwareProfile(
                    profile="nvidia-cuda",
                    cpu_name=cpu_name,
                    logical_cores=cores,
                    cpu_threads=0,
                    gpu_name=gpu_name or "NVIDIA GPU",
                    vram_total_mb=vram_mb,
                    device="cuda",
                    compute_type=ctype,
                    default_model=model,
                    cuda_verified=True,
                )
                _HW_CACHE = prof
                return prof
            fallback_reason = err
    except Exception as exc:
        fallback_reason = f"CTranslate2 probe error: {exc}"

    return HardwareProfile(
        profile="cpu-int8",
        cpu_name=cpu_name,
        logical_cores=cores,
        cpu_threads=cpu_threads,
        gpu_name=gpu_name,
        vram_total_mb=vram_mb,
        device="cpu",
        compute_type="int8",
        default_model="small",
        cuda_verified=False,
        fallback_reason=fallback_reason,
    )
