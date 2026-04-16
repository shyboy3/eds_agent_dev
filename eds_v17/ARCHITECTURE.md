# EDS App v5 Architecture

This application is a non-AI expert desktop tool for EDS workflow validation before later agent automation.

## Design goals

- Support Bruker `.bcf` and Oxford `.h5oina` as primary formats, plus `.emd`, `.dm3`, `.dm4`, `.msa`, and `.oipx` placeholder handling.
- Keep every processing step callable as an independent module.
- Separate GUI state from analysis services so future agents can call the same modules directly.
- Treat file-reader `signal_type` values as hints, not ground truth.

## Signal-type policy

- Raw vendor/reader values are preserved.
- `EDS_STEM` is normalized internally to `EDS_TEM`.
- Dataset classification is shape-first:
  - `signal_dimension == 1` and navigation dimensions >= 1 -> EDS spectrum-image
  - `signal_dimension == 1` and navigation dimensions == 0 -> EDS spectrum
  - `signal_dimension == 2` -> image dataset
- Image datasets never receive EDS signal-type promotion.

## Processing pipeline

The implemented GUI follows the user's requested workflow while staying close to the HyperSpy/eXSpy EDS model.

1. Open file and inspect embedded datasets.
2. Select a dataset channel and render either a large spectrum view or image view.
3. Extract metadata hints for likely elements and X-ray lines.
4. Choose target and background elements with the periodic-table dialog.
5. Preview the average EDS spectrum and detect candidate peaks.
6. Estimate and subtract the baseline.
7. Suggest likely X-ray line assignments from detected peaks.
8. Generate sideband-corrected elemental maps for selected target lines.
9. Store generated maps as explicit results so the user can revisit them later.
10. Draw or define a line and extract a 1D profile from an image or map.

## Alignment with HyperSpy / eXSpy concepts

- HyperSpy current documentation explains that domain-specific signal types are provided by extension libraries and that supported signal types can be inspected via `print_known_signal_types()`.
- eXSpy's EDS guide centers EDS analysis around EDS TEM/SEM signal classes and line-based workflows.
- HyperSpy ROI tools include `Line2DROI`, which matches the application's explicit line-profile step.

## Main GUI layout

- Left pane: datasets plus generated result list.
- Center pane: large tabs for Spectrum, Image, Map, and Profile.
- Right pane: Dataset Info, Elements, Spectrum controls, Mapping/Profile controls, and Logs/Peaks.

## Independent service boundaries

- `app/services/io/*`: file scanning and loading.
- `app/services/metadata/*`: metadata extraction and hint building.
- `app/services/analysis/*`: baseline, peak detection, line candidates, mapping, profile extraction.
- `app/services/visualization/*`: spectrum/image preview helpers.
- `app/ui/*`: only presentation and user interaction.

This layout keeps the code agent-ready: the GUI is thin, and the analysis services are reusable in later automation layers.
