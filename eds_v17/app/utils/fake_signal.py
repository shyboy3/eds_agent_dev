from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
import numpy as np


@dataclass
class FakeAxis:
    axis: np.ndarray


class FakeAxesManager:
    def __init__(self, shape: Tuple[int, ...], signal_dimension: int):
        self._shape = tuple(shape)
        self.signal_dimension = int(signal_dimension)
        self.navigation_dimension = max(0, len(shape) - self.signal_dimension)
        self.signal_shape = shape[-self.signal_dimension:] if self.signal_dimension > 0 else tuple()
        self.navigation_shape = shape[: len(shape) - self.signal_dimension] if self.navigation_dimension > 0 else tuple()
        if self.signal_dimension == 1:
            self.signal_axes = [FakeAxis(np.arange(self.signal_shape[0], dtype=float) * 0.01)]
        elif self.signal_dimension == 2:
            self.signal_axes = [
                FakeAxis(np.arange(self.signal_shape[0], dtype=float)),
                FakeAxis(np.arange(self.signal_shape[1], dtype=float)),
            ]
        else:
            self.signal_axes = []


class FakeMetadataNode:
    def __init__(self, mapping: Any):
        if isinstance(mapping, dict):
            for key, value in mapping.items():
                setattr(self, key, FakeMetadataNode(value) if isinstance(value, dict) else value)
        else:
            self.value = mapping

    def as_dictionary(self):
        out = {}
        for key, value in self.__dict__.items():
            out[key] = value.as_dictionary() if isinstance(value, FakeMetadataNode) else value
        return out

    def __str__(self):
        return str(self.as_dictionary())


class FakeSignal:
    def __init__(self, data: np.ndarray, signal_dimension: int, metadata: Optional[Dict[str, Any]] = None, title: str = ""):
        self.data = np.asarray(data)
        self.axes_manager = FakeAxesManager(self.data.shape, signal_dimension)
        md = dict(metadata) if metadata else {}
        general = dict(md.get("General", {}))
        general.setdefault("title", title)
        md["General"] = general
        self.metadata = FakeMetadataNode(md)
        self._title = title

    def mean(self):
        if self.axes_manager.navigation_dimension >= 1 and self.axes_manager.signal_dimension == 1:
            nav_axes = tuple(range(self.axes_manager.navigation_dimension))
            mean_data = self.data.mean(axis=nav_axes)
            metadata = self.metadata.as_dictionary()
            return FakeSignal(mean_data, signal_dimension=1, metadata=metadata, title=self._title + " [mean]")
        return self

    def set_signal_type(self, signal_type: str):
        if self.axes_manager.signal_dimension != 1:
            raise ValueError("Only 1D signal datasets can be promoted to EDS signal types")
        if signal_type not in {"EDS_TEM", "EDS_SEM", "", None}:
            raise ValueError("Unsupported normalized signal type: {0}".format(signal_type))
        if not hasattr(self.metadata, "Signal"):
            self.metadata.Signal = FakeMetadataNode({"signal_type": signal_type})
        else:
            self.metadata.Signal.signal_type = signal_type
