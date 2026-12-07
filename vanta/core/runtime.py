"""Choose an ONNX Runtime execution provider without importing it eagerly.

The detector is optional and so is the runtime. A live checkout may have the
CPU wheel, the DirectML wheel, the CUDA wheel, or none at all. This module
maps the small public choice (`auto`, `cpu`, `dml`, `cuda`) onto the provider
names ONNX Runtime accepts, and always leaves the CPU provider as the fallback.

`auto` prefers CUDA, then DirectML, then CPU. The order is deliberate: CUDA is
the fastest path when its wheel and CUDA libraries are present; DirectML is the
Windows path that needs no CUDA toolkit. An explicit request that cannot be
served becomes a reported CPU fallback instead of a run that cannot start.

Nothing here imports onnxruntime at module import time, opens a window or runs
a subprocess.
"""
from __future__ import annotations

from dataclasses import dataclass

CPU = "CPUExecutionProvider"
PROVIDERS = {
    "cpu": CPU,
    "dml": "DmlExecutionProvider",
    "cuda": "CUDAExecutionProvider",
}
DEVICES = ("auto", "cpu", "dml", "cuda")
_ALIASES = {"directml": "dml", "gpu": "auto"}


@dataclass(frozen=True)
class RuntimeChoice:
    """The provider a detector asked for and the one it will actually use."""

    requested: str
    device: str
    provider: str
    providers: tuple[str, ...]
    fallback: bool = False
    reason: str = ""


def normalize_device(value: str | None) -> str:
    """One of DEVICES, accepting the two names people actually type."""
    text = str(value or "auto").strip().lower()
    text = _ALIASES.get(text, text)
    if text not in DEVICES:
        raise ValueError(
            "device must be auto, cpu, dml or cuda; got %r" % (value,))
    return text


def available_providers() -> tuple[str, ...]:
    """The provider names the installed wheel reports; empty when absent."""
    try:
        import onnxruntime as ort
    except (ImportError, OSError):
        return ()
    try:
        return tuple(str(name) for name in ort.get_available_providers())
    except (AttributeError, OSError):
        return ()


def provider_for(device: str) -> str:
    return PROVIDERS[normalize_device(device)]


def device_for_provider(provider: str | None) -> str:
    """The short name for a provider a session actually reports."""
    name = str(provider or "")
    for device, candidate in PROVIDERS.items():
        if candidate == name:
            return device
    return "custom"


def available_devices(available=None) -> tuple[str, ...]:
    """Every short device name this wheel can run, GPU first, CPU last.

    A wheel with only DML answers `('dml', 'cpu')`; a CPU wheel answers
    `('cpu',)`. The CPU entry is kept even when the wheel reports an odd list:
    ONNX Runtime always has it, and it is the fallback this project promises.
    """
    pool = tuple(available) if available is not None else available_providers()
    found = tuple(device for device in ("cuda", "dml", "cpu")
                  if PROVIDERS[device] in pool)
    return found or ("cpu",)


def choose_device(requested: str = "auto", available=None) -> RuntimeChoice:
    """Resolve one request against a provider list (or the installed wheel)."""
    wanted = normalize_device(requested)
    pool = tuple(available) if available is not None else available_providers()

    if wanted == "cpu":
        return RuntimeChoice("cpu", "cpu", CPU, (CPU,))

    if wanted == "auto":
        for candidate in ("cuda", "dml"):
            provider = PROVIDERS[candidate]
            if provider in pool:
                return RuntimeChoice(
                    "auto", candidate, provider, (provider, CPU))
        reason = ("onnxruntime is not importable"
                  if not pool else "CUDA and DirectML are not available")
        return RuntimeChoice("auto", "cpu", CPU, (CPU,), True, reason)

    provider = PROVIDERS[wanted]
    if provider in pool:
        return RuntimeChoice(wanted, wanted, provider, (provider, CPU))
    return RuntimeChoice(
        wanted, "cpu", CPU, (CPU,), True,
        "%s requested but %s is not available" % (wanted, provider))
