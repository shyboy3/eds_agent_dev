# Pipeline examples

## Self test
python main.py self-test

## Inspect file
python main.py inspect your_file.bcf

## Launch GUI
python main.py gui your_file.bcf

## Export manifest
python main.py export-manifest your_file.bcf manifest.json

## Typical GUI workflow
1. Open `.bcf` or `.h5oina`.
2. Select the EDS SI dataset.
3. Open the periodic table and choose target/background elements.
4. Review peaks and candidate lines.
5. Turn on baseline/corrected-spectrum display.
6. Generate an elemental map.
7. Use `Pick line on plot` to create a 1D profile.
