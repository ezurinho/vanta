# Inference on the GPU

The live detector can run its ONNX model on DirectML or CUDA instead of the
CPU. The frame capture, the detector API and the playstyle interface do not
change: only the execution provider inside ONNX Runtime changes.

## Runtimes

Install one runtime, not several. `onnxruntime`, `onnxruntime-directml` and
`onnxruntime-gpu` all provide the same `onnxruntime` Python module, so mixing
their wheels is not supported.

| Platform | Extra | Runtime |
|---|---|---|
| CPU | `.[live]` | `onnxruntime>=1.17` |
| Windows, DirectML | `.[gpu]` | `onnxruntime-directml>=1.20` |
| Linux, CUDA | `.[gpu]` | `onnxruntime-gpu>=1.17` |
| Windows, CUDA | `.[gpu-cuda]` | `onnxruntime-gpu>=1.17` |

For the RTX 4060 Ti on Windows, DirectML is the simplest path:

    python -m pip install -e ".[gpu]"

DirectML needs Windows 10 1903 or newer, a DirectX 12-capable GPU and a current
NVIDIA driver. The RTX 4060 Ti target reports driver 621.47; this checkout did
not get a GPU session because the model and the DirectML wheel were absent, so
treat that version as the target machine, not as a measured baseline. CUDA
needs the NVIDIA driver plus the CUDA and cuDNN libraries that the installed
`onnxruntime-gpu` wheel supports. A provider that is listed but cannot create
a session falls back to CPU; a wheel that cannot even be imported is reported
as a setup error instead of a traceback.

Do not install `.[live]` beside `.[gpu]` or `.[gpu-cuda]`; install the extra
that matches the runtime you want. A CPU-only wheel has no DirectML or CUDA
provider, and `--device dml`/`--device cuda` will report the fallback.

## Model

The model is not in this repository. The existing fetch script downloads the
Pyla model only after the licence is accepted and writes its class sidecar:

    python scripts/fetch_model.py --preset pyla-specific --accept-license --classes

The resulting file is `models/PylaSpecificBrawlerDetectorV1.onnx` and its
`models/PylaSpecificBrawlerDetectorV1.classes.json` sidecar. The preset's
licence is unresolved; keep the file local and do not redistribute it.

## Configuration and startup

The live command accepts:

    --device auto|cpu|dml|cuda

`auto` prefers CUDA, then DirectML, then CPU. The same key can be saved in
`%LOCALAPPDATA%\Vanta\settings.json`:

    "device": "auto"

The command-line value wins over the saved value. An explicit `dml` or `cuda`
that is not available is reported as a CPU fallback in the result; the live run
does not fail because the operator asked for a runtime that is absent.

## Reproduction

The existing live bench takes a saved frame, so it needs no MuMu, no game and
no input device. With the model and the DirectML runtime installed:

    python -m vanta.live --bench 10s \
        --replay docs/calibration/mumu-default.webp \
        --device auto \
        --model models/PylaSpecificBrawlerDetectorV1.onnx \
        --bench-out bench-inference.json

`--device auto` in the bench measures every provider the wheel exposes, so the
same file contains the CPU and DirectML rows on a machine with both. Use
`--device dml` or `--device cpu` for one row only. The pixel size and the
driver affect the result; run on the target machine, not in a VM.

The JSON has one `providers` entry per measured provider. The values below are
only a shape example; a real run writes the measured numbers (or `null`):

    "providers": [
      {
        "device": "dml",
        "requested_device": "dml",
        "provider": "DmlExecutionProvider",
        "fallback": false,
        "fallback_reason": null,
        "samples": 0,
        "ms_mean": null,
        "ms_p50": null,
        "ms_p95": null,
        "fps": null
      }
    ]

`ms_*` are inference-only milliseconds; capture and input are separate. The
target is a p50 below 40 ms for this model, but the number must come from this
bench on the target GPU, not from the CPU fallback.

## Missing model and fallback

If no `.onnx` is present, the bench prints a JSON object whose
`model.status` is `"missing"` and exits 0. It does not open a device or fail.
If a provider cannot start, the detector retries the model on CPU and reports
`fallback: true` with the provider that failed in `fallback_reason`. If a
provider fails during a frame, the same CPU reload happens once and the next
frame continues on CPU.

The bench is local and uses no network. Fetching the model, when needed, is the
separate, explicit command above.
