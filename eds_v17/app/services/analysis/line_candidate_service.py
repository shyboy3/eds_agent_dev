from app.models.contracts import XRayLineCandidate

# Fallback built-in X-ray line table. When eXSpy is installed, the service will
# prefer the eXSpy elemental database and only fall back to this list when
# needed.
REFERENCE_LINES = [
    ('C', 'Ka', 0.277), ('N', 'Ka', 0.392), ('O', 'Ka', 0.525), ('F', 'Ka', 0.677),
    ('Na', 'Ka', 1.041), ('Mg', 'Ka', 1.254), ('Al', 'Ka', 1.486), ('Al', 'Kb', 1.557),
    ('Si', 'Ka', 1.740), ('Si', 'Kb', 1.836), ('P', 'Ka', 2.013), ('P', 'Kb', 2.139),
    ('S', 'Ka', 2.307), ('S', 'Kb', 2.464), ('Cl', 'Ka', 2.622), ('Cl', 'Kb', 2.816),
    ('K', 'Ka', 3.312), ('K', 'Kb', 3.590), ('Ca', 'Ka', 3.692), ('Ca', 'Kb', 4.013),
    ('Ti', 'Ka', 4.511), ('Ti', 'Kb', 4.933), ('Cr', 'Ka', 5.415), ('Cr', 'Kb', 5.947),
    ('Mn', 'Ka', 5.899), ('Mn', 'Kb', 6.490), ('Fe', 'Ka', 6.404), ('Fe', 'Kb', 7.058),
    ('Co', 'Ka', 6.930), ('Co', 'Kb', 7.649), ('Ni', 'Ka', 7.478), ('Ni', 'Kb', 8.265),
    ('Cu', 'Ka', 8.047), ('Cu', 'Kb', 8.905), ('Zn', 'Ka', 8.638), ('Zn', 'Kb', 9.572),
    ('Zr', 'La', 2.042), ('Zr', 'Lb', 2.124), ('Mo', 'La', 2.293), ('Mo', 'Lb', 2.395),
    ('Ag', 'La', 2.984), ('Ag', 'Lb', 3.150), ('Sn', 'La', 3.444), ('W', 'Ma', 1.775),
    ('Pt', 'Ma', 2.048), ('Au', 'Ma', 2.123),
]



EXTRA_FALLBACK_LINES = {
    'Ru': [('Ma', 2.558), ('Mb', 2.683), ('Mg', 2.833), ('Ll', 2.558), ('Ln', 2.683)],
    'Rh': [('Ma', 2.697), ('Mb', 2.834), ('Mg', 2.997)],
    'Pd': [('Ma', 2.838), ('Mb', 2.990), ('Mg', 3.172)],
    'Ag': [('Ma', 2.984), ('Mb', 3.151), ('Mg', 3.349)],
    'Cd': [('Ma', 3.133), ('Mb', 3.316), ('Mg', 3.533)],
    'Sn': [('Ma', 3.444), ('Mb', 3.663), ('Mg', 3.904)],
    'W': [('Mb', 1.835), ('Mg', 2.120)],
    'Re': [('Ma', 1.842), ('Mb', 1.900), ('Mg', 2.195)],
    'Os': [('Ma', 1.914), ('Mb', 1.976), ('Mg', 2.290)],
    'Ir': [('Ma', 1.977), ('Mb', 2.042), ('Mg', 2.386)],
    'Pt': [('Mb', 2.150), ('Mg', 2.437)],
    'Au': [('Mb', 2.205), ('Mg', 2.498)],
}

EDGE_FALLBACK = {
    'Ru': [('M5 edge', 0.280), ('M4 edge', 0.296), ('L3 edge', 2.838), ('L2 edge', 2.967), ('L1 edge', 3.224), ('K edge', 22.117)],
    'Fe': [('M edge', 0.054), ('L3 edge', 0.708), ('L2 edge', 0.721), ('L1 edge', 0.845), ('K edge', 7.112)],
    'Si': [('L2 edge', 0.100), ('L1 edge', 0.149), ('K edge', 1.839)],
    'O': [('K edge', 0.532)],
}


def _display_line_name(name):
    s = str(name).strip().replace('_', '')
    if not s:
        return s
    family = s[0].upper()
    suffix = s[1:]
    if suffix.startswith(('a', 'b', 'g', 'l', 'n')):
        suffix = suffix[0] + (suffix[1:] or '')
    return family + suffix


def _canonical_line_name(name):
    return _display_line_name(name)


def _is_generic_major_line(name):
    s = _canonical_line_name(name).strip()
    if len(s) != 2:
        return False
    return s[0] in 'KLM' and s[1] in ('a','b','g','l','n')


