# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
# Note: Raycast geometry, doors, pickups, and enemies are derived from
# DOOM1.WAD (id Software shareware WAD) via wad.py and world.py.
# Do not commit WAD-derived .ttf binaries to the repository.
"""First-person COLRv0 + monochrome fallback renderer for E1M1 font.

Produces:
  1. Deduplicated 32-column sector-aware raycast base viewport glyphs
     (advanceWidth = 32, x in [0, 32], viewport y in [128, 640],
     HUD background bar y in [0, 128]) for all 89 E1M1 cells x 8 headings
     (712 poses), with progression doors cast OPEN in base geometry.
  2. Zero-advance overlay glyphs (advanceWidth = 0, x in [-1024, 0]) drawn
     directly on top of the viewport in painter's order:
       - Doors (closed / raising-or-lowering half-open) projected per pose
       - Exit switch (SW1STRTN panel on linedef 330) projected per pose
       - Pickups (Health Bonus, Shells, Medikit) at left/center/right x near/mid/far
       - Enemies (Zombieman, Imp, Shotgun Guy) in alive/wind/pain/atk/dead,
         projected per pose and horizontally clipped to unoccluded raycast
         column runs at their depth
       - HUD numeric ammo readout (0..15) in the lower-left of y in [0, 128]
       - HUD numeric health readout, arms/face/armor panel (y in [0, 128])
         + foreground DOOM pistol (ready / fire with muzzle flash / cool)
         + red DEAD banner (hp_0) and green/gold DOOM-style results screen
         (c_win: 24 stat overlays with Kills %, Items %, Secrets + dynamic
         input-tick TIME overlay in M:SS)
  3. Classic DOOM-inspired 28-color CPAL palette (26 solid + 2 translucent
     status-tint overlays) and clean monochrome fallback outlines in glyf.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import sys

from fontTools.pens.ttGlyphPen import TTGlyphPen

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wad
import world as world_mod

# Layout constants (unitsPerEm = 1024, matching TextEdit & LibreOffice Writer)
UPM = 1024
NUM_COLS = 32
COL_W = 32
VIEW_W = NUM_COLS * COL_W  # 1024
VIEW_Y0 = 128
VIEW_Y1 = 640
VIEW_H = VIEW_Y1 - VIEW_Y0   # 512
HORIZON = (VIEW_Y0 + VIEW_Y1) // 2  # 384
HUD_Y0 = 0
HUD_Y1 = VIEW_Y0  # 128
ASCENT = VIEW_Y1  # 640
DESCENT = 0

# Projection scale: 90-degree horizontal FOV, square aspect pixels
PROJ_SCALE = VIEW_W / 2.0  # 512.0
WALL_QUANT = 4  # font-unit vertical quantization for compact reusable columns

# Classic DOOM-inspired CPAL palette (26 opaque + 2 translucent tints)
PALETTE: list[tuple[float, float, float, float]] = [
    (0.11, 0.14, 0.19, 1.00),  # 0:  sky / cool hangar ceiling (#1C2430)
    (0.22, 0.19, 0.16, 1.00),  # 1:  floor / stone ground (#383029)
    (0.68, 0.53, 0.39, 1.00),  # 2:  lit wall tan (#AD8763)
    (0.43, 0.34, 0.24, 1.00),  # 3:  shaded / far wall brown (#6E573D)
    (0.29, 0.31, 0.34, 1.00),  # 4:  dark steel / door frame / gun slide (#4A4F57)
    (0.54, 0.57, 0.62, 1.00),  # 5:  light metal / door panel / gun body (#8A919E)
    (0.14, 0.15, 0.18, 1.00),  # 6:  HUD background / deep shadow (#24262E)
    (0.06, 0.07, 0.09, 1.00),  # 7:  dark room ceiling / black outline (#0F1217)
    (0.86, 0.22, 0.16, 1.00),  # 8:  red (medikit cross, low HP, Imp eyes, DEAD) (#DB3829)
    (1.00, 0.58, 0.14, 1.00),  # 9:  orange (muzzle flash outer, fireball) (#FF9424)
    (1.00, 0.89, 0.30, 1.00),  # 10: yellow (muzzle flash core, shells, stripes) (#FFE34D)
    (0.22, 0.56, 0.98, 1.00),  # 11: blue (Health Bonus potion) (#388FFA)
    (0.28, 0.78, 0.34, 1.00),  # 12: green (HP bar, Zombieman uniform, WIN) (#47C757)
    (0.50, 0.30, 0.17, 1.00),  # 13: brown (Imp hide, wood) (#804D2B)
    (0.92, 0.91, 0.86, 1.00),  # 14: off-white (Medikit, banner text, glint) (#EBE8DB)
    (0.56, 0.10, 0.10, 1.00),  # 15: dark crimson (blood, corpse pool) (#8F1A1A)
    (0.75, 0.08, 0.08, 0.54),  # 16: translucent crimson death screen tint
    (0.06, 0.42, 0.16, 0.58),  # 17: translucent green victory screen tint
    # Appended DOOM1.WAD PLAYPAL-derived sprite tones (indices 18..27)
    (0.97, 0.67, 0.48, 1.00),  # 18: light peach skin highlight (#F7AB7B)
    (0.75, 0.48, 0.29, 1.00),  # 19: tan / mid skin (#BF7B4B)
    (0.56, 0.34, 0.20, 1.00),  # 20: dark skin / imp lit hide (#8F5633)
    (0.62, 0.51, 0.39, 1.00),  # 21: lit khaki uniform (#9F8363)
    (0.24, 0.44, 0.17, 1.00),  # 22: olive-green flat-top hair (#3D702B)
    (0.00, 0.00, 0.33, 1.00),  # 23: deep navy potion shading (#000054)
    (0.69, 0.48, 0.12, 1.00),  # 24: brass shotgun-shell rim (#B07A1F)
    (0.42, 0.28, 0.15, 1.00),  # 25: dark brown imp hide (#6B4726)
    (0.69, 0.69, 0.69, 1.00),  # 26: light neutral gray (spikes, bevels) (#B0B0B0)
    (0.80, 0.00, 0.00, 1.00),  # 27: bright pure blood red (#CC0000)
]

C_SKY = 0
C_FLOOR = 1
C_WALL_LIT = 2
C_WALL_SHADE = 3
C_STEEL_DARK = 4
C_STEEL_LIGHT = 5
C_HUD_BG = 6
C_BLACK = 7
C_RED = 8
C_ORANGE = 9
C_YELLOW = 10
C_BLUE = 11
C_GREEN = 12
C_BROWN = 13
C_WHITE = 14
C_CRIMSON = 15
C_TINT_DEAD = 16
C_TINT_WIN = 17
C_SKIN_LIGHT = 18
C_SKIN_MID = 19
C_SKIN_DARK = 20
C_KHAKI = 21
C_OLIVE_HAIR = 22
C_NAVY = 23
C_BRASS = 24
C_IMP_HIDE = 25
C_GRAY_LIGHT = 26
C_BLOOD_BRIGHT = 27

# Quantized screen-space projection bins
HORIZ_BINS = ('L', 'C', 'R')
HORIZ_CENTERS = {'L': 230, 'C': 512, 'R': 794}
DIST_BINS = ('near', 'mid', 'far')
ENEMY_SCALES = {'near': 1.00, 'mid': 0.62, 'far': 0.36}
ENEMY_STATE_KINDS = ('alive', 'wind', 'pain', 'atk', 'dead')
PICKUP_SCALES = {'near': 1.00, 'mid': 0.65, 'far': 0.40}

# Crisp 5x5 bitmap font for HUD labels, digits, and status banners
_FONT_5X5: dict[str, tuple[str, ...]] = {
    'A': ('01110', '10001', '11111', '10001', '10001'),
    'B': ('11110', '10001', '11110', '10001', '11110'),
    'C': ('01111', '10000', '10000', '10000', '01111'),
    'D': ('11110', '10001', '10001', '10001', '11110'),
    'E': ('11111', '10000', '11110', '10000', '11111'),
    'F': ('11111', '10000', '11110', '10000', '10000'),
    'G': ('01110', '10001', '10000', '10011', '01110'),
    'H': ('10001', '10001', '11111', '10001', '10001'),
    'I': ('11111', '00100', '00100', '00100', '11111'),
    'J': ('00111', '00010', '00010', '10010', '01100'),
    'K': ('10001', '10010', '11100', '10010', '10001'),
    'L': ('10000', '10000', '10000', '10000', '11111'),
    'M': ('10001', '11011', '10101', '10001', '10001'),
    'N': ('10001', '11001', '10101', '10011', '10001'),
    'O': ('01110', '10001', '10001', '10001', '01110'),
    'P': ('11110', '10001', '11110', '10000', '10000'),
    'Q': ('01110', '10001', '10101', '10010', '01101'),
    'R': ('11110', '10001', '11110', '10100', '10010'),
    'S': ('01111', '10000', '01110', '00001', '11110'),
    'T': ('11111', '00100', '00100', '00100', '00100'),
    'U': ('10001', '10001', '10001', '10001', '01110'),
    'V': ('10001', '10001', '10001', '01010', '00100'),
    'W': ('10001', '10001', '10101', '11011', '10001'),
    'X': ('10001', '01010', '00100', '01010', '10001'),
    'Y': ('10001', '01010', '00100', '00100', '00100'),
    'Z': ('11111', '00010', '00100', '01000', '11111'),
    '0': ('01110', '10011', '10101', '11001', '01110'),
    '1': ('00100', '01100', '00100', '00100', '01110'),
    '2': ('01110', '10001', '00110', '01000', '11111'),
    '3': ('11110', '00001', '01110', '00001', '11110'),
    '4': ('00010', '00110', '01010', '11111', '00010'),
    '5': ('11111', '10000', '11110', '00001', '11110'),
    '6': ('01110', '10000', '11110', '10001', '01110'),
    '7': ('11111', '00001', '00010', '00100', '00100'),
    '8': ('01110', '10001', '01110', '10001', '01110'),
    '9': ('01110', '10001', '01111', '00001', '01110'),
    '%': ('11001', '11010', '00100', '01011', '10011'),
    ':': ('00000', '00100', '00000', '00100', '00000'),
    ' ': ('00000', '00000', '00000', '00000', '00000'),
}

Rect = tuple[int, int, int, int]  # (x0, y0, x1, y1)


def _add_rect(pen: TTGlyphPen, x0: int, y0: int, x1: int, y1: int) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()


def _glyph_from_rects(rects: list[Rect]):
    pen = TTGlyphPen(None)
    for x0, y0, x1, y1 in rects:
        _add_rect(pen, x0, y0, x1, y1)
    return pen.glyph()


def _shift_rects(rects: list[Rect], dx: int, dy: int = 0) -> list[Rect]:
    return [(x0 + dx, y0 + dy, x1 + dx, y1 + dy) for x0, y0, x1, y1 in rects]


def _text_rects(
    text: str, cx: int, y0: int, pixel: int, gap: int = 1, gap_px: int | None = None
) -> list[Rect]:
    """Return horizontally centered bitmap-text rectangles.

    `gap_px` overrides `gap * pixel` when a fixed pixel gap is needed.
    """
    char_w = 5 * pixel
    gap_units = gap * pixel if gap_px is None else gap_px
    step = char_w + gap_units
    total_w = len(text) * step - gap_units if text else 0
    ox = cx - total_w // 2
    rects: list[Rect] = []
    for idx, ch in enumerate(text):
        bmp = _FONT_5X5.get(ch, _FONT_5X5[' '])
        gx = ox + idx * step
        for row_i, row in enumerate(bmp):
            gy = y0 + (4 - row_i) * pixel
            # Merge horizontal runs for fewer contours
            c = 0
            while c < len(row):
                if row[c] == '1':
                    start = c
                    while c < len(row) and row[c] == '1':
                        c += 1
                    rects.append((gx + start * pixel, gy, gx + c * pixel, gy + pixel))
                else:
                    c += 1
    return rects


def _text_width(text: str, pixel: int, gap: int = 1, gap_px: int | None = None) -> int:
    """Return total pixel width of `text` as laid out by `_text_rects`."""
    gap_units = gap * pixel if gap_px is None else gap_px
    step = 5 * pixel + gap_units
    return len(text) * step - gap_units if text else 0


def _sprite_grid_rects(
    rows: tuple[str, ...],
    cmap: dict[str, int],
    cx: int,
    bottom_y: int,
    px: int,
) -> dict[int, list[Rect]]:
    """Convert ASCII pixel art rows into color_idx -> list of merged rectangles."""
    h = len(rows)
    w = max((len(r) for r in rows), default=0)
    ox = cx - (w * px) // 2
    out: dict[int, list[Rect]] = {}
    for ri, row in enumerate(rows):
        y0 = bottom_y + (h - 1 - ri) * px
        y1 = y0 + px
        c = 0
        while c < len(row):
            ch = row[c]
            if ch in cmap:
                col_idx = cmap[ch]
                start = c
                while c < len(row) and row[c] == ch:
                    c += 1
                out.setdefault(col_idx, []).append((ox + start * px, y0, ox + c * px, y1))
            else:
                c += 1
    return out


# ---------------------------------------------------------------------------
# Sector-aware raycaster for E1M1 (progression doors cast OPEN in base walls)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Edge:
    index: int
    ax: float
    ay: float
    bx: float
    by: float
    front: int
    back: int | None


class E1M1Raycaster:
    """Fast sector-portal raycaster over E1M1 linedefs/sectors."""

    def __init__(self, wad_map: wad.E1M1Map):
        self.wad = wad_map
        self.edges: list[_Edge] = []
        for ld in wad_map.linedefs:
            s_front, s_back = wad_map.linedef_sectors(ld)
            ax, ay, bx, by = wad_map.linedef_coords(ld)
            self.edges.append(_Edge(ld.index, float(ax), float(ay), float(bx), float(by), s_front, s_back))

        # Precompute open ceiling heights for the 3 progression doors
        self.open_door_ceilings: dict[int, int] = {}
        for d in wad_map.progression_doors():
            adj_min_ceil = min(wad_map.sectors[s].ceiling_height for s in d.adj_sectors)
            self.open_door_ceilings[d.sector] = adj_min_ceil

    def _sector_heights(self, sec_idx: int) -> tuple[int, int]:
        sec = self.wad.sectors[sec_idx]
        ceil = self.open_door_ceilings.get(sec_idx, sec.ceiling_height)
        return sec.floor_height, ceil

    def _sector_is_dark(self, sec_idx: int) -> bool:
        return self.wad.sectors[sec_idx].light <= 135

    def _resolve_start_sector(self, ox: float, oy: float, dx: float, dy: float) -> int:
        """Resolve starting sector slightly forward along the ray to avoid boundary ties."""
        rlen = math.hypot(dx, dy)
        if rlen > 0.0:
            px = ox + 0.05 * (dx / rlen)
            py = oy + 0.05 * (dy / rlen)
            if self.wad.is_point_inside_sector(px, py):
                return self.wad.point_to_sector(px, py)
        return self.wad.point_to_sector(ox, oy)

    def cast_column(
        self, ox: float, oy: float, start_sector: int, dx: float, dy: float
    ) -> tuple[tuple[tuple[int, int], ...], int, int, float]:
        """Cast one ray (dx, dy) in camera-depth units.

        Returns (quantized_wall_intervals, wall_color_idx, sky_color_idx, hit_dist).
        """
        start_sector = self._resolve_start_sector(ox, oy, dx, dy)
        floor0, _ = self._sector_heights(start_sector)
        eye = floor0 + 41.0
        sky_idx = C_BLACK if self._sector_is_dark(start_sector) else C_SKY

        # Find all ray-edge crossings with t > eps
        hits: list[tuple[float, _Edge]] = []
        for e in self.edges:
            sx = e.bx - e.ax
            sy = e.by - e.ay
            den = dx * sy - dy * sx
            if -1e-10 < den < 1e-10:
                continue
            qx = e.ax - ox
            qy = e.ay - oy
            t = (qx * sy - qy * sx) / den
            if t <= 1e-5:
                continue
            u = (qx * dy - qy * dx) / den
            if -1e-7 <= u <= 1.0 + 1e-7:
                hits.append((t, e))
        hits.sort(key=lambda item: (item[0], item[1].index))

        def proj_y(h: float, dist: float) -> float:
            return HORIZON + (h - eye) * PROJ_SCALE / dist

        win_lo, win_hi = float(VIEW_Y0), float(VIEW_Y1)
        current = start_sector
        segs: list[tuple[float, float]] = []
        hit_dist = 1200.0
        hit_sector = start_sector

        def add_seg(lo: float, hi: float) -> None:
            lo_c = max(win_lo, lo)
            hi_c = min(win_hi, hi)
            if hi_c > lo_c:
                segs.append((lo_c, hi_c))

        for dist, e in hits:
            if e.front == e.back or (current != e.front and current != e.back):
                continue
            other = e.back if e.front == current else e.front
            fl, cl = self._sector_heights(current)
            lo_cur, hi_cur = proj_y(fl, dist), proj_y(cl, dist)
            if other is None:
                add_seg(lo_cur, hi_cur)
                hit_dist = dist
                hit_sector = current
                break
            ofl, ocl = self._sector_heights(other)
            open_fl = max(fl, ofl)
            open_cl = min(cl, ocl)
            if open_fl >= open_cl:
                add_seg(lo_cur, hi_cur)
                hit_dist = dist
                hit_sector = current
                break
            op_lo, op_hi = proj_y(open_fl, dist), proj_y(open_cl, dist)
            add_seg(lo_cur, op_lo)
            add_seg(op_hi, hi_cur)
            win_lo = max(win_lo, op_lo)
            win_hi = min(win_hi, op_hi)
            if win_lo >= win_hi:
                hit_dist = dist
                hit_sector = other
                break
            current = other
            hit_dist = dist
            hit_sector = current

        # Quantize & merge intervals cleanly
        def q(val: float) -> int:
            return max(VIEW_Y0, min(VIEW_Y1, round(val / WALL_QUANT) * WALL_QUANT))

        raw_q = sorted((q(lo), q(hi)) for lo, hi in segs)
        merged: list[tuple[int, int]] = []
        for lo, hi in raw_q:
            if hi <= lo:
                continue
            # Snap near-edge upper/lower segments to viewport boundary to prevent slivers
            if hi >= VIEW_Y1 - WALL_QUANT:
                hi = VIEW_Y1
            if lo <= VIEW_Y0 + WALL_QUANT:
                lo = VIEW_Y0
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
            else:
                merged.append((lo, hi))

        # Two-tone wall shading (distance + sector darkness) for crisp DOOM depth
        if hit_dist > 520.0 or self._sector_is_dark(hit_sector):
            wall_idx = C_WALL_SHADE
        else:
            wall_idx = C_WALL_LIT

        # If a dark-sector ray opens onto a bright sector, use sky/ceiling tone so
        # open-portal ceiling gaps do not look like floating walls against pure black.
        if sky_idx == C_BLACK and not self._sector_is_dark(hit_sector):
            sky_idx = C_SKY

        return tuple(merged), wall_idx, sky_idx, hit_dist

    def cast_pose(self, x: float, y: float, heading_idx: int) -> tuple[list[tuple], list[float]]:
        """Cast all 32 columns for one pose.

        Returns (column_specs, column_hit_dists).
        Each column spec is (intervals, wall_color_idx, sky_color_idx).
        """
        sec_idx = self.wad.point_to_sector(x, y)
        theta = math.radians(heading_idx * 45.0)
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        specs: list[tuple] = []
        dists: list[float] = []
        for c in range(NUM_COLS):
            k = 1.0 - 2.0 * (c + 0.5) / NUM_COLS
            dx = cos_t - k * sin_t
            dy = sin_t + k * cos_t
            intervals, wall_idx, sky_idx, dist = self.cast_column(x, y, sec_idx, dx, dy)
            specs.append((intervals, wall_idx, sky_idx))
            dists.append(dist)
        return specs, dists


def _world_to_camera(cx: float, cy: float, heading_idx: int, tx: float, ty: float) -> tuple[float, float]:
    """Return (depth_forward, lateral_left) in map units."""
    theta = math.radians(heading_idx * 45.0)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    vx, vy = tx - cx, ty - cy
    depth = vx * cos_t + vy * sin_t
    # Positive lateral is LEFT (matching k = 1 - 2*(c+0.5)/N where left is k=+1)
    lateral_left = -vx * sin_t + vy * cos_t
    return depth, lateral_left


def _project_point_x(depth: float, lateral_left: float) -> float:
    """Project a camera-space point to viewport x in [0, VIEW_W]."""
    k = lateral_left / depth
    return (1.0 - k) * 0.5 * VIEW_W


def _bin_horiz(x_px: float) -> str:
    if x_px < 360:
        return 'L'
    if x_px > 664:
        return 'R'
    return 'C'


def _bin_dist(depth: float) -> str:
    if depth < 240.0:
        return 'near'
    if depth < 500.0:
        return 'mid'
    return 'far'


def _enemy_sprite_kind(eid: str) -> str:
    if eid in ('e1', 'e2'):
        return 'zombie'
    if eid == 'e5':
        return 'shotgun'
    return 'imp'


# ---------------------------------------------------------------------------
# Sprite & Overlay Pixel Art Definitions
# ---------------------------------------------------------------------------

_HEALTH_BONUS_ART = (
    '  KDDK  ',
    '  KBBK  ',
    ' KBBBBK ',
    'KBWBBBBK',
    'KBWBBBBK',
    'KBBBBBNK',
    ' KNBBNK ',
    '  KKKK  ',
)

_SHELLS_ART = (
    'YH.YH.YH.YH.',
    'HH.HH.HH.HH.',
    'HD.HD.HD.HD.',
    'VV.VV.VV.VV.',
    'VC.VC.VC.VC.',
    'VC.VC.VC.VC.',
    'CC.CC.CC.CC.',
    'CC.CC.CC.CC.',
)

_MEDIKIT_ART = (
    '  LLLLLLLL  ',
    ' KLSSSSSSLK ',
    'KSLSSVVSSLSK',
    'KSSSVVVVSSSK',
    'KSSSVVVVSSSK',
    'KSSSSVVSSSSK',
    'KGGSDDDDSGGK',
    ' KGGDDDDGGK ',
)

_ZOMBIE_ALIVE = (
    '  GGGGGG  ',
    ' GERTTREG ',
    ' ETOYYOTE ',
    ' JJJTTJJJ ',
    'EJJJVVJSIJ',
    'TJJCVVSIJH',
    'TJCSIVJHHH',
    '  JV  JH  ',
    '  HJ  JH  ',
    '  HJ  JH  ',
    '  CC  CC  ',
)

_ZOMBIE_WIND = (
    '  GGGGGG  ',
    ' GERTTREG ',
    ' ETOYYOTE ',
    ' JJJTTJJTE',
    'JSIJVVJTTE',
    'SIJCVVJTHH',
    'SIJCVJHHHH',
    '  JV  JH  ',
    '  HJ  JH  ',
    '  HJ  JH  ',
    '  CC  CC  ',
)

_ZOMBIE_PAIN = (
    '   O  GGGG',
    '  O  GERTE',
    '   O EOOYO',
    ' JJJTTJJJ ',
    'SIIJVVJJEJ',
    'SIIJCVJHHE',
    ' JJCVJJHH ',
    '  JV  JH  ',
    '  HJ  JH  ',
    '  CC  CC  ',
)

_ZOMBIE_ATK = (
    '  GGGGGG  ',
    ' GERTTREG ',
    ' ETOYYOTE ',
    ' JJJTTJJO ',
    ' OYJVVSIJO',
    'OYWYVSIJJH',
    ' OYJCVJHHH',
    '  JV  JH  ',
    '  HJ  JH  ',
    '  HJ  JH  ',
    '  CC  CC  ',
)

_ZOMBIE_DEAD = (
    '            ',
    ' CC JJVVGGGG',
    ' CC JVVVGERG',
    '  CC VVCVVVH',
    ' VVCCVVVVVV ',
    '  CCCCCCCC  ',
)

_IMP_ALIVE = (
    '   DDDD   ',
    '  DDBBDD  ',
    ' LDRBDRDL ',
    'LDDWCVWDDL',
    'BDBWDDWBDB',
    ' DBBUUBBD ',
    ' DBDUUBDB ',
    ' DDB  BDD ',
    ' DDB  BDD ',
    '  DB  DB  ',
    '  WW  WW  ',
)

_IMP_WIND = (
    '    DDDD  ',
    '   DDDDDD ',
    '   DRDDRD ',
    ' LDDWCVWDD',
    '  DDBDDBDL',
    'WDDDDBDBD ',
    'WDDDBDD   ',
    '   DBB DBB',
    '   DDB DBB',
    '   DB  DB ',
    '   WW  WW ',
)

_IMP_PAIN = (
    '     DDDD ',
    '    DDDDDD',
    '    DRDDRD',
    ' L DDDDDD ',
    '  DDBDDBDL',
    'WDDDDBDBD ',
    'WDDDBDD   ',
    '   DBB DBB',
    '   DDB DBB',
    '   WW  WW ',
)

_IMP_ATK = (
    'L  DDDD  L',
    'D DDDDDD D',
    'D DRDDRD D',
    'DDDWCVWDDD',
    'DDBDDDDBDD',
    ' DBBUUBBD ',
    ' DBDUUBDB ',
    ' DDB  BDD ',
    ' DDB  BDD ',
    ' WWW  WWW ',
)

_IMP_DEAD = (
    '     VV     ',
    ' L  DDDD  L ',
    ' DDBDVCVBDD ',
    'DDLDBVCVBDLD',
    'WDDDCVVVCDDW',
    ' WW CCCC WW ',
)

# Shotgun Guy (SPOS*): brown shirt/jacket, peach skin, red eyes, dark steel
# trousers, light steel shotgun with brown stock, orange muzzle flash.
_SHOTGUN_ALIVE = (
    '  BBBBBB  ',
    ' BTTTTTTB ',
    ' ETTRRTTE ',
    '  TTTTTT  ',
    ' KGGGGGGK ',
    'KGGSGGKBBK',
    'KGGSKKLLBK',
    ' KGGGGGGK ',
    '  GG  GG  ',
    '  GG  GG  ',
    '  KK  KK  ',
)

_SHOTGUN_WIND = (
    '  BBBBBB  ',
    ' BTTTTTTB ',
    ' ETTRRTTE ',
    '  TTTTTT  ',
    ' KGGKKLLBK',
    'KGGSGGGBBK',
    'KGGSGGGGGK',
    ' KGGGGGGK ',
    '  GG  GG  ',
    '  GG  GG  ',
    '  KK  KK  ',
)

_SHOTGUN_PAIN = (
    '   O  BBBB',
    '  O  BTTTE',
    '   O TTRRT',
    ' GGGSGGGG ',
    'SGGSGGKBBG',
    'SGGSKKLLBK',
    ' GGGSGGGG ',
    '  GG  GG  ',
    '  GG  GG  ',
    '  KK  KK  ',
)

_SHOTGUN_ATK = (
    '  BBBBBB  ',
    ' BTTTTTTB ',
    ' ETTRRTTE ',
    '  TTTTTT  ',
    'OYKGKKLLBK',
    'OOYGSGGBBK',
    ' OYKGGGGGK',
    ' KGGGGGGK ',
    '  GG  GG  ',
    '  GG  GG  ',
    '  KK  KK  ',
)

_SHOTGUN_DEAD = (
    '          ',
    ' KK GGGGBB',
    ' KK GLLLBB',
    '  GG GGGG ',
    ' GGGGGGGG ',
    '  KKKKKK  ',
)

# Exit switch panel (SW1STRTN-inspired): steel frame, red top button, green
# lower panel, white/gray lever on the right.
_SWITCH_PANEL = (
    'KKKKKKKKKKKKKKKK',
    'KLLLLLLLLLLLLLLK',
    'KLKKKKKKKSKKKKDK',
    'KLKRRRRRKSKWWKDK',
    'KLKRRRRRKSKWWKDK',
    'KLKRRRRRKSKLLKDK',
    'KLKrrrrrKSKDDKDK',
    'KLKKKKKKKSKDDKDK',
    'KLKKKKKKKSKDDKDK',
    'KLKGGGGGKSKDDKDK',
    'KLKGGGGGKSKDDKDK',
    'KLKGGGGGKSKDDKDK',
    'KLKGGGGGKSKDDKDK',
    'KLKKKKKKKSKDDKDK',
    'KDDDDDDDDDDDDDDK',
    'KKKKKKKKKKKKKKKK',
)

_PISTOL_READY = (
    '       KK       ',
    '      KSSK      ',
    '     KSSSSK     ',
    '     KSGGSK     ',
    '    KSSSSSSK    ',
    '    KGSGGSGK    ',
    '    KGGSSGGK    ',
    '   KGGGGGGGGK   ',
    '   KGGSSSSGGK   ',
    '   KGGGGGGGGK   ',
    '  KGGKKKKKKGGK  ',
    '  KGGGGGGGGGGK  ',
)

_PISTOL_COOL = (
    '   SW  WW  WS   ',
    '  SSW WWW  WSS  ',
    '   SS  WW  SS   ',
    '     WOOOO W    ',
    '     KOYYOK     ',
    '    KSSSSSSK    ',
    '    KSGOGGSK    ',
    '   KSSSSSSSSK   ',
    '   KGGSSSSGGK   ',
    '  KGGKKKKKKGGK  ',
    '  KGGGGGGGGGGK  ',
    '  KGGGGGGGGGGK  ',
)

_PISTOL_FIRE = (
    '    O   Y   O   ',
    '  OO OYYYYO OO  ',
    ' OYYOYYWWYYOYYO ',
    '  OOYYWWWWYYOO  ',
    '    OYYWWYYO    ',
    '     KOOOOAK    ',
    '     KSSSSK     ',
    '     KSGGSK     ',
    '    KSSSSSSK    ',
    '    KGSGGSGK    ',
    '   KGGGGGGGGK   ',
    '  KGGKKKKKKGGK  ',
)

_SPRITE_CMAP = {
    'K': C_BLACK,
    'W': C_WHITE,
    'B': C_BLUE,
    'R': C_RED,
    'Y': C_YELLOW,
    'O': C_ORANGE,
    'A': C_ORANGE,
    'S': C_STEEL_LIGHT,
    'G': C_STEEL_DARK,
    'D': C_BROWN,
    'C': C_CRIMSON,
    'N': C_NAVY,
    'H': C_BRASS,
    'L': C_GRAY_LIGHT,
    'V': C_BLOOD_BRIGHT,
}

# Zombieman (POSS*): olive flat-top hair, peach skin, red eyes, khaki uniform,
# bloodstains, dark steel rifle, red boots.
_ZOMBIE_CMAP = {
    'G': C_OLIVE_HAIR,
    'E': C_SKIN_LIGHT,
    'T': C_SKIN_MID,
    'J': C_KHAKI,
    'H': C_WALL_SHADE,
    'S': C_STEEL_LIGHT,
    'I': C_STEEL_DARK,
    'R': C_RED,
    'V': C_BLOOD_BRIGHT,
    'C': C_CRIMSON,
    'Y': C_YELLOW,
    'O': C_ORANGE,
    'W': C_WHITE,
}

# Imp (TROO*): dark brown hide, tan/brown highlights, gray-white spikes and
# claws, bright red eyes, gaping dark-red mouth with white teeth.
_IMP_CMAP = {
    'D': C_IMP_HIDE,
    'B': C_BROWN,
    'U': C_SKIN_DARK,
    'L': C_GRAY_LIGHT,
    'W': C_WHITE,
    'R': C_RED,
    'V': C_BLOOD_BRIGHT,
    'C': C_CRIMSON,
}

# Shotgun Guy (SPOS*): brown jacket, peach skin, dark steel trousers, steel
# shotgun, brass-brown stock, red eyes, orange/yellow muzzle flash.
_SHOTGUN_CMAP = {
    'K': C_BLACK,
    'B': C_BROWN,
    'T': C_SKIN_MID,
    'E': C_SKIN_LIGHT,
    'G': C_STEEL_DARK,
    'S': C_STEEL_LIGHT,
    'L': C_GRAY_LIGHT,
    'R': C_RED,
    'V': C_BLOOD_BRIGHT,
    'C': C_CRIMSON,
    'O': C_ORANGE,
    'Y': C_YELLOW,
    'W': C_WHITE,
    'H': C_KHAKI,
}

_SWITCH_CMAP = {
    'K': C_BLACK,
    'L': C_GRAY_LIGHT,
    'S': C_STEEL_LIGHT,
    'D': C_STEEL_DARK,
    'R': C_RED,
    'r': C_CRIMSON,
    'G': C_GREEN,
    'W': C_WHITE,
}


# ---------------------------------------------------------------------------
# Doomguy status-bar face (14x16 pixel art, STF* inspired) & HUD panel helper
# ---------------------------------------------------------------------------

_FACE_CMAP = {
    'H': C_BROWN,          # dark brown hair
    'h': C_IMP_HIDE,       # shaded / blood-matted dark brown hair
    'L': C_SKIN_LIGHT,     # healthy skin highlight
    'M': C_SKIN_MID,       # mid skin tone
    'D': C_SKIN_DARK,      # skin shadow / nose
    'K': C_BLACK,          # outlines, brows, pupils, mouth
    'W': C_WHITE,          # eye whites and teeth
    'C': C_CRIMSON,        # dark blood / eye socket shadow / mouth
    'B': C_BLOOD_BRIGHT,   # bright blood
    'R': C_RED,            # open mouth interior
}

_FACE_GRIDS: dict[str, tuple[str, ...]] = {
    'ready': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMKKKLLKKKMH.',
        '.HMWKWLLWKWMH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMLLKKKKLLMH.',
        '.HMLLMMMMLLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'ready_l': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HKKKLLKKKLMH.',
        '.HKWWLLKWWLMH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMLKKKKLLLMH.',
        '.HMLLMMMMLLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'ready_r': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMLKKKLLKKKH.',
        '.HMWWKLLWWKLH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLKKKKLMH.',
        '.HMLLMMMMLLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'fire': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HKKKKLLKKKKH.',
        '.HMWKWLLWKWMH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLDDLLLMH.',
        '.HMLKKKKKKLMH.',
        '.HMLWKWKWKWLH.',
        '.HMLWWWWWWLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'cool': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMKKKLLKKKMH.',
        '.HMKKWLLWKKMH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLDDDDLLMH.',
        '.HMLCCCCCCLMH.',
        '.HMLCWWWWCLMH.',
        '.HMLCCCCCCLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'win': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHHHHHHHHHHH.',
        '.HHHHHHHHHHHH.',
        '.HMLLLLLLLLMH.',
        '.HMLLLLLLLLMH.',
        '.HMKKKLLKKKMH.',
        '.HMWKWLLWKWMH.',
        '.HMMDDLLDDMMH.',
        '.HMLLLDDLLLMH.',
        '.HMLLLDDLLLMH.',
        '.HMLKKKKKKLMH.',
        '.HMLWWWWWWLMH.',
        '.HMLKWKWKWLMH.',
        '.HMMLLLLLLMMH.',
        '...MMLLLLMM...',
    ),
    'dead': (
        '....HHHHHH....',
        '..HHHHHHHHHH..',
        '.HHCCBHHHCCBH.',
        '.HCCBHHHHBCCH.',
        '.HMCBCCCCBCMH.',
        '.HMCCBCCBCCMH.',
        '.HMKKCCCCKKMH.',
        '.HMCKKCCKKCMH.',
        '.HMCCKKKKCCMH.',
        '.HMCBCCCCBCMH.',
        '.HMBCBCCBCBMH.',
        '.HMBCKCCKCBMH.',
        '.HMCKRRRRKCMH.',
        '.HMCBKRRKBCMH.',
        '.HMBCCBBCCBMH.',
        '...MBCCCCBM...',
    ),
}


def _face_rows(reaction: str, hp_val: int) -> tuple[str, ...]:
    """Return the 14x16 Doomguy face grid for a reaction and HP value."""
    if hp_val <= 0:
        return _FACE_GRIDS['dead']
    grid = [list(r) for r in _FACE_GRIDS[reaction]]

    def put(r: int, c: int, ch: str) -> None:
        grid[r][c] = ch

    if hp_val >= 10:
        return tuple(''.join(r) for r in grid)

    # hp 7..9, 4..6, 1..3: slightly ruffled hair
    for r, c, ch in (
        (0, 3, 'H'), (0, 10, 'H'), (1, 1, 'H'), (1, 12, 'H'),
        (2, 0, 'h'), (2, 13, 'h'), (3, 3, 'h'), (3, 10, 'h'),
    ):
        put(r, c, ch)

    if hp_val >= 7:
        # hp 7..9: thin blood trickle by nose/mouth
        for r, c, ch in ((10, 7, 'C'), (11, 7, 'B'), (13, 6, 'B')):
            put(r, c, ch)
        return tuple(''.join(r) for r in grid)

    # hp 4..6 and 1..3: darkened/reddish eye sockets + bloodied nose/mouth
    for r, c, ch in (
        (8, 4, 'C'), (8, 5, 'C'), (8, 8, 'C'), (8, 9, 'C'),
        (9, 4, 'C'), (9, 9, 'C'),
        (10, 6, 'B'), (10, 7, 'B'),
        (11, 5, 'C'), (11, 8, 'C'),
        (12, 5, 'B'), (12, 8, 'B'),
        (13, 6, 'B'), (13, 7, 'B'),
    ):
        put(r, c, ch)

    if hp_val >= 4:
        return tuple(''.join(r) for r in grid)

    # hp 1..3: heavily bloodied cheeks/mouth/chin + blood-matted hair
    for r, c, ch in (
        (0, 4, 'C'), (0, 7, 'B'), (0, 9, 'C'),
        (1, 3, 'B'), (1, 8, 'C'),
        (2, 2, 'C'), (2, 6, 'B'), (2, 10, 'C'),
        (3, 1, 'C'), (3, 5, 'B'), (3, 9, 'C'), (3, 11, 'B'),
        (8, 2, 'B'), (8, 3, 'C'), (8, 10, 'C'), (8, 11, 'B'),
        (9, 2, 'C'), (9, 3, 'B'), (9, 10, 'B'), (9, 11, 'C'),
        (10, 2, 'C'), (10, 3, 'B'), (10, 10, 'B'), (10, 11, 'C'),
        (11, 4, 'C'), (11, 9, 'C'),
        (12, 4, 'B'), (12, 9, 'B'),
        (13, 4, 'C'), (13, 5, 'B'), (13, 8, 'C'), (13, 9, 'B'),
        (14, 4, 'B'), (14, 5, 'C'), (14, 7, 'C'), (14, 8, 'B'),
        (15, 5, 'C'), (15, 6, 'B'), (15, 7, 'C'), (15, 8, 'B'),
    ):
        put(r, c, ch)
    return tuple(''.join(r) for r in grid)


def _hud_panel_parts(
    x0: int, y0: int, x1: int, y1: int, bevel: int = 4, frame: int = 3, inner: int = 3
) -> tuple[dict[int, list[Rect]], dict[int, list[Rect]], Rect]:
    """Build a beveled, recessed DOOM STBAR-style panel.

    Returns (base_layers, inner_highlight_layers, face_rect).
    """
    fx0, fy0 = x0 + bevel + frame, y0 + bevel + frame
    fx1, fy1 = x1 - bevel - frame, y1 - bevel - frame
    base: dict[int, list[Rect]] = {}
    # Outer bevel: top/left light, bottom/right dark
    base[C_STEEL_LIGHT] = [(x0, y1 - bevel, x1, y1), (x0, y0, x0 + bevel, y1 - bevel)]
    base[C_GRAY_LIGHT] = [(x0 + bevel, y1 - 2, x1 - bevel, y1)]
    base[C_BLACK] = [(x0, y0, x1, y0 + bevel), (x1 - bevel, y0 + bevel, x1, y1 - bevel)]
    # Black frame ring between bevel and recessed face
    base[C_BLACK] += [
        (x0 + bevel, fy1, x1 - bevel, y1 - bevel),
        (x0 + bevel, y0 + bevel, x1 - bevel, fy0),
        (x0 + bevel, fy0, fx0, fy1),
        (fx1, fy0, x1 - bevel, fy1),
    ]
    # Recessed dark face
    base[C_HUD_BG] = [(fx0, fy0, fx1, fy1)]
    hl: dict[int, list[Rect]] = {}
    if inner > 0:
        # Inner recess shadow on top and left
        base[C_BLACK] += [
            (fx0, fy1 - inner, fx1, fy1),
            (fx0, fy0, fx0 + inner, fy1 - inner),
        ]
        # Inner recess highlight on bottom and right
        hl[C_STEEL_DARK] = [
            (fx0 + inner, fy0, fx1, fy0 + inner),
            (fx1 - inner, fy0 + inner, fx1, fy1 - inner),
        ]
    return base, hl, (fx0, fy0, fx1, fy1)


# ---------------------------------------------------------------------------
# Asset Registry: collects all COLRv0 layers & glyf contours cleanly
# ---------------------------------------------------------------------------

class RenderAssets:
    """Builds and deduplicates all viewport column glyphs and overlay glyphs."""

    def __init__(self, w: world_mod.E1M1World):
        self.world = w
        self.raycaster = E1M1Raycaster(w.wad)

        # Output tables to be installed in FontBuilder
        self.extra_glyphs: list[str] = []
        self.glyf: dict[str, object] = {}
        self.metrics: dict[str, tuple[int, int]] = {}
        self.colr: dict[str, list[tuple[str, int]]] = {}

        # Deduplication caches
        self._layer_cache: dict[tuple[Rect, ...], str] = {}
        self._col_cache: dict[tuple, str] = {}
        self._door_cache: dict[tuple, str] = {}
        self._switch_cache: dict[tuple[int, int, int, int], str] = {}
        self._blank_name = 'blank'

        # Shared static HUD / sky / floor layer glyphs
        self._col_sky_light = self._get_layer([(0, HORIZON, COL_W, VIEW_Y1)], 'ly_col_sky_l')
        self._col_sky_dark = self._get_layer([(0, HORIZON, COL_W, VIEW_Y1)], 'ly_col_sky_d')
        self._col_floor = self._get_layer([(0, VIEW_Y0, COL_W, HORIZON)], 'ly_col_flr')
        # Beveled steel status bar: dark bottom shadow, main steel panel,
        # light top bevel, bright top edge, and subtle panel seam per 32u column.
        self._col_hud_shadow = self._get_layer([(0, HUD_Y0, COL_W, HUD_Y0 + 8)], 'ly_col_hudsh')
        self._col_hud_main = self._get_layer([(0, 14, COL_W, HUD_Y1 - 12)], 'ly_col_hudmain')
        self._col_hud_dark = self._get_layer(
            [(0, 8, COL_W, 14), (0, 14, 2, HUD_Y1 - 12)],
            'ly_col_huddark',
        )
        self._col_hud_light = self._get_layer(
            [(0, HUD_Y1 - 12, COL_W, HUD_Y1 - 5), (2, 14, 3, HUD_Y1 - 12)],
            'ly_col_hudlight',
        )
        self._col_hud_bright = self._get_layer([(0, HUD_Y1 - 5, COL_W, HUD_Y1)], 'ly_col_hudbright')

        # Build all 712 pose column mappings (+ pose_win)
        self.pose_columns: dict[str, list[str]] = {}
        self.pose_hit_dists: dict[tuple[str, int], list[float]] = {}
        self._build_viewports()

        # Build static overlays
        self.pickup_overlays: dict[tuple[str, str, str], str] = {}
        self._build_pickups()

        self.enemy_overlays: dict[tuple[str, str, int, int, int, int, int], str] = {}
        self._build_enemies()

        self.weapon_overlays: dict[str, str] = {}
        self._build_weapon_ammo()

        self.hp_overlays: dict[str, str] = {}
        self._build_hp_and_banners()

        self.win_stat_overlays: dict[tuple[int, int], str] = {}
        self._build_win_results()
        self.time_overlays: dict[int, str] = {}
        self._build_time_overlays()

        # Precompute per-pose visibility mappings for ContextualOverlays
        self.pose_door_spans: dict[str, dict[str, tuple[int, int, int, int]]] = {}
        self.door_overlay_glyphs: dict[tuple[tuple[int, int, int, int], str], str] = {}
        self._build_door_projections()

        self.switch_overlays: dict[tuple[int, int, int, int], str] = {}
        self.pose_switch_overlays: dict[str, str] = {}
        self._build_switch_projections()

        self.pose_pickup_vis: dict[str, list[tuple[int, str, str | None]]] = {}
        self._build_pickup_visibility()

        self.pose_enemy_vis: dict[
            tuple[str, int], dict[str, tuple[tuple[int, int, int, int, int], str | None]]
        ] = {}
        self._build_enemy_visibility()

    def _add_glyph(self, name: str, glyph_obj, advance: int = 0) -> str:
        if name in self.glyf:
            return name
        self.extra_glyphs.append(name)
        self.glyf[name] = glyph_obj
        # Compute exact lsb from bounding box if contours exist
        glyph_obj.recalcBounds(None) if hasattr(glyph_obj, 'recalcBounds') else None
        lsb = glyph_obj.xMin if getattr(glyph_obj, 'numberOfContours', 0) > 0 else 0
        self.metrics[name] = (advance, lsb)
        return name

    def _get_layer(self, rects: list[Rect], prefix: str = 'ly') -> str:
        key = tuple(rects)
        if key in self._layer_cache:
            return self._layer_cache[key]
        name = f'{prefix}_{len(self._layer_cache)}'
        g = _glyph_from_rects(rects)
        self._add_glyph(name, g, advance=0)
        self._layer_cache[key] = name
        return name

    def _register_overlay_layers(
        self,
        name: str,
        layer_groups: list[tuple[dict[int, list[Rect]], list[int]]],
        fallback_rects: list[Rect],
        shift_x: int = -VIEW_W,
    ) -> str:
        """Create a zero-advance overlay glyph from ordered color layer groups."""
        layers: list[tuple[str, int]] = []
        for color_rects, order in layer_groups:
            for col_idx in order:
                rs = color_rects.get(col_idx)
                if not rs:
                    continue
                shifted = _shift_rects(rs, shift_x)
                ly_name = self._get_layer(shifted, 'ly_ov')
                layers.append((ly_name, col_idx))

        fb_rs = _shift_rects(fallback_rects, shift_x)
        self._add_glyph(name, _glyph_from_rects(fb_rs), advance=0)
        if layers:
            self.colr[name] = layers
        return name

    def _register_overlay(
        self,
        name: str,
        color_rects: dict[int, list[Rect]],
        layer_order: list[int],
        fallback_rects: list[Rect] | None = None,
        shift_x: int = -VIEW_W,
    ) -> str:
        """Create a zero-advance overlay glyph at x in [-VIEW_W, 0]."""
        if fallback_rects is not None:
            fb_rs = fallback_rects
        elif C_BLACK in color_rects:
            fb_rs = list(color_rects[C_BLACK])
        else:
            fb_rs = [r for rs in color_rects.values() for r in rs]
        return self._register_overlay_layers(name, [(color_rects, layer_order)], fb_rs, shift_x=shift_x)

    # --- Base 32-column raycast viewports ---

    def _get_column_glyph(self, spec: tuple) -> str:
        if spec in self._col_cache:
            return self._col_cache[spec]
        intervals, wall_idx, sky_idx = spec
        name = f'col_{len(self._col_cache)}'
        wall_rects = [(0, lo, COL_W, hi) for lo, hi in intervals]
        # Monochrome fallback: wall silhouettes + thick top/bottom HUD frame lines
        fb_rects = list(wall_rects) + [(0, HUD_Y0, COL_W, HUD_Y0 + 8), (0, HUD_Y1 - 8, COL_W, HUD_Y1)]
        self._add_glyph(name, _glyph_from_rects(fb_rects), advance=COL_W)

        sky_ly = self._col_sky_dark if sky_idx == C_BLACK else self._col_sky_light
        layers: list[tuple[str, int]] = [
            (sky_ly, sky_idx),
            (self._col_floor, C_FLOOR),
        ]
        if wall_rects:
            wall_ly = self._get_layer(wall_rects, 'ly_w')
            layers.append((wall_ly, wall_idx))
        layers.append((self._col_hud_shadow, C_BLACK))
        layers.append((self._col_hud_main, C_STEEL_DARK))
        layers.append((self._col_hud_dark, C_HUD_BG))
        layers.append((self._col_hud_light, C_STEEL_LIGHT))
        layers.append((self._col_hud_bright, C_GRAY_LIGHT))
        self.colr[name] = layers
        self._col_cache[spec] = name
        return name

    def _build_viewports(self) -> None:
        for c in self.world.cells:
            for h in range(world_mod.NUM_HEADINGS):
                pose_name = f'pose_{c.id}_h{h}'
                specs, dists = self.raycaster.cast_pose(c.x, c.y, h)
                self.pose_columns[pose_name] = [self._get_column_glyph(s) for s in specs]
                self.pose_hit_dists[(c.id, h)] = dists

        # Victory pose displays the exit room looking directly West at the exit switch
        win_pose_key = f'pose_{self.world.exit_cell}_h{self.world.exit_facing}'
        self.pose_columns['pose_win'] = list(self.pose_columns[win_pose_key])

    # --- Door overlays (closed & half-open raising/lowering) ---

    def _get_door_overlay(self, span: tuple[int, int, int, int], state: str) -> str:
        key = (span, state)
        if key in self._door_cache:
            return self._door_cache[key]
        x0, x1, y0, y1 = span
        # For 'mid' (raising/lowering), lift bottom edge halfway up the doorway
        if state == 'mid':
            y0 = (y0 + y1) // 2
        w = x1 - x0
        h = y1 - y0
        if w < 8 or h < 8:
            self._door_cache[key] = self._blank_name
            return self._blank_name

        rects: dict[int, list[Rect]] = {
            C_BLACK: [(x0, y0, x1, y1)],
            C_STEEL_DARK: [(x0 + 4, y0 + 4, x1 - 4, y1 - 4)],
            C_STEEL_LIGHT: [],
            C_YELLOW: [],
            C_RED: [],
            C_GREEN: [],
        }
        # Recessed twin panels
        pad_x = max(8, w // 10)
        pad_y = max(8, h // 10)
        if w > 3 * pad_x and h > 2 * pad_y:
            mid_x = (x0 + x1) // 2
            rects[C_STEEL_LIGHT].append((x0 + pad_x, y0 + pad_y, mid_x - 3, y1 - pad_y))
            rects[C_STEEL_LIGHT].append((mid_x + 3, y0 + pad_y, x1 - pad_x, y1 - pad_y))
            # Horizontal ribs inside panels
            rib_y = (y0 + y1) // 2
            rects[C_STEEL_DARK].append((x0 + pad_x, rib_y - 4, x1 - pad_x, rib_y + 4))

        # Caution stripe along bottom edge
        stripe_h = max(8, min(20, h // 8))
        stripe_y1 = min(y1 - 4, y0 + 4 + stripe_h)
        sx = x0 + 6
        while sx + 12 < x1 - 6:
            rects[C_YELLOW].append((sx, y0 + 4, min(x1 - 6, sx + 16), stripe_y1))
            sx += 32

        # Status light near center-right (red when closed, green when raising/lowering)
        if w >= 40 and h >= 40:
            lx = (x0 + x1) // 2 - 8
            ly = (y0 + y1) // 2 - 8
            light_col = C_RED if state == 'closed' else C_GREEN
            rects[light_col].append((lx, ly, lx + 16, ly + 16))

        name = f'ov_door_{len(self._door_cache)}'
        order = [C_BLACK, C_STEEL_DARK, C_STEEL_LIGHT, C_YELLOW, C_RED, C_GREEN]
        fb = [(x0, y0, x1, y1)]
        self._register_overlay(name, rects, order, fallback_rects=fb)
        self._door_cache[key] = name
        return name

    def _build_door_projections(self) -> None:
        # Quantize door spans so similar poses share glyphs cleanly
        def qx(v: float) -> int:
            return max(0, min(VIEW_W, round(v / 16.0) * 16))

        def qy(v: float) -> int:
            return max(VIEW_Y0, min(VIEW_Y1, round(v / 16.0) * 16))

        for c in self.world.cells:
            floor0 = self.world.wad.sectors[c.sector].floor_height
            eye = floor0 + 41.0
            for h in range(world_mod.NUM_HEADINGS):
                pose_name = f'pose_{c.id}_h{h}'
                dists = self.pose_hit_dists[(c.id, h)]
                spans_for_pose: dict[str, tuple[int, int, int, int]] = {}
                for d in self.world.doors:
                    # Pick the closest door linedef to the player
                    best_ld = None
                    best_dist = float('inf')
                    for li in d.lines:
                        ax, ay, bx, by = self.world.wad.linedef_coords(self.world.wad.linedefs[li])
                        mx, my = (ax + bx) * 0.5, (ay + by) * 0.5
                        dist = math.hypot(mx - c.x, my - c.y)
                        if dist < best_dist:
                            best_dist = dist
                            best_ld = (ax, ay, bx, by)
                    if best_ld is None:
                        continue
                    ax, ay, bx, by = best_ld
                    d1, l1 = _world_to_camera(c.x, c.y, h, ax, ay)
                    d2, l2 = _world_to_camera(c.x, c.y, h, bx, by)
                    if d1 <= 16.0 and d2 <= 16.0:
                        continue
                    # Clip segment to near plane depth = 16.0
                    if d1 < 16.0:
                        t = (16.0 - d1) / (d2 - d1)
                        d1, l1 = 16.0, l1 + t * (l2 - l1)
                    elif d2 < 16.0:
                        t = (16.0 - d2) / (d1 - d2)
                        d2, l2 = 16.0, l2 + t * (l1 - l2)
                    x_a = _project_point_x(d1, l1)
                    x_b = _project_point_x(d2, l2)
                    x0_f, x1_f = min(x_a, x_b), max(x_a, x_b)
                    if x1_f <= 8.0 or x0_f >= VIEW_W - 8.0:
                        continue
                    x0_f = max(0.0, x0_f)
                    x1_f = min(float(VIEW_W), x1_f)
                    if x1_f - x0_f < 16.0:
                        continue
                    mid_d = (d1 + d2) * 0.5
                    # Require door center not occluded behind a closer solid wall
                    # Check LOS to door center allowing this door itself
                    if not self.world.wad.segment_line_of_sight(
                        c.x, c.y, d.center[0], d.center[1], open_door_sectors=frozenset((d.sector,))
                    ):
                        continue
                    # Also verify at least one raycast column across [x0, x1] reaches >= door depth - 40
                    col_lo = max(0, int(x0_f // COL_W))
                    col_hi = min(NUM_COLS - 1, int((x1_f - 1) // COL_W))
                    min_door_d = min(d1, d2) - 48.0
                    if all(dists[ci] < min_door_d for ci in range(col_lo, col_hi + 1)):
                        continue
                    # Project vertical doorway opening
                    adj_sec = self.world.wad.sectors[d.adj_sectors[0]]
                    door_fl = adj_sec.floor_height
                    door_cl = min(self.world.wad.sectors[s].ceiling_height for s in d.adj_sectors)
                    y0_f = HORIZON + (door_fl - eye) * PROJ_SCALE / mid_d
                    y1_f = HORIZON + (door_cl - eye) * PROJ_SCALE / mid_d
                    span = (qx(x0_f), qx(x1_f), qy(y0_f), qy(y1_f))
                    if span[1] - span[0] >= 16 and span[3] - span[2] >= 16:
                        spans_for_pose[d.id] = span
                        for st_kind in ('closed', 'mid'):
                            self.door_overlay_glyphs[(span, st_kind)] = self._get_door_overlay(span, st_kind)
                if spans_for_pose:
                    self.pose_door_spans[pose_name] = spans_for_pose

    # --- Exit switch overlay (SW1STRTN panel on linedef 330) ---

    def _get_switch_overlay(self, box: tuple[int, int, int, int], order: list[int]) -> str:
        if box in self.switch_overlays:
            return self.switch_overlays[box]
        x0, y0, x1, y1 = box
        rows = _SWITCH_PANEL
        gh = len(rows)
        gw = max(len(r) for r in rows)
        bw, bh = x1 - x0, y1 - y0
        cr: dict[int, list[Rect]] = {}
        for ri, row in enumerate(rows):
            ry1 = y1 - (ri * bh) // gh
            ry0 = y1 - ((ri + 1) * bh) // gh
            ci = 0
            while ci < len(row):
                ch = row[ci]
                if ch not in _SWITCH_CMAP:
                    ci += 1
                    continue
                start = ci
                while ci < len(row) and row[ci] == ch:
                    ci += 1
                rx0 = x0 + (start * bw) // gw
                rx1 = x0 + (ci * bw) // gw
                if rx1 > rx0 and ry1 > ry0:
                    cr.setdefault(_SWITCH_CMAP[ch], []).append((rx0, ry0, rx1, ry1))
        if not cr:
            self.switch_overlays[box] = self._blank_name
            return self._blank_name
        name = f'ov_switch_{len(self.switch_overlays)}'
        self._register_overlay(name, cr, order)
        self.switch_overlays[box] = name
        return name

    def _build_switch_projections(self) -> None:
        wad = self.world.wad
        ld = wad.exit_switch()
        ax, ay, bx, by = wad.linedef_coords(ld)
        front_sec, _ = wad.linedef_sectors(ld)
        sec = wad.sectors[front_sec]
        # SW1STRTN is a 64x128 wall texture top-aligned at the ceiling; its
        # gray switch panel occupies texture columns 16..48 and rows 72..105.
        u0, u1 = 16.0 / 64.0, 48.0 / 64.0
        tex_row_top, tex_row_bottom = 72.0, 105.0
        corners = [
            (
                ax + (bx - ax) * u,
                ay + (by - ay) * u,
                sec.ceiling_height - row,
            )
            for u in (u0, u1)
            for row in (tex_row_top, tex_row_bottom)
        ]
        order = [
            C_BLACK, C_STEEL_DARK, C_STEEL_LIGHT, C_GRAY_LIGHT,
            C_CRIMSON, C_RED, C_GREEN, C_WHITE,
        ]
        for c in self.world.cells:
            eye = wad.sectors[c.sector].floor_height + 41.0
            for h in range(world_mod.NUM_HEADINGS):
                pose_name = f'pose_{c.id}_h{h}'
                dists = self.pose_hit_dists[(c.id, h)]
                xs: list[float] = []
                ys: list[float] = []
                valid = True
                for wx, wy, wz in corners:
                    depth, lat = _world_to_camera(c.x, c.y, h, wx, wy)
                    if depth <= 16.0:
                        valid = False
                        break
                    xs.append(_project_point_x(depth, lat))
                    ys.append(HORIZON + (wz - eye) * PROJ_SCALE / depth)
                if not valid:
                    continue
                # Raycast columns whose center ray actually hits linedef 330.
                th = math.radians(h * 45.0)
                cos_t, sin_t = math.cos(th), math.sin(th)
                sx, sy = bx - ax, by - ay
                hit_cols: list[int] = []
                for ci in range(NUM_COLS):
                    k = 1.0 - 2.0 * (ci + 0.5) / NUM_COLS
                    dx = cos_t - k * sin_t
                    dy = sin_t + k * cos_t
                    den = dx * sy - dy * sx
                    if abs(den) < 1e-10:
                        continue
                    qx, qy = ax - c.x, ay - c.y
                    t = (qx * sy - qy * sx) / den
                    u = (qx * dy - qy * dx) / den
                    if t > 0.0 and 0.0 <= u <= 1.0 and dists[ci] >= t - 2.0:
                        hit_cols.append(ci)
                if not hit_cols:
                    continue
                # Keep the contiguous visible column run nearest the panel center.
                panel_cx = (min(xs) + max(xs)) * 0.5
                runs: list[tuple[int, int]] = []
                run_lo = run_hi = hit_cols[0]
                for ci in hit_cols[1:]:
                    if ci == run_hi + 1:
                        run_hi = ci
                    else:
                        runs.append((run_lo, run_hi))
                        run_lo = run_hi = ci
                runs.append((run_lo, run_hi))

                def _run_dist(r: tuple[int, int]) -> float:
                    lo_px, hi_px = r[0] * COL_W, (r[1] + 1) * COL_W
                    if panel_cx < lo_px:
                        return lo_px - panel_cx
                    if panel_cx >= hi_px:
                        return panel_cx - hi_px
                    return 0.0

                run_lo, run_hi = min(runs, key=lambda r: (_run_dist(r), r[0]))
                x0 = max(min(xs), float(run_lo * COL_W))
                x1 = min(max(xs), float((run_hi + 1) * COL_W))
                y0 = max(min(ys), float(VIEW_Y0))
                y1 = min(max(ys), float(VIEW_Y1))
                box = (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))
                if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                    continue
                gname = self._get_switch_overlay(box, order)
                if gname != self._blank_name:
                    self.pose_switch_overlays[pose_name] = gname
        # Victory pose reuses the exit-cell west view; the results screen is
        # painted later in the Pk slot and covers the panel on c_win.
        win_pose_key = f'pose_{self.world.exit_cell}_h{self.world.exit_facing}'
        if win_pose_key in self.pose_switch_overlays:
            self.pose_switch_overlays['pose_win'] = self.pose_switch_overlays[win_pose_key]

    # --- Pickup overlays ---

    def _build_pickups(self) -> None:
        art_map = {
            'pk0': (_HEALTH_BONUS_ART, _SPRITE_CMAP),
            'pk1': (_SHELLS_ART, _SPRITE_CMAP),
            'pk2': (_MEDIKIT_ART, _SPRITE_CMAP),
        }
        order = [
            C_BLACK, C_NAVY, C_BLUE, C_STEEL_DARK, C_STEEL_LIGHT, C_BRASS, C_BROWN,
            C_GRAY_LIGHT, C_WHITE, C_CRIMSON, C_BLOOD_BRIGHT, C_RED, C_ORANGE, C_YELLOW,
        ]
        for pid, (rows, cmap) in art_map.items():
            for hb in HORIZ_BINS:
                cx = HORIZ_CENTERS[hb]
                for db in DIST_BINS:
                    scale = PICKUP_SCALES[db]
                    px = max(4, round(12 * scale))
                    # Place pickup clearly visible on the floor above the foreground pistol
                    floor_y = round(HORIZON - 92 * scale)
                    floor_y = max(VIEW_Y0 + 16, floor_y)
                    cr = _sprite_grid_rects(rows, cmap, cx, floor_y, px)
                    name = f'ov_{pid}_{hb}_{db}'
                    self._register_overlay(name, cr, order)
                    self.pickup_overlays[(pid, hb, db)] = name

    def _build_pickup_visibility(self) -> None:
        all_ds = frozenset(d.sector for d in self.world.doors)
        for c in self.world.cells:
            for h in range(world_mod.NUM_HEADINGS):
                pose_name = f'pose_{c.id}_h{h}'
                vis: list[tuple[float, int, str, str | None]] = []
                for p in self.world.pickups:
                    dist = math.hypot(p.x - c.x, p.y - c.y)
                    if dist > 800.0 or dist < 1.0:
                        continue
                    # Don't render pickup if player is literally standing on it? No, they collect it that tick!
                    depth, lat = _world_to_camera(c.x, c.y, h, p.x, p.y)
                    if depth <= 24.0:
                        continue
                    x_px = _project_point_x(depth, lat)
                    if x_px < 40 or x_px > VIEW_W - 40:
                        continue
                    # Check LOS (closed vs door-gated)
                    if self.world.wad.segment_line_of_sight(c.x, c.y, p.x, p.y, frozenset()):
                        gate = None
                    elif self.world.wad.segment_line_of_sight(c.x, c.y, p.x, p.y, all_ds):
                        gate = None
                        for d in self.world.doors:
                            if self.world.wad.segment_line_of_sight(
                                c.x, c.y, p.x, p.y, frozenset((d.sector,))
                            ):
                                gate = d.id
                                break
                        if gate is None:
                            continue
                    else:
                        continue
                    hb = _bin_horiz(x_px)
                    db = _bin_dist(depth)
                    vis.append((depth, p.bit, self.pickup_overlays[(p.id, hb, db)], gate))
                if vis:
                    vis.sort(key=lambda item: item[0])  # nearest first
                    self.pose_pickup_vis[pose_name] = [(b, gname, gate) for _, b, gname, gate in vis]

    # --- Enemy overlays (per-pose exact projection + column-depth clipping) ---

    def _build_enemies(self) -> None:
        self._enemy_art: dict[str, tuple[dict[str, tuple[str, ...]], dict[str, int], list[int]]] = {
            'zombie': (
                {
                    'alive': _ZOMBIE_ALIVE,
                    'wind': _ZOMBIE_WIND,
                    'pain': _ZOMBIE_PAIN,
                    'atk': _ZOMBIE_ATK,
                    'dead': _ZOMBIE_DEAD,
                },
                _ZOMBIE_CMAP,
                [
                    C_BLACK, C_CRIMSON, C_BLOOD_BRIGHT, C_WALL_SHADE, C_KHAKI,
                    C_OLIVE_HAIR, C_SKIN_MID, C_SKIN_LIGHT, C_STEEL_DARK, C_STEEL_LIGHT,
                    C_RED, C_ORANGE, C_YELLOW, C_WHITE,
                ],
            ),
            'imp': (
                {
                    'alive': _IMP_ALIVE,
                    'wind': _IMP_WIND,
                    'pain': _IMP_PAIN,
                    'atk': _IMP_ATK,
                    'dead': _IMP_DEAD,
                },
                _IMP_CMAP,
                [
                    C_BLACK, C_CRIMSON, C_BLOOD_BRIGHT, C_IMP_HIDE, C_BROWN,
                    C_SKIN_DARK, C_RED, C_GRAY_LIGHT, C_WHITE,
                ],
            ),
            'shotgun': (
                {
                    'alive': _SHOTGUN_ALIVE,
                    'wind': _SHOTGUN_WIND,
                    'pain': _SHOTGUN_PAIN,
                    'atk': _SHOTGUN_ATK,
                    'dead': _SHOTGUN_DEAD,
                },
                _SHOTGUN_CMAP,
                [
                    C_BLACK, C_CRIMSON, C_BLOOD_BRIGHT, C_BROWN, C_KHAKI,
                    C_SKIN_MID, C_SKIN_LIGHT, C_STEEL_DARK, C_STEEL_LIGHT,
                    C_GRAY_LIGHT, C_RED, C_ORANGE, C_YELLOW, C_WHITE,
                ],
            ),
        }
        # Widest state art grid width per kind, used to bound occlusion column spans.
        self._enemy_max_w: dict[str, int] = {
            kind: max(max((len(r) for r in rows), default=0) for rows in art_by_state.values())
            for kind, (art_by_state, _, _) in self._enemy_art.items()
        }

    def _get_enemy_overlay(
        self, kind: str, st_kind: str, sig: tuple[int, int, int, int, int]
    ) -> str:
        key = (kind, st_kind, *sig)
        if key in self.enemy_overlays:
            return self.enemy_overlays[key]
        cx, px, bottom_y, vis_lo, vis_hi = sig
        art_by_state, cmap, order = self._enemy_art[kind]
        raw_cr = _sprite_grid_rects(art_by_state[st_kind], cmap, cx, bottom_y, px)
        cr: dict[int, list[Rect]] = {}
        for col_idx, rects in raw_cr.items():
            clipped: list[Rect] = []
            for rx0, ry0, rx1, ry1 in rects:
                x0 = max(rx0, vis_lo)
                x1 = min(rx1, vis_hi)
                if x1 > x0:
                    clipped.append((x0, ry0, x1, ry1))
            if clipped:
                cr[col_idx] = clipped
        if not cr:
            self.enemy_overlays[key] = self._blank_name
            return self._blank_name
        # px uniquely determines the distance bin (and thus bottom_y), so the
        # glyph name is unique and deterministic for every signature.
        name = f'ov_{kind}_{st_kind}_{cx}_{px}_{vis_lo}_{vis_hi}'
        self._register_overlay(name, cr, order)
        self.enemy_overlays[key] = name
        return name

    def _build_enemy_visibility(self) -> None:
        for c in self.world.cells:
            for h in range(world_mod.NUM_HEADINGS):
                dists = self.pose_hit_dists[(c.id, h)]
                ev: dict[str, tuple[tuple[int, int, int, int, int], str | None]] = {}
                for e in self.world.enemies:
                    los_gate = self.world.enemy_los[e.id].get(c.id)
                    if los_gate is None:
                        continue
                    depth, lat = _world_to_camera(c.x, c.y, h, e.x, e.y)
                    if depth <= 24.0:
                        continue
                    x_px = _project_point_x(depth, lat)
                    if x_px < 20 or x_px > VIEW_W - 20:
                        continue
                    cx = max(20, min(VIEW_W - 20, round(x_px / 4) * 4))
                    kind = _enemy_sprite_kind(e.id)
                    scale = ENEMY_SCALES[_bin_dist(depth)]
                    px = max(6, round(24 * scale))
                    bottom_y = max(VIEW_Y0 + 12, round(HORIZON - 110 * scale))

                    # Unclipped horizontal span [x0, x1) of the widest state sprite.
                    sprite_w = self._enemy_max_w[kind] * px
                    x0 = cx - sprite_w // 2
                    x1 = x0 + sprite_w
                    col_lo = max(0, x0 // COL_W)
                    col_hi = min(NUM_COLS - 1, (x1 - 1) // COL_W)
                    if col_lo > col_hi:
                        continue

                    # Contiguous column runs that reach at least this enemy's depth.
                    runs: list[tuple[int, int]] = []
                    ci = 0
                    while ci < NUM_COLS:
                        if dists[ci] >= depth - 1.0:
                            run_lo = ci
                            while ci + 1 < NUM_COLS and dists[ci + 1] >= depth - 1.0:
                                ci += 1
                            runs.append((run_lo, ci))
                        ci += 1

                    span_runs = [r for r in runs if r[1] >= col_lo and r[0] <= col_hi]
                    if not span_runs:
                        # Fully hidden behind a closer wall in this pose.
                        continue

                    # Prefer the unoccluded run containing cx; else the closest one.
                    chosen: tuple[int, int] | None = None
                    for r in span_runs:
                        if r[0] * COL_W <= cx < (r[1] + 1) * COL_W:
                            chosen = r
                            break
                    if chosen is None:
                        def _run_dist(r: tuple[int, int]) -> int:
                            lo_px = r[0] * COL_W
                            hi_px = (r[1] + 1) * COL_W
                            if cx < lo_px:
                                return lo_px - cx
                            if cx >= hi_px:
                                return cx - hi_px + 1
                            return 0

                        chosen = min(span_runs, key=lambda r: (_run_dist(r), r[0]))
                    # Maximal contiguous unoccluded pixel interval for this sprite.
                    vis_lo = max(0, chosen[0] * COL_W)
                    vis_hi = min(VIEW_W, (chosen[1] + 1) * COL_W)
                    sig = (cx, px, bottom_y, vis_lo, vis_hi)
                    gate = None if los_gate == 'always' else los_gate
                    ev[e.id] = (sig, gate)
                    for st_kind in ENEMY_STATE_KINDS:
                        self._get_enemy_overlay(kind, st_kind, sig)
                if ev:
                    self.pose_enemy_vis[(c.id, h)] = ev

    # --- HUD Ammo Panel + Numeric Ammo Counter (weapon overlay, y in [0, 128]) ---

    def _build_weapon_ammo(self) -> None:
        ammo_base, ammo_hl, _ = _hud_panel_parts(16, 8, 200, 116)

        base_order = [C_STEEL_LIGHT, C_GRAY_LIGHT, C_HUD_BG, C_BLACK]
        content_order = [
            C_BLACK, C_STEEL_DARK, C_CRIMSON, C_BLOOD_BRIGHT, C_RED, C_YELLOW,
            C_WHITE, C_GRAY_LIGHT,
        ]
        label_rects = _text_rects('AMMO', 108, 24, pixel=4, gap=1)

        # Reuse 16 distinct ammo visuals across ready/fire/cool states
        ammo_colr_cache: dict[int, tuple[dict[int, list[Rect]], list[Rect]]] = {}
        for ammo in range(world_mod.MAX_AMMO + 1):
            low = ammo <= 3
            fill_col = C_YELLOW if low else C_RED
            shadow_col = C_RED if low else C_CRIMSON
            digits = _text_rects(str(ammo), 108, 48, pixel=8, gap=1, gap_px=4)
            content: dict[int, list[Rect]] = {}
            content.setdefault(C_BLACK, []).extend(_shift_rects(digits, 4, -4))
            content.setdefault(shadow_col, []).extend(_shift_rects(digits, 2, -2))
            content.setdefault(fill_col, []).extend(digits)
            content.setdefault(C_GRAY_LIGHT, []).extend(label_rects)
            fb = [(16, 8, 200, 116)] + digits
            ammo_colr_cache[ammo] = (content, fb)

        for wst in self.world.weapon_states:
            _, phase, ammo_s = wst.split('_')
            ammo = int(ammo_s)
            content, fb = ammo_colr_cache[ammo]
            ov_name = f'ov_{wst}'
            self._register_overlay_layers(
                ov_name,
                [
                    (ammo_base, base_order),
                    (ammo_hl, [C_STEEL_DARK]),
                    (content, content_order),
                ],
                fallback_rects=fb,
            )
            self.weapon_overlays[wst] = ov_name

    # --- HUD HEALTH / ARMS / DOOMGUY FACE / ARMOR + pistol + banners ---

    def _build_hp_and_banners(self) -> None:
        pistol_art = {
            'ready': _PISTOL_READY,
            'fire': _PISTOL_FIRE,
            'cool': _PISTOL_COOL,
        }
        pistol_order = [C_BLACK, C_STEEL_DARK, C_STEEL_LIGHT, C_ORANGE, C_YELLOW, C_WHITE]
        base_order = [C_STEEL_LIGHT, C_GRAY_LIGHT, C_HUD_BG, C_BLACK]
        content_order = [
            C_BLACK, C_STEEL_DARK, C_CRIMSON, C_BLOOD_BRIGHT, C_RED, C_YELLOW,
            C_WHITE, C_GRAY_LIGHT, C_BROWN, C_IMP_HIDE,
            C_SKIN_DARK, C_SKIN_MID, C_SKIN_LIGHT,
        ]

        # Static recessed panels (x in [212, 760], y in [6, 122])
        health_base, health_hl, _ = _hud_panel_parts(212, 8, 412, 116)
        arms_base, arms_hl, _ = _hud_panel_parts(420, 8, 464, 116, bevel=1, frame=1, inner=0)
        face_base, face_hl, _ = _hud_panel_parts(468, 6, 556, 122, bevel=3, frame=2, inner=2)
        armor_base, armor_hl, _ = _hud_panel_parts(568, 8, 760, 116)
        hud_base: dict[int, list[Rect]] = {}
        for src in (health_base, arms_base, face_base, armor_base):
            for col, rs in src.items():
                hud_base.setdefault(col, []).extend(rs)
        hud_hl: dict[int, list[Rect]] = {}
        for src in (health_hl, arms_hl, face_hl, armor_hl):
            for col, rs in src.items():
                hud_hl.setdefault(col, []).extend(rs)

        health_label = _text_rects('HEALTH', 312, 24, pixel=4, gap=1)
        armor_label = _text_rects('ARMOR', 664, 24, pixel=4, gap=1)
        arms_label = _text_rects('ARMS', 442, 100, pixel=2, gap=0)

        # ARMS mini-panel: 2x3 slot grid (2,3 / 4,5 / 6,7), slot 2 highlighted yellow
        arms_content: dict[int, list[Rect]] = {}
        slot_cols = (428, 444)
        slot_rows = (72, 48, 24)  # top, middle, bottom y0
        slots = [
            (2, slot_cols[0], slot_rows[0]), (3, slot_cols[1], slot_rows[0]),
            (4, slot_cols[0], slot_rows[1]), (5, slot_cols[1], slot_rows[1]),
            (6, slot_cols[0], slot_rows[2]), (7, slot_cols[1], slot_rows[2]),
        ]
        for num, bx, by in slots:
            arms_content.setdefault(C_BLACK, []).append((bx + 1, by + 1, bx + 11, by + 19))
            col = C_YELLOW if num == 2 else C_STEEL_DARK
            arms_content.setdefault(col, []).extend([
                (bx, by + 19, bx + 12, by + 20),
                (bx, by, bx + 12, by + 1),
                (bx, by + 1, bx + 1, by + 19),
                (bx + 11, by + 1, bx + 12, by + 19),
            ])
            arms_content.setdefault(col, []).extend(
                _text_rects(str(num), bx + 6, by + 5, pixel=2, gap=0)
            )
        arms_content.setdefault(C_GRAY_LIGHT, []).extend(arms_label)

        def digit_layers(
            text: str, cx: int, y0: int, fill_col: int, shadow_col: int
        ) -> tuple[dict[int, list[Rect]], list[Rect]]:
            fill = _text_rects(text, cx, y0, pixel=8, gap=1, gap_px=4)
            out: dict[int, list[Rect]] = {}
            out.setdefault(C_BLACK, []).extend(_shift_rects(fill, 4, -4))
            out.setdefault(shadow_col, []).extend(_shift_rects(fill, 2, -2))
            out.setdefault(fill_col, []).extend(fill)
            return out, fill

        def hp_content(hp_val: int, reaction: str) -> tuple[dict[int, list[Rect]], list[Rect]]:
            content: dict[int, list[Rect]] = {}
            for col, rs in arms_content.items():
                content.setdefault(col, []).extend(rs)
            content.setdefault(C_GRAY_LIGHT, []).extend(health_label)
            content.setdefault(C_GRAY_LIGHT, []).extend(armor_label)
            h_digits, h_fill = digit_layers(f'{hp_val * 10}%', 312, 48, C_RED, C_CRIMSON)
            a_digits, a_fill = digit_layers('0%', 664, 48, C_RED, C_CRIMSON)
            for col, rs in h_digits.items():
                content.setdefault(col, []).extend(rs)
            for col, rs in a_digits.items():
                content.setdefault(col, []).extend(rs)
            face_cr = _sprite_grid_rects(_face_rows(reaction, hp_val), _FACE_CMAP, 512, 24, 5)
            for col, rs in face_cr.items():
                content.setdefault(col, []).extend(rs)
            return content, h_fill + a_fill

        # Compact monochrome fallback for the HUD band (xMin <= -1000, yMin <= 32)
        hud_fb_base = [
            (0, 0, 24, 128),
            (212, 8, 412, 116),
            (420, 8, 464, 116),
            (468, 6, 556, 122),
            (568, 8, 760, 116),
            (477, 24, 547, 104),
        ]

        # Normal alive HP + foreground pistol (ready / fire / cool) + gaze reactions
        pistol_phase = {'ready': 'ready', 'ready_l': 'ready', 'ready_r': 'ready',
                        'fire': 'fire', 'cool': 'cool'}
        for hp_val in range(1, world_mod.MAX_HP + 1):
            for phase in ('ready', 'ready_l', 'ready_r', 'fire', 'cool'):
                content, digit_fill = hp_content(hp_val, phase)
                p_px = 13
                p_rows = pistol_art[pistol_phase[phase]]
                p_cr = _sprite_grid_rects(p_rows, _SPRITE_CMAP, VIEW_W // 2, VIEW_Y0, p_px)
                fb = list(hud_fb_base) + list(digit_fill) + [r for rs in p_cr.values() for r in rs]
                ov_name = f'ov_hp_{hp_val}_{phase}'
                self._register_overlay_layers(
                    ov_name,
                    [
                        (hud_base, base_order),
                        (hud_hl, [C_STEEL_DARK]),
                        (content, content_order),
                        (p_cr, pistol_order),
                    ],
                    fallback_rects=fb,
                )
                self.hp_overlays[ov_name] = ov_name

        # DEAD banner (hp_0): STFDEAD0 face + translucent crimson tint + bold "DEAD" banner
        dead_content, dead_digit_fill = hp_content(0, 'dead')
        dead_box_outer = [(212, 276, 812, 492)]
        dead_box_inner = [(228, 292, 796, 476)]
        dead_text = _text_rects('DEAD', VIEW_W // 2, 334, pixel=20, gap=2)
        dead_banner_cr = {
            C_TINT_DEAD: [(0, VIEW_Y0, VIEW_W, VIEW_Y1)],
            C_BLACK: dead_box_outer,
            C_CRIMSON: dead_box_inner,
            C_WHITE: dead_text,
        }
        dead_banner_ord = [C_TINT_DEAD, C_BLACK, C_CRIMSON, C_WHITE]
        dead_fb = list(hud_fb_base) + list(dead_digit_fill) + list(dead_text)
        self._register_overlay_layers(
            'ov_hp_0_dead',
            [
                (hud_base, base_order),
                (hud_hl, [C_STEEL_DARK]),
                (dead_content, content_order),
                (dead_banner_cr, dead_banner_ord),
            ],
            fallback_rects=dead_fb,
        )
        self.hp_overlays['ov_hp_0_dead'] = 'ov_hp_0_dead'

        # VICTORY HUD (c_win): STFEVL0 evil grin + bottom HUD only.
        # The full-viewport results screen (tint + panel + stats) is drawn by
        # the separate ov_win_stats_i{I}_k{K} overlay in the Pk slot.
        for hp_val in range(1, world_mod.MAX_HP + 1):
            content, digit_fill = hp_content(hp_val, 'win')
            win_fb = list(hud_fb_base) + list(digit_fill)
            ov_name = f'ov_hp_{hp_val}_win'
            self._register_overlay_layers(
                ov_name,
                [
                    (hud_base, base_order),
                    (hud_hl, [C_STEEL_DARK]),
                    (content, content_order),
                ],
                fallback_rects=win_fb,
            )
            self.hp_overlays[ov_name] = ov_name

    # --- DOOM-style intermission / results screen (24 stat combos) ---

    def _build_win_results(self) -> None:
        """Build ov_win_stats_i{items}_k{kills} for items in 0..3, kills in 0..5.

        Viewport bounds are x in [0, 1024], y in [128, 640]; the bottom HUD band
        y in [0, 128] stays completely clear so STBAR + Doomguy's grin remain visible.
        """
        tint_rect = (0, VIEW_Y0, VIEW_W, VIEW_Y1)
        outer_rect = (76, 164, 948, 604)
        black_rect = (88, 176, 936, 592)
        inner_rect = (96, 184, 928, 584)
        # Beveled gold frame highlights (top/left) and shadows (bottom/right)
        bevel_hi = [
            (76, 596, 948, 604),
            (76, 172, 84, 596),
        ]
        bevel_lo = [
            (76, 164, 948, 172),
            (940, 172, 948, 596),
        ]
        divider = [(160, 446, 864, 452)]

        # Header text
        hangar = _text_rects('HANGAR', VIEW_W // 2, 514, pixel=10, gap=1)
        finished = _text_rects('FINISHED', VIEW_W // 2, 470, pixel=5, gap=1)

        # Stat labels (left-aligned at x=160) and values (right-aligned at x=864)
        label_x = 160
        value_x = 864
        row_specs = (
            ('KILLS', 396),
            ('ITEMS', 344),
            ('SECRETS', 292),
            ('TIME', 240),
        )
        label_rects: list[Rect] = []
        for text, y0 in row_specs:
            w_txt = _text_width(text, pixel=6, gap=1)
            label_rects.extend(_text_rects(text, label_x + w_txt // 2, y0, pixel=6, gap=1))

        # Monochrome fallback frame: thin panel border outline + divider
        # (no translucent tint rects, no solid viewport fill)
        panel_fb = [
            (76, 596, 948, 604),
            (76, 164, 948, 172),
            (76, 172, 84, 596),
            (940, 172, 948, 596),
            (88, 176, 936, 184),
            (88, 584, 936, 592),
            (88, 184, 96, 584),
            (928, 184, 936, 584),
        ] + divider

        panel_base_cr: dict[int, list[Rect]] = {
            C_YELLOW: [outer_rect],
            C_ORANGE: bevel_lo,
            C_WHITE: bevel_hi,
            C_BLACK: [black_rect],
        }
        panel_base_order = [C_YELLOW, C_ORANGE, C_WHITE, C_BLACK]

        header_cr: dict[int, list[Rect]] = {
            C_BLACK: _shift_rects(hangar, 4, -4) + _shift_rects(finished, 2, -2),
            C_YELLOW: hangar,
            C_WHITE: finished,
        }
        header_order = [C_BLACK, C_YELLOW, C_WHITE]

        for items_count in range(4):
            items_pct = items_count * 100 // 3
            items_str = f'{items_pct}%'
            items_rects = _text_rects(
                items_str,
                value_x - _text_width(items_str, pixel=6, gap=1) // 2,
                344,
                pixel=6,
                gap=1,
            )
            for kills_count in range(6):
                kills_pct = kills_count * 100 // 5
                kills_str = f'{kills_pct}%'
                kills_rects = _text_rects(
                    kills_str,
                    value_x - _text_width(kills_str, pixel=6, gap=1) // 2,
                    396,
                    pixel=6,
                    gap=1,
                )
                value_rects = kills_rects + items_rects
                content_cr: dict[int, list[Rect]] = {
                    C_BLACK: _shift_rects(value_rects, 3, -3) + _shift_rects(label_rects, 3, -3),
                    C_YELLOW: value_rects + divider,
                    C_GRAY_LIGHT: label_rects,
                }
                content_order = [C_BLACK, C_YELLOW, C_GRAY_LIGHT]
                fb = (
                    list(panel_fb)
                    + list(hangar)
                    + list(finished)
                    + list(label_rects)
                    + list(value_rects)
                )
                ov_name = f'ov_win_stats_i{items_count}_k{kills_count}'
                self._register_overlay_layers(
                    ov_name,
                    [
                        ({C_TINT_WIN: [tint_rect]}, [C_TINT_WIN]),
                        (panel_base_cr, panel_base_order),
                        ({C_TINT_WIN: [inner_rect]}, [C_TINT_WIN]),
                        (header_cr, header_order),
                        (content_cr, content_order),
                    ],
                    fallback_rects=fb,
                )
                self.win_stat_overlays[(items_count, kills_count)] = ov_name

    def _build_time_overlays(self) -> None:
        """Build ov_time_{sec} zero-advance M:SS overlays for the TIME row.

        Elapsed time counts command inputs (DOOM 35 Hz tics) from the simulation
        timer lanes; the results screen draws this overlay in the final TimerSec
        slot at the same y/centering/colors as the other stat values.
        """
        value_x = 864
        y0 = 240
        pixel = 6
        gap = 1
        step = 5 * pixel + gap * pixel
        total_w = _text_width('0:00', pixel=pixel, gap=gap)
        ox = value_x - total_w // 2

        def char_rects(pos: int, ch: str) -> list[Rect]:
            cx = ox + pos * step + (5 * pixel) // 2
            return _text_rects(ch, cx, y0, pixel=pixel, gap=gap)

        fill_cache: dict[tuple[int, str], str] = {}
        shadow_cache: dict[tuple[int, str], str] = {}
        for sec in range(world_mod.MAX_TIME_SECONDS + 1):
            text = f'{sec // 60}:{sec % 60:02d}'
            fb_rects: list[Rect] = []
            shadow_layers: list[str] = []
            fill_layers: list[str] = []
            for pos, ch in enumerate(text):
                key = (pos, ch)
                rs = char_rects(pos, ch)
                fb_rects.extend(rs)
                if key not in fill_cache:
                    fill_cache[key] = self._get_layer(
                        _shift_rects(rs, -VIEW_W), 'ly_time'
                    )
                fill_layers.append(fill_cache[key])
                if key not in shadow_cache:
                    shadow_cache[key] = self._get_layer(
                        _shift_rects(rs, 3 - VIEW_W, -3), 'ly_time_sh'
                    )
                shadow_layers.append(shadow_cache[key])
            name = f'ov_time_{sec}'
            self._add_glyph(
                name,
                _glyph_from_rects(_shift_rects(fb_rects, -VIEW_W)),
                advance=0,
            )
            self.colr[name] = (
                [(g, C_BLACK) for g in shadow_layers]
                + [(g, C_YELLOW) for g in fill_layers]
            )
            self.time_overlays[sec] = name
