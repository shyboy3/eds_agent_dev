from __future__ import annotations
from typing import List
import os
import numpy as np

from app.models.contracts import DatasetSummary, LoadedDataset
from app.services.io.common import ensure_list, load_with_captured_warnings
from app.services.io.dataset_classifier import DatasetClassifier
from app.services.metadata.metadata_extractor import MetadataExtractor
from app.utils.fake_signal import FakeSignal
from app.utils.signal_type_utils import normalize_signal_type, safe_get_signal_type, try_promote_signal_type


class HyperSpyLoader:
    def _mock_signals(self, path: str):
        rng = np.random.default_rng(42)
        cube = rng.poisson(3, size=(12, 10, 2048)).astype(np.float32)
        cube[..., 52] += 120
        cube[..., 174] += 80
        cube[..., 640] += 150
        eds = FakeSignal(
            cube,
            signal_dimension=1,
            metadata={
                'Signal': {'signal_type': 'EDS_STEM'},
                'General': {'title': 'EDS SI'},
                'Sample': {'elements': 'O Si Fe'},
                'Acquisition': {'beam_energy_keV': 200.0, 'live_time_s': 12.5},
            },
            title='EDS SI'
        )
        haadf = FakeSignal(
            rng.random((256, 256)).astype(np.float32),
            signal_dimension=2,
            metadata={'General': {'title': 'HAADF-STEM image'}},
            title='HAADF-STEM image'
        )
        spec = FakeSignal(
            cube.mean(axis=(0,1)),
            signal_dimension=1,
            metadata={'Signal': {'signal_type': 'EDS_STEM'}, 'General': {'title': 'Sum Spectrum'}, 'Sample': {'elements': 'O Si Fe'}},
            title='Sum Spectrum'
        )
        return [eds, haadf, spec]

    def _real_load(self, path: str, lazy: bool):
        import hyperspy.api as hs  # type: ignore
        return hs.load(path, lazy=lazy)

    def _load_all(self, path: str, lazy: bool):
        ext = os.path.splitext(path)[1].lower()
        if path.startswith('mock_') or ext in ('.mock',) or not os.path.exists(path):
            return self._mock_signals(path), []
        loaded, warnings_list = load_with_captured_warnings(self._real_load, path, lazy)
        return ensure_list(loaded), warnings_list

    def _energy_axis_range(self, sig):
        try:
            axis = sig.axes_manager.signal_axes[0].axis
            return float(axis[0]), float(axis[-1])
        except Exception:
            return None, None

    def scan(self, path: str) -> List[DatasetSummary]:
        signals, warnings_list = self._load_all(path, lazy=True)
        out = []
        for idx, sig in enumerate(signals):
            raw = safe_get_signal_type(sig)
            norm = normalize_signal_type(raw)
            emin, emax = self._energy_axis_range(sig)
            summary = DatasetSummary(
                dataset_id='ds:{0}'.format(idx),
                source_path=path,
                title=str(getattr(getattr(sig, 'metadata', None), 'General', None).title) if hasattr(getattr(sig, 'metadata', None), 'General') and hasattr(sig.metadata.General, 'title') else 'dataset_{0}'.format(idx),
                dataset_type=DatasetClassifier.classify(sig),
                raw_signal_type=raw,
                normalized_signal_type=norm,
                shape=tuple(sig.data.shape),
                navigation_shape=tuple(sig.axes_manager.navigation_shape),
                signal_shape=tuple(sig.axes_manager.signal_shape),
                dtype=str(sig.data.dtype),
                energy_min_keV=emin,
                energy_max_keV=emax,
                metadata_summary=MetadataExtractor.extract_summary(sig),
                element_hints=MetadataExtractor.extract_full(sig).element_hints,
                runtime_class=sig.__class__.__name__,
            )
            if warnings_list:
                summary.metadata_summary['loader_warnings'] = list(warnings_list)
            out.append(summary)
        return out

    def load(self, path: str, dataset_id: str) -> LoadedDataset:
        index = int(dataset_id.split(':')[1])
        signals, warnings_list = self._load_all(path, lazy=False)
        sig = signals[index]
        raw = safe_get_signal_type(sig)
        norm = normalize_signal_type(raw)
        promoted, promote_error = try_promote_signal_type(sig, norm)
        summaries = self.scan(path)
        summary = summaries[index]
        bundle = MetadataExtractor.extract_full(sig)
        bundle.log_messages.extend(warnings_list)
        bundle.log_messages.append('raw_signal_type={0}'.format(raw))
        bundle.log_messages.append('normalized_signal_type={0}'.format(norm))
        if promoted:
            bundle.log_messages.append('signal promotion succeeded')
        elif promote_error:
            bundle.log_messages.append('signal promotion skipped/failed: {0}'.format(promote_error))
        return LoadedDataset(summary=summary, signal=sig, metadata_bundle=bundle, preview_kind=DatasetClassifier.preview_kind(sig))
