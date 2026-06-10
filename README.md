# StarShots — TG-142 Starshot Analysis

Desktop GUI application for analysing TG-142 starshot films (300 DPI RTQA film scans) to calculate the radiation isocenter radius of excursion for linear accelerator quality assurance.

## Features

- Load TIFF / JPEG / PNG film scans (300 DPI)
- Interactive spoke and centre-point placement with magnifier assist
- Minimax LP isocenter algorithm (incircle / Chebyshev centre) per TG-142
- Window/Level controls (sliders + right-drag on image)
- Isocenter zoom view with auto-scaling and dynamic scale bar
- One-page PDF report with electronic signature block
- Persistent settings for operators, machines, and departments

## Pass/Fail Tolerance

**≤ 1.0 mm radius** of excursion for all starshot types (TG-142 Table II, monthly).

## Windows Installation

**Requirements:** Python 3.10 or later — download from [python.org](https://www.python.org/downloads/)

```
1. Clone or download this repository
2. Double-click  setup_windows.bat   (creates venv, installs dependencies)
3. Double-click  StarShots.bat       (launches the application)
```

### Manual install

```cmd
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Linux / macOS Installation

```bash
pip install -r requirements.txt
python main.py
```

## Sample Data

Three 300 DPI RTQA film scans are included for testing:

| File | Test type |
|---|---|
| `Couch MLC.tif` | Couch rotation, MLC field |
| `Couch.tif` | Couch rotation, Y-jaw field |
| `Gantry.tif` | Gantry rotation, Y-jaw field |

## Reference

Klein EE, Hanley J, Bayouth J, et al. *Task Group 142 report: Quality assurance of medical accelerators.* Med Phys. 2009;36(9):4197–4212.
