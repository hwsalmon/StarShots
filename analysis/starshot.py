"""
Starshot analysis pipeline — no Qt imports.

Public API:
    analyze(image, center_px, spoke_seeds, dpi) -> StarshotResult
"""

from __future__ import annotations

import math
import numpy as np
from dataclasses import dataclass
from scipy.optimize import linprog

from .geometry import Line, Circle

DEFAULT_DPI: float = 300.0
TOLERANCE_MM: float = 1.0          # TG-142 pass/fail threshold


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class StarshotResult:
    """All outputs of a completed starshot analysis."""
    isocenter_px: tuple             # (x, y) center of MEC, pixel coords
    radius_px: float                # MEC radius in pixels
    radius_mm: float                # MEC radius in mm (via DPI)
    lines: list                     # list[Line] — spoke lines
    intersection_points: list       # list[np.ndarray] — pairwise intersections
    passed: bool                    # True if radius_mm <= TOLERANCE_MM
    dpi: float                      # DPI used for conversion


# ---------------------------------------------------------------------------
# Minimax isocenter: smallest circle all lines pass through
# ---------------------------------------------------------------------------

def _minimax_isocenter(lines: list) -> tuple:
    """
    Find the point that minimizes the maximum perpendicular distance to all
    lines.  That point is the radiation isocenter; the minimised maximum
    distance is the radius of excursion.

    Formulated as a linear program:
        minimise   r
        subject to  n_i · (c - p_i) ≤ r   for each line i
                   -n_i · (c - p_i) ≤ r   for each line i
    where c = (cx, cy) is the unknown isocenter and n_i is the unit normal
    to line i.  Variables: [cx, cy, r].

    This gives the circle that is INSIDE the polygon formed by the lines
    (the incircle / Chebyshev centre), matching the standard starshot
    radius-of-excursion definition.
    """
    A_ub: list = []
    b_ub: list = []

    for line in lines:
        px, py = float(line.point[0]), float(line.point[1])
        dx, dy = float(line.direction[0]), float(line.direction[1])
        nx, ny = -dy, dx   # unit normal (direction is already unit length)

        # n · (c - p) ≤ r  →  [nx, ny, -1] · [cx, cy, r] ≤ nx*px + ny*py
        A_ub.append([nx,  ny,  -1.0])
        b_ub.append(nx * px + ny * py)

        # -n · (c - p) ≤ r  →  [-nx, -ny, -1] · [cx, cy, r] ≤ -(nx*px + ny*py)
        A_ub.append([-nx, -ny, -1.0])
        b_ub.append(-(nx * px + ny * py))

    res = linprog(
        [0.0, 0.0, 1.0],          # minimise r
        A_ub=A_ub, b_ub=b_ub,
        bounds=[(None, None), (None, None), (0.0, None)],
        method="highs",
    )

    if not res.success:
        raise ValueError(f"Isocenter optimisation failed: {res.message}")

    cx, cy, r = res.x
    return np.array([cx, cy]), float(r)


# ---------------------------------------------------------------------------
# Seed pairing: match opposite endpoints of the same physical beam
# ---------------------------------------------------------------------------

def _pair_seeds(center: np.ndarray, seeds: list,
                tolerance_deg: float = 20.0) -> list:
    """
    Group seeds into (seed_a, seed_b) pairs where seed_a and seed_b are
    ~180° apart as seen from `center` — i.e. opposite ends of the same beam.

    Returns a list of (seed_a, seed_b_or_None).  seed_b is None when no
    opposite partner was found (single-end click).

    The user-placed center is used only for azimuth computation; it does not
    influence the resulting line direction.
    """
    cx, cy = float(center[0]), float(center[1])
    azimuths = [
        math.degrees(math.atan2(float(s[1]) - cy, float(s[0]) - cx)) % 360.0
        for s in seeds
    ]

    used = [False] * len(seeds)
    pairs: list = []

    for i in range(len(seeds)):
        if used[i]:
            continue

        partner = None
        best_diff = tolerance_deg  # only accept within tolerance

        for j in range(i + 1, len(seeds)):
            if used[j]:
                continue
            # Collapse angular distance to [0, 180], then measure deviation from 180°
            diff = abs((azimuths[i] - azimuths[j] + 360.0) % 360.0)
            diff = min(diff, 360.0 - diff)   # [0, 180]
            diff = abs(diff - 180.0)         # 0 = perfectly opposite
            if diff < best_diff:
                best_diff = diff
                partner = j

        pairs.append((seeds[i], seeds[partner] if partner is not None else None))
        used[i] = True
        if partner is not None:
            used[partner] = True

    return pairs


