import os
from app.services.io.bcf_loader import BCFLoader
from app.services.io.h5oina_loader import H5OINALoader
from app.services.io.hyperspy_loader import HyperSpyLoader
from app.services.io.oipx_loader import OIPXLoader


class DatasetCatalogService:
    def __init__(self):
        self.generic = HyperSpyLoader()

    def _loader_for(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext == '.bcf':
            return BCFLoader()
        if ext == '.h5oina':
            return H5OINALoader()
        if ext == '.oipx':
            return OIPXLoader()
        return self.generic

    def scan_file(self, path):
        return self._loader_for(path).scan(path)

    def load_dataset(self, path, dataset_id):
        return self._loader_for(path).load(path, dataset_id)
