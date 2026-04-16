import numpy as np


class ImageViewService:
    @staticmethod
    def build_preview(loaded):
        arr = np.asarray(loaded.signal.data)
        return {
            'image': arr,
            'shape': arr.shape,
            'title': loaded.summary.title,
            'dataset_type': loaded.summary.dataset_type,
        }
