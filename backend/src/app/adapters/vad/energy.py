"""Energy VAD: the deterministic stand-in for Silero in tests.

RMS above a threshold counts as speech. Wrong for real rooms (any noise is
"speech"), exactly right for synthetic test audio where speech is a loud
segment and silence is zeros.
"""

from __future__ import annotations

import numpy as np


class EnergyModel:
    def __init__(self, rms_threshold: float = 0.02) -> None:
        self._threshold = rms_threshold

    def reset(self) -> None:
        return None

    def speech_probability(self, window: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(window)))) if window.size else 0.0
        return 1.0 if rms >= self._threshold else 0.0


class EnergyFactory:
    def __call__(self) -> EnergyModel:
        return EnergyModel()
