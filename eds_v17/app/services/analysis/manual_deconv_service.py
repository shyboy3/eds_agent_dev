import numpy as np

try:
    from scipy.optimize import nnls
except Exception:
    nnls = None

from app.services.analysis.line_candidate_service import LineCandidateService


class ManualDeconvService:
    """Fast manual reference-based sequential line fitting.

    This is not a true inverse-problem deconvolution. It is a constrained,
    template-based Gaussian mixture fit with a user-specified reference line
    per element.
    """

    @staticmethod
    def _gaussian(axis, mu, sigma):
        sigma = max(float(sigma), 1e-6)
        return np.exp(-0.5 * ((axis - float(mu)) / sigma) ** 2)

    @staticmethod
    def _sigma_from_resolution(fwhm_keV, divisor=2.355, energy_keV=None):
        # Supports either a scalar FWHM value or an energy-dependent specification dict.
        # Dict form:
        # {'mode': 'energy_dependent', 'divisor': 2.355, 'a_keV': 0.055, 'b_keV2_per_keV': 0.0023525}
        if isinstance(fwhm_keV, dict):
            mode = str(fwhm_keV.get('mode', 'constant')).strip().lower()
            try:
                div = float(fwhm_keV.get('divisor', divisor))
            except Exception:
                div = 2.355
            if div <= 0:
                div = 2.355
            if mode == 'energy_dependent':
                try:
                    a_keV = float(fwhm_keV.get('a_keV', 0.055))
                except Exception:
                    a_keV = 0.055
                try:
                    b_keV2_per_keV = float(fwhm_keV.get('b_keV2_per_keV', 0.0023525))
                except Exception:
                    b_keV2_per_keV = 0.0023525
                try:
                    e = max(float(energy_keV if energy_keV is not None else 0.0), 0.0)
                except Exception:
                    e = 0.0
                fwhm_eff = (a_keV ** 2 + b_keV2_per_keV * e) ** 0.5
                return max(float(fwhm_eff) / div, 1e-6)
            # fallback to constant mode inside dict
            try:
                fwhm_const = float(fwhm_keV.get('fwhm_keV', 0.13))
            except Exception:
                fwhm_const = 0.13
            return max(float(fwhm_const) / div, 1e-6)
        try:
            div = float(divisor)
        except Exception:
            div = 2.355
        if div <= 0:
            div = 2.355
        return max(float(fwhm_keV) / div, 1e-6)

    @staticmethod
    def _resolution_meta_value(energy_resolution_keV):
        if isinstance(energy_resolution_keV, dict):
            return dict(energy_resolution_keV)
        try:
            return float(energy_resolution_keV)
        except Exception:
            return 0.13


    @staticmethod
    def _fit_one_component(axis, y, center, sigma, local_bound_sigma=1.0, amp_prior=None, amp_bound=(0.35, 2.8),
                           search_half_window_keV=None, fit_half_window_keV=None):
        search_hw = float(search_half_window_keV) if search_half_window_keV not in (None, '') else 3.0 * sigma
        fit_hw = float(fit_half_window_keV) if fit_half_window_keV not in (None, '') else 3.0 * sigma
        search_hw = max(search_hw, sigma)
        fit_hw = max(fit_hw, sigma)
        search_mask = (axis >= center - search_hw) & (axis <= center + search_hw)
        fit_mask = (axis >= center - fit_hw) & (axis <= center + fit_hw)
        if not np.any(fit_mask):
            return {'mu': float(center), 'area': 0.0, 'height': 0.0, 'template': np.zeros_like(axis)}
        xa = axis[search_mask] if np.any(search_mask) else axis[fit_mask]
        ya = np.maximum(y[search_mask], 0.0) if np.any(search_mask) else np.maximum(y[fit_mask], 0.0)
        obs_center = float(center)
        if np.any(ya > 0):
            peak_idx = int(np.argmax(ya))
            peak_x = float(xa[peak_idx])
            obs_center = min(max(peak_x, center - local_bound_sigma * sigma), center + local_bound_sigma * sigma)
        g = ManualDeconvService._gaussian(axis, obs_center, sigma)
        g_fit = g[fit_mask]
        y_fit = np.maximum(y[fit_mask], 0.0)
        denom = float(np.dot(g_fit, g_fit))
        if denom <= 0:
            amp = 0.0
        else:
            amp = float(np.dot(y_fit, g_fit) / denom)
            if amp < 0:
                amp = 0.0
        if amp_prior is not None and amp_prior > 0:
            low = float(amp_prior) * float(amp_bound[0])
            high = float(amp_prior) * float(amp_bound[1])
            amp = max(low, min(high, amp))
            amp = 0.65 * amp + 0.35 * float(amp_prior)
        template = g * amp
        return {
            'mu': float(obs_center),
            'area': float(np.sum(template[fit_mask])),
            'height': float(np.max(template)) if template.size else 0.0,
            'template': template,
            'search_half_window_keV': float(search_hw),
            'fit_half_window_keV': float(fit_hw),
        }

    @staticmethod
    def solve_element(axis, y, element, reference_line, energy_range=None, energy_resolution_keV=0.13,
                      fixed_components=None, include_all_lines=True, excluded_lines=None,
                      included_lines=None, search_half_window_keV=None, fit_half_window_keV=None,
                      fwhm_divisor=2.355):
        axis = np.asarray(axis, dtype=float)
        y = np.asarray(y, dtype=float)
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
        if not lines:
            return {'element': element, 'reference_line': reference_line, 'components': [], 'residual': y.copy()}

        ref_energy = None
        for item in lines:
            if item['line'] == reference_line:
                ref_energy = float(item['energy_keV'])
                break
        if ref_energy is None:
            ref_energy = float(lines[0]['energy_keV'])
            reference_line = str(lines[0]['line'])

        excluded = {str(v).strip() for v in (excluded_lines or []) if str(v).strip()}
        selected = []
        ref_weight = 1.0
        include_set = {str(v).strip() for v in (included_lines or []) if str(v).strip()}
        for item in lines:
            if item['line'] in excluded:
                continue
            if include_set:
                if item['line'] in include_set or item['line'] == reference_line:
                    selected.append(item)
            elif include_all_lines:
                selected.append(item)
            elif item['line'] == reference_line:
                selected.append(item)
            if item['line'] == reference_line:
                ref_weight = max(float(item.get('weight', 1.0)), 1e-6)

        residual = y.copy()
        for comp in fixed_components or []:
            template = np.asarray(comp.get('template', np.zeros_like(residual)), dtype=float)
            if template.shape == residual.shape:
                residual = residual - template
        residual[residual < 0] = 0.0

        components = []
        reference_height = None
        reference_template = None
        # reference first, then all remaining lines in the measured range. This no longer assumes
        # the reference is the highest-energy family line.
        ordered = sorted(selected, key=lambda d: (0 if d['line'] == reference_line else 1, -float(d['energy_keV'])))
        for item in ordered:
            amp_prior = None
            fit_mode = 'reference_local_fit' if item['line'] == reference_line else 'reference_guided_bounded_fit'
            if item['line'] != reference_line and reference_height is not None:
                weight = max(float(item.get('weight', 1.0)), 1e-6)
                amp_prior = reference_height * (weight / ref_weight)
            sigma = ManualDeconvService._sigma_from_resolution(
                energy_resolution_keV,
                divisor=fwhm_divisor,
                energy_keV=float(item['energy_keV'])
            )
            fit = ManualDeconvService._fit_one_component(
                axis,
                residual,
                center=float(item['energy_keV']),
                sigma=sigma,
                local_bound_sigma=0.6 if item['line'] == reference_line else 0.9,
                amp_prior=amp_prior,
                search_half_window_keV=search_half_window_keV,
                fit_half_window_keV=fit_half_window_keV,
            )
            template = np.asarray(fit['template'], dtype=float)
            residual = residual - template
            residual[residual < 0] = 0.0
            if item['line'] == reference_line:
                reference_height = float(fit['height'])
                reference_template = template.copy()
            components.append({
                'element': element,
                'line': item['line'],
                'theory_energy_keV': float(item['energy_keV']),
                'centroid_keV': float(fit['mu']),
                'sigma_keV': float(sigma),
                'height': float(fit['height']),
                'area': float(fit['area']),
                'is_reference': bool(item['line'] == reference_line),
                'fit_mode': fit_mode,
                'weight': float(item.get('weight', 1.0)),
                'prior_height': float(amp_prior) if amp_prior is not None else None,
                'template': template,
                'reference_template': reference_template.copy() if reference_template is not None else None,
                'search_half_window_keV': float(fit.get('search_half_window_keV', 0.0)),
                'fit_half_window_keV': float(fit.get('fit_half_window_keV', 0.0)),
            })

        return {
            'element': element,
            'reference_line': reference_line,
            'reference_energy_keV': float(ref_energy),
            'components': components,
            'residual': residual,
            'energy_resolution_keV': ManualDeconvService._resolution_meta_value(energy_resolution_keV),
        }


    @staticmethod
    def _reconcile_components(y, components):
        y = np.asarray(y, dtype=float)
        if y.ndim != 1 or y.size == 0 or not components:
            return components, np.zeros_like(y), np.asarray(y, dtype=float).copy(), {'enabled': False, 'reason': 'empty'}

        # Reconcile at the element-group level so global fitting does not zero out
        # individual lines from manually confirmed elements. Every line belonging to
        # the same element shares a single reconciliation scale.
        grouped = {}
        for idx, comp in enumerate(components):
            element = str(comp.get('element', ''))
            t = np.asarray(comp.get('template', np.zeros_like(y)), dtype=float)
            if not element or t.shape != y.shape:
                continue
            bucket = grouped.setdefault(element, {'indices': [], 'template': np.zeros_like(y, dtype=float)})
            bucket['indices'].append(idx)
            bucket['template'] += np.maximum(t, 0.0)

        templates = []
        element_order = []
        col_norms = []
        for element, info in grouped.items():
            t = np.asarray(info['template'], dtype=float)
            norm = float(np.linalg.norm(t))
            if norm <= 1e-12:
                continue
            templates.append(t / norm)
            col_norms.append(norm)
            element_order.append(element)

        if not templates:
            model = np.zeros_like(y)
            return components, model, np.maximum(y - model, 0.0), {'enabled': False, 'reason': 'no_valid_templates'}

        A = np.column_stack(templates)
        target = np.maximum(y, 0.0)
        if nnls is not None:
            coeffs, _ = nnls(A, target)
        else:
            coeffs, _, _, _ = np.linalg.lstsq(A, target, rcond=None)
            coeffs = np.maximum(coeffs, 0.0)

        # Protect manually assigned elements from collapsing to exact zero when they
        # already explained residual signal earlier in the sequential solve.
        min_scale = 0.15
        group_scales = {}
        for local_idx, element in enumerate(element_order):
            scale = float(coeffs[local_idx] / max(col_norms[local_idx], 1e-12))
            group_scales[element] = max(scale, min_scale)

        for comp in components:
            element = str(comp.get('element', ''))
            scale = float(group_scales.get(element, 1.0))
            old_t = np.asarray(comp.get('template', np.zeros_like(y)), dtype=float)
            new_t = old_t * scale
            comp['template'] = new_t
            comp['reconcile_scale'] = scale
            comp['reconcile_group'] = element
            comp['height'] = float(np.max(new_t)) if new_t.size else 0.0
            comp['area'] = float(np.sum(new_t))

        model = np.zeros_like(y, dtype=float)
        for comp in components:
            t = np.asarray(comp.get('template', np.zeros_like(y)), dtype=float)
            if t.shape == y.shape:
                model += t

        measured_sum = float(np.sum(np.maximum(y, 0.0)))
        model_sum = float(np.sum(np.maximum(model, 0.0)))
        total_scale = 1.0
        if model_sum > 1e-12 and measured_sum > 0.0 and model_sum > measured_sum:
            total_scale = measured_sum / model_sum
            for comp in components:
                comp['template'] = np.asarray(comp.get('template', np.zeros_like(y)), dtype=float) * total_scale
                comp['reconcile_scale'] = float(comp.get('reconcile_scale', 1.0)) * total_scale
                comp['height'] = float(np.max(comp['template'])) if comp['template'].size else 0.0
                comp['area'] = float(np.sum(comp['template']))
            model *= total_scale
            model_sum *= total_scale

        residual = np.maximum(y - model, 0.0)
        return components, model, residual, {
            'enabled': True,
            'method': 'element_group_nnls_global_reconciliation' if nnls is not None else 'element_group_nonnegative_lstsq_global_reconciliation',
            'measured_sum': measured_sum,
            'model_sum': model_sum,
            'total_scale': total_scale,
            'component_count': len(components),
            'group_count': len(element_order),
            'group_scales': group_scales,
            'min_scale': min_scale,
        }

    @staticmethod
    def solve_assigned(axis, y, reference_assignments, energy_range=None, energy_resolution_keV=0.13,
                       background_elements=None, excluded_lines_by_element=None,
                       included_lines_by_element=None, search_half_window_keV=None, fit_half_window_keV=None,
                       enable_reconciliation=True, fwhm_divisor=2.355):
        assignments = dict(reference_assignments or {})
        if not assignments:
            return {'order': [], 'components': [], 'residual': np.asarray(y, dtype=float).copy(), 'by_element': {}}

        # Solve in the user's manual assignment order.
        ordering = []
        for idx, (element, line) in enumerate(assignments.items()):
            ordering.append((idx, element, line))

        all_components = []
        by_element = {}
        residual = np.asarray(y, dtype=float).copy()
        for _, element, line in ordering:
            solved = ManualDeconvService.solve_element(
                axis,
                residual,
                element=element,
                reference_line=line,
                energy_range=energy_range,
                energy_resolution_keV=energy_resolution_keV,
                fixed_components=[],
                include_all_lines=True,
                excluded_lines=(excluded_lines_by_element or {}).get(element, []),
                included_lines=(included_lines_by_element or {}).get(element, []),
                search_half_window_keV=search_half_window_keV,
                fit_half_window_keV=fit_half_window_keV,
            )
            by_element[element] = solved
            residual = np.asarray(solved['residual'], dtype=float)
            all_components.extend(solved['components'])

        if enable_reconciliation:
            all_components, reconciled_model, residual, reconcile_info = ManualDeconvService._reconcile_components(np.asarray(y, dtype=float), all_components)
        else:
            reconciled_model = np.zeros_like(np.asarray(y, dtype=float))
            for comp in all_components:
                t = np.asarray(comp.get('template', np.zeros_like(y)), dtype=float)
                if t.shape == reconciled_model.shape:
                    reconciled_model += t
            residual = np.maximum(np.asarray(y, dtype=float) - reconciled_model, 0.0)
            reconcile_info = {
                'enabled': False,
                'reason': 'manual_mode_deferred',
                'method': 'residual_sequential_without_global_reconciliation',
                'measured_sum': float(np.sum(np.maximum(np.asarray(y, dtype=float), 0.0))),
                'model_sum': float(np.sum(np.maximum(reconciled_model, 0.0))),
                'total_scale': 1.0,
                'component_count': len(all_components),
            }

        # Refresh per-element solved payloads after global reconciliation so UI, mapping, and
        # downstream review all use the same mass-balanced templates.
        comp_by_element = {}
        for comp in all_components:
            comp_by_element.setdefault(comp.get('element'), []).append(comp)
        refreshed_by_element = {}
        for _, element, line in ordering:
            solved = dict(by_element.get(element, {}))
            solved['components'] = list(comp_by_element.get(element, []))
            refreshed_by_element[element] = solved

        bg_only = []
        for comp in all_components:
            if comp['element'] in set(background_elements or []):
                bg_only.append(comp)

        bg_subtracted = np.asarray(y, dtype=float).copy()
        for comp in bg_only:
            bg_subtracted -= np.asarray(comp['template'], dtype=float)
        bg_subtracted[bg_subtracted < 0] = 0.0

        return {
            'order': [(element, line) for _, element, line in ordering],
            'components': all_components,
            'residual': residual,
            'background_subtracted': bg_subtracted,
            'by_element': refreshed_by_element,
            'energy_resolution_keV': ManualDeconvService._resolution_meta_value(energy_resolution_keV),
            'reconciled_model': reconciled_model,
            'global_reconciliation': reconcile_info,
        }
