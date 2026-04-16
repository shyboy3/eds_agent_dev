import copy
import numpy as np


class PCADenoiseService:
    @staticmethod
    def _signal_copy(signal):
        if hasattr(signal, 'deepcopy'):
            try:
                return signal.deepcopy()
            except Exception:
                pass
        return copy.deepcopy(signal)

    @staticmethod
    def apply(signal, components=3):
        comps = max(1, int(components))
        s = PCADenoiseService._signal_copy(signal)
        try:
            if hasattr(s, 'change_dtype'):
                s.change_dtype('float64')
            else:
                s.data = np.asarray(s.data, dtype=np.float64)
        except Exception:
            try:
                s.data = np.asarray(s.data, dtype=np.float64)
            except Exception:
                pass
        try:
            s.decomposition(output_dimension=max(comps, 2))
        except TypeError:
            s.decomposition()
        model = s.get_decomposition_model(comps)
        try:
            if hasattr(model, 'change_dtype'):
                model.change_dtype('float64')
            else:
                model.data = np.asarray(model.data, dtype=np.float64)
        except Exception:
            pass
        out = {
            'signal': model,
            'components': comps,
            'explained_variance_ratio': [],
        }
        # HyperSpy attribute compatibility across versions
        lr = getattr(s, 'learning_results', None) or getattr(s, 'mva_results', None)
        ev = None
        if lr is not None:
            for name in ('explained_variance_ratio', 'explained_variance', 'variance_ratio', 'pca_v'):
                val = getattr(lr, name, None)
                if val is not None:
                    ev = np.asarray(val, dtype=float).ravel()
                    break
        if ev is not None and ev.size:
            if np.max(ev) > 1.0:
                total = float(np.sum(ev))
                if total > 0:
                    ev = ev / total
            out['explained_variance_ratio'] = ev.tolist()
        try:
            factors_sig = s.get_decomposition_factors()
            factors = np.asarray(factors_sig.data, dtype=float)
            out['factors_shape'] = list(factors.shape)
            out['factors'] = factors.tolist()
            axis_mgr = getattr(factors_sig, 'axes_manager', None)
            if axis_mgr is not None and len(axis_mgr) >= 1:
                ax = axis_mgr[-1]
                try:
                    out['factor_axis'] = np.asarray(ax.axis, dtype=float).tolist()
                except Exception:
                    pass
                out['factor_axis_label'] = getattr(ax, 'name', None) or 'Channel / Energy'
        except Exception:
            pass
        try:
            loadings_sig = s.get_decomposition_loadings()
            loadings = np.asarray(loadings_sig.data, dtype=float)
            out['loadings_shape'] = list(loadings.shape)
        except Exception:
            pass
        return out
