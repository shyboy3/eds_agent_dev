import numpy as np
from scipy.ndimage import gaussian_filter, median_filter, uniform_filter1d
from scipy.signal import savgol_filter

try:
    from skimage.restoration import denoise_tv_chambolle, denoise_nl_means, estimate_sigma
except Exception:  # pragma: no cover
    denoise_tv_chambolle = None
    denoise_nl_means = None
    estimate_sigma = None


class FilterService:
    @staticmethod
    def apply_2d(image, method='none', **kwargs):
        arr = np.asarray(image, dtype=float)
        method = str(method or 'none').strip().lower()
        if method in ('', 'none', 'raw', 'off'):
            return np.asarray(arr, dtype=float)
        if method == 'gaussian':
            sigma = max(float(kwargs.get('sigma', 1.0)), 0.0)
            return gaussian_filter(arr, sigma=sigma)
        if method == 'median':
            size = max(int(round(float(kwargs.get('size', 3)))), 1)
            return median_filter(arr, size=size)
        if method == 'mean':
            size = max(int(round(float(kwargs.get('size', 3)))), 1)
            return uniform_filter1d(uniform_filter1d(arr, size=size, axis=0), size=size, axis=1)
        if method == 'tv':
            if denoise_tv_chambolle is None:
                return np.asarray(arr, dtype=float)
            weight = max(float(kwargs.get('weight', 0.08)), 0.0)
            return np.asarray(denoise_tv_chambolle(arr, weight=weight, channel_axis=None), dtype=float)
        if method == 'nlm':
            if denoise_nl_means is None:
                return np.asarray(arr, dtype=float)
            patch_size = max(int(round(float(kwargs.get('patch_size', 5)))), 1)
            patch_distance = max(int(round(float(kwargs.get('patch_distance', 6)))), 1)
            h = kwargs.get('h', None)
            if h in (None, ''):
                if estimate_sigma is not None:
                    sigma_est = float(np.mean(estimate_sigma(arr, channel_axis=None)))
                    h = max(0.6 * sigma_est, 1e-6)
                else:
                    h = 0.8
            return np.asarray(
                denoise_nl_means(
                    arr,
                    h=float(h),
                    patch_size=patch_size,
                    patch_distance=patch_distance,
                    fast_mode=True,
                    channel_axis=None,
                ),
                dtype=float,
            )
        return np.asarray(arr, dtype=float)

    @staticmethod
    def apply_1d(profile, method='none', **kwargs):
        arr = np.asarray(profile, dtype=float)
        method = str(method or 'none').strip().lower()
        if method in ('', 'none', 'raw', 'off'):
            return np.asarray(arr, dtype=float)
        if arr.size <= 2:
            return np.asarray(arr, dtype=float)
        if method == 'gaussian':
            sigma = max(float(kwargs.get('sigma', 1.0)), 0.0)
            return gaussian_filter(arr, sigma=sigma)
        if method == 'median':
            size = max(int(round(float(kwargs.get('size', 5)))), 1)
            return median_filter(arr, size=size)
        if method == 'mean':
            size = max(int(round(float(kwargs.get('size', 5)))), 1)
            return uniform_filter1d(arr, size=size)
        if method == 'savgol':
            window = max(int(round(float(kwargs.get('window_length', 9)))), 3)
            if window % 2 == 0:
                window += 1
            if window > arr.size:
                window = arr.size if arr.size % 2 == 1 else max(arr.size - 1, 3)
            polyorder = max(int(round(float(kwargs.get('polyorder', 2)))), 0)
            polyorder = min(polyorder, max(window - 2, 0))
            if window <= polyorder:
                window = polyorder + 3 if (polyorder + 3) % 2 == 1 else polyorder + 4
            if window > arr.size:
                return np.asarray(arr, dtype=float)
            return savgol_filter(arr, window_length=window, polyorder=polyorder, mode='interp')
        return np.asarray(arr, dtype=float)
