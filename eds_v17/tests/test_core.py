from app.services.io.dataset_catalog_service import DatasetCatalogService
from app.services.analysis.peak_detection_service import PeakDetectionService
from app.services.analysis.line_candidate_service import LineCandidateService
from app.services.analysis.baseline_service import BaselineService
from app.services.analysis.mapping_service import MappingService
from app.services.analysis.line_profile_service import LineProfileService
from app.services.visualization.spectrum_view_service import SpectrumViewService


def test_mock_bcf_flow():
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file('mock_sample.bcf')
    assert any(item.dataset_type == 'EDS_SI' for item in summaries)
    assert any(item.dataset_type.startswith('IMAGE_') for item in summaries)
    eds_summary = next(item for item in summaries if item.dataset_type == 'EDS_SI')
    loaded = catalog.load_dataset('mock_sample.bcf', eds_summary.dataset_id)
    preview = SpectrumViewService.build_preview(loaded)
    peaks = PeakDetectionService.detect_xy(preview['x'], preview['y'])
    assert peaks
    candidates = LineCandidateService.suggest(peaks, loaded.metadata_bundle.element_hints)
    assert candidates
    baseline = BaselineService.run(preview['y'], window=51, smooth_sigma=2.0)
    assert baseline['corrected'].shape == preview['y'].shape


def test_image_not_promoted_to_eds():
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file('mock_sample.bcf')
    img_summary = next(item for item in summaries if item.dataset_type.startswith('IMAGE_'))
    loaded = catalog.load_dataset('mock_sample.bcf', img_summary.dataset_id)
    assert loaded.preview_kind == 'image'
    assert loaded.summary.normalized_signal_type == ''


def test_mapping_and_profile():
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file('mock_sample.bcf')
    eds_summary = next(item for item in summaries if item.dataset_type == 'EDS_SI')
    loaded = catalog.load_dataset('mock_sample.bcf', eds_summary.dataset_id)
    map_result = MappingService.map_for_element_line(loaded.signal, 'O', 'Kα', half_window_keV=0.08)
    assert map_result['map'].ndim == 2
    profile = LineProfileService.extract(map_result['map'], (0, 0), (map_result['map'].shape[1] - 1, map_result['map'].shape[0] - 1), width_px=3)
    assert len(profile['distance_px']) == len(profile['intensity'])
    assert len(profile['distance_px']) > 1
from app.services.analysis.pipeline_service import PipelineService


def test_manual_reference_override_orders_lines():
    axis = __import__('numpy').linspace(0.2, 8.0, 2000)
    y = __import__('numpy').exp(-0.5 * ((axis - 6.404) / 0.05) ** 2) * 100.0
    out = PipelineService.analyze_average_spectrum(
        axis,
        y,
        target_elements=['Fe'],
        metadata_bundle=type('MB', (), {'raw_metadata': {}})(),
        reference_overrides={'Fe': 'Kα'},
    )
    assert any(item.get('is_reference') for item in out['reference_lines'] if item['element'] == 'Fe')


def test_element_group_reconciliation_keeps_element_scales_consistent():
    import numpy as np
    from app.services.analysis.manual_deconv_service import ManualDeconvService
    axis = np.linspace(0.2, 8.0, 2000)
    sigma = 0.13 / 2.355
    g = lambda mu, amp: np.exp(-0.5 * ((axis - mu) / sigma) ** 2) * amp
    y = g(6.404, 100.0) + g(7.058, 12.0) + g(0.525, 40.0)
    solved = ManualDeconvService.solve_assigned(
        axis,
        y,
        reference_assignments={'Fe': 'Ka', 'O': 'Ka'},
        energy_range=(0.2, 8.0),
        energy_resolution_keV=0.13,
        enable_reconciliation=True,
    )
    comps = solved['components']
    fe_scales = {round(c['reconcile_scale'], 8) for c in comps if c['element'] == 'Fe'}
    o_scales = {round(c['reconcile_scale'], 8) for c in comps if c['element'] == 'O'}
    assert len(fe_scales) == 1
    assert len(o_scales) == 1
    assert next(iter(fe_scales)) >= 0.15
    assert next(iter(o_scales)) >= 0.15
