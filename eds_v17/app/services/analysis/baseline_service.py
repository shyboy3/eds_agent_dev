import numpy as np

try:
    from scipy.ndimage import minimum_filter1d, gaussian_filter1d  # type: ignore
except Exception:
    minimum_filter1d = None
    gaussian_filter1d = None

from app.services.analysis.pipeline_service import PipelineService


class BaselineService:
    @staticmethod
    def estimate(y, window=101, smooth_sigma=3.0):
        y = np.asarray(y, dtype=float)
        if y.ndim != 1:
            raise ValueError('Baseline estimation expects a 1D spectrum')
        window = int(max(5, window))
        if window % 2 == 0:
            window += 1
        if minimum_filter1d is not None:
            baseline = minimum_filter1d(y, size=window, mode='nearest')
        else:
            pad = window // 2
            padded = np.pad(y, (pad, pad), mode='edge')
            baseline = np.empty_like(y)
            for i in range(len(y)):
                baseline[i] = np.min(padded[i:i + window])
        if smooth_sigma and smooth_sigma > 0:
            if gaussian_filter1d is not None:
                baseline = gaussian_filter1d(baseline, sigma=float(smooth_sigma), mode='nearest')
            else:
                k = int(max(3, 2 * round(float(smooth_sigma)) + 1))
                kernel = np.ones(k, dtype=float) / float(k)
                baseline = np.convolve(baseline, kernel, mode='same')
        return baseline

    @staticmethod
    def subtract(y, baseline):
        y = np.asarray(y, dtype=float)
        baseline = np.asarray(baseline, dtype=float)
        corrected = y - baseline
        corrected[corrected < 0] = 0.0
        return corrected

    @staticmethod
    def run(y, x=None, window=101, smooth_sigma=3.0, target_elements=None, background_elements=None, metadata_bundle=None, energy_resolution_keV_override=None, reference_overrides=None):
        baseline = BaselineService.estimate(y, window=window, smooth_sigma=smooth_sigma)
        corrected = BaselineService.subtract(y, baseline)
        pipeline = None
        bg_subtracted = None
        if x is not None and (background_elements or target_elements):
            try:
                pipeline = PipelineService.analyze_average_spectrum(
                    x,
                    corrected,
                    target_elements=target_elements or [],
                    background_elements=background_elements or [],
                    metadata_bundle=metadata_bundle,
                    energy_resolution_keV_override=energy_resolution_keV_override,
                    reference_overrides=reference_overrides,
                )
                bg_subtracted = PipelineService.subtract_background_lines(
                    x,
                    corrected,
                    pipeline,
                    protect_target=True,
                )
            except Exception:
                pipeline = None
                bg_subtracted = None
        return {
            'baseline': baseline,
            'corrected': corrected,
            'bg_subtracted': bg_subtracted,
            'pipeline': pipeline,
            'window': int(window),
            'smooth_sigma': float(smooth_sigma),
        }
