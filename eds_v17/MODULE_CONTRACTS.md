# Module contracts

## DatasetCatalogService.scan_file(path)
Returns `list[DatasetSummary]`.

## DatasetCatalogService.load_dataset(path, dataset_id)
Returns `LoadedDataset`.

## PeakDetectionService.detect_xy(x, y, ...)
Returns `list[PeakCandidate]` using only explicit numeric inputs.

## MetadataExtractor.extract_full(signal)
Returns `MetadataBundle` and never mutates the signal.
