from __future__ import annotations
import os
from typing import List
import numpy as np

from app.models.contracts import DatasetSummary, LoadedDataset
from app.services.io.dataset_classifier import DatasetClassifier
from app.services.metadata.metadata_extractor import MetadataExtractor
from app.utils.fake_signal import FakeSignal
from app.utils.signal_type_utils import normalize_signal_type, try_promote_signal_type


class H5OINALoader:
    def scan(self, path: str) -> List[DatasetSummary]:
        if path.startswith('mock_') or not os.path.exists(path):
            return self._mock_scan(path)
        try:
            import h5py  # type: ignore
            out = []
            with h5py.File(path, 'r') as handle:
                def visitor(name, obj):
                    if isinstance(obj, h5py.Dataset):
                        shape = tuple(obj.shape)
                        raw = obj.attrs.get('signal_type', '')
                        if isinstance(raw, bytes):
                            raw = raw.decode('utf-8', errors='ignore')
                        raw = str(raw)
                        norm = normalize_signal_type(raw)
                        if len(shape) == 3:
                            navigation_shape = shape[:2]
                            signal_shape = (shape[2],)
                        elif len(shape) == 2:
                            navigation_shape = tuple()
                            signal_shape = shape
                        else:
                            navigation_shape = tuple()
                            signal_shape = shape
                        summary = DatasetSummary(
                            dataset_id='h5:/{0}'.format(name),
                            source_path=path,
                            title='/{0}'.format(name),
                            dataset_type='UNKNOWN',
                            raw_signal_type=raw,
                            normalized_signal_type=norm,
                            shape=shape,
                            navigation_shape=navigation_shape,
                            signal_shape=signal_shape,
                            dtype=str(obj.dtype),
                            metadata_summary={k: str(v) for k, v in obj.attrs.items()},
                            runtime_class='H5Dataset',
                        )
                        summary.dataset_type = DatasetClassifier.classify_from_summary(summary)
                        out.append(summary)
                handle.visititems(visitor)
            return out or self._mock_scan(path)
        except Exception:
            return self._mock_scan(path)

    def _mock_scan(self, path: str) -> List[DatasetSummary]:
        return [
            DatasetSummary(
                dataset_id='h5:/EDS/Cube', source_path=path, title='/EDS/Cube', dataset_type='EDS_SI',
                raw_signal_type='EDS_STEM', normalized_signal_type='EDS_TEM', shape=(8,8,2048),
                navigation_shape=(8,8), signal_shape=(2048,), dtype='float32',
                energy_min_keV=0.0, energy_max_keV=20.47, metadata_summary={'elements': ['Fe','O']}, element_hints=['Fe','O'], runtime_class='H5Fallback'
            ),
            DatasetSummary(
                dataset_id='h5:/ElectronImage/HAADF', source_path=path, title='/ElectronImage/HAADF', dataset_type='IMAGE_HAADF',
                raw_signal_type='', normalized_signal_type='', shape=(256,256), navigation_shape=tuple(), signal_shape=(256,256), dtype='float32', runtime_class='H5Fallback'
            ),
        ]

    def load(self, path: str, dataset_id: str) -> LoadedDataset:
        if path.startswith('mock_') or not os.path.exists(path):
            return self._mock_load(path, dataset_id)
        try:
            import h5py  # type: ignore
            ds_path = dataset_id[3:]
            with h5py.File(path, 'r') as handle:
                ds = handle[ds_path]
                arr = np.asarray(ds)
                attrs = {k: (v.decode('utf-8', errors='ignore') if isinstance(v, bytes) else v) for k, v in ds.attrs.items()}
            raw = str(attrs.get('signal_type', ''))
            signal_dimension = 1 if arr.ndim in (1,3) else 2
            title = ds_path.split('/')[-1]
            sig = FakeSignal(arr, signal_dimension=signal_dimension, metadata={'Signal': {'signal_type': raw}, 'General': {'title': title}, 'attrs': attrs}, title=title)
            norm = normalize_signal_type(raw)
            try_promote_signal_type(sig, norm)
            summary = next(item for item in self.scan(path) if item.dataset_id == dataset_id)
            return LoadedDataset(summary=summary, signal=sig, metadata_bundle=MetadataExtractor.extract_full(sig), preview_kind=DatasetClassifier.preview_kind_from_type(summary.dataset_type))
        except Exception:
            return self._mock_load(path, dataset_id)

    def _mock_load(self, path: str, dataset_id: str) -> LoadedDataset:
        if 'HAADF' in dataset_id.upper():
            arr = np.random.default_rng(1).random((256,256)).astype(np.float32)
            sig = FakeSignal(arr, signal_dimension=2, metadata={'General': {'title': 'HAADF'}}, title='HAADF')
        else:
            arr = np.random.default_rng(2).poisson(3, size=(8,8,2048)).astype(np.float32)
            arr[..., 60] += 90
            arr[..., 170] += 60
            sig = FakeSignal(arr, signal_dimension=1, metadata={'Signal': {'signal_type': 'EDS_STEM'}, 'General': {'title': 'EDS Cube'}, 'Sample': {'elements': 'Fe O'}}, title='EDS Cube')
            try_promote_signal_type(sig, 'EDS_TEM')
        summary = next(item for item in self.scan(path) if item.dataset_id == dataset_id)
        return LoadedDataset(summary=summary, signal=sig, metadata_bundle=MetadataExtractor.extract_full(sig), preview_kind=DatasetClassifier.preview_kind_from_type(summary.dataset_type))
