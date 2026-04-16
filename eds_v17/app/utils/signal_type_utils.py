from typing import Optional, Tuple


def safe_get_signal_type(sig) -> str:
    try:
        value = sig.metadata.Signal.signal_type
        return "" if value is None else str(value)
    except Exception:
        return ""


def normalize_signal_type(raw_signal_type: str) -> str:
    if not raw_signal_type:
        return ""
    s = raw_signal_type.strip().upper()
    aliases = {
        "EDS_STEM": "EDS_TEM",
        "STEM_EDS": "EDS_TEM",
        "TEM_EDS": "EDS_TEM",
        "EDS-TEM": "EDS_TEM",
        "EDSTEM": "EDS_TEM",
        "EDSSEM": "EDS_SEM",
    }
    return aliases.get(s, s)


def is_probable_eds_dataset(sig) -> bool:
    try:
        return int(sig.axes_manager.signal_dimension) == 1
    except Exception:
        return False


def try_promote_signal_type(sig, normalized_signal_type: str) -> Tuple[bool, Optional[str]]:
    if not normalized_signal_type or not is_probable_eds_dataset(sig):
        return False, "not an EDS-like dataset or no normalized signal type"
    try:
        sig.set_signal_type(normalized_signal_type)
        return True, None
    except Exception as exc:
        return False, str(exc)
