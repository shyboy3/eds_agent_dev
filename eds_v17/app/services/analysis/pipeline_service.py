import math
import numpy as np

from app.services.analysis.line_candidate_service import REFERENCE_LINES


class PipelineService:
    """Approximate implementation of the user's pipeline steps 4-11.

    The implementation is intentionally conservative and shape-driven:
    - build theoretical reference lines in range
    - locate observed local maxima near the references
    - refine line centroids with weighted local moments
    - detect overlap groups using gaussian widths
    - fit gaussian templates in each overlap group on the average spectrum
    - provide per-line contribution estimates for downstream mapping
    """

    @staticmethod
    def energy_resolution_keV(metadata_bundle, default_fwhm_keV=0.13, override_keV=None):
        if override_keV is not None:
            try:
                v = float(override_keV)
                if v > 0:
                    return v
            except Exception:
                pass
        raw = getattr(metadata_bundle, 'raw_metadata', {}) or {}
        candidates = []
        keys = [
            'Acquisition_instrument.TEM.Detector.EDS.energy_resolution_MnKa',
            'Acquisition_instrument.SEM.Detector.EDS.energy_resolution_MnKa',
            'Acquisition_instrument.TEM.Detector.EDS.energy_resolution',
            'Acquisition_instrument.SEM.Detector.EDS.energy_resolution',
        ]
        for key in keys:
            value = raw.get(key)
            if value is None:
                continue
            try:
                v = float(value)
                if v > 5.0:  # eV
                    v /= 1000.0
                candidates.append(v)
            except Exception:
                pass
        return float(candidates[0]) if candidates else float(default_fwhm_keV)

    @staticmethod
    def _refs_for_elements(elements, axis_min, axis_max, reference_overrides=None):
        refs = []
        allowed = list(elements or [])
        reference_overrides = reference_overrides or {}
        by_element = {}
        for el, ln, energy in REFERENCE_LINES:
            if allowed and el not in allowed:
                continue
            if axis_min <= energy <= axis_max:
                by_element.setdefault(el, []).append((ln, float(energy)))
        for el in allowed:
            lines = sorted(by_element.get(el, []), key=lambda t: t[1], reverse=True)
            if not lines:
                continue
            chosen_line = reference_overrides.get(el)
            chosen_energy = None
            if chosen_line:
                for ln, energy in lines:
                    if ln == chosen_line:
                        chosen_energy = energy
                        break
            if chosen_energy is None:
                chosen_line, chosen_energy = lines[0]
            for ln, energy in lines:
                if energy <= chosen_energy + 1e-9:
                    refs.append({
                        'element': el,
                        'line': ln,
                        'ref_energy_keV': float(energy),
                        'is_reference': bool(ln == chosen_line),
                        'anchor_energy_keV': float(chosen_energy),
                    })
        return refs

    @staticmethod
    def _local_window(axis, center, half_window):
        return (axis >= center - half_window) & (axis <= center + half_window)

    @staticmethod
    def _refine_peak(axis, y, ref_energy, search_half_window, sigma_keV):
        mask = PipelineService._local_window(axis, ref_energy, search_half_window)
        if not np.any(mask):
            return {
                'observed_peak_keV': float(ref_energy),
                'centroid_keV': float(ref_energy),
                'peak_intensity': 0.0,
                'window': (float(ref_energy - search_half_window), float(ref_energy + search_half_window)),
            }
        xa = axis[mask]
        ya = y[mask]
        idx = int(np.argmax(ya))
        observed = float(xa[idx])
        peak_intensity = float(ya[idx])
        centroid_mask = (axis >= observed - 1.5 * sigma_keV) & (axis <= observed + 1.5 * sigma_keV)
        if np.any(centroid_mask):
            xc = axis[centroid_mask]
            yc = np.maximum(y[centroid_mask], 0.0)
            if np.sum(yc) > 0:
                centroid = float(np.sum(xc * yc) / np.sum(yc))
            else:
                centroid = observed
        else:
            centroid = observed
        return {
            'observed_peak_keV': observed,
            'centroid_keV': centroid,
            'peak_intensity': peak_intensity,
            'window': (float(ref_energy - search_half_window), float(ref_energy + search_half_window)),
        }

    @staticmethod
    def _gaussian(axis, mu, sigma):
        sigma = max(float(sigma), 1e-6)
        return np.exp(-0.5 * ((axis - float(mu)) / sigma) ** 2)

    @staticmethod
    def _fit_group(axis, y, group_lines, sigma_keV):
        if len(group_lines) == 1:
            line = dict(group_lines[0])
            line['fit_area'] = float(max(line.get('peak_intensity', 0.0), 0.0))
            line['fit_height'] = float(max(line.get('peak_intensity', 0.0), 0.0))
            return [line]

        left = min(item['centroid_keV'] for item in group_lines) - 3.0 * sigma_keV
        right = max(item['centroid_keV'] for item in group_lines) + 3.0 * sigma_keV
        mask = (axis >= left) & (axis <= right)
        if not np.any(mask):
            out = []
            for item in group_lines:
                new = dict(item)
                new['fit_area'] = 0.0
                new['fit_height'] = 0.0
                out.append(new)
            return out

        xg = axis[mask]
        yg = np.maximum(y[mask], 0.0)
        basis = []
        for item in group_lines:
            g = PipelineService._gaussian(xg, item['centroid_keV'], sigma_keV)
            area = np.sum(g)
            if area > 0:
                g = g / area
            basis.append(g)
        basis.append(np.ones_like(xg) / max(len(xg), 1))
        A = np.vstack(basis).T
        coeffs, _, _, _ = np.linalg.lstsq(A, yg, rcond=None)
        coeffs = np.maximum(coeffs, 0.0)
        coeffs[:-1] = np.maximum(coeffs[:-1], 0.0)
        out = []
        for idx, item in enumerate(group_lines):
            new = dict(item)
            new['fit_area'] = float(coeffs[idx])
            new['fit_height'] = float(np.max(basis[idx]) * coeffs[idx])
            out.append(new)
        return out

    @staticmethod
    def _group_overlaps(lines, sigma_keV):
        if not lines:
            return []
        ordered = sorted(lines, key=lambda item: item['centroid_keV'])
        groups = [[ordered[0]]]
        for item in ordered[1:]:
            prev = groups[-1][-1]
            if item['centroid_keV'] - prev['centroid_keV'] <= 2.5 * sigma_keV:
                groups[-1].append(item)
            else:
                groups.append([item])
        return groups

    @staticmethod
    def analyze_average_spectrum(axis, y, target_elements=None, background_elements=None, metadata_bundle=None,
                                 search_half_window_keV=0.12, energy_resolution_keV_override=None, reference_overrides=None,
                                 fwhm_divisor=2.355):
        axis = np.asarray(axis, dtype=float)
        y = np.asarray(y, dtype=float)
        if axis.ndim != 1 or y.ndim != 1:
            raise ValueError('analyze_average_spectrum expects 1D axis and 1D intensity')
        axis_min = float(np.min(axis))
        axis_max = float(np.max(axis))
        energy_res = PipelineService.energy_resolution_keV(metadata_bundle, override_keV=energy_resolution_keV_override)
        try:
            _div = float(fwhm_divisor)
        except Exception:
            _div = 2.355
        if _div <= 0:
            _div = 2.355
        sigma_keV = energy_res / _div

        target_refs = PipelineService._refs_for_elements(target_elements or [], axis_min, axis_max, reference_overrides=reference_overrides)
        background_refs = PipelineService._refs_for_elements(background_elements or [], axis_min, axis_max, reference_overrides=reference_overrides)
        all_refs = []
        for item in target_refs:
            x = dict(item)
            x['role'] = 'target'
            all_refs.append(x)
        for item in background_refs:
            x = dict(item)
            x['role'] = 'background'
            all_refs.append(x)

        refined = []
        for item in all_refs:
            obs = PipelineService._refine_peak(axis, y, item['ref_energy_keV'], search_half_window_keV, sigma_keV)
            merged = dict(item)
            merged.update(obs)
            refined.append(merged)

        groups = PipelineService._group_overlaps(refined, sigma_keV)
        fitted_groups = [PipelineService._fit_group(axis, y, group, sigma_keV) for group in groups]
        fitted_lines = [item for group in fitted_groups for item in group]

        per_element = {}
        for item in fitted_lines:
            key = '{0} {1}'.format(item['element'], item['line'])
            per_element[key] = {
                'role': item['role'],
                'ref_energy_keV': float(item['ref_energy_keV']),
                'observed_peak_keV': float(item['observed_peak_keV']),
                'centroid_keV': float(item['centroid_keV']),
                'fit_area': float(item.get('fit_area', 0.0)),
                'fit_height': float(item.get('fit_height', 0.0)),
            }

        return {
            'energy_resolution_keV': float(energy_res),
            'sigma_keV': float(sigma_keV),
            'reference_lines': all_refs,
            'refined_lines': refined,
            'overlap_groups': [
                [{k: v for k, v in line.items() if k not in ('window',)} for line in group] for group in groups
            ],
            'fitted_lines': fitted_lines,
            'per_element': per_element,
        }

    @staticmethod
    def subtract_background_lines(axis, y, pipeline_result, protect_target=True):
        axis = np.asarray(axis, dtype=float)
        y = np.asarray(y, dtype=float)
        sigma_keV = float(pipeline_result.get('sigma_keV', 0.055))
        result = np.asarray(y, dtype=float).copy()
        fitted_lines = pipeline_result.get('fitted_lines', [])
        target_windows = []
        if protect_target:
            for item in fitted_lines:
                if item.get('role') == 'target':
                    target_windows.append((item['centroid_keV'] - 1.5 * sigma_keV, item['centroid_keV'] + 1.5 * sigma_keV))
        for item in fitted_lines:
            if item.get('role') != 'background':
                continue
            area = float(item.get('fit_area', 0.0))
            if area <= 0:
                continue
            template = PipelineService._gaussian(axis, item['centroid_keV'], sigma_keV)
            area_norm = np.sum(template)
            if area_norm <= 0:
                continue
            template = template / area_norm
            contribution = template * area
            if protect_target and target_windows:
                for left, right in target_windows:
                    mask = (axis >= left) & (axis <= right)
                    contribution[mask] *= 0.35
            result -= contribution
        result[result < 0] = 0.0
        return result

    @staticmethod
    def fit_map_with_templates(signal, target_line, background_lines=None, sigma_keV=0.055,
                               half_window_keV=0.12, sideband_gap_keV=0.04):
        axis = np.asarray(signal.axes_manager.signal_axes[0].axis, dtype=float)
        data = np.asarray(signal.data, dtype=float)
        lines = [target_line] + list(background_lines or [])
        centers = [float(item['centroid_keV']) for item in lines]
        left = min(centers) - max(half_window_keV, 3 * sigma_keV)
        right = max(centers) + max(half_window_keV, 3 * sigma_keV)
        mask = (axis >= left) & (axis <= right)
        if not np.any(mask):
            raise ValueError('Selected line group does not overlap the energy axis')
        xg = axis[mask]
        cube = data[..., mask]
        basis = []
        for item in lines:
            g = PipelineService._gaussian(xg, item['centroid_keV'], sigma_keV)
            area = np.sum(g)
            g = g / area if area > 0 else g
            basis.append(g)
        basis.append(np.ones_like(xg) / max(len(xg), 1))
        A = np.vstack(basis).T
        pinv = np.linalg.pinv(A)
        flat = cube.reshape((-1, cube.shape[-1]))
        coeffs = flat @ pinv.T
        coeffs = np.maximum(coeffs, 0.0)
        coeff_cube = coeffs.reshape(cube.shape[:-1] + (coeffs.shape[-1],))
        target_map = coeff_cube[..., 0]
        bg_maps = {}
        for i, item in enumerate(background_lines or []):
            bg_maps['{0} {1}'.format(item['element'], item['line'])] = coeff_cube[..., i + 1]
        return {
            'map': target_map,
            'coeff_cube': coeff_cube,
            'energy_window_keV': (float(left), float(right)),
            'background_maps': bg_maps,
            'line_models': lines,
            'x_axis': xg,
        }
