from app.models.contracts import DatasetSummary


class DatasetClassifier:
    @staticmethod
    def classify(sig) -> str:
        try:
            sig_dim = int(sig.axes_manager.signal_dimension)
            nav_dim = int(sig.axes_manager.navigation_dimension)
            title = ""
            try:
                title = str(sig.metadata.General.title).lower()
            except Exception:
                title = ""
            if sig_dim == 1 and nav_dim >= 1:
                return "EDS_SI"
            if sig_dim == 1 and nav_dim == 0:
                return "EDS_SPECTRUM"
            if sig_dim == 2:
                if "haadf" in title:
                    return "IMAGE_HAADF"
                if "bse" in title:
                    return "IMAGE_BSE"
                if "stem" in title or "image" in title:
                    return "IMAGE_GENERIC"
                return "IMAGE_GENERIC"
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    @staticmethod
    def preview_kind(sig) -> str:
        dataset_type = DatasetClassifier.classify(sig)
        return DatasetClassifier.preview_kind_from_type(dataset_type)

    @staticmethod
    def preview_kind_from_type(dataset_type: str) -> str:
        if dataset_type in ("EDS_SI", "EDS_SPECTRUM"):
            return "spectrum"
        if dataset_type.startswith("IMAGE_"):
            return "image"
        return "unknown"

    @staticmethod
    def classify_from_summary(summary: DatasetSummary) -> str:
        if len(summary.signal_shape) == 1 and len(summary.navigation_shape) >= 1:
            return "EDS_SI"
        if len(summary.signal_shape) == 1 and len(summary.navigation_shape) == 0:
            return "EDS_SPECTRUM"
        if len(summary.signal_shape) == 2:
            title = summary.title.lower()
            if "haadf" in title:
                return "IMAGE_HAADF"
            if "bse" in title:
                return "IMAGE_BSE"
            return "IMAGE_GENERIC"
        return "UNKNOWN"
