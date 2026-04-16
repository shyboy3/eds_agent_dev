import argparse
import json
import os

from app.services.io.dataset_catalog_service import DatasetCatalogService
from app.services.visualization.spectrum_view_service import SpectrumViewService
from app.services.visualization.image_view_service import ImageViewService
from app.services.analysis.peak_detection_service import PeakDetectionService
from app.services.analysis.line_candidate_service import LineCandidateService
from app.services.analysis.baseline_service import BaselineService
from app.services.analysis.mapping_service import MappingService
from app.services.analysis.line_profile_service import LineProfileService
from app.services.project.project_service import ProjectService
from app.ui.main_window import MainWindow


def run_self_test():
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file('mock_sample.bcf')
    assert len(summaries) >= 3
    eds_items = [s for s in summaries if s.dataset_type in ('EDS_SI', 'EDS_SPECTRUM')]
    image_items = [s for s in summaries if s.dataset_type.startswith('IMAGE_')]
    assert eds_items
    assert image_items

    loaded_eds = catalog.load_dataset('mock_sample.bcf', eds_items[0].dataset_id)
    loaded_img = catalog.load_dataset('mock_sample.bcf', image_items[0].dataset_id)
    assert loaded_eds.preview_kind == 'spectrum'
    assert loaded_img.preview_kind == 'image'

    spec = SpectrumViewService.build_preview(loaded_eds)
    peaks = PeakDetectionService.detect_xy(spec['x'], spec['y'])
    cands = LineCandidateService.suggest(peaks, loaded_eds.metadata_bundle.element_hints)
    assert peaks
    assert cands

    baseline = BaselineService.run(spec['y'], window=51, smooth_sigma=2.0)
    assert baseline['corrected'].shape == spec['y'].shape

    element = loaded_eds.metadata_bundle.element_hints[0] if loaded_eds.metadata_bundle.element_hints else 'O'
    line = 'Kα'
    map_result = MappingService.map_for_element_line(loaded_eds.signal, element, line, half_window_keV=0.08)
    assert map_result['map'].ndim == 2

    profile = LineProfileService.extract(
        map_result['map'],
        (0, 0),
        (map_result['map'].shape[1] - 1, map_result['map'].shape[0] - 1),
        width_px=3,
    )
    assert len(profile['distance_px']) == len(profile['intensity'])

    img = ImageViewService.build_preview(loaded_img)
    assert len(img['shape']) == 2

    h5 = catalog.scan_file('mock_sample.h5oina')
    assert h5
    return {
        'bcf_count': len(summaries),
        'h5_count': len(h5),
        'peak_count': len(peaks),
        'candidate_count': len(cands),
        'map_shape': list(map_result['map'].shape),
        'profile_points': len(profile['distance_px']),
        'first_candidate': cands[0].__dict__,
    }


def cmd_inspect(path):
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file(path)
    print(json.dumps([item.__dict__ for item in summaries], indent=2, ensure_ascii=False, default=str))


def cmd_preview(path, dataset_id=None):
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file(path)
    if not summaries:
        raise SystemExit('No datasets found')
    selected = dataset_id or summaries[0].dataset_id
    loaded = catalog.load_dataset(path, selected)
    out = {
        'summary': loaded.summary.__dict__,
        'metadata_bundle': loaded.metadata_bundle.__dict__,
        'preview_kind': loaded.preview_kind,
    }
    if loaded.preview_kind == 'spectrum':
        preview = SpectrumViewService.build_preview(loaded)
        peaks = PeakDetectionService.detect_xy(preview['x'], preview['y'])
        candidates = LineCandidateService.suggest(peaks, loaded.metadata_bundle.element_hints)
        out['peak_count'] = len(peaks)
        out['candidate_count'] = len(candidates)
        out['top_candidates'] = [item.__dict__ for item in candidates[:10]]
    elif loaded.preview_kind == 'image':
        preview = ImageViewService.build_preview(loaded)
        out['image_shape'] = preview['shape']
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))


def cmd_export_manifest(path, out_path):
    catalog = DatasetCatalogService()
    summaries = catalog.scan_file(path)
    ProjectService.export_manifest(summaries, out_path)
    print(out_path)


def cmd_gui(path=None):
    app = MainWindow(initial_path=path)
    app.mainloop()


def main():
    parser = argparse.ArgumentParser(description='EDS desktop app')
    parser.add_argument('path', nargs='?', default=None, help='Optional data file to open directly in the GUI')
    parser.add_argument('--self-test', action='store_true', help='Run self-test and exit')
    parser.add_argument('--inspect', action='store_true', help='Inspect file datasets and exit')
    parser.add_argument('--preview', action='store_true', help='Preview first dataset and exit')
    parser.add_argument('--dataset-id', default=None, help='Dataset id for --preview')
    parser.add_argument('--export-manifest', default=None, metavar='OUT_JSON', help='Export manifest JSON and exit')
    args = parser.parse_args()

    if args.self_test:
        print(json.dumps(run_self_test(), indent=2, ensure_ascii=False, default=str))
        return

    if args.inspect:
        if not args.path:
            raise SystemExit('--inspect requires a path')
        cmd_inspect(args.path)
        return

    if args.preview:
        if not args.path:
            raise SystemExit('--preview requires a path')
        cmd_preview(args.path, dataset_id=args.dataset_id)
        return

    if args.export_manifest:
        if not args.path:
            raise SystemExit('--export-manifest requires a path')
        cmd_export_manifest(args.path, args.export_manifest)
        return

    cmd_gui(args.path if args.path and os.path.exists(args.path) else None)


if __name__ == '__main__':
    main()