def _family_prefix(name):
    s = _canonical_line_name(name).strip()
    if len(s) < 2:
        return s
    first = s[0]
    second = s[1]
    if first in 'KLM' and second in ('a','b','g','l','n'):
        return first + second
    return s


def _major_lines_only(lines):
    by_prefix = {}
    for item in lines:
        line = _canonical_line_name(item.get('line', ''))
        if _is_generic_major_line(line):
            by_prefix[_family_prefix(line)] = dict(item)
    out = list(by_prefix.values())
    out.sort(key=lambda item: (float(item.get('energy_keV', 0.0)), float(item.get('weight', 0.0))), reverse=True)
    return out


def _family_lines_only(lines):
    prefixes_with_specific = set()
    for item in lines:
        line = _canonical_line_name(item.get('line', ''))
        if not _is_generic_major_line(line):
            prefixes_with_specific.add(_family_prefix(line))
    out = []
    for item in lines:
        line = _canonical_line_name(item.get('line', ''))
        prefix = _family_prefix(line)
        if _is_generic_major_line(line) and prefix in prefixes_with_specific:
            continue
        if not _is_generic_major_line(line) or prefix not in prefixes_with_specific:
            out.append(dict(item))
    dedup = {}
    for item in out:
        key = str(item.get('line','')).strip()
        dedup[key] = item
    vals = list(dedup.values())
    vals.sort(key=lambda item: (float(item.get('energy_keV', 0.0)), float(item.get('weight', 0.0))), reverse=True)
    return vals