# ---------------------------------------------------------------------------
# Main analysis entry point
# ---------------------------------------------------------------------------

def analyze(
    image: np.ndarray,
    center_px: tuple,
    spoke_seeds: list,
    dpi: float = DEFAULT_DPI,
) -> StarshotResult:
    """
    Full starshot analysis pipeline.

    Lines are placed directly through paired spoke endpoints.  When both ends
    of a beam are clicked the line passes exactly through those two points,
    with no image-processing adjustment.  When only one end is clicked the
    line passes through that endpoint in the direction away from the center.

    Parameters
    ----------
    image      : numpy array, shape (H, W) or (H, W, C).
    center_px  : Approximate pattern centre (x, y) in pixel coordinates.
                 Used only to identify which seeds are opposite ends of the
                 same beam — does not alter line directions.
    spoke_seeds: List of (x, y) spoke seed points.  Clicking both ends of
                 each beam is recommended; opposite pairs are matched
                 automatically using the center as reference.
    dpi        : Scan resolution in dots-per-inch.

    Returns
    -------
    StarshotResult

    Raises
    ------
    ValueError  : Fewer than 2 lines or no valid intersections found.
    """
    mm_per_pixel = 25.4 / dpi
    center = np.asarray(center_px, float)

    if image.ndim == 3:
        h, w = image.shape[:2]
    else:
        h, w = image.shape

    # --- Match opposite endpoints into beam pairs ----------------------------
    pairs = _pair_seeds(center, list(spoke_seeds))

    lines: list[Line] = []
    for seed_a_xy, seed_b_xy in pairs:
        pt_a = np.asarray(seed_a_xy, float)

        if seed_b_xy is not None:
            # Both ends clicked: line direction from endpoint to endpoint
            pt_b = np.asarray(seed_b_xy, float)
            vec = pt_a - pt_b
            norm = float(np.linalg.norm(vec))
            if norm > 5.0:
                lines.append(Line(pt_a, vec / norm))
        else:
            # Single endpoint only: fall back to direction through center
            vec = pt_a - center
            norm = float(np.linalg.norm(vec))
            if norm > 5.0:
                lines.append(Line(pt_a, vec / norm))

    if len(lines) < 2:
        raise ValueError(
            f"Only {len(lines)} spoke line(s) could be built from "
            f"{len(spoke_seeds)} seed points. "
            "Place at least 2 spoke markers (both ends of each beam recommended)."
        )

    # --- Pairwise intersections (visualisation only) -------------------------
    # These are shown as white dots in the zoom view so the physicist can see
    # where the lines cross.  They are NOT used to compute the radius.
    guard = float(np.hypot(h, w)) * 0.5

    intersections: list[np.ndarray] = []
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            pt = lines[i].intersect(lines[j])
            if pt is not None and float(np.linalg.norm(pt - center)) < guard:
                intersections.append(pt)

    # --- Minimax isocenter: smallest circle all lines pass through -----------
    #
    # The radius of excursion is the smallest r such that every spoke line
    # passes within r pixels of the isocenter c.  Defined by the 3 "worst"
    # lines (those that are farthest from the consensus center); all other
    # lines pass through the resulting circle.
    iso_center, radius_px = _minimax_isocenter(lines)
    radius_mm = radius_px * mm_per_pixel

    return StarshotResult(
        isocenter_px=(float(iso_center[0]), float(iso_center[1])),
        radius_px=float(radius_px),
        radius_mm=float(radius_mm),
        lines=lines,
        intersection_points=intersections,
        passed=radius_mm <= TOLERANCE_MM,
        dpi=dpi,
    )
