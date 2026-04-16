from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class DatasetSummary:
    dataset_id: str
    source_path: str
    title: str
    dataset_type: str
    raw_signal_type: str
    normalized_signal_type: str
    shape: Tuple[int, ...]
    navigation_shape: Tuple[int, ...]
    signal_shape: Tuple[int, ...]
    dtype: str
    energy_min_keV: Optional[float] = None
    energy_max_keV: Optional[float] = None
    lazy: bool = True
    metadata_summary: Dict[str, Any] = field(default_factory=dict)
    element_hints: List[str] = field(default_factory=list)
    companion_group_id: Optional[str] = None
    runtime_class: str = ""


@dataclass
class MetadataBundle:
    beam_energy_keV: Optional[float] = None
    live_time_s: Optional[float] = None
    real_time_s: Optional[float] = None
    detector_name: Optional[str] = None
    stage_position: Dict[str, float] = field(default_factory=dict)
    element_hints: List[str] = field(default_factory=list)
    xray_line_hints: List[str] = field(default_factory=list)
    raw_metadata: Dict[str, Any] = field(default_factory=dict)
    log_messages: List[str] = field(default_factory=list)


@dataclass
class LoadedDataset:
    summary: DatasetSummary
    signal: Any
    metadata_bundle: MetadataBundle
    preview_kind: str


@dataclass
class PeakCandidate:
    index: int
    energy_keV: float
    intensity: float
    prominence: float


@dataclass
class XRayLineCandidate:
    peak_index: int
    element: str
    line: str
    ref_energy_keV: float
    delta_keV: float
    priority: float
    reason: str


@dataclass
class OperationRecord:
    op_name: str
    version: str
    inputs: Dict[str, Any]
    outputs: Dict[str, Any]
    timestamp: str
