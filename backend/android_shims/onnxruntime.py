"""formcut's stand-in for ONNX Runtime on Android, where it has no Python build (C5, lesson 8c).

On Android only (formcut_android.py puts this folder first on sys.path), an InferenceSession is a handle on a session
the window keeps: app/window_infer.py hands each run to the window, which runs the same .onnx file with
onnxruntime-web on WebGPU or WebAssembly. The engine's code around the model is unchanged.
"""

from __future__ import annotations

from app import window_infer

__version__ = "formcut-android-window"


def get_available_providers() -> list[str]:
    return ["CPUExecutionProvider"]


def get_device() -> str:
    return "CPU"


class SessionOptions:
    def __init__(self):
        self.intra_op_num_threads = 0
        self.inter_op_num_threads = 0
        self.graph_optimization_level = None
        self.log_severity_level = 3


class GraphOptimizationLevel:
    ORT_DISABLE_ALL, ORT_ENABLE_BASIC, ORT_ENABLE_EXTENDED, ORT_ENABLE_ALL = 0, 1, 2, 99


class NodeArg:
    def __init__(self, name: str, shape: list | None = None, type: str = "tensor(float)"):  # noqa: A002
        self.name, self.shape, self.type = name, shape or [], type


class InferenceSession:
    def __init__(self, path_or_bytes, sess_options=None, providers=None, **_options):
        if not isinstance(path_or_bytes, (str, bytes)) and not hasattr(path_or_bytes, "__fspath__"):
            raise TypeError("the Android stand-in takes a model file path")
        self._key = window_infer.model_key(path_or_bytes)
        told = window_infer.ask("open", self._key)
        names = told.get("names") or []
        self._inputs = [NodeArg(n["name"]) for n in names if n.get("io") == "input"]
        self._outputs = [NodeArg(n["name"]) for n in names if n.get("io") == "output"]

    def get_inputs(self) -> list[NodeArg]:
        return list(self._inputs)

    def get_outputs(self) -> list[NodeArg]:
        return list(self._outputs)

    def get_providers(self) -> list[str]:
        return ["CPUExecutionProvider"]

    def run(self, output_names, input_feed, run_options=None) -> list:
        wanted = list(output_names) if output_names else [arg.name for arg in self._outputs]
        got = window_infer.run(self._key, dict(input_feed), wanted)
        return [got[name] for name in wanted]