class LineCandidateService:
    @staticmethod
    def _exspy_lines_for_element(element):
        try:
            import exspy
            element_obj = getattr(exspy.material.elements, element)
            xray_lines = element_obj.Atomic_properties.Xray_lines
        except Exception:
            return []

        out = []
        for attr in dir(xray_lines):
            if attr.startswith('_'):
                continue
            try:
                line_obj = getattr(xray_lines, attr)
            except Exception:
                continue
            try:
                energy = getattr(line_obj, 'energy', None)
                if energy is None:
                    energy = getattr(line_obj, 'energy_keV', None)
                energy = float(energy)
            except Exception:
                continue
            if energy <= 0:
                continue
            try:
                weight = float(getattr(line_obj, 'weight', 1.0))
            except Exception:
                weight = 1.0
            out.append({
                'element': element,
                'line': _display_line_name(attr),
                'energy_keV': float(energy),
                'weight': float(weight),
                'source': 'exspy',
            })
        out.sort(key=lambda item: (item['energy_keV'], item.get('weight', 0.0)), reverse=True)
        uniq = []
        seen = set()
        for item in out:
            key = (item['element'], item['line'], round(float(item['energy_keV']), 6))
            if key in seen:
                continue
            seen.add(key)
            uniq.append(item)
        return uniq

    @staticmethod
    def _xraydb_lines_for_element(element):
        try:
            import xraydb
            xlines = xraydb.xray_lines(element)
        except Exception:
            return []
        out = []
        for key, val in (xlines or {}).items():
            try:
                energy = float(getattr(val, 'energy', None)) / 1000.0
            except Exception:
                continue
            if energy <= 0:
                continue
            try:
                weight = float(getattr(val, 'intensity', 1.0))
            except Exception:
                weight = 1.0
            out.append({'element': element, 'line': _display_line_name(key), 'energy_keV': energy, 'weight': weight, 'source': 'xraydb'})
        out.sort(key=lambda item: (item['energy_keV'], item.get('weight', 0.0)), reverse=True)
        return out

    @staticmethod
    def _fallback_lines_for_element(element):
        lines = [
            {'element': el, 'line': _display_line_name(ln), 'energy_keV': float(energy), 'weight': 1.0, 'source': 'fallback'}
            for el, ln, energy in REFERENCE_LINES if el == element
        ]
        for ln, energy in EXTRA_FALLBACK_LINES.get(element, []):
            lines.append({'element': element, 'line': _display_line_name(ln), 'energy_keV': float(energy), 'weight': 0.7, 'source': 'fallback+'})
        lines.sort(key=lambda item: item['energy_keV'], reverse=True)
        return lines

    @staticmethod
    def suggest(peaks, element_hints=None, tolerance_keV=0.08):
        element_hints = set(element_hints or [])
        candidates = []
        line_table = []
        if element_hints:
            for el in sorted(element_hints):
                line_table.extend(LineCandidateService.lines_for_element(el))
        else:
            for el, ln, ref in REFERENCE_LINES:
                line_table.append({'element': el, 'line': _display_line_name(ln), 'energy_keV': float(ref)})
        for peak in peaks:
            for item in line_table:
                element = item['element']; line = item['line']; ref = float(item['energy_keV'])
                delta = abs(float(peak.energy_keV) - ref)
                if delta <= tolerance_keV:
                    priority = 100.0 - delta * 1000.0
                    reason = 'energy match'
                    if element_hints and element in element_hints:
                        priority += 25.0
                        reason = 'energy match + metadata hint'
                    candidates.append(XRayLineCandidate(
                        peak_index=peak.index,
                        element=element,
                        line=line,
                        ref_energy_keV=ref,
                        delta_keV=delta,
                        priority=priority,
                        reason=reason,
                    ))
        candidates.sort(key=lambda item: (-item.priority, item.delta_keV, item.element, item.line))
        return candidates

    @staticmethod
    def lines_for_element(element, energy_range=None):
        axis_min, axis_max = energy_range if energy_range else (-1e9, 1e9)
        merged = []
        merged.extend(LineCandidateService._exspy_lines_for_element(element))
        merged.extend(LineCandidateService._xraydb_lines_for_element(element))
        merged.extend(LineCandidateService._fallback_lines_for_element(element))

        dedup = {}
        for item in merged:
            try:
                energy = float(item['energy_keV'])
            except Exception:
                continue
            if not (axis_min <= energy <= axis_max):
                continue
            key = str(item.get('line', '')).strip()
            prev = dedup.get(key)
            source_priority = {'exspy': 3, 'xraydb': 2, 'fallback+': 1, 'fallback': 0}.get(str(item.get('source')), 0)
            score = (energy, float(item.get('weight', 0.0)), source_priority)
            if prev is None:
                dedup[key] = dict(item)
            else:
                prev_source_priority = {'exspy': 3, 'xraydb': 2, 'fallback+': 1, 'fallback': 0}.get(str(prev.get('source')), 0)
                prev_score = (float(prev.get('energy_keV', 0.0)), float(prev.get('weight', 0.0)), prev_source_priority)
                if score > prev_score:
                    dedup[key] = dict(item)
        lines = list(dedup.values())
        lines.sort(key=lambda item: (float(item['energy_keV']), float(item.get('weight', 0.0))), reverse=True)
        return lines

    @staticmethod
    def lines_for_elements(elements, energy_range=None):
        out = []
        for element in elements or []:
            out.extend(LineCandidateService.lines_for_element(element, energy_range=energy_range))
        return out

    @staticmethod
    def default_reference_lines(elements, energy_range=None):
        refs = {}
        for element in elements or []:
            lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
            if lines:
                refs[element] = lines[0]['line']
        return refs


    @staticmethod
    def _xraydb_edges_for_element(element):
        try:
            import xraydb
            edges = xraydb.xray_edges(element)
        except Exception:
            return []
        out = []
        for key, val in (edges or {}).items():
            try:
                energy = float(getattr(val, 'energy', None)) / 1000.0
            except Exception:
                continue
            if energy <= 0:
                continue
            out.append({'element': element, 'edge': str(key), 'label': '{0} edge'.format(key), 'energy_keV': energy, 'source': 'xraydb'})
        out.sort(key=lambda item: item['energy_keV'], reverse=True)
        return out

    @staticmethod
    def _fallback_edges_for_element(element):
        out = []
        for label, energy in EDGE_FALLBACK.get(element, []):
            edge = label.split()[0]
            out.append({'element': element, 'edge': edge, 'label': label, 'energy_keV': float(energy), 'source': 'fallback'})
        out.sort(key=lambda item: item['energy_keV'], reverse=True)
        return out

    @staticmethod
    def edges_for_element(element, energy_range=None, families=None):
        axis_min, axis_max = energy_range if energy_range else (-1e9, 1e9)
        edges = LineCandidateService._xraydb_edges_for_element(element)
        if not edges:
            edges = LineCandidateService._fallback_edges_for_element(element)
        shell_best = {}
        famset = {str(f).upper()[:1] for f in families} if families else None
        for item in edges:
            shell = str(item.get('edge', '')).upper()[:1]
            if famset and shell not in famset:
                continue
            prev = shell_best.get(shell)
            if prev is None or float(item['energy_keV']) > float(prev['energy_keV']):
                shell_best[shell] = item
        selected = list(shell_best.values())
        selected.sort(key=lambda item: item['energy_keV'], reverse=True)
        return [item for item in selected if axis_min <= float(item['energy_keV']) <= axis_max]

    @staticmethod
    def edges_for_elements(elements, energy_range=None, families=None):
        out = []
        for element in elements or []:
            out.extend(LineCandidateService.edges_for_element(element, energy_range=energy_range, families=families))
        return out
