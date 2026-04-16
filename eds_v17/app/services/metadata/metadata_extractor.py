import re
from typing import Any, Dict, List

from app.models.contracts import MetadataBundle

ELEMENTS = {
    'H','He','Li','Be','B','C','N','O','F','Ne','Na','Mg','Al','Si','P','S','Cl','Ar','K','Ca',
    'Sc','Ti','V','Cr','Mn','Fe','Co','Ni','Cu','Zn','Ga','Ge','As','Se','Br','Kr','Rb','Sr','Y','Zr',
    'Nb','Mo','Tc','Ru','Rh','Pd','Ag','Cd','In','Sn','Sb','Te','I','Xe','Cs','Ba','La','Ce','Pr','Nd',
    'Pm','Sm','Eu','Gd','Tb','Dy','Ho','Er','Tm','Yb','Lu','Hf','Ta','W','Re','Os','Ir','Pt','Au','Hg',
    'Tl','Pb','Bi','Po','At','Rn','Fr','Ra','Ac','Th','Pa','U'
}

LINE_RE = re.compile(r'\b([A-Z][a-z]?)\s*([KLM][αabβ12]*)\b', re.UNICODE)
ELEM_RE = re.compile(r'\b([A-Z][a-z]?)\b')


class MetadataExtractor:
    @staticmethod
    def _to_dict(node: Any):
        if hasattr(node, 'as_dictionary'):
            try:
                return node.as_dictionary()
            except Exception:
                pass
        if isinstance(node, dict):
            return {k: MetadataExtractor._to_dict(v) for k, v in node.items()}
        if hasattr(node, '__dict__'):
            return {k: MetadataExtractor._to_dict(v) for k, v in node.__dict__.items() if not k.startswith('_')}
        return node

    @staticmethod
    def _flatten_strings(obj: Any) -> List[str]:
        strings = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                strings.append(str(k))
                strings.extend(MetadataExtractor._flatten_strings(v))
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                strings.extend(MetadataExtractor._flatten_strings(item))
        else:
            strings.append(str(obj))
        return strings

    @staticmethod
    def _extract_elements(md: Dict[str, Any]) -> List[str]:
        text = ' '.join(MetadataExtractor._flatten_strings(md))
        found = []
        for match in ELEM_RE.finditer(text):
            token = match.group(1)
            if token in ELEMENTS and token not in found:
                found.append(token)
        return found[:20]

    @staticmethod
    def _extract_lines(md: Dict[str, Any]) -> List[str]:
        text = ' '.join(MetadataExtractor._flatten_strings(md))
        found = []
        for match in LINE_RE.finditer(text):
            token = '{0} {1}'.format(match.group(1), match.group(2))
            if token not in found:
                found.append(token)
        return found[:20]

    @staticmethod
    def extract_summary(sig) -> Dict[str, Any]:
        md = MetadataExtractor._to_dict(getattr(sig, 'metadata', {}))
        elements = MetadataExtractor._extract_elements(md)
        lines = MetadataExtractor._extract_lines(md)
        title = ""
        try:
            title = str(sig.metadata.General.title)
        except Exception:
            pass
        return {
            'title': title,
            'elements': elements,
            'xray_lines': lines,
        }

    @staticmethod
    def extract_full(sig) -> MetadataBundle:
        md = MetadataExtractor._to_dict(getattr(sig, 'metadata', {}))
        elements = MetadataExtractor._extract_elements(md)
        lines = MetadataExtractor._extract_lines(md)
        bundle = MetadataBundle(
            element_hints=elements,
            xray_line_hints=lines,
            raw_metadata=md,
        )
        for text in MetadataExtractor._flatten_strings(md):
            low = text.lower()
            if 'beam' in low and bundle.beam_energy_keV is None:
                nums = re.findall(r'[-+]?\d*\.?\d+', text)
                if nums:
                    bundle.beam_energy_keV = float(nums[0])
            if 'live' in low and bundle.live_time_s is None:
                nums = re.findall(r'[-+]?\d*\.?\d+', text)
                if nums:
                    bundle.live_time_s = float(nums[0])
            if 'detector' in low and bundle.detector_name is None:
                bundle.detector_name = text
        return bundle
