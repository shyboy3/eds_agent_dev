import warnings
from typing import List, Tuple


def load_with_captured_warnings(loader_fn, *args, **kwargs):
    captured = []
    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter("always")
        obj = loader_fn(*args, **kwargs)
    for warning_item in wlist:
        captured.append(str(warning_item.message))
    return obj, captured


def ensure_list(obj):
    return obj if isinstance(obj, list) else [obj]
