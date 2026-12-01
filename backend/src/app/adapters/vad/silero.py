"""Silero VAD v5 on ONNX Runtime. ~2 MB, loaded once in the API lifespan.

ONNX, never PyTorch (stack.md §10): the model ships as ONNX and PyTorch would
cost ~2.5 GB of wheels for one 2 MB model.

v5 contract (checked against the model file): inputs `input` float32
[batch, 64 + 512] (the last 64 samples of the previous window are prepended
as context), `state` float32 [2, batch, 128], `sr` int64; outputs `output`
[batch, 1] and `stateN`.
"""

from __future__ import annotations

import threading

import numpy as np
import onnxruntime as ort

from app.adapters.vad.base import WINDOW_SAMPLES

_CONTEXT = 64


class SileroModel:
    """One instance per stream: it carries recurrent state."""

    def __init__(self, session: ort.InferenceSession) -> None:
        self._session = session
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, _CONTEXT), dtype=np.float32)

    def speech_probability(self, window: np.ndarray) -> float:
        if window.shape[-1] != WINDOW_SAMPLES:
            raise ValueError(f"silero expects {WINDOW_SAMPLES} samples per window")
        x = np.concatenate([self._context, window.reshape(1, -1).astype(np.float32)], axis=1)
        output, state = self._session.run(
            None, {"input": x, "state": self._state, "sr": np.array(16_000, dtype=np.int64)}
        )
        self._state = state
        self._context = x[:, -_CONTEXT:]
        return float(output[0][0])


class SileroFactory:
    """Holds the shared ONNX session; hands out a stateful model per connection."""

    def __init__(self, model_path: str) -> None:
        options = ort.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            model_path, sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._lock = threading.Lock()

    def __call__(self) -> SileroModel:
        with self._lock:
            return SileroModel(self._session)
