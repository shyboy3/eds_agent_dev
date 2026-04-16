import numpy as np
from app.models.contracts import PeakCandidate

try:
    from scipy.signal import find_peaks as scipy_find_peaks  # type: ignore
except Exception:
    scipy_find_peaks = None


class PeakDetectionService:
    @staticmethod
    def detect_xy(x, y, min_prominence=None, max_peaks=25):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        if y.ndim != 1:
            raise ValueError('Peak detection expects a 1D spectrum')
        if min_prominence is None:
            min_prominence = max(1.0, 0.05 * float(np.nanmax(y) - np.nanmin(y)))
        indices = []
        prominences = []
        if scipy_find_peaks is not None:
            peaks, props = scipy_find_peaks(y, prominence=min_prominence)
            indices = peaks.tolist()
            prominences = props.get('prominences', np.zeros(len(indices))).tolist()
        else:
            for i in range(1, len(y)-1):
                if y[i] > y[i-1] and y[i] >= y[i+1] and y[i] >= min_prominence:
                    indices.append(i)
                    prominences.append(float(y[i] - min(y[i-1], y[i+1])))
        order = np.argsort([-p for p in prominences])[:max_peaks]
        result = []
        for idx_order in order:
            idx = int(indices[idx_order])
            result.append(PeakCandidate(index=idx, energy_keV=float(x[idx]), intensity=float(y[idx]), prominence=float(prominences[idx_order])))
        return result
