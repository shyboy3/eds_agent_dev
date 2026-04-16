import numpy as np

from app.services.analysis.line_candidate_service import REFERENCE_LINES
from app.services.analysis.pipeline_service import PipelineService


class MappingService:
    @staticmethod
    def _normalize_line_name(line):
        s = str(line).strip()
        replacements = {'α':'a','β':'b','γ':'g','κ':'k','Α':'A','Β':'B','Γ':'G'}
        for k,v in replacements.items():
            s = s.replace(k,v)
        s = s.replace('_','')
        if not s:
            return s
        return s[0].upper() + s[1:]

    @staticmethod
    def _energy_axis(signal):
        return np.asarray(signal.axes_manager.signal_axes[0].axis, dtype=float)

    @staticmethod
    def _find_line_energy(element, line):
        norm = MappingService._normalize_line_name(line)
        for el, ln, energy in REFERENCE_LINES:
            if el == element and MappingService._normalize_line_name(ln) == norm:
                return float(energy)
        raise ValueError('Unknown line: {0} {1}'.format(element, line))

    @staticmethod
    def _window_mask(axis, center_keV, half_window_keV):
        return (axis >= center_keV - half_window_keV) & (axis <= center_keV + half_window_keV)

    @staticmethod
    def integrate_map(signal, center_keV, half_window_keV=0.06, baseline_mode='sidebands', sideband_gap_keV=0.03):
        if int(signal.axes_manager.signal_dimension) != 1:
            raise ValueError('Element mapping requires 1D spectral signal axis')
        if int(signal.axes_manager.navigation_dimension) < 1:
            raise ValueError('Element mapping requires navigation dimensions')
        data = np.asarray(signal.data, dtype=float)
        axis = MappingService._energy_axis(signal)
        mask = MappingService._window_mask(axis, center_keV, half_window_keV)
        if not np.any(mask):
            raise ValueError('Selected energy window does not intersect the spectrum axis')
        integrated = np.sum(data[..., mask], axis=-1)

        baseline = None
        if baseline_mode == 'sidebands':
            left = (axis >= center_keV - half_window_keV - sideband_gap_keV - half_window_keV) & (axis < center_keV - sideband_gap_keV)
            right = (axis > center_keV + sideband_gap_keV) & (axis <= center_keV + half_window_keV + sideband_gap_keV + half_window_keV)
            left_mean = np.mean(data[..., left], axis=-1) if np.any(left) else 0.0
            right_mean = np.mean(data[..., right], axis=-1) if np.any(right) else 0.0
            baseline_level = (left_mean + right_mean) / 2.0
            baseline = baseline_level * float(np.sum(mask))
            integrated = integrated - baseline
            integrated[integrated < 0] = 0.0

        return {
            'map': integrated,
            'baseline_map': baseline,
            'center_keV': float(center_keV),
            'half_window_keV': float(half_window_keV),
            'method': 'window_integration',
        }

    @staticmethod
    def map_for_element_line(signal, element, line, half_window_keV=0.06, baseline_mode='sidebands', sideband_gap_keV=0.03,
                             target_elements=None, background_elements=None, metadata_bundle=None,
                             average_pipeline=None, manual_solution=None, excluded_lines=None):
        center = None
        norm_line = MappingService._normalize_line_name(line)
        excluded_norm = {MappingService._normalize_line_name(v) for v in (excluded_lines or [])}
        if manual_solution:
            for comp in manual_solution.get('components', []):
                if comp.get('element') == element and MappingService._normalize_line_name(comp.get('line', '')) == norm_line:
                    center = float(comp.get('centroid_keV', comp.get('theory_energy_keV', 0.0)))
                    break
        if center is None:
            center = MappingService._find_line_energy(element, line)

        # If background elements are provided, run the approximate pipeline-style local deconvolution.
        if background_elements:
            pipeline = average_pipeline
            if pipeline is None:
                axis = MappingService._energy_axis(signal)
                avg = np.mean(np.asarray(signal.data, dtype=float), axis=tuple(range(np.asarray(signal.data).ndim - 1)))
                pipeline = PipelineService.analyze_average_spectrum(
                    axis,
                    avg,
                    target_elements=target_elements or [element],
                    background_elements=background_elements,
                    metadata_bundle=metadata_bundle,
                )
            fitted_lines = pipeline.get('fitted_lines', [])
            target_line = None
            bg_lines = []
            for item in fitted_lines:
                if item['element'] == element and item['line'] == line and item.get('role') == 'target':
                    target_line = item
                elif item.get('role') == 'background':
                    # Include only nearby background lines so unrelated high-energy lines do not destabilize fitting.
                    if abs(float(item['centroid_keV']) - center) <= max(half_window_keV * 2.5, pipeline.get('sigma_keV', 0.055) * 4.0):
                        bg_lines.append(item)
            if target_line is not None and MappingService._normalize_line_name(target_line.get('line','')) not in excluded_norm:
                fit_result = PipelineService.fit_map_with_templates(
                    signal,
                    target_line=target_line,
                    background_lines=bg_lines,
                    sigma_keV=float(pipeline.get('sigma_keV', 0.055)),
                    half_window_keV=max(float(half_window_keV), float(pipeline.get('sigma_keV', 0.055)) * 2.5),
                    sideband_gap_keV=float(sideband_gap_keV),
                )
                fit_result['center_keV'] = float(target_line['centroid_keV'])
                fit_result['half_window_keV'] = float(half_window_keV)
                fit_result['element'] = element
                fit_result['line'] = line
                fit_result['method'] = 'template_deconvolution'
                fit_result['pipeline'] = pipeline
                return fit_result

        if manual_solution:
            target_comp = None
            background_comps = []
            for comp in manual_solution.get('components', []):
                if comp.get('element') == element and MappingService._normalize_line_name(comp.get('line', '')) == norm_line:
                    target_comp = comp
                elif comp.get('element') in set(background_elements or []):
                    if abs(float(comp.get('centroid_keV', 0.0)) - center) <= max(half_window_keV * 2.5, float(comp.get('sigma_keV', 0.03)) * 4.0):
                        background_comps.append(comp)
            if target_comp is not None and MappingService._normalize_line_name(target_comp.get('line','')) not in excluded_norm:
                sigma_keV = float(target_comp.get('sigma_keV', 0.055))
                target_line = {
                    'element': element, 'line': line, 'centroid_keV': float(target_comp.get('centroid_keV', center)),
                    'fit_area': float(target_comp.get('area', 0.0)), 'fit_height': float(target_comp.get('height', 0.0)),
                }
                bg_lines = []
                for comp in background_comps:
                    bg_lines.append({
                        'element': comp.get('element'), 'line': comp.get('line'), 'centroid_keV': float(comp.get('centroid_keV', 0.0)),
                        'fit_area': float(comp.get('area', 0.0)), 'fit_height': float(comp.get('height', 0.0)),
                    })
                fit_result = PipelineService.fit_map_with_templates(
                    signal,
                    target_line=target_line,
                    background_lines=bg_lines,
                    sigma_keV=sigma_keV,
                    half_window_keV=max(float(half_window_keV), sigma_keV * 2.5),
                    sideband_gap_keV=float(sideband_gap_keV),
                )
                fit_result['center_keV'] = float(target_line['centroid_keV'])
                fit_result['half_window_keV'] = float(half_window_keV)
                fit_result['element'] = element
                fit_result['line'] = line
                fit_result['method'] = 'manual_solution_template'
                return fit_result

        result = MappingService.integrate_map(
            signal,
            center,
            half_window_keV=half_window_keV,
            baseline_mode=baseline_mode,
            sideband_gap_keV=sideband_gap_keV,
        )
        result['element'] = element
        result['line'] = line
        return result
