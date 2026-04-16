from app.models.contracts import DatasetSummary


class OIPXLoader:
    def scan(self, path):
        return [DatasetSummary(
            dataset_id='oipx:unsupported', source_path=path, title='OIPX file', dataset_type='UNSUPPORTED',
            raw_signal_type='', normalized_signal_type='', shape=tuple(), navigation_shape=tuple(), signal_shape=tuple(), dtype='unknown',
            metadata_summary={'message': 'Direct OIPX loading is not implemented. Export to BCF, MSA, or RPL/RAW.'}, runtime_class='unsupported'
        )]

    def load(self, path, dataset_id):
        raise NotImplementedError('Direct OIPX loading is not implemented. Export to BCF, MSA, or RPL/RAW.')
