import numpy as np


class SpectrumViewService:
    @staticmethod
    def build_preview(loaded):
        sig = loaded.signal.mean() if getattr(loaded.signal.axes_manager, 'navigation_dimension', 0) >= 1 and getattr(loaded.signal.axes_manager, 'signal_dimension', 0) == 1 else loaded.signal
        x = np.asarray(sig.axes_manager.signal_axes[0].axis)
        y = np.asarray(sig.data)
        return {
            'x': x,
            'y': y,
            'title': loaded.summary.title,
            'elements': loaded.metadata_bundle.element_hints,
        }
