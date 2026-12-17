"""
Fully generated (code-only) maze race — no stock footage, no real photos, no
LLM script. 6-9 square "racer" icons with faces are dropped into a
procedurally generated top-down labyrinth and steer themselves toward the
finish using a baked flood-fill distance field, bumping off walls and each
other under real pymunk physics (no gravity — motion comes from a continuous
steering force toward the next waypoint, plus small per-racer jitter/mistake
chance so identical mazes never play out the same way twice). First racer to
reach the finish zone wins. Video frames, the live "K/N finished" counter,
bump flashes and impact sound effects are all synthesized from the physics
log, so a race is fully reproducible from its `seed`.
"""
import colorsys
import hashlib
import math
import os
import random
from collections import deque
from functools import lru_cache

import numpy as np
import pymunk
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from video_motion import ImpactRecorder, VideoMotion, VICTORY_SECONDS, victory_tile

# --- Racer roster -----------------------------------------------------
# "weight" is a mild mass/pushiness trait (heavier racers shrug off bumps and
# shove lighter ones around a bit more) and "confusion" is the per-decision
# chance a racer ignores the shortest-path signal and takes a different open
# passage anyway — together they give otherwise-identical maze runs some
# personality without any combat/attack mechanic.
RACER_POOL = [
    {"name": "Blacky", "color": (40, 40, 46), "weight": 1.05, "confusion": 0.08},
    {"name": "Sunny", "color": (250, 205, 45), "weight": 0.92, "confusion": 0.10},
    {"name": "Cocoa", "color": (122, 82, 48), "weight": 1.10, "confusion": 0.07},
    {"name": "Pine", "color": (35, 112, 72), "weight": 1.00, "confusion": 0.09},
    {"name": "Tango", "color": (235, 120, 35), "weight": 0.95, "confusion": 0.12},
    {"name": "Ghost", "color": (218, 218, 224), "weight": 0.88, "confusion": 0.11},
    {"name": "Sky", "color": (55, 140, 225), "weight": 1.00, "confusion": 0.09},
    {"name": "Rosy", "color": (232, 72, 150), "weight": 0.90, "confusion": 0.13},
    {"name": "Cherry", "color": (216, 46, 56), "weight": 1.02, "confusion": 0.08},
    {"name": "Minty", "color": (70, 210, 172), "weight": 0.94, "confusion": 0.10},
    {"name": "Grape", "color": (142, 82, 202), "weight": 0.98, "confusion": 0.11},
    {"name": "Coral", "color": (255, 132, 112), "weight": 0.90, "confusion": 0.14},
    {"name": "Lime", "color": (172, 220, 52), "weight": 0.93, "confusion": 0.12},
    {"name": "Slate", "color": (102, 112, 132), "weight": 1.12, "confusion": 0.06},
    {"name": "Amber", "color": (236, 166, 42), "weight": 0.96, "confusion": 0.10},
    {"name": "Ruby", "color": (190, 32, 72), "weight": 1.08, "confusion": 0.07},
]

# Full 2-8 range (was a narrow 6-9 window) — smaller races are punchier/
# easier to follow, larger ones are more chaotic; weights skew toward the
# middle so most uploads land in the readable 4-6 range with 2/3 and 7/8 as
# real but less frequent variety, mirroring weapon-ball-bot's
# N_FIGHTERS_WEIGHTS skew pattern.
N_RACERS_WEIGHTS = {2: 6, 3: 10, 4: 16, 5: 20, 6: 20, 7: 16, 8: 12}


def _det_jitter(n):
    """Deterministic pseudo-random float in [0, 1) from an integer — cheap
    per-frame shake-direction jitter with no RNG object to thread through."""
    x = math.sin(n * 12.9898) * 43758.5453
    return x - math.floor(x)


def _color_dist(c1, c2):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))


def _boost_color_contrast(racers, rng):
    """Nudge any racer's color that's too close to an already-placed one in
    this race so every racer stays visually distinguishable at a glance,
    same idea as weapon-ball's fighter-color spacing pass."""
    used = []
    for r in racers:
        color = r["color"]
        tries = 0
        while any(_color_dist(color, u) < 55 for u in used) and tries < 6:
            h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in color))
            h = (h + 0.15 + tries * 0.06) % 1.0
            s = max(s, 0.45)
            rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
            color = (int(rr * 255), int(gg * 255), int(bb * 255))
            tries += 1
        r["color"] = color
        used.append(color)


# --- Fonts ---------------------------------------------------------------

_FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_FONT_CANDIDATES = [
    os.path.join(_FONTS_DIR, "Anton-Regular.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
]


@lru_cache(maxsize=128)
def get_font(size):
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


# --- Maze generation -------------------------------------------------------

def generate_maze(cols, rows, rng):
    """Randomized DFS (recursive backtracker), iterative to avoid recursion
    limits on tall mazes. Returns two boolean grids: open_right[r][c] (True =
    passage between cell (r,c) and (r,c+1)) and open_down[r][c] (True =
    passage between (r,c) and (r+1,c))."""
    open_right = [[False] * (cols - 1) for _ in range(rows)]
    open_down = [[False] * cols for _ in range(rows - 1)]
    visited = [[False] * cols for _ in range(rows)]
    start = (0, rng.randrange(cols))
    stack = [start]
    visited[start[0]][start[1]] = True
    while stack:
        r, c = stack[-1]
        neighbors = []
        if c > 0 and not visited[r][c - 1]:
            neighbors.append(("L", r, c - 1))
        if c < cols - 1 and not visited[r][c + 1]:
            neighbors.append(("R", r, c + 1))
        if r > 0 and not visited[r - 1][c]:
            neighbors.append(("U", r - 1, c))
        if r < rows - 1 and not visited[r + 1][c]:
            neighbors.append(("D", r + 1, c))
        if not neighbors:
            stack.pop()
            continue
        direction, nr, nc = neighbors[rng.randrange(len(neighbors))]
        visited[nr][nc] = True
        if direction == "L":
            open_right[r][c - 1] = True
        elif direction == "R":
            open_right[r][c] = True
        elif direction == "U":
            open_down[r - 1][c] = True
        else:
            open_down[r][c] = True
        stack.append((nr, nc))
    return open_right, open_down


def add_loops(open_right, open_down, cols, rows, rng, p=0.12):
    """Opens a few extra passages on top of the spanning tree so the maze has
    genuine alternate routes/loops — a single-path maze has no suspense
    about who finds the way first."""
    for r in range(rows):
        for c in range(cols - 1):
            if not open_right[r][c] and rng.random() < p:
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            if not open_down[r][c] and rng.random() < p:
                open_down[r][c] = True


def carve_rooms(open_right, open_down, cols, rows, rng, room_count=None, min_size=2, max_size=3):
    """Merges a handful of small cell clusters into fully-open 'rooms' on top
    of the corridor maze — real maze-race videos aren't uniformly one-wide
    corridors everywhere, they alternate tight passages with open areas
    where the pack can spread out, jostle, and bump past each other (which
    also gives the racer-vs-racer collision physics actual room to read on
    screen). Mutates open_right/open_down in place; every other function
    that follows (BFS, wall-segment building, drawing, pathfinding) just
    sees a maze with a few extra open passages, no special-casing needed."""
    if room_count is None:
        room_count = max(2, (cols * rows) // 45)
    for _ in range(room_count):
        rw = rng.randint(min_size, max_size)
        rh = rng.randint(min_size, max_size)
        if cols <= rw or rows <= rh:
            continue
        c0 = rng.randint(0, cols - rw - 1) if cols - rw - 1 > 0 else 0
        r0 = rng.randint(0, rows - rh - 1) if rows - rh - 1 > 0 else 0
        for r in range(r0, r0 + rh):
            for c in range(c0, c0 + rw - 1):
                open_right[r][c] = True
        for r in range(r0, r0 + rh - 1):
            for c in range(c0, c0 + rw):
                open_down[r][c] = True


def bfs_distance_field(open_right, open_down, cols, rows, finish_cell):
    dist = [[None] * cols for _ in range(rows)]
    fr, fc = finish_cell
    dist[fr][fc] = 0
    q = deque([finish_cell])
    while q:
        r, c = q.popleft()
        d = dist[r][c]
        if c > 0 and open_right[r][c - 1] and dist[r][c - 1] is None:
            dist[r][c - 1] = d + 1
            q.append((r, c - 1))
        if c < cols - 1 and open_right[r][c] and dist[r][c + 1] is None:
            dist[r][c + 1] = d + 1
            q.append((r, c + 1))
        if r > 0 and open_down[r - 1][c] and dist[r - 1][c] is None:
            dist[r - 1][c] = d + 1
            q.append((r - 1, c))
        if r < rows - 1 and open_down[r][c] and dist[r + 1][c] is None:
            dist[r + 1][c] = d + 1
            q.append((r + 1, c))
    return dist


SPAWN_ROWS = 2  # how many top rows racers can spawn across for larger n_racers


def _maze_symmetric(cols, rows, rng):
    """Independently generates a spanning tree on the LEFT half, mirrors it
    onto the right half, then stitches the two halves together with a
    handful of explicit seam connectors down the middle — provably fully
    connected (each half is its own spanning tree; any single seam
    connector bridges the two), and reads as a genuinely left-right
    symmetric layout rather than just a recolor of the classic maze."""
    half = max(2, cols // 2)
    l_right, l_down = generate_maze(half, rows, rng)
    open_right = [[False] * (cols - 1) for _ in range(rows)]
    open_down = [[False] * cols for _ in range(rows - 1)]
    for r in range(rows):
        for c in range(half - 1):
            open_right[r][c] = l_right[r][c]
            mc = cols - 1 - c
            if mc - 1 >= 0:
                open_right[r][mc - 1] = l_right[r][c]
    for r in range(rows - 1):
        for c in range(half):
            open_down[r][c] = l_down[r][c]
            mc = cols - 1 - c
            if 0 <= mc < cols:
                open_down[r][mc] = l_down[r][c]
    seam_c = half - 1
    if cols % 2:
        # The unmirrored middle column needs its own connected spine and
        # bridges to BOTH halves. Previously odd-width tournament arenas
        # left the entire right half disconnected from the finish.
        for r in range(rows - 1):
            open_down[r][half] = True
    if seam_c < cols - 1:
        for r in range(0, rows, max(2, rows // 5)):
            open_right[r][seam_c] = True
            if cols % 2:
                open_right[r][half] = True
    return open_right, open_down


def _bias_spiral(open_right, open_down, cols, rows, rng):
    cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
    max_r = math.hypot(cx, cy) or 1.0
    turns = rng.uniform(2.0, 3.0)
    band = 0.07

    def _on_band(x, y):
        dx, dy = x - cx, y - cy
        ang = (math.atan2(dy, dx) + math.pi) / (2 * math.pi)
        rad = math.hypot(dx, dy) / max_r
        spiral = (ang + rad * turns) % 1.0
        return min(spiral, 1.0 - spiral) < band

    for r in range(rows):
        for c in range(cols - 1):
            if _on_band(c + 1.0, r + 0.5):
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            if _on_band(c + 0.5, r + 1.0):
                open_down[r][c] = True


def _bias_radial(open_right, open_down, cols, rows, rng):
    cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
    n_spokes = rng.randint(6, 9)
    spoke_offset = rng.uniform(0, math.pi)
    ring_gaps = sorted(rng.uniform(0.25, 0.9) for _ in range(2))
    max_r = math.hypot(cx, cy) or 1.0

    def _near_spoke(x, y):
        ang = math.atan2(y - cy, x - cx) + spoke_offset
        frac = (ang / (2 * math.pi / n_spokes)) % 1.0
        return min(frac, 1.0 - frac) < 0.12

    def _near_ring(x, y):
        rad = math.hypot(x - cx, y - cy) / max_r
        return any(abs(rad - g) < 0.05 for g in ring_gaps)

    for r in range(rows):
        for c in range(cols - 1):
            x, y = c + 1.0, r + 0.5
            if _near_spoke(x, y) or _near_ring(x, y):
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            x, y = c + 0.5, r + 1.0
            if _near_spoke(x, y) or _near_ring(x, y):
                open_down[r][c] = True


def _bias_double_helix(open_right, open_down, cols, rows, rng):
    amp = cols * 0.28
    period = rows / rng.uniform(2.2, 3.4)
    phase2 = math.pi
    width = 0.85

    def _near(x, r, phase):
        center = cols / 2.0 + amp * math.sin(2 * math.pi * r / period + phase)
        return abs(x - center) < width

    for r in range(rows):
        for c in range(cols - 1):
            x = c + 1.0
            if _near(x, r, 0.0) or _near(x, r, phase2):
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            x = c + 0.5
            if _near(x, r, 0.0) or _near(x, r, phase2):
                open_down[r][c] = True


def _bias_spine_branches(open_right, open_down, cols, rows, rng):
    spine_c = rng.randrange(cols)
    for r in range(rows - 1):
        open_down[r][spine_c] = True
    r = 0
    while r < rows:
        side = rng.choice([-1, 1])
        length = rng.randint(1, min(3, max(1, cols - 1)))
        c = spine_c
        for _ in range(length):
            nc = c + side
            if not (0 <= nc < cols):
                break
            if side > 0:
                open_right[r][c] = True
            else:
                open_right[r][nc] = True
            c = nc
        r += rng.randint(1, 3)


def _bias_terraces(open_right, open_down, cols, rows, rng):
    for r in range(rows):
        for c in range(cols - 1):
            if rng.random() < 0.65:
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            if rng.random() < 0.16:
                open_down[r][c] = True


def _bias_scatter_pillars(open_right, open_down, cols, rows, rng):
    for r in range(rows):
        for c in range(cols - 1):
            if rng.random() < 0.80:
                open_right[r][c] = True
    for r in range(rows - 1):
        for c in range(cols):
            if rng.random() < 0.80:
                open_down[r][c] = True


MAZE_STRUCTURE_KINDS = [
    "classic", "sparse_labyrinth", "open_rooms", "spiral", "radial",
    "double_helix", "spine_branches", "terraces", "scatter_pillars", "symmetric",
    "aurora_loops", "pulse_grid",
]

MAZE_ARENA_NAMES = {
    "classic": "Classic Circuit", "sparse_labyrinth": "Deep Labyrinth",
    "open_rooms": "Open Chambers", "spiral": "Spiral Passage",
    "radial": "Radial Junction", "double_helix": "Double Helix",
    "spine_branches": "Branch Run", "terraces": "Terrace Steps",
    "scatter_pillars": "Pillar Park", "symmetric": "Mirror Maze",
    "aurora_loops": "Aurora Loops", "pulse_grid": "Pulse Grid",
}


# Reference (Square Race: Color Clash) boards read as one big open room —
# racers clash, collide and bounce across a mostly-open floor with sparse
# obstacles, not a tightly-branching 1-wide-corridor labyrinth. Weighted so
# the open/wide kinds dominate (also a nice side effect: wide corridors are
# far less prone to the multi-racer chokepoint deadlocks a true labyrinth
# invites), while the tighter/artsier kinds still show up occasionally for
# variety across many uploads instead of every board looking identical.
MAZE_STRUCTURE_WEIGHTS = {
    "open_rooms": 30, "classic": 20, "scatter_pillars": 15, "terraces": 15,
    "spine_branches": 5, "spiral": 4, "radial": 4, "double_helix": 3,
    "symmetric": 2, "sparse_labyrinth": 2,
    "aurora_loops": 10, "pulse_grid": 10,
}


def pick_maze_structure(seed):
    struct_rng = random.Random(hashlib.sha256((str(seed) + "structure").encode()).hexdigest())
    kinds = list(MAZE_STRUCTURE_WEIGHTS.keys())
    weights = list(MAZE_STRUCTURE_WEIGHTS.values())
    return struct_rng.choices(kinds, weights=weights, k=1)[0]


def generate_structured_maze(kind, cols, rows, rng, n_racers=6):
    """Returns (open_right, open_down) for the given MAZE_STRUCTURE_KINDS
    entry. The loop/grid/symmetric kinds build connected lanes directly;
    all other kinds start from the same guaranteed-
    connected spanning tree (generate_maze) and OR-merges in a kind-specific
    extra-opening pattern on top — OR-ing can only ever ADD passages, so
    full connectivity from any cell to the finish is preserved by
    construction no matter how aggressive the pattern is."""
    if kind == "symmetric":
        return _maze_symmetric(cols, rows, rng)

    if kind in ("aurora_loops", "pulse_grid"):
        # Connected two-cell lanes and full-width bridges, shared with web.
        right = [[True] * (cols - 1) for _ in range(rows)]
        down = [[True] * cols for _ in range(rows - 1)]
        reverse = rng.randrange(2)
        if kind == "aurora_loops":
            for band in range(0, rows - 2, 4):
                for col in range(1, cols - 1):
                    down[band + 1][col] = False
                if band + 3 < rows - 2:
                    to_right = (band // 4 + reverse) % 2
                    down[band + 3] = [col >= cols - 2 if to_right else col < 2 for col in range(cols)]
        else:
            for row in range(2, rows - 2):
                right[row] = [col % 2 == 0 for col in range(cols - 1)]
            for row in range(2, rows - 2, 4):
                right[row] = [True] * (cols - 1)
                right[row + 1] = [True] * (cols - 1)
                to_right = (row // 4 + reverse) % 2
                down[row] = [col >= cols // 2 if to_right else col < cols // 2 for col in range(cols)]
        return right, down

    open_right, open_down = generate_maze(cols, rows, rng)
    room_scale = max(0, n_racers - 5)

    if kind == "classic":
        add_loops(open_right, open_down, cols, rows, rng, p=0.12)
        carve_rooms(open_right, open_down, cols, rows, rng,
                    room_count=max(2, (cols * rows) // 45) + room_scale)
    elif kind == "sparse_labyrinth":
        add_loops(open_right, open_down, cols, rows, rng, p=0.02)
    elif kind == "open_rooms":
        # The reference's own dominant look: one big mostly-open board
        # rather than a branching corridor network — pushed wider/roomier
        # than before (p 0.55->0.72, bigger/denser rooms) now that this is
        # the primary structure kind instead of one of ten equally-likely
        # options.
        add_loops(open_right, open_down, cols, rows, rng, p=0.72)
        carve_rooms(open_right, open_down, cols, rows, rng,
                    room_count=max(5, (cols * rows) // 18) + room_scale, max_size=5)
    elif kind == "spiral":
        _bias_spiral(open_right, open_down, cols, rows, rng)
    elif kind == "radial":
        _bias_radial(open_right, open_down, cols, rows, rng)
    elif kind == "double_helix":
        _bias_double_helix(open_right, open_down, cols, rows, rng)
    elif kind == "spine_branches":
        _bias_spine_branches(open_right, open_down, cols, rows, rng)
        add_loops(open_right, open_down, cols, rows, rng, p=0.05)
    elif kind == "terraces":
        _bias_terraces(open_right, open_down, cols, rows, rng)
    elif kind == "scatter_pillars":
        _bias_scatter_pillars(open_right, open_down, cols, rows, rng)

    if room_scale > 0 and kind not in ("classic", "open_rooms"):
        # Larger races (more racers) get a little extra room-carving on ANY
        # structure so bunching near a chokepoint has somewhere to resolve
        # instead of turning into an unreadable pileup.
        carve_rooms(open_right, open_down, cols, rows, rng, room_count=room_scale)

    return open_right, open_down


def open_neighbors(r, c, open_right, open_down, cols, rows):
    out = []
    if c > 0 and open_right[r][c - 1]:
        out.append((r, c - 1))
    if c < cols - 1 and open_right[r][c]:
        out.append((r, c + 1))
    if r > 0 and open_down[r - 1][c]:
        out.append((r - 1, c))
    if r < rows - 1 and open_down[r][c]:
        out.append((r + 1, c))
    return out


def finish_routes(open_right, open_down, cols, rows, finish_cell, n_racers):
    """Keep spawn-to-finish detours within a playable arena length.

    Connectivity alone is insufficient: a 32-row tournament maze could
    require 150 cell crossings, longer than its entire heat. Open a small
    number of real wall passages until every spawn has a route no longer
    than twice the arena height (or its width-plus-height for wide boards).
    Prefer shortcuts that retain as much of the maze's route as possible.
    Rendering and physics both consume these same modified grids.
    """
    limit = max(rows * 2, rows + cols)
    spawn_rows = min(rows, max(2, math.ceil(n_racers / cols)))
    starts = [(r, c) for r in range(spawn_rows) for c in range(cols)]
    while True:
        distances = bfs_distance_field(open_right, open_down, cols, rows, finish_cell)
        start = max(starts, key=lambda p: distances[p[0]][p[1]])
        current = distances[start[0]][start[1]]
        if current <= limit:
            return distances
        from_start = bfs_distance_field(open_right, open_down, cols, rows, start)
        shortcuts = []
        for r in range(rows):
            for c in range(cols):
                for nr, nc, grid in ((r, c+1, open_right), (r+1, c, open_down)):
                    if nr >= rows or nc >= cols or grid[r][c]:
                        continue
                    length = min(from_start[r][c] + 1 + distances[nr][nc],
                                 from_start[nr][nc] + 1 + distances[r][c])
                    if length < current:
                        score = (0, limit-length) if length <= limit else (1, length)
                        shortcuts.append((score, r, c, grid))
        if not shortcuts:
            raise ValueError("Maze has no passage that can shorten its finish route")
        _, r, c, grid = min(shortcuts, key=lambda item: item[0])
        grid[r][c] = True


def balanced_spawn_cells(distances, cols, rows, n_racers, seed):
    """Choose a compact band of similar route lengths, then draw positions.

    Roster order must not reserve the easiest starting lane. A separate RNG
    makes this draw reproducible without changing racer identity or traits.
    """
    spawn_rows = min(rows, max(2, math.ceil(n_racers / cols)))
    cells = [(r, c) for r in range(spawn_rows) for c in range(cols)]
    cells.sort(key=lambda p: (distances[p[0]][p[1]], p[0], p[1]))
    groups = [cells[i:i+n_racers] for i in range(len(cells)-n_racers+1)]
    selected = min(groups, key=lambda group: (
        distances[group[-1][0]][group[-1][1]] - distances[group[0][0]][group[0][1]],
        sum(p[0] for p in group)))
    random.Random(f'{seed}:starting-grid').shuffle(selected)
    return selected


class StormEscapeRoutes:
    """Shortest routes to any safe cell, recomputed as the storm advances."""
    def __init__(self, geo, open_right, open_down):
        self.geo = geo
        self.right, self.down = open_right, open_down
        self.fields = {}

    def distances(self, safe_y):
        g = self.geo
        first_row = min(g.rows-1, max(0, math.ceil((safe_y-g.top_border)/g.cell-.5)))
        if first_row not in self.fields:
            field = [[None]*g.cols for _ in range(g.rows)]
            queue = deque()
            for r in range(first_row,g.rows):
                for c in range(g.cols):
                    field[r][c] = 0
                    queue.append((r,c))
            while queue:
                r,c = queue.popleft()
                for nr,nc in open_neighbors(r,c,self.right,self.down,g.cols,g.rows):
                    if field[nr][nc] is None:
                        field[nr][nc] = field[r][c]+1
                        queue.append((nr,nc))
            self.fields[first_row] = field
        return self.fields[first_row]

    def waypoint(self, cell, position, top_y, velocity, finish_distances):
        g = self.geo
        # A small head start keeps a newly reached cell safe while turning.
        safe_y = top_y + g.racer_radius + max(0,velocity)*.35
        field = self.distances(safe_y)
        r,c = cell
        if field[r][c] == 0 and position[1] < safe_y:
            return g.cell_center(r,c)
        choices = open_neighbors(r,c,self.right,self.down,g.cols,g.rows)
        if not choices:
            return g.cell_center(r,c)
        choice = min(choices,key=lambda p:(field[p[0]][p[1]],finish_distances[p[0]][p[1]]))
        if field[r][c] == 0 and field[choice[0]][choice[1]] > 0:
            return g.cell_center(r,c)
        return g.cell_center(*choice)


# --- Themes ------------------------------------------------------------
# Purely code-generated (flat floor/wall colors + checkerboard border tint +
# drifting ambient particles), picked from a hash of the race seed.

def _brighten(rgb, val_floor=0.62, val_span=0.30, sat_target=0.42):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    v = min(0.95, val_floor + v * val_span)
    s = min(1.0, max(0.18, sat_target * (0.5 + s)))
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (int(r * 255), int(g * 255), int(b * 255))


MAZE_THEMES = [
    {"name": "Mint Maze", "floor": (206, 240, 218), "wall": (28, 96, 92), "border_a": (24, 84, 80), "border_b": (206, 240, 218), "particle": (30, 140, 120), "accent": (255, 210, 60)},
    {"name": "Neon Grid", "floor": (24, 14, 40), "wall": (210, 60, 230), "border_a": (40, 20, 60), "border_b": (210, 60, 230), "particle": (255, 90, 220), "accent": (60, 255, 220)},
    {"name": "Candy Corridor", "floor": (255, 232, 240), "wall": (230, 90, 150), "border_a": (255, 210, 225), "border_b": (230, 90, 150), "particle": (255, 150, 190), "accent": (110, 200, 255)},
    {"name": "Ice Labyrinth", "floor": (224, 244, 255), "wall": (80, 160, 210), "border_a": (200, 232, 250), "border_b": (80, 160, 210), "particle": (190, 230, 255), "accent": (255, 210, 90)},
    {"name": "Desert Maze", "floor": (244, 224, 176), "wall": (150, 100, 55), "border_a": (230, 196, 140), "border_b": (150, 100, 55), "particle": (255, 220, 150), "accent": (60, 140, 210)},
    {"name": "Space Station", "floor": (18, 20, 30), "wall": (120, 140, 210), "border_a": (30, 32, 48), "border_b": (120, 140, 210), "particle": (200, 205, 255), "accent": (255, 190, 60)},
    {"name": "Toxic Sewer", "floor": (30, 42, 16), "wall": (150, 230, 40), "border_a": (24, 34, 12), "border_b": (150, 230, 40), "particle": (180, 255, 70), "accent": (255, 120, 60)},
    {"name": "Volcanic Tunnels", "floor": (48, 22, 16), "wall": (230, 100, 40), "border_a": (32, 14, 10), "border_b": (230, 100, 40), "particle": (255, 150, 60), "accent": (255, 230, 120)},
    {"name": "Coral Maze", "floor": (214, 246, 240), "wall": (60, 190, 178), "border_a": (180, 232, 224), "border_b": (60, 190, 178), "particle": (255, 140, 170), "accent": (255, 210, 90)},
    {"name": "Golden Vault", "floor": (60, 46, 16), "wall": (232, 188, 70), "border_a": (40, 30, 10), "border_b": (232, 188, 70), "particle": (255, 224, 140), "accent": (110, 200, 255)},
    {"name": "Storm Circuit", "floor": (206, 214, 226), "wall": (72, 88, 116), "border_a": (170, 182, 200), "border_b": (72, 88, 116), "particle": (220, 230, 255), "accent": (255, 210, 60)},
    {"name": "Cyber Maze", "floor": (10, 30, 20), "wall": (60, 230, 140), "border_a": (14, 40, 26), "border_b": (60, 230, 140), "particle": (110, 255, 180), "accent": (255, 80, 160)},
]


def pick_theme(seed):
    rng = random.Random(hashlib.sha256((str(seed) + "theme").encode()).hexdigest())
    return rng.choice(MAZE_THEMES)


def maze_arena_theme(kind, fallback):
    palettes = {
        "aurora_loops": ((35, 26, 56), (166, 138, 206), (255, 158, 213)),
        "pulse_grid": ((27, 43, 40), (92, 158, 136), (152, 228, 110)),
    }
    if kind not in palettes:
        return fallback
    floor, wall, accent = palettes[kind]
    return dict(fallback, name=MAZE_ARENA_NAMES[kind], floor=floor, wall=wall,
                border_a=floor, border_b=wall, particle=accent, accent=accent)


# --- Geometry helper -------------------------------------------------------

class MazeGeometry:
    def __init__(self, w, cols, rows, has_finish=True):
        self.cols, self.rows = cols, rows
        self.border_w = w * 0.045
        self.cell = (w - 2 * self.border_w) / cols
        self.wall_thickness = self.cell * 0.30
        self.racer_radius = (self.cell - self.wall_thickness) * 0.30
        self.top_border = self.border_w
        self.has_finish = has_finish
        self.finish_depth = self.cell * 1.3 if has_finish else 0
        self.bottom_border = self.border_w
        self.w = w
        self.img_h = self.top_border + rows * self.cell + self.finish_depth + self.bottom_border

    def cell_left(self, c):
        return self.border_w + c * self.cell

    def cell_top(self, r):
        return self.top_border + r * self.cell

    def cell_center(self, r, c):
        return (self.cell_left(c) + self.cell / 2, self.cell_top(r) + self.cell / 2)

    def finish_zone_center(self, finish_col):
        x = self.cell_left(finish_col) + self.cell / 2
        y = self.top_border + self.rows * self.cell + self.finish_depth / 2
        return (x, y)

    @property
    def finish_line_y(self):
        return self.top_border + self.rows * self.cell + self.finish_depth * 0.45


def _add_finish_sensor(space, geo):
    sensor = pymunk.Segment(space.static_body,
                            (geo.border_w, geo.finish_line_y),
                            (geo.w - geo.border_w, geo.finish_line_y), 2)
    sensor.sensor = True
    sensor.collision_type = FINISH_TYPE
    space.add(sensor)
    return sensor


def build_wall_segments(geo, open_right, open_down, finish_col):
    """finish_col=None (battle mode's closed arena, no finish zone) closes the
    bottom off like a normal wall instead of leaving a finish-zone gap."""
    cols, rows, cell = geo.cols, geo.rows, geo.cell
    left = geo.border_w
    right = geo.w - geo.border_w
    top = geo.top_border
    bottom = geo.top_border + rows * cell
    zone_bottom = bottom + geo.finish_depth

    segments = [((left, top), (right, top))]

    if finish_col is not None:
        finish_x0 = geo.cell_left(finish_col)
        finish_x1 = finish_x0 + cell
        if finish_x0 > left:
            segments.append(((left, bottom), (finish_x0, bottom)))
        if finish_x1 < right:
            segments.append(((finish_x1, bottom), (right, bottom)))
        segments.append(((left, bottom), (left, zone_bottom)))
        segments.append(((right, bottom), (right, zone_bottom)))
        segments.append(((left, zone_bottom), (right, zone_bottom)))
    else:
        segments.append(((left, bottom), (right, bottom)))

    segments.append(((left, top), (left, bottom)))
    segments.append(((right, top), (right, bottom)))

    for r in range(rows):
        for c in range(cols - 1):
            if not open_right[r][c]:
                x = geo.cell_left(c + 1)
                segments.append(((x, geo.cell_top(r)), (x, geo.cell_top(r) + cell)))
    for r in range(rows - 1):
        for c in range(cols):
            if not open_down[r][c]:
                y = geo.cell_top(r + 1)
                segments.append(((geo.cell_left(c), y), (geo.cell_left(c) + cell, y)))

    return segments


def _mix_color(a, b, amount):
    return tuple(round(x + (y-x)*amount) for x, y in zip(a, b))


def _draw_finish_stripe(draw, left, right, y, height, tile):
    """A two-row finish line centred on the physical finish sensor."""
    for row in range(2):
        x, column = left, 0
        while x < right:
            color = (244, 249, 255) if (row+column) % 2 == 0 else (22, 32, 49)
            draw.rectangle((x, y-height/2+row*height/2,
                            min(right, x+tile), y-height/2+(row+1)*height/2),
                           fill=(*color, 255))
            x += tile
            column += 1


def draw_maze_background(geo, open_right, open_down, finish_col, theme, spawn_cells=()):
    w, h = int(geo.w), int(math.ceil(geo.img_h))
    # All floor, starting-grid and wall detail is baked once. Keep the
    # travel lanes quiet so moving racers and event labels stay prominent.
    img = Image.new("RGBA", (w, h), (*theme["floor"], 255))
    d = ImageDraw.Draw(img, "RGBA")

    left = geo.border_w
    right = geo.w - geo.border_w
    top = geo.top_border
    bottom = geo.top_border + geo.rows * geo.cell
    zone_bottom = bottom + geo.finish_depth

    floor_detail = _mix_color(theme["floor"], theme["wall"], .06)
    for r in range(geo.rows):
        for c in range(geo.cols):
            if (r+c) % 2 == 0:
                d.rectangle((geo.cell_left(c), geo.cell_top(r),
                             geo.cell_left(c)+geo.cell, geo.cell_top(r)+geo.cell),
                            fill=(*floor_detail, 255))
    # The pads are markings, not obstacles, and follow the actual shuffled
    # starting grid rather than implying fixed lanes for roster order.
    pad_color = _mix_color(theme["floor"], theme["accent"], .42)
    for r, c in spawn_cells:
        cx, cy = geo.cell_center(r, c)
        radius = geo.racer_radius * 1.55
        d.rounded_rectangle((cx-radius, cy-radius, cx+radius, cy+radius),
                            radius=radius*.3, outline=(*pad_color, 255),
                            width=max(1, round(geo.cell*.018)))

    # checkerboard border frame (left/right run full height, top/bottom cap it)
    tile = geo.border_w
    for region in [(0, 0, left, h), (right, 0, w, h), (left, 0, right, top), (left, zone_bottom, right, h)]:
        rx0, ry0, rx1, ry1 = region
        yy = ry0
        row_i = 0
        while yy < ry1:
            xx = rx0
            col_i = 0
            while xx < rx1:
                color = theme["border_a"] if (row_i + col_i) % 2 == 0 else theme["border_b"]
                d.rectangle([xx, yy, min(xx + tile, rx1), min(yy + tile, ry1)], fill=(*color, 255))
                xx += tile
                col_i += 1
            yy += tile
            row_i += 1

    if finish_col is not None:
        d.rectangle([left, bottom, right, zone_bottom], fill=(27, 116, 91, 255))
        _draw_finish_stripe(d, left, right, geo.finish_line_y,
                            geo.finish_depth*.24, geo.cell/6)
        fin_font = get_font(int(geo.cell * 0.32))
        ftext = "FINISH"
        # Centre the label between the stripe and the bottom wall, which
        # otherwise covers the lower half of the glyphs.
        d.text((left + (right - left) / 2, bottom + geo.finish_depth * 0.76), ftext, anchor="mm",
               font=fin_font, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))

        d.rectangle([left, top, right, top+geo.wall_thickness], fill=(*pad_color, 255))

    # Walls drawn as flat filled rectangles (axis-aligned, since every
    # segment from build_wall_segments is purely horizontal or vertical),
    # each extended half a thickness past its own endpoints so adjoining
    # segments' rectangles overlap and self-fill the corner between them —
    # gives the reference's crisp square-block wall look with no separate
    # corner-patching step, instead of the old centered-line-plus-round-cap
    # "tube" rendering.
    wt = geo.wall_thickness
    wall_color = theme["wall"]
    boxes = []
    for (p1, p2) in build_wall_segments(geo, open_right, open_down, finish_col):
        x0, y0 = p1
        x1, y1 = p2
        if y0 == y1:
            boxes.append((min(x0,x1)-wt/2, y0-wt/2, max(x0,x1)+wt/2, y0+wt/2))
        else:
            boxes.append((x0-wt/2, min(y0,y1)-wt/2, x0+wt/2, max(y0,y1)+wt/2))
    depth = max(1, round(wt*.10))
    shadow = _mix_color(theme["floor"], (11, 20, 35), .22)
    for x0, y0, x1, y1 in boxes:
        d.rectangle((x0+depth, y0+depth, x1+depth, y1+depth), fill=(*shadow, 255))
    for box in boxes:
        d.rectangle(box, fill=(*wall_color, 255))
    edge = _mix_color(wall_color, (255, 255, 255), .20)
    for x0, y0, x1, y1 in boxes:
        d.line((x0+1, y0+1, x1-1, y0+1), fill=(*edge, 255), width=depth)

    # Place a compact label inside the playfield, clear of the top wall.
    d.text(((left+right)/2, top+wt*.62), "START", anchor="mt",
           font=get_font(max(8, int(geo.cell*.13))),
           fill=(*_mix_color(theme["floor"], theme["wall"], .8), 255))

    return img


def _make_ambient_particles(seed, count, w, h):
    rng = random.Random(hashlib.sha256((str(seed) + "ambient").encode()).hexdigest())
    particles = []
    for _ in range(count):
        depth = rng.random()
        particles.append({
            "x": rng.uniform(0, w), "y": rng.uniform(0, h),
            "r": 1.5 + depth * 3.5, "phase": rng.uniform(0, 6.28318),
        })
    return particles


# --- Racer icon ------------------------------------------------------------

def _star_points(cx, cy, r_outer, r_inner, points=5, rotation=-90):
    """Vertex list for a regular N-point star, used for both the standalone
    weapon pickup icon and the smaller 'armed' badge — one shape, two sizes,
    so a battle-mode racer's weapon state reads instantly without borrowing
    any specific weapon silhouette (knife/shield/etc.) from a reference."""
    pts = []
    for i in range(points * 2):
        ang = math.radians(rotation + i * 180 / points)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _make_weapon_icon(size=48, color=(255, 200, 40)):
    """Standalone weapon-pickup icon for battle mode: a flat gold star with
    a dark outline, matching make_racer_icon's flat-cel-shaded construction
    (solid fill + bold outline, no gradients) so it reads as part of the
    same visual system as the racers and maze."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    dark = tuple(max(0, c - 90) for c in color)
    cx = cy = size / 2
    d.polygon(_star_points(cx, cy, size * 0.46, size * 0.19), fill=(*color, 255),
              outline=(*dark, 255), width=max(2, int(size * 0.06)))
    return img


def make_racer_icon(color, size=90, armed=False, name=""):
    from racer_art import make_portrait
    return make_portrait(color, size, armed, name)


# --- Physics simulation ---------------------------------------------------

PHYSICS_HZ = 120
INTRO_SECONDS = 0.9
# Moving, spoiler-free action before the countdown; frame selection never
# depends on winner identity and ends before any finish-line crossing.
COLD_OPEN_SECONDS = 0.8
COLS = 6
ROWS = 26
# Target on-screen corridor cell size in pixels, used to pick a column count
# that fits the requested video width — this is what lets simulate_race
# adapt to any aspect ratio (portrait Shorts vs. landscape Tournament video)
# instead of always carving the same fixed 6-wide maze into a wider frame.
TARGET_CELL_PX = 196  # five columns at 1080 px: larger, more legible racers on phones

WALL_TYPE = 0
RACER_TYPE_BASE = 10
FINISH_TYPE = 500


def _corridor_waypoint(geo, cell, position, target, space):
    """Clear the inside of a junction before steering around its corner.

    Cell-entry detection happens when a racer's centre crosses a grid line,
    while its body is still in the previous passage. Aiming immediately at
    the next cell cuts through a solid corner and pins the racer to a wall.
    """
    r, c = cell
    cx, cy = geo.cell_center(r, c)
    hits = space.segment_query(position, target, geo.racer_radius * 0.85,
                               pymunk.ShapeFilter())
    if any(hit.shape.collision_type == WALL_TYPE and
           hit.shape.body.body_type == pymunk.Body.STATIC for hit in hits):
        return cx, cy
    return target


def _validate_simulation(w, h, fps, max_seconds, min_seconds, n_racers, forced_racers):
    if not isinstance(fps, int) or fps <= 0 or PHYSICS_HZ % fps:
        raise ValueError("fps must be a positive divisor of 120 (e.g. 24, 30 or 60)")
    if (not all(math.isfinite(value) for value in (w, h, max_seconds, min_seconds))
            or w <= 0 or h <= 0 or not 0 <= min_seconds <= max_seconds
            or max_seconds * PHYSICS_HZ < 1):
        raise ValueError("Invalid video dimensions or simulation duration")
    count = len(forced_racers) if forced_racers is not None else n_racers
    if count is not None and (not isinstance(count, int) or not 2 <= count <= len(RACER_POOL)):
        raise ValueError("A race needs between 2 and 16 racers")


def _remove_inactive(space, bodies, shapes, active):
    # Apply on every physics step, not on video-frame boundaries. Finished
    # racers must not keep bumping the field at lower rendering frame rates.
    for i, shape in enumerate(shapes):
        if not active[i] and shape in space.shapes:
            space.remove(bodies[i], shape)


def _step_and_order_finishes(space, dt, shapes, active, finish_log, winner, finish_surface_y):
    # Collision callbacks share one physics timestamp, but their dispatch
    # order does not say which racer's leading edge crossed first.
    # Pymunk BB.top is maximum y, the lower edge in our downward-y world.
    previous_bottoms = [shape.bb.top if active[i] else None for i, shape in enumerate(shapes)]
    previous_count = len(finish_log)
    space.step(dt)
    if len(finish_log) == previous_count:
        return
    if len(finish_log) - previous_count > 1:
        def crossing(event):
            i = event[1]
            before = previous_bottoms[i]
            travel = shapes[i].bb.top - before
            fraction = (finish_surface_y - before) / travel if travel > 0 else 0.0
            return (max(0.0, min(1.0, fraction)), i)
        finish_log[previous_count:] = sorted(finish_log[previous_count:], key=crossing)
    winner[0] = finish_log[0][1]


class _MotionRecovery:
    """Yield into a real neighbouring passage after sustained confined motion.

    A bouncing pair can move every frame without leaving the doorway. Track
    the whole movement envelope, rather than just displacement at two instants.
    All recovery is through forces and reachable waypoints, never teleportation.
    """
    def __init__(self, count):
        self.history = [deque(maxlen=7) for _ in range(count)]
        self.until = [0] * count
        self.targets = [None] * count

    def waypoint(self, i, step, geo, cell, bodies, active, open_right, open_down, target):
        body = bodies[i]
        if step % (PHYSICS_HZ // 4) == 0:
            samples = self.history[i]
            samples.append(tuple(body.position))
            if len(samples) == samples.maxlen and step >= self.until[i]:
                span = max(max(p[k] for p in samples) - min(p[k] for p in samples) for k in (0, 1))
                if span < geo.racer_radius * 1.5:
                    choices = open_neighbors(*cell, open_right, open_down, geo.cols, geo.rows)
                    if choices:
                        others = [b.position for j, b in enumerate(bodies) if j != i and active[j]]
                        def room(c):
                            point = geo.cell_center(*c)
                            separation = min((math.dist(point, p) for p in others), default=geo.cell * 3)
                            # Prefer an escape different from the blocked target.
                            return separation + min(geo.cell, math.dist(point, target)) * 0.5
                        self.targets[i] = geo.cell_center(*max(choices, key=room))
                        self.until[i] = step + int(PHYSICS_HZ * 0.85)
                        dx = self.targets[i][0] - body.position.x
                        dy = self.targets[i][1] - body.position.y
                        length = math.hypot(dx, dy) or 1
                        impulse = body.mass * geo.cell * 0.9
                        body.apply_impulse_at_world_point((dx / length * impulse, dy / length * impulse), body.position)
                        samples.clear()
        if step < self.until[i]:
            return self.targets[i]
        return target

# Race mode's racer-vs-racer separation force (see simulate_race) — module
# level so a batch audit script can tune these without editing the function.
REPEL_RADIUS_CELLS = 1.6
_REPEL_STRENGTH = 1200.0


def simulate_race(w, h, seed, fps=24, max_seconds=28, min_seconds=13, n_racers=None,
                   cols=None, rows=None, forced_racers=None, required_finishers=1, arena_kind=None):
    _validate_simulation(w, h, fps, max_seconds, min_seconds, n_racers, forced_racers)
    if arena_kind is not None and arena_kind not in MAZE_STRUCTURE_KINDS:
        raise ValueError(f"Unknown maze arena: {arena_kind}")
    rng = random.Random(seed)
    theme = pick_theme(seed)

    if forced_racers is not None:
        racers = [dict(r) for r in forced_racers]
        n_racers = len(racers)
    else:
        if n_racers is None:
            options = list(N_RACERS_WEIGHTS.keys())
            weights = list(N_RACERS_WEIGHTS.values())
            n_racers = rng.choices(options, weights=weights, k=1)[0]
        racers = [dict(r) for r in rng.sample(RACER_POOL, n_racers)]
    # Object characters keep the same canonical colours as browser PNGs.
    # Run the legacy palette pass on discarded copies to retain its RNG
    # contract without changing identity or the seeded physics sequence.
    if forced_racers is None:
        _boost_color_contrast([dict(r) for r in racers], rng)

    border_w_est = w * 0.045
    cols = cols if cols is not None else max(4, round((w - 2 * border_w_est) / TARGET_CELL_PX))
    # Slightly shorter maze for a small pack (quicker to watch, less empty
    # travel time with few racers on screen), slightly taller for a big pack
    # (more room to spread out before things get chaotic near the finish).
    rows = rows if rows is not None else max(16, min(34, ROWS + (n_racers - 6) * 2))

    geo = MazeGeometry(w, cols, rows)
    maze_rng = random.Random(hashlib.sha256((str(seed) + "maze").encode()).hexdigest())
    structure_kind = arena_kind or pick_maze_structure(seed)
    theme = maze_arena_theme(structure_kind, theme)
    open_right, open_down = generate_structured_maze(structure_kind, cols, rows, maze_rng, n_racers)
    finish_col = maze_rng.randrange(cols)
    finish_cell = (rows - 1, finish_col)
    dist_field = finish_routes(open_right, open_down, cols, rows, finish_cell, n_racers)
    spawn_cells = balanced_spawn_cells(dist_field, cols, rows, n_racers, seed)
    maze_img = draw_maze_background(geo, open_right, open_down, finish_col, theme, spawn_cells)

    space = pymunk.Space()
    space.gravity = (0, 0)
    space.damping = 0.996

    for (p1, p2) in build_wall_segments(geo, open_right, open_down, finish_col):
        seg = pymunk.Segment(space.static_body, p1, p2, geo.wall_thickness / 2)
        seg.elasticity = 0.35
        seg.friction = 0.5
        seg.collision_type = WALL_TYPE
        space.add(seg)

    fzx, fzy = geo.finish_zone_center(finish_col)
    finish_sensor = _add_finish_sensor(space, geo)

    # Racers collide as squares, not circles — a circle-vs-circle/wall
    # contact normal always passes straight through the circle's own
    # center, so it generates ~zero spin on impact (physically correct for
    # smooth circles, but reads as robotic compared to the reference's
    # squares "spinning wildly... based on physics, inertia, and sharp
    # corner collisions"). A real corner catching a wall or another racer
    # off-center produces genuine torque. RACER_SIDE is sized so the
    # square's corner-to-center reach (half_side*sqrt(2)) equals the old
    # circle's radius exactly — same worst-case clearance through a
    # corridor as the already-battle-tested circle, so this doesn't
    # reopen any of the stuck/wedge bugs fixed earlier; only its straight
    # (non-diagonal) reach shrinks, which if anything leaves more room.
    RACER_SIDE = geo.racer_radius * math.sqrt(2)
    # Tried widening this from 0.08 (rounder corners = a bigger, more
    # circle-like contact normal, theoretically a "cleaner" bounce) but
    # batch-tested WORSE for jam-clearing (13.7% -> ~22% same-cell dwell
    # rate): a corner-vs-corner hit's actual escape mechanism is the torque
    # it imparts, which shunts a racer sideways at an angle past whatever
    # it's jammed against — rounding the corners suppresses exactly that
    # torque, so hits land closer to head-on/central and racers just bounce
    # straight back into the same jam instead of glancing off it. Reverted.
    RACER_POLY_RADIUS = RACER_SIDE * 0.08
    bodies, shapes = [], []
    for i in range(n_racers):
        start_r, start_c = spawn_cells[i]
        cx, cy = geo.cell_center(start_r, start_c)
        jx, jy = rng.uniform(-6, 6), rng.uniform(-6, 6)
        mass = racers[i]["weight"]
        body = pymunk.Body(mass=mass, moment=pymunk.moment_for_box(mass, (RACER_SIDE, RACER_SIDE)))
        body.position = (cx + jx, cy + jy)
        body.angle = rng.uniform(0, 2 * math.pi)
        shape = pymunk.Poly.create_box(body, (RACER_SIDE, RACER_SIDE), radius=RACER_POLY_RADIUS)
        shape.elasticity = 0.5
        shape.friction = 0.35
        shape.collision_type = RACER_TYPE_BASE + i
        space.add(body, shape)
        bodies.append(body)
        shapes.append(shape)

    finished = [False] * n_racers
    active = [True] * n_racers  # mirrors weapon-ball's "alive" flag naming for rendering
    last_cell = list(spawn_cells)
    target = [geo.cell_center(*last_cell[i]) for i in range(n_racers)]
    winner_idx = [None]
    # populated below once _recompute_target exists — a racer's initial
    # target must be the NEXT waypoint toward the finish, not its own start
    # cell center (leaving it as the start cell makes the desired velocity
    # ~zero and the racer never actually sets off).
    finish_log = []  # (step, racer_idx, x, y)
    bump_log = []  # (step, x, y, intensity, kind)  kind in {"wall","racer"}
    motion_impacts = ImpactRecorder(n_racers, RACER_TYPE_BASE, geo.racer_radius, PHYSICS_HZ)
    step_counter = {"n": 0}
    per_racer_rng = [random.Random(hashlib.sha256((str(seed) + f"racer{i}").encode()).hexdigest()) for i in range(n_racers)]

    # Post-bump "recovery" window: right after a racer-vs-racer collision,
    # the flood-fill steering force is dialed way down for a short stretch
    # so the elastic bounce itself is what moves the racer on screen (full
    # instant steering would cancel the bounce out immediately and the
    # collision would read as nothing happening), then ramps back to full
    # strength. recovery_until[i] is the physics step at which racer i's
    # steering is back to 100%.
    RECOVERY_STEPS = int(0.30 * PHYSICS_HZ)
    RECOVERY_MIN_STEER_MULT = 0.12
    recovery_until = [0] * n_racers
    motion_recovery = _MotionRecovery(n_racers)

    # Stuck-detection: a racer occasionally gets wedged in a dead-end/corner
    # (especially now that racer-racer bounces are more violent) and can
    # bounce in place indefinitely without the steering force ever winning.
    # Every STUCK_CHECK_STEPS, compare against where it was at the previous
    # check; too little net displacement for STUCK_LIMIT consecutive checks
    # triggers a one-off unstick impulse toward its current waypoint.
    STUCK_CHECK_STEPS = int(0.5 * PHYSICS_HZ)
    STUCK_LIMIT = 3
    stuck_dist_threshold = geo.racer_radius * 0.7
    stuck_check_pos = [None] * n_racers
    stuck_counters = [0] * n_racers

    # Progress-based stall detection: the raw displacement check above
    # samples RAW position every 0.5s, which two racers deadlocked
    # head-to-head in a 1-wide corridor can fool — their mutual elastic
    # bounce/jitter keeps bumping them a few pixels each way, so displacement
    # between samples can clear stuck_dist_threshold even though neither is
    # making any actual progress through the maze. This checks real
    # progress instead (the flood-fill distance to the finish from each
    # racer's current cell) on a longer window, and — since a plain forward
    # nudge is exactly what got them into this head-on deadlock in the
    # first place — corrects with a forward+sideways impulse to help one
    # of them route around the other.
    PROGRESS_CHECK_STEPS = int(1.2 * PHYSICS_HZ)
    PROGRESS_STALL_LIMIT = 2
    progress_last_dist = [None] * n_racers
    progress_stall = [0] * n_racers

    def _recompute_target(i):
        """Returns True when this call landed on a real fork (more than one
        open neighbor) — the caller uses that to trigger a brief steering
        hesitation, so a racer visibly 'thinks' for an instant at a genuine
        decision point instead of snapping onto its new line immediately."""
        r, c = last_cell[i]
        if (r, c) == finish_cell:
            target[i] = (fzx, fzy)
            return False
        candidates = open_neighbors(r, c, open_right, open_down, cols, rows)
        if not candidates:
            return False
        best = min(dist_field[nr][nc] for (nr, nc) in candidates)
        best_candidates = [n for n in candidates if dist_field[n[0]][n[1]] == best]
        prng = per_racer_rng[i]
        if len(candidates) > 1 and prng.random() < racers[i]["confusion"]:
            choice = candidates[prng.randrange(len(candidates))]
        else:
            choice = best_candidates[prng.randrange(len(best_candidates))]
        target[i] = geo.cell_center(*choice)
        return len(candidates) > 1

    def on_begin(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        if FINISH_TYPE in (ct1, ct2):
            other = ct2 if ct1 == FINISH_TYPE else ct1
            idx = other - RACER_TYPE_BASE
            if 0 <= idx < n_racers and not finished[idx]:
                finished[idx] = True
                active[idx] = False
                finish_log.append((step_counter["n"], idx, bodies[idx].position.x, bodies[idx].position.y))
                if winner_idx[0] is None:
                    winner_idx[0] = idx
        return True

    # Racer-vs-racer restitution is forced explicitly here (rather than left
    # to shape.elasticity's default combine, which is a soft ~0.5x0.5 mix)
    # so two racers colliding always carom off each other like glass
    # marbles/billiard balls — a real, visible bounce/redirect — regardless
    # of each racer's own material elasticity. Wall bounces are untouched
    # (left at whatever the shapes' own elasticity combine already gives).
    RACER_VS_RACER_ELASTICITY = 0.92

    def on_pre_solve(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        if ct1 >= RACER_TYPE_BASE and ct2 >= RACER_TYPE_BASE:
            arbiter.elasticity = RACER_VS_RACER_ELASTICITY
        return True

    def on_post_solve(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        impulse = arbiter.total_impulse.length
        if impulse < 0.5:
            return
        cps = arbiter.contact_point_set.points
        if not cps:
            return
        motion_impacts.record(arbiter, step_counter["n"])
        cx_, cy_ = cps[0].point_a.x, cps[0].point_a.y
        intensity = min(1.0, impulse / 400.0)
        if ct1 == WALL_TYPE or ct2 == WALL_TYPE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "wall"))
        elif ct1 >= RACER_TYPE_BASE and ct2 >= RACER_TYPE_BASE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "racer"))
            # A real collision (not just a graze) opens a brief recovery
            # window on BOTH racers involved — see RECOVERY_STEPS above for
            # why: without this the steering force cancels the bounce out
            # before it's ever visible on screen.
            if impulse > 15.0:
                i1, i2 = ct1 - RACER_TYPE_BASE, ct2 - RACER_TYPE_BASE
                until = step_counter["n"] + RECOVERY_STEPS
                if 0 <= i1 < n_racers:
                    recovery_until[i1] = max(recovery_until[i1], until)
                if 0 <= i2 < n_racers:
                    recovery_until[i2] = max(recovery_until[i2], until)

    space.on_collision(begin=on_begin, pre_solve=on_pre_solve, post_solve=on_post_solve)

    for i in range(n_racers):
        _recompute_target(i)

    dt = 1.0 / PHYSICS_HZ
    steps_per_frame = max(1, PHYSICS_HZ // fps)
    max_steps = int(max_seconds * PHYSICS_HZ)

    MAX_SPEED = geo.cell / 0.42
    STEER_GAIN = 7.5
    SLOWDOWN_RADIUS = geo.cell * 0.55
    JITTER_HZ_SCALE = 3.0

    # Per-racer handling texture from the roster's "weight" stat (0.88-1.12):
    # a lighter racer tops out faster but turns/redirects a touch more
    # eagerly (twitchier), a heavier one is a bit slower outright but holds
    # its line more (already shoves harder / gets shoved less via its real
    # pymunk mass in collisions) — without this every racer had IDENTICAL
    # top speed and steering response and "weight" only affected collision
    # physics, which read as one script with a random-detour dice roll
    # rather than genuinely independent racers.
    speed_mult = [1.0 + (1.0 - racers[i]["weight"]) * 0.6 for i in range(n_racers)]
    steer_mult = [1.0 - (racers[i]["weight"] - 1.0) * 0.5 for i in range(n_racers)]

    # Junction hesitation: reuses the same steering-dampening ramp as the
    # post-bump recovery window (recovery_until/RECOVERY_STEPS), just
    # triggered by a genuine fork-in-the-road decision instead of a
    # collision, and for a shorter stretch (JUNCTION_HESITATE_STEPS <
    # RECOVERY_STEPS means the ramp starts already partway recovered — a
    # brief waver, not a full stop) — a racer visibly "thinks" for an
    # instant at a real junction instead of snapping onto its new line
    # immediately, which is what made movement read as scripted.
    JUNCTION_HESITATE_STEPS = int(0.15 * PHYSICS_HZ)

    frames = []
    finish_frame_flags = {}  # frame_idx -> [(racer_idx, x, y), ...]
    bump_frame_flags = {}  # frame_idx -> (x, y, intensity, kind)
    frame_idx = 0
    last_frame_step = 0

    # Short-range separation force: every racer's steering target is picked
    # from the maze graph alone, with zero awareness of where any OTHER
    # racer currently is, so several racers converging on the same doorway
    # pile directly on top of each other. An earlier version of this applied
    # the push to every nearby pair unconditionally — batch-tested it cut
    # stuck-dwell cases a lot (15% -> ~2%) but also suppressed ~95% of the
    # visible racer-vs-racer bump/spin events the whole square-body physics
    # change exists to show, because it started shoving racers apart before
    # they ever actually touched. Gated on closing speed instead: skip the
    # push entirely when a pair is approaching each other fast (that's a
    # real bump — let the elastic collision itself produce the visible
    # bounce/spin, unmodified) and only apply it when they're already close
    # AND not separating (near-zero or negative relative speed along the
    # line between them) — i.e. genuinely idling against each other, which
    # is what an actual jam/wedge looks like, not a passing bump.
    REPEL_RADIUS = geo.cell * REPEL_RADIUS_CELLS
    REPEL_STRENGTH = _REPEL_STRENGTH
    REPEL_CLOSING_SPEED_GATE = MAX_SPEED * 0.25

    while step_counter["n"] < max_steps:
        step_counter["n"] += 1
        t_now = step_counter["n"] * dt

        positions_now = {i: bodies[i].position for i in range(n_racers) if active[i]}
        repel_force = {i: [0.0, 0.0] for i in positions_now}
        active_idxs = list(positions_now.keys())
        for a_ in range(len(active_idxs)):
            for b_ in range(a_ + 1, len(active_idxs)):
                i_, j_ = active_idxs[a_], active_idxs[b_]
                xi, yi = positions_now[i_]
                xj, yj = positions_now[j_]
                ddx, ddy = xi - xj, yi - yj
                d = math.hypot(ddx, ddy)
                if 0 < d < REPEL_RADIUS:
                    nx, ny = ddx / d, ddy / d
                    vix, viy = bodies[i_].velocity
                    vjx, vjy = bodies[j_].velocity
                    closing_speed = -((vix - vjx) * nx + (viy - vjy) * ny)
                    if closing_speed > REPEL_CLOSING_SPEED_GATE:
                        continue
                    # Racers in separate corridors cannot separate through
                    # the wall between them; that force cancels navigation.
                    if any(hit.shape.collision_type == WALL_TYPE for hit in
                           space.segment_query((xi, yi), (xj, yj), 0, pymunk.ShapeFilter())):
                        continue
                    strength = REPEL_STRENGTH * (1 - d / REPEL_RADIUS)
                    repel_force[i_][0] += nx * strength
                    repel_force[i_][1] += ny * strength
                    repel_force[j_][0] -= nx * strength
                    repel_force[j_][1] -= ny * strength

        for i in range(n_racers):
            if not active[i]:
                continue
            x, y = positions_now[i]
            c = min(cols - 1, max(0, int((x - geo.border_w) / geo.cell)))
            r = min(rows - 1, max(0, int((y - geo.top_border) / geo.cell)))
            r = min(r, rows - 1)
            if (r, c) != last_cell[i] and y < geo.top_border + rows * geo.cell:
                last_cell[i] = (r, c)
                if _recompute_target(i):
                    until = step_counter["n"] + JUNCTION_HESITATE_STEPS
                    recovery_until[i] = max(recovery_until[i], until)
            elif last_cell[i] == finish_cell:
                target[i] = (fzx, fzy)

            waypoint = motion_recovery.waypoint(i, step_counter["n"], geo, last_cell[i],
                bodies, active, open_right, open_down, target[i])
            tx, ty = _corridor_waypoint(geo, last_cell[i], (x, y), waypoint, space)
            dx, dy = tx - x, ty - y
            dist = math.hypot(dx, dy) or 1.0
            speed_scale = min(1.0, max(0.35, dist / SLOWDOWN_RADIUS))
            desired_vx = dx / dist * MAX_SPEED * speed_mult[i] * speed_scale
            desired_vy = dy / dist * MAX_SPEED * speed_mult[i] * speed_scale
            vx, vy = bodies[i].velocity
            steer_gain = STEER_GAIN * steer_mult[i]
            if step_counter["n"] < recovery_until[i]:
                # Ramp from RECOVERY_MIN_STEER_MULT back up to full strength
                # over the recovery window instead of snapping instantly, so
                # the bounce fades out of a racer's motion smoothly rather
                # than the steering force reasserting itself as a jolt.
                remaining = (recovery_until[i] - step_counter["n"]) / RECOVERY_STEPS
                steer_gain *= RECOVERY_MIN_STEER_MULT + (1 - RECOVERY_MIN_STEER_MULT) * (1 - remaining)
            steer_x = (desired_vx - vx) * steer_gain
            steer_y = (desired_vy - vy) * steer_gain
            mass = racers[i]["weight"]
            jr = per_racer_rng[i]
            jitter_ang = math.sin(t_now * JITTER_HZ_SCALE + i * 1.7) * jr.uniform(0.5, 1.0)
            jitter_mag = mass * 60
            rfx, rfy = repel_force[i]
            fx = mass * steer_x + math.cos(jitter_ang) * jitter_mag + rfx
            fy = mass * steer_y + math.sin(jitter_ang) * jitter_mag + rfy
            bodies[i].apply_force_at_world_point((fx, fy), bodies[i].position)

        _step_and_order_finishes(space, dt, shapes, active, finish_log, winner_idx,
                                finish_sensor.bb.bottom)
        _remove_inactive(space, bodies, shapes, active)

        if step_counter["n"] % STUCK_CHECK_STEPS == 0:
            for i in range(n_racers):
                if not active[i]:
                    continue
                pos_now = bodies[i].position
                prev = stuck_check_pos[i]
                stuck_check_pos[i] = (pos_now.x, pos_now.y)
                if prev is None:
                    continue
                moved = math.hypot(pos_now.x - prev[0], pos_now.y - prev[1])
                if moved < stuck_dist_threshold:
                    stuck_counters[i] += 1
                else:
                    stuck_counters[i] = 0
                if stuck_counters[i] >= STUCK_LIMIT:
                    tx, ty = target[i]
                    ddx, ddy = tx - pos_now.x, ty - pos_now.y
                    ddist = math.hypot(ddx, ddy) or 1.0
                    nudge = MAX_SPEED * racers[i]["weight"] * 1.4
                    bodies[i].apply_impulse_at_world_point(
                        (ddx / ddist * nudge, ddy / ddist * nudge), pos_now)
                    recovery_until[i] = 0  # let steering re-engage immediately, not fight the nudge
                    stuck_counters[i] = 0

        if step_counter["n"] % PROGRESS_CHECK_STEPS == 0:
            for i in range(n_racers):
                if not active[i]:
                    continue
                r, c = last_cell[i]
                cur_dist = dist_field[r][c]
                if cur_dist is None:
                    continue
                prev_dist = progress_last_dist[i]
                progress_last_dist[i] = cur_dist
                if prev_dist is not None and cur_dist >= prev_dist:
                    progress_stall[i] += 1
                else:
                    progress_stall[i] = 0
                if progress_stall[i] >= PROGRESS_STALL_LIMIT:
                    pos_now = bodies[i].position
                    tx, ty = target[i]
                    ddx, ddy = tx - pos_now.x, ty - pos_now.y
                    ddist = math.hypot(ddx, ddy) or 1.0
                    ndx, ndy = ddx / ddist, ddy / ddist
                    # Alternate by racer index rather than picking randomly
                    # per racer — a multi-racer pileup jammed in one doorway
                    # (square bodies can wedge corner-to-corner in a way
                    # circles never did) naturally splits left/right instead
                    # of several racers independently rolling the same side
                    # and re-jamming.
                    side = per_racer_rng[i].choice([-1, 1])
                    sdx, sdy = -ndy * side, ndx * side
                    nudge = MAX_SPEED * racers[i]["weight"] * 2.2
                    bodies[i].apply_impulse_at_world_point(
                        ((ndx * 0.6 + sdx * 0.7) * nudge, (ndy * 0.6 + sdy * 0.7) * nudge), pos_now)
                    recovery_until[i] = 0
                    progress_stall[i] = 0

        # A result belongs to its physics step, not the next video frame.
        # Otherwise a lower rendering FPS lets extra racers finish or move
        # after the result is decided, changing the final ranking/state.
        decisive = not any(active) or len(finish_log) >= required_finishers
        if (step_counter["n"] % steps_per_frame == 0
                or step_counter["n"] == max_steps or decisive):
            pos = []
            for i in range(n_racers):
                if active[i]:
                    b = bodies[i]
                    # Real physics rotation (same convention Drop mode
                    # already uses), not a synthetic velocity-heading
                    # snap-to-forward — now that racers collide as squares
                    # (see the RACER_SIDE comment above), collisions impart
                    # genuine torque, so this is what actually shows them
                    # "spinning wildly... from sharp corner collisions."
                    ang = -math.degrees(b.angle)
                    pos.append((b.position.x, b.position.y, ang))
                else:
                    pos.append(None)
            n_finished_so_far = sum(1 for f in finished if f)
            frames.append({"pos": pos, "active": list(active), "finished": list(finished), "n_finished": n_finished_so_far,
                           "step": step_counter["n"]})
            frame_idx += 1

            if finish_log and finish_log[-1][0] > last_frame_step:
                events = [(fl[1], fl[2], fl[3]) for fl in finish_log if fl[0] > last_frame_step]
                if events:
                    finish_frame_flags[frame_idx - 1] = events

            recent_bumps = [b for b in bump_log if b[0] > last_frame_step]
            if recent_bumps:
                best = max(recent_bumps, key=lambda b: b[3])
                bump_frame_flags[frame_idx - 1] = (best[1], best[2], best[3], best[4])

            last_frame_step = step_counter["n"]
            if decisive:
                break

    def _progress(i):
        r, c = last_cell[i]
        return dist_field[r][c] if dist_field[r][c] is not None else 999999

    finished_order_list = [fl[1] for fl in finish_log]
    remaining = sorted((i for i in range(n_racers) if i not in finished_order_list), key=_progress)
    full_ranking = finished_order_list + remaining
    if winner_idx[0] is None and full_ranking:
        winner_idx[0] = full_ranking[0]

    finale_frames = math.ceil(VICTORY_SECONDS * fps)
    if frames:
        last = dict(frames[-1])
        last["pos"] = list(last["pos"])
        for _ in range(finale_frames):
            frames.append(dict(last))

    return {
        "frames": frames,
        "finish_frame_flags": finish_frame_flags,
        "bump_frame_flags": bump_frame_flags,
        "motion_impacts": tuple(motion_impacts.events),
        "racers": racers,
        "n_racers": n_racers,
        "winner_idx": winner_idx[0],
        "winner_name": racers[winner_idx[0]]["name"],
        "winner_finished": winner_idx[0] in finished_order_list,
        "result_reason": "finish" if finished_order_list else "timeout",
        "finish_order": finished_order_list,
        "n_finished_total": len(finish_log),
        "full_ranking": full_ranking,
        "fps": fps,
        "w": w,
        "h": h,
        "geo": geo,
        "maze_img": maze_img,
        "theme": theme,
        "finish_col": finish_col,
        "finish_zone": (fzx, fzy),
        "spawn_cells": spawn_cells,
        "spawn_distances": [dist_field[r][c] for r,c in spawn_cells],
        "arena_kind": structure_kind,
        "arena_name": MAZE_ARENA_NAMES[structure_kind],
        "finale_start": len(frames) - finale_frames,
        "seed": seed,
    }


# --- Battle mode: shrinking-zone elimination arena --------------------------

BATTLE_KNOCKBACK_IMPULSE = 950.0  # throw strength when a weapon lands a hit
BATTLE_WALL_KILL_IMPULSE = 260.0  # impact strength vs a wall, while airborne, that's fatal
BATTLE_FLYING_SECONDS = 0.5  # window after being thrown during which a hard wall hit eliminates
BATTLE_ZONE_SHRINK_START_FRAC = 0.15  # of max_seconds: the storm starts advancing
BATTLE_ZONE_SHRINK_END_FRAC = 0.85  # storm reaches its final boundary
BATTLE_ZONE_MIN_HALF_WIDTH_CELLS = 1.5  # how narrow the left/right walls can close to
BATTLE_ZONE_END_MARGIN_ROWS = 2  # rows of headroom always left above the finish
BATTLE_STORM_KILL_SECONDS = 2.5  # time in the storm without escape progress that's fatal
# A storm row can turn a racer's area into a pocket whose only exit runs
# 10+ cells back through the storm; racers shortening that route keep
# their clock reset, but total exposure stays bounded by this cap.
BATTLE_STORM_MAX_EXPOSURE_SECONDS = 8.0


def _open_downhill_routes(open_right, open_down, cols, rows, finish_col, rng):
    """Give every cell a finish route that never climbs.

    The battle storm descends from the top. In tree mazes a cell's only
    route can climb back through it, so a storm row could seal racers in
    a pocket. Each horizontal run of open cells gets at least one opening
    downward, and the bottom row is joined to the finish column.
    """
    def runs(r):
        start = 0
        for c in range(cols):
            if c == cols - 1 or not open_right[r][c]:
                yield list(range(start, c + 1))
                start = c + 1
    for r in range(rows - 1):
        for run in runs(r):
            if not any(open_down[r][c] for c in run):
                open_down[r][rng.choice(run)] = True
    last = rows - 1
    for c in range(finish_col):
        open_right[last][c] = True
    for c in range(finish_col, cols - 1):
        open_right[last][c] = True


def _place_pickups(open_right, open_down, cols, rows, rng, k):
    """Scatter k weapon pickups on junction/room cells (>=2 open neighbors,
    so they sit somewhere reachable from more than one direction), spread
    apart via a greedy min-separation pick instead of pure random placement
    so they don't cluster in one corner of the arena."""
    candidates = [(r, c) for r in range(rows) for c in range(cols)
                  if len(open_neighbors(r, c, open_right, open_down, cols, rows)) >= 2]
    rng.shuffle(candidates)
    min_sep = max(2, (cols + rows) // 6)
    chosen = []
    for (r, c) in candidates:
        if all(abs(r - cr) + abs(c - cc) >= min_sep for (cr, cc) in chosen):
            chosen.append((r, c))
            if len(chosen) >= k:
                break
    if len(chosen) < k:
        for cell in candidates:
            if cell not in chosen:
                chosen.append(cell)
                if len(chosen) >= k:
                    break
    return chosen


def simulate_battle(w, h, seed, fps=24, max_seconds=32, min_seconds=14, n_racers=None,
                     cols=None, rows=None, forced_racers=None, arena_kind=None):
    """Race and combat inside a maze overtaken by a descending storm.

    The danger boundary is passable so racers can escape through real maze
    passages. BATTLE_STORM_KILL_SECONDS in the storm without shortening the
    escape route (or BATTLE_STORM_MAX_EXPOSURE_SECONDS in total) eliminates
    a racer; returning to safety resets the timer. Finish first or outlast
    the field. Resolve immediately when only one racer remains.
    """
    _validate_simulation(w, h, fps, max_seconds, min_seconds, n_racers, forced_racers)
    if arena_kind is not None and arena_kind not in MAZE_STRUCTURE_KINDS:
        raise ValueError(f"Unknown maze arena: {arena_kind}")
    rng = random.Random(seed)
    theme = pick_theme(seed)

    if forced_racers is not None:
        racers = [dict(r) for r in forced_racers]
        n_racers = len(racers)
    else:
        if n_racers is None:
            options = list(N_RACERS_WEIGHTS.keys())
            weights = list(N_RACERS_WEIGHTS.values())
            n_racers = rng.choices(options, weights=weights, k=1)[0]
        racers = [dict(r) for r in rng.sample(RACER_POOL, n_racers)]
    if forced_racers is None:
        # Preserve legacy setup/RNG consumption, but never recolour the
        # canonical objects independently from their browser portraits.
        _boost_color_contrast([dict(r) for r in racers], rng)

    border_w_est = w * 0.045
    cols = cols if cols is not None else max(4, round((w - 2 * border_w_est) / TARGET_CELL_PX))
    rows = rows if rows is not None else max(14, min(24, 18 + (n_racers - 6)))

    geo = MazeGeometry(w, cols, rows, has_finish=True)
    maze_rng = random.Random(hashlib.sha256((str(seed) + "maze").encode()).hexdigest())
    structure_kind = arena_kind or pick_maze_structure(seed)
    theme = maze_arena_theme(structure_kind, theme)
    open_right, open_down = generate_structured_maze(structure_kind, cols, rows, maze_rng, n_racers)
    finish_col = maze_rng.randrange(cols)
    finish_cell = (rows - 1, finish_col)
    _open_downhill_routes(open_right, open_down, cols, rows, finish_col,
                          random.Random(f"{seed}:downhill"))
    dist_field = finish_routes(open_right, open_down, cols, rows, finish_cell, n_racers)
    spawn_cells = balanced_spawn_cells(dist_field, cols, rows, n_racers, seed)
    maze_img = draw_maze_background(geo, open_right, open_down, finish_col, theme, spawn_cells)

    left, right = geo.border_w, geo.w - geo.border_w
    top, bottom = geo.top_border, geo.top_border + rows * geo.cell
    zone_cx, zone_cy = (left + right) / 2, (top + bottom) / 2

    shrink_start = BATTLE_ZONE_SHRINK_START_FRAC * max_seconds
    shrink_end = BATTLE_ZONE_SHRINK_END_FRAC * max_seconds
    shrink_dur = max(0.001, shrink_end - shrink_start)
    # Maze routes can climb, so the rows below the storm's resting line may
    # only reach the finish through the storm. Rest the storm on the lowest
    # row whose safe region still connects every cell to the finish.
    def _safe_region_connected(first_row):
        seen = {finish_cell}
        queue = deque([finish_cell])
        while queue:
            for cell in open_neighbors(*queue.popleft(), open_right, open_down, cols, rows):
                if cell[0] >= first_row and cell not in seen:
                    seen.add(cell)
                    queue.append(cell)
        return len(seen) == (rows - first_row) * cols
    end_row = next(row for row in range(rows - BATTLE_ZONE_END_MARGIN_ROWS, -1, -1)
                   if _safe_region_connected(row))
    top_end_y = top + end_row * geo.cell
    # Left/right no longer narrow — see _zone_state docstring for why.
    half_w_start = (right - left) / 2

    def _zone_state(t_now):
        """Storm boundary and its velocity, without an impassable collider."""
        frac = min(1.0, max(0.0, (t_now - shrink_start) / shrink_dur))
        top_y = top + frac * (top_end_y - top)
        moving = shrink_start <= t_now <= shrink_end
        vy = (top_end_y - top) / shrink_dur if moving else 0.0
        return top_y, zone_cx - half_w_start, zone_cx + half_w_start, vy, 0.0

    n_pickups = max(2, n_racers // 2)
    pickup_cells = _place_pickups(open_right, open_down, cols, rows, maze_rng, n_pickups)
    pickup_pos = [geo.cell_center(r, c) for (r, c) in pickup_cells]
    pickup_collected = [False] * n_pickups
    pickup_collect_step = [None] * n_pickups
    PICKUP_RADIUS = geo.racer_radius * 1.3

    space = pymunk.Space()
    space.gravity = (0, 0)
    space.damping = 0.996

    for (p1, p2) in build_wall_segments(geo, open_right, open_down, finish_col):
        seg = pymunk.Segment(space.static_body, p1, p2, geo.wall_thickness / 2)
        seg.elasticity = 0.35
        seg.friction = 0.5
        seg.collision_type = WALL_TYPE
        space.add(seg)

    fzx, fzy = geo.finish_zone_center(finish_col)
    finish_sensor = _add_finish_sensor(space, geo)

    # The storm is a timed hazard, not a solid moving collider. A solid
    # full-width wall squeezes racers against internal maze walls and
    # blocks their only escape back into safety. Ordinary arena walls
    # still collide normally; the storm is rendered from _zone_state.

    # Circle collision body (NOT square, unlike race mode's racers) --
    # tried square/spinning collisions here too for reference-matching
    # visual flair, but batch-tested worse: square bodies wedge
    # corner-to-corner in multi-racer pileups at doorways/chokepoints far
    # more than circles do, and battle mode already has more of those
    # (zone-driven funneling plus knockback throws sending racers
    # careening) than race mode does. Confirmed via the same batch
    # harness: nothing-happened rate went 13% (circle) -> 16-23% (square,
    # several corner-rounding values tried) and never recovered to
    # baseline. Race/Drop mode use real square bodies successfully;
    # battle mode keeps the proven-stable circle.
    bodies, shapes = [], []
    for i in range(n_racers):
        start_r, start_c = spawn_cells[i]
        cx, cy = geo.cell_center(start_r, start_c)
        jx, jy = rng.uniform(-6, 6), rng.uniform(-6, 6)
        mass = racers[i]["weight"]
        body = pymunk.Body(mass=mass, moment=pymunk.moment_for_circle(mass, 0, geo.racer_radius))
        body.position = (cx + jx, cy + jy)
        shape = pymunk.Circle(body, geo.racer_radius)
        shape.elasticity = 0.5
        shape.friction = 0.35
        shape.collision_type = RACER_TYPE_BASE + i
        space.add(body, shape)
        bodies.append(body)
        shapes.append(shape)

    armed = [False] * n_racers
    finished = [False] * n_racers
    eliminated = [False] * n_racers
    active = [True] * n_racers
    flying_until = [0] * n_racers
    outside_zone_steps = [0] * n_racers  # storm kill clock shown in the HUD
    storm_total_steps = [0] * n_racers
    storm_best_escape = [None] * n_racers
    storm_stall_steps = [0] * n_racers
    BATTLE_STORM_KILL_STEPS = int(BATTLE_STORM_KILL_SECONDS * PHYSICS_HZ)
    BATTLE_STORM_MAX_STEPS = int(BATTLE_STORM_MAX_EXPOSURE_SECONDS * PHYSICS_HZ)
    last_cell = list(spawn_cells)
    target = [geo.cell_center(*last_cell[i]) for i in range(n_racers)]
    winner_idx_box = [None]
    finish_log = []  # (step, racer_idx, x, y)
    elim_log = []  # (step, racer_idx, x, y)
    elimination_reasons = {}
    bump_log = []
    motion_impacts = ImpactRecorder(n_racers, RACER_TYPE_BASE, geo.racer_radius, PHYSICS_HZ)
    step_counter = {"n": 0}
    per_racer_rng = [random.Random(hashlib.sha256((str(seed) + f"racer{i}").encode()).hexdigest()) for i in range(n_racers)]

    RECOVERY_STEPS = int(0.30 * PHYSICS_HZ)
    RECOVERY_MIN_STEER_MULT = 0.12
    recovery_until = [0] * n_racers
    motion_recovery = _MotionRecovery(n_racers)
    DECISION_STEPS = int(0.5 * PHYSICS_HZ)
    next_decision = [0] * n_racers
    JUNCTION_HESITATE_STEPS = int(0.15 * PHYSICS_HZ)

    STUCK_CHECK_STEPS = int(0.5 * PHYSICS_HZ)
    STUCK_LIMIT = 3
    stuck_dist_threshold = geo.racer_radius * 0.7
    stuck_check_pos = [None] * n_racers
    stuck_counters = [0] * n_racers

    # See simulate_race's identical block for why this exists alongside
    # the raw-displacement check above: two racers deadlocked head-to-head
    # in a 1-wide corridor can bounce/jitter enough between 0.5s samples to
    # look like they're still moving, so this checks real flood-fill
    # progress toward the finish on a longer window instead.
    PROGRESS_CHECK_STEPS = int(1.2 * PHYSICS_HZ)
    PROGRESS_STALL_LIMIT = 2
    progress_last_dist = [None] * n_racers
    progress_stall = [0] * n_racers

    AWARENESS_PICKUP = geo.cell * 6
    DANGER_RADIUS = geo.cell * 4
    AWARENESS_CHASE = geo.cell * 6

    route_fields = {}
    escape_routes = StormEscapeRoutes(geo, open_right, open_down)

    def _route_to(cell, point, flee=False):
        """Navigate actual maze passages, including a goal in this cell.

        Euclidean greedy steps oscillate at U-shaped walls. They also walk
        away from a pickup as soon as its cell is entered, before collecting
        it. A cached BFS field solves both cases without changing collisions.
        """
        goal = (min(rows - 1, max(0, int((point[1] - geo.top_border) / geo.cell))),
                min(cols - 1, max(0, int((point[0] - geo.border_w) / geo.cell))))
        if cell == goal and not flee:
            return point
        if goal not in route_fields:
            route_fields[goal] = bfs_distance_field(open_right, open_down, cols, rows, goal)
        field = route_fields[goal]
        choices = open_neighbors(*cell, open_right, open_down, cols, rows)
        choices = [p for p in choices if field[p[0]][p[1]] is not None]
        if not choices:
            return geo.cell_center(*cell)
        chosen = (max if flee else min)(choices, key=lambda p: field[p[0]][p[1]])
        return geo.cell_center(*chosen)

    def _eliminate(i, step, reason="impact"):
        if eliminated[i] or finished[i]:
            return
        # Once only one racer is left the result is settled. Do not kill
        # that survivor while waiting for a video minimum-duration target.
        if not finish_log and sum(active) <= 1:
            return
        eliminated[i] = True
        elimination_reasons[i] = reason
        active[i] = False
        pos = bodies[i].position
        elim_log.append((step, i, pos.x, pos.y))

    def _battle_recompute_target(i):
        """Same shape as simulate_race's _recompute_target (returns True on
        a real fork, for junction hesitation), but the target priority is
        battle-specific: seek a pickup when unarmed, chase the nearest foe
        when armed, flee an armed foe when unarmed and threatened, else fall
        back to the exact same finish-seeking flood-fill race mode uses."""
        r, c = last_cell[i]
        if (r, c) == finish_cell:
            target[i] = (fzx, fzy)
            return False
        candidates = open_neighbors(r, c, open_right, open_down, cols, rows)
        if not candidates:
            return False
        x, y = bodies[i].position

        # Survival takes priority over the finish: the nearest safe passage
        # can be in a different direction from the shortest finish route.
        top_y, s_left, s_right, _vy, _vx = _zone_state(step_counter["n"] / PHYSICS_HZ)
        if x < s_left or x > s_right or y < top_y + geo.cell:
            target[i] = escape_routes.waypoint((r,c),(x,y),top_y,_vy,dist_field)
            return len(candidates) > 1

        if not armed[i]:
            best_pickup, best_d = None, AWARENESS_PICKUP
            for k in range(n_pickups):
                if pickup_collected[k]:
                    continue
                if pickup_pos[k][1] < top_y + geo.racer_radius:
                    continue
                d = math.hypot(pickup_pos[k][0] - x, pickup_pos[k][1] - y)
                if d < best_d:
                    best_pickup, best_d = pickup_pos[k], d
            if best_pickup is not None:
                target[i] = _route_to((r, c), best_pickup)
                return len(candidates) > 1
            best_enemy, best_d = None, DANGER_RADIUS
            for j in range(n_racers):
                if j == i or not active[j] or not armed[j]:
                    continue
                epos = bodies[j].position
                d = math.hypot(epos.x - x, epos.y - y)
                if d < best_d:
                    best_enemy, best_d = (epos.x, epos.y), d
            if best_enemy is not None:
                target[i] = _route_to((r, c), best_enemy, flee=True)
                return len(candidates) > 1
        else:
            best_enemy, best_d = None, AWARENESS_CHASE
            for j in range(n_racers):
                if j == i or not active[j]:
                    continue
                epos = bodies[j].position
                d = math.hypot(epos.x - x, epos.y - y)
                if d < best_d:
                    best_enemy, best_d = (epos.x, epos.y), d
            if best_enemy is not None:
                target[i] = _route_to((r, c), best_enemy)
                return len(candidates) > 1

        best = min(dist_field[nr][nc] for (nr, nc) in candidates)
        best_candidates = [n for n in candidates if dist_field[n[0]][n[1]] == best]
        prng = per_racer_rng[i]
        if len(candidates) > 1 and prng.random() < racers[i]["confusion"]:
            choice = candidates[prng.randrange(len(candidates))]
        else:
            choice = best_candidates[prng.randrange(len(best_candidates))]
        target[i] = geo.cell_center(*choice)
        return len(candidates) > 1

    def on_begin(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        if FINISH_TYPE in (ct1, ct2):
            other = ct2 if ct1 == FINISH_TYPE else ct1
            idx = other - RACER_TYPE_BASE
            if 0 <= idx < n_racers and not finished[idx] and not eliminated[idx]:
                finished[idx] = True
                active[idx] = False
                finish_log.append((step_counter["n"], idx, bodies[idx].position.x, bodies[idx].position.y))
                if winner_idx_box[0] is None:
                    winner_idx_box[0] = idx
        return True

    RACER_VS_RACER_ELASTICITY = 0.92

    def on_pre_solve(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        if ct1 >= RACER_TYPE_BASE and ct2 >= RACER_TYPE_BASE:
            arbiter.elasticity = RACER_VS_RACER_ELASTICITY
        return True

    def _throw(loser_i, from_pos):
        lp = bodies[loser_i].position
        dx, dy = lp.x - from_pos.x, lp.y - from_pos.y
        dist = math.hypot(dx, dy) or 1.0
        bodies[loser_i].apply_impulse_at_world_point(
            (dx / dist * BATTLE_KNOCKBACK_IMPULSE, dy / dist * BATTLE_KNOCKBACK_IMPULSE), lp)
        flying_until[loser_i] = step_counter["n"] + int(BATTLE_FLYING_SECONDS * PHYSICS_HZ)

    def on_post_solve(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        impulse = arbiter.total_impulse.length
        if impulse < 0.5:
            return
        cps = arbiter.contact_point_set.points
        if not cps:
            return
        motion_impacts.record(arbiter, step_counter["n"])
        cx_, cy_ = cps[0].point_a.x, cps[0].point_a.y
        intensity = min(1.0, impulse / 400.0)

        if ct1 == WALL_TYPE or ct2 == WALL_TYPE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "wall"))
            other = ct2 if ct1 == WALL_TYPE else ct1
            idx = other - RACER_TYPE_BASE
            if (0 <= idx < n_racers and active[idx] and step_counter["n"] < flying_until[idx]
                    and impulse > BATTLE_WALL_KILL_IMPULSE):
                _eliminate(idx, step_counter["n"])

        elif ct1 >= RACER_TYPE_BASE and ct2 >= RACER_TYPE_BASE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "racer"))
            if impulse > 15.0:
                i1, i2 = ct1 - RACER_TYPE_BASE, ct2 - RACER_TYPE_BASE
                until = step_counter["n"] + RECOVERY_STEPS
                if 0 <= i1 < n_racers:
                    recovery_until[i1] = max(recovery_until[i1], until)
                if 0 <= i2 < n_racers:
                    recovery_until[i2] = max(recovery_until[i2], until)
                if 0 <= i1 < n_racers and 0 <= i2 < n_racers and active[i1] and active[i2]:
                    a1, a2 = armed[i1], armed[i2]
                    p1, p2 = bodies[i1].position, bodies[i2].position
                    if a1 and not a2:
                        armed[i1] = False
                        _throw(i2, p1)
                    elif a2 and not a1:
                        armed[i2] = False
                        _throw(i1, p2)
                    elif a1 and a2:
                        armed[i1] = False
                        armed[i2] = False
                        _throw(i2, p1)
                        _throw(i1, p2)

    space.on_collision(begin=on_begin, pre_solve=on_pre_solve, post_solve=on_post_solve)

    for i in range(n_racers):
        _battle_recompute_target(i)

    dt = 1.0 / PHYSICS_HZ
    steps_per_frame = max(1, PHYSICS_HZ // fps)
    max_steps = int(max_seconds * PHYSICS_HZ)

    MAX_SPEED = geo.cell / 0.42
    STEER_GAIN = 7.5
    SLOWDOWN_RADIUS = geo.cell * 0.55
    JITTER_HZ_SCALE = 3.0

    speed_mult = [1.0 + (1.0 - racers[i]["weight"]) * 0.6 for i in range(n_racers)]
    steer_mult = [1.0 - (racers[i]["weight"] - 1.0) * 0.5 for i in range(n_racers)]

    frames = []
    finish_frame_flags = {}
    elim_frame_flags = {}
    bump_frame_flags = {}
    frame_idx = 0
    last_frame_step = 0

    while step_counter["n"] < max_steps:
        step_counter["n"] += 1
        t_now = step_counter["n"] * dt

        top_y, s_left, s_right, vy, vx = _zone_state(t_now)
        for i in range(n_racers):
            if not active[i]:
                continue
            x, y = bodies[i].position

            if not armed[i]:
                for k in range(n_pickups):
                    if pickup_collected[k]:
                        continue
                    if math.hypot(pickup_pos[k][0] - x, pickup_pos[k][1] - y) < PICKUP_RADIUS:
                        armed[i] = True
                        pickup_collected[k] = True
                        pickup_collect_step[k] = step_counter["n"]
                        break

            c = min(cols - 1, max(0, int((x - geo.border_w) / geo.cell)))
            r = min(rows - 1, max(0, int((y - geo.top_border) / geo.cell)))
            r = min(r, rows - 1)
            if (r, c) != last_cell[i] and y < geo.top_border + rows * geo.cell:
                last_cell[i] = (r, c)
                if _battle_recompute_target(i):
                    until = step_counter["n"] + JUNCTION_HESITATE_STEPS
                    recovery_until[i] = max(recovery_until[i], until)
                next_decision[i] = step_counter["n"] + DECISION_STEPS
            elif last_cell[i] == finish_cell:
                target[i] = (fzx, fzy)
            elif step_counter["n"] >= next_decision[i]:
                _battle_recompute_target(i)
                next_decision[i] = step_counter["n"] + DECISION_STEPS

            # Recompute escape paths promptly when the storm reaches a
            # racer. The boundary is passable; steering must also stop
            # chasing an item or opponent back into the danger area.
            outside_zone = x < s_left or x > s_right or y < top_y
            if outside_zone:
                _battle_recompute_target(i)
                storm_total_steps[i] += 1
                escape = escape_routes.distances(top_y + geo.racer_radius)[r][c]
                if escape is not None and (storm_best_escape[i] is None or escape < storm_best_escape[i]):
                    storm_best_escape[i] = escape
                    storm_stall_steps[i] = 0
                else:
                    storm_stall_steps[i] += 1
                outside_zone_steps[i] = max(storm_stall_steps[i],
                    storm_total_steps[i] - (BATTLE_STORM_MAX_STEPS - BATTLE_STORM_KILL_STEPS))
                if outside_zone_steps[i] >= BATTLE_STORM_KILL_STEPS:
                    # Bound continuous exposure even if no safe route
                    # remains. Elimination uses the same event/result path
                    # as combat, so the ranking and animation stay aligned.
                    _eliminate(i, step_counter["n"], reason="storm")
                    continue
            else:
                outside_zone_steps[i] = storm_total_steps[i] = storm_stall_steps[i] = 0
                storm_best_escape[i] = None
            waypoint = motion_recovery.waypoint(i, step_counter["n"], geo, last_cell[i],
                bodies, active, open_right, open_down, target[i])
            tx, ty = _corridor_waypoint(geo, last_cell[i], (x, y), waypoint, space)
            dx, dy = tx - x, ty - y
            dist = math.hypot(dx, dy) or 1.0
            speed_scale = min(1.0, max(0.35, dist / SLOWDOWN_RADIUS))
            desired_vx = dx / dist * MAX_SPEED * speed_mult[i] * speed_scale
            desired_vy = dy / dist * MAX_SPEED * speed_mult[i] * speed_scale
            vx_, vy_ = bodies[i].velocity
            steer_gain = STEER_GAIN * steer_mult[i]
            if outside_zone:
                steer_gain *= 2.2  # escape urgently, not at normal cruising authority
            if step_counter["n"] < motion_recovery.until[i]:
                # Repeated contacts otherwise renew collision hesitation on
                # every step, cancelling the watchdog's attempt to back out.
                steer_gain *= 1.5
            elif step_counter["n"] < recovery_until[i]:
                remaining = (recovery_until[i] - step_counter["n"]) / RECOVERY_STEPS
                steer_gain *= RECOVERY_MIN_STEER_MULT + (1 - RECOVERY_MIN_STEER_MULT) * (1 - remaining)
            steer_x = (desired_vx - vx_) * steer_gain
            steer_y = (desired_vy - vy_) * steer_gain
            mass = racers[i]["weight"]
            jr = per_racer_rng[i]
            jitter_ang = math.sin(t_now * JITTER_HZ_SCALE + i * 1.7) * jr.uniform(0.5, 1.0)
            jitter_mag = mass * 60
            fx = mass * steer_x + math.cos(jitter_ang) * jitter_mag
            fy = mass * steer_y + math.sin(jitter_ang) * jitter_mag
            bodies[i].apply_force_at_world_point((fx, fy), bodies[i].position)

        _step_and_order_finishes(space, dt, shapes, active, finish_log, winner_idx_box,
                                finish_sensor.bb.bottom)
        _remove_inactive(space, bodies, shapes, active)

        if step_counter["n"] % STUCK_CHECK_STEPS == 0:
            for i in range(n_racers):
                if not active[i]:
                    continue
                pos_now = bodies[i].position
                prev = stuck_check_pos[i]
                stuck_check_pos[i] = (pos_now.x, pos_now.y)
                if prev is None:
                    continue
                moved = math.hypot(pos_now.x - prev[0], pos_now.y - prev[1])
                if moved < stuck_dist_threshold:
                    stuck_counters[i] += 1
                else:
                    stuck_counters[i] = 0
                if stuck_counters[i] >= STUCK_LIMIT:
                    tx, ty = target[i]
                    ddx, ddy = tx - pos_now.x, ty - pos_now.y
                    ddist = math.hypot(ddx, ddy) or 1.0
                    nudge = MAX_SPEED * racers[i]["weight"] * 1.4
                    bodies[i].apply_impulse_at_world_point(
                        (ddx / ddist * nudge, ddy / ddist * nudge), pos_now)
                    recovery_until[i] = 0
                    stuck_counters[i] = 0

        if step_counter["n"] % PROGRESS_CHECK_STEPS == 0:
            for i in range(n_racers):
                if not active[i]:
                    continue
                r, c = last_cell[i]
                cur_dist = dist_field[r][c]
                if cur_dist is None:
                    continue
                prev_dist = progress_last_dist[i]
                progress_last_dist[i] = cur_dist
                if prev_dist is not None and cur_dist >= prev_dist:
                    progress_stall[i] += 1
                else:
                    progress_stall[i] = 0
                if progress_stall[i] >= PROGRESS_STALL_LIMIT:
                    pos_now = bodies[i].position
                    tx, ty = target[i]
                    ddx, ddy = tx - pos_now.x, ty - pos_now.y
                    ddist = math.hypot(ddx, ddy) or 1.0
                    ndx, ndy = ddx / ddist, ddy / ddist
                    # Alternate by racer index rather than picking randomly
                    # per racer — a multi-racer pileup jammed in one doorway
                    # (square bodies can wedge corner-to-corner in a way
                    # circles never did) naturally splits left/right instead
                    # of several racers independently rolling the same side
                    # and re-jamming.
                    side = per_racer_rng[i].choice([-1, 1])
                    sdx, sdy = -ndy * side, ndx * side
                    nudge = MAX_SPEED * racers[i]["weight"] * 2.2
                    bodies[i].apply_impulse_at_world_point(
                        ((ndx * 0.6 + sdx * 0.7) * nudge, (ndy * 0.6 + sdy * 0.7) * nudge), pos_now)
                    recovery_until[i] = 0
                    progress_stall[i] = 0

        decisive = bool(finish_log) or sum(active) <= 1
        if (step_counter["n"] % steps_per_frame == 0
                or step_counter["n"] == max_steps or decisive):
            pos = []
            for i in range(n_racers):
                if active[i]:
                    b = bodies[i]
                    vx_, vy_ = b.velocity
                    ang = math.degrees(math.atan2(vy_, vx_)) + 90 if (vx_ or vy_) else 0.0
                    pos.append((b.position.x, b.position.y, ang))
                else:
                    pos.append(None)
            n_alive_now = sum(1 for a in active if a)
            frames.append({"pos": pos, "active": list(active), "finished": list(finished), "armed": list(armed), "n_alive": n_alive_now,
                           "n_finished": len(finish_log), "step": step_counter["n"],
                           "storm_exposure": [s / PHYSICS_HZ for s in outside_zone_steps]})
            frame_idx += 1

            if finish_log and finish_log[-1][0] > last_frame_step:
                events = [(fl[1], fl[2], fl[3]) for fl in finish_log if fl[0] > last_frame_step]
                if events:
                    finish_frame_flags[frame_idx - 1] = events

            if elim_log and elim_log[-1][0] > last_frame_step:
                events = [(el[1], el[2], el[3]) for el in elim_log if el[0] > last_frame_step]
                if events:
                    elim_frame_flags[frame_idx - 1] = events

            recent_bumps = [b for b in bump_log if b[0] > last_frame_step]
            if recent_bumps:
                best = max(recent_bumps, key=lambda b: b[3])
                bump_frame_flags[frame_idx - 1] = (best[1], best[2], best[3], best[4])

            last_frame_step = step_counter["n"]
            if decisive:
                break

    def _progress(i):
        r, c = last_cell[i]
        return dist_field[r][c] if dist_field[r][c] is not None else 999999

    if winner_idx_box[0] is not None:
        winner_idx = winner_idx_box[0]
    else:
        alive_now = [i for i in range(n_racers) if active[i]]
        if len(alive_now) == 1:
            winner_idx = alive_now[0]
        elif alive_now:
            winner_idx = min(alive_now, key=_progress)
        else:
            winner_idx = elim_log[-1][1] if elim_log else 0

    eliminated_order = [el[1] for el in elim_log]
    other_finishers = [fl[1] for fl in finish_log if fl[1] != winner_idx]
    remaining_alive = sorted((i for i in range(n_racers) if active[i] and i != winner_idx), key=_progress)
    remaining_eliminated = [i for i in reversed(eliminated_order) if i != winner_idx]
    full_ranking = [winner_idx] + other_finishers + remaining_alive + remaining_eliminated

    finale_frames = math.ceil(VICTORY_SECONDS * fps)
    if frames:
        last = dict(frames[-1])
        last["pos"] = list(last["pos"])
        for _ in range(finale_frames):
            frames.append(dict(last))

    return {
        "frames": frames,
        "finish_frame_flags": finish_frame_flags,
        "elim_frame_flags": elim_frame_flags,
        "elimination_reasons": elimination_reasons,
        "bump_frame_flags": bump_frame_flags,
        "motion_impacts": tuple(motion_impacts.events),
        "racers": racers,
        "n_racers": n_racers,
        "winner_idx": winner_idx,
        "winner_name": racers[winner_idx]["name"],
        "winner_finished": winner_idx in [fl[1] for fl in finish_log],
        "result_reason": ("finish" if finish_log else "last_standing" if sum(active) == 1 else "timeout"),
        "finish_order": [fl[1] for fl in finish_log],
        "n_finished_total": len(finish_log),
        "full_ranking": full_ranking,
        "pickup_pos": pickup_pos,
        "pickup_collect_step": pickup_collect_step,
        "steps_per_frame": steps_per_frame,
        "zone_state_fn": _zone_state,
        "zone_bounds": (top, bottom),
        "maze": (open_right, open_down, finish_cell),
        "max_seconds": max_seconds,
        "fps": fps,
        "w": w,
        "h": h,
        "geo": geo,
        "maze_img": maze_img,
        "theme": theme,
        "finish_col": finish_col,
        "finish_zone": (fzx, fzy),
        "spawn_cells": spawn_cells,
        "spawn_distances": [dist_field[r][c] for r,c in spawn_cells],
        "arena_kind": structure_kind,
        "arena_name": MAZE_ARENA_NAMES[structure_kind],
        "finale_start": len(frames) - finale_frames,
        "seed": seed,
    }


# --- Drop mode: zero-AI gravity descent (Plinko-style marble race) --------
#
# Third mode, architecturally unlike race/battle: there is NO steering AI
# and NO maze grid at all. Squares spawn at the top of a long vertical
# track under real downward gravity and pure pymunk physics — bouncing off
# staggered static pegs, a couple of spinning kinematic blades, and the
# side walls — decides the outcome. First to cross the finish line at the
# bottom wins. This matches a "Marble Race"/Plinko spectator-game brief the
# user provided (gravity + collisions only, dynamic camera on the current
# leader) rather than simulate_race's top-down BFS-steered navigation.

DROP_GRAVITY = 1600.0
# "Vibrant & Cartoon" tuning: high elasticity everywhere so racers and
# obstacles bounce off each other playfully instead of settling/deadening.
DROP_PEG_ELASTICITY = 0.88
DROP_RACER_ELASTICITY = 0.85
DROP_WALL_ELASTICITY = 0.8

DROP_SKY_BLUE = (110, 205, 248)
# Legacy palette constants remain available to external preview scripts.
# Current Drop racers keep RACER_POOL colours; track art uses arena styles.
DROP_CANDY_COLORS = [
    (255, 105, 180),  # bubblegum pink
    (70, 220, 90),    # lime green
    (60, 220, 235),   # bright cyan
    (255, 220, 40),   # banana yellow
    (255, 140, 30),   # bright orange
    (185, 90, 240),   # bright purple
]
DROP_OBSTACLE_COLORS = [(255, 140, 30), (255, 255, 255), (185, 90, 240)]  # orange, white, purple

# Six board layouts, picked per-seed (see `arena_kind` in simulate_drop).
# Every kind uses the same peg spacing, jitter and staggered phases.
# Sparse layouts retain a few full gate pairs so masking obstacles out
# cannot accidentally turn an entire side lane into an empty freefall.
DROP_ARENA_KINDS = ["classic_plinko", "chevron_funnel", "blade_storm", "narrows_chute",
                    "split_cascade", "orbit_run", "diamond_drift", "pinwheel_pass"]

# Muted track colours keep all sixteen roster colours readable. Arena
# identity lives in the floor/rails/obstacles, never recolouring a racer.
DROP_ARENA_STYLES = {
    "classic_plinko": {"name": "Classic Plinko", "floor": (208, 231, 246),
        "rail": (42, 78, 116), "accent": (78, 176, 231), "obstacle": (74, 134, 187)},
    "chevron_funnel": {"name": "Chevron Funnel", "floor": (246, 230, 209),
        "rail": (112, 76, 50), "accent": (236, 164, 75), "obstacle": (189, 124, 62)},
    "blade_storm": {"name": "Blade Storm", "floor": (231, 215, 230),
        "rail": (93, 49, 80), "accent": (224, 119, 151), "obstacle": (166, 82, 122)},
    "narrows_chute": {"name": "Narrows Chute", "floor": (221, 235, 216),
        "rail": (49, 87, 65), "accent": (117, 184, 121), "obstacle": (83, 141, 102)},
    "split_cascade": {"name": "Split Cascade", "floor": (207, 235, 235),
        "rail": (30, 88, 106), "accent": (57, 189, 198), "obstacle": (44, 137, 157)},
    "orbit_run": {"name": "Orbit Run", "floor": (225, 222, 243),
        "rail": (63, 58, 112), "accent": (155, 136, 230), "obstacle": (111, 101, 181)},
    "diamond_drift": {"name": "Diamond Drift", "floor": (217, 235, 247),
        "rail": (41, 80, 118), "accent": (102, 189, 238), "obstacle": (71, 133, 181)},
    "pinwheel_pass": {"name": "Pinwheel Pass", "floor": (246, 226, 214),
        "rail": (107, 66, 54), "accent": (238, 157, 113), "obstacle": (176, 104, 80)},
}

# Spinning blades per arena, as (y_frac along the track, length as a
# fraction of track width, optional horizontal fraction). Rotation alternates;
# speed is randomized per-seed same as the original 2-blade layout was.
DROP_ARENA_SPINNERS = {
    "classic_plinko": [(0.34, 0.55), (0.63, 0.55)],
    "chevron_funnel": [(0.50, 0.30)],
    "blade_storm": [(0.20, 0.50), (0.42, 0.42), (0.64, 0.50), (0.86, 0.42)],
    "narrows_chute": [(0.55, 0.34)],
    "split_cascade": [(0.30, 0.34), (0.58, 0.34), (0.82, 0.30)],
    "orbit_run": [(0.25, 0.42), (0.50, 0.48), (0.75, 0.42)],
    "diamond_drift": [(0.29, 0.36), (0.65, 0.34)],
    "pinwheel_pass": [(0.18, 0.28, 0.30), (0.34, 0.32, 0.68), (0.50, 0.28, 0.32),
                      (0.66, 0.32, 0.68), (0.82, 0.28, 0.30)],
}

# Five alternating rotors should redirect a small pack, not repeatedly
# launch it upward until the publishing time limit. Keep old arenas' speeds.
DROP_ARENA_SPIN_SPEED = {"pinwheel_pass": .72}

# Each gate is two offset rows of real pegs between rotor chambers. Sparse
# decorative rows alone leave a straight shot down the sides (especially
# when only even-numbered lattice rows survive the arena mask).
DROP_ARENA_GATES = {
    "classic_plinko": (), "chevron_funnel": (.18, .76),
    "blade_storm": (.08, .32, .54, .76), "narrows_chute": (.20, .80),
    "split_cascade": (.12, .44, .70), "orbit_run": (.12, .37, .62, .88),
    "diamond_drift": (.12, .44, .77, .92), "pinwheel_pass": (.08, .25, .42, .59, .75, .92),
}


def _drop_gate_rows(kind, row_ys, top_y, finish_y, track_w, racer_radius, peg_radius):
    """Choose complete staggered gates outside every blade's swept disk."""
    clearance = peg_radius*1.8 + racer_radius*2.5 + peg_radius*.35
    safe = [all(abs(y-(top_y+(finish_y-top_y)*fraction)) > track_w*length/2+clearance
                for fraction, length, *_ in DROP_ARENA_SPINNERS[kind]) for y in row_ys]
    pairs = [i for i in range(len(row_ys)-1) if safe[i] and safe[i+1]]
    gates = {}
    for fraction in DROP_ARENA_GATES[kind]:
        choices = [i for i in pairs if i not in gates and i+1 not in gates]
        if not choices:
            break
        target = top_y+(finish_y-top_y)*fraction
        start = min(choices, key=lambda i: abs((row_ys[i]+row_ys[i+1])/2-target))
        gates[start], gates[start+1] = 0, 1
    return gates


def _drop_peg_keep(kind, row_i, col_i, x, cx, track_w, col_spacing, progress):
    """True if this grid position gets a peg in this arena. `progress` is
    0 at the top of the peg field, 1 at the bottom."""
    if kind == "classic_plinko":
        return True
    if kind == "blade_storm":
        # Sparse field (half the rows) so the 4 blades dominate the board
        # instead of getting buried in a dense peg field.
        return row_i % 2 == 0
    if kind == "chevron_funnel":
        # A repeating hourglass/funnel gap: wide open, narrows to a pinch,
        # widens again, over and over down the track.
        band_period = 8
        phase = (row_i % band_period) / band_period
        triangle = 1 - abs(1 - 2 * phase)  # 0 at phase 0/1, 1 at phase 0.5
        gap_half = track_w * (0.06 + 0.40 * triangle)
        return abs(x - cx) > gap_half
    if kind == "narrows_chute":
        # Two peg "walls" that converge from the side walls toward the
        # center as the track descends, funneling racers into a single
        # chute — the chute stays >= 0.40*track_w wide even at its
        # narrowest, comfortably more than the racer diameter needs, and
        # clears out entirely for the last 15% before the finish.
        if progress > 0.85:
            return False
        wall_dist = track_w * (0.46 - 0.26 * min(1.0, progress))
        return abs(abs(x - cx) - wall_dist) < col_spacing * 0.9
    if kind == "split_cascade":
        # A short central divider splits the pack while alternating outer
        # shelves hand it from one wide channel to the other.
        divider = row_i % 2 == 0 and abs(x-cx) < col_spacing*.42
        shelf = x < cx-track_w*.26 if (row_i//3) % 2 == 0 else x > cx+track_w*.26
        return divider or shelf
    if kind == "orbit_run":
        # Sparse banks between three open rotor chambers. Masking the
        # original lattice can only widen the tested peg gaps.
        return row_i % 4 == 0 or (row_i % 2 == 0 and abs(x-cx) > track_w*.22)
    if kind == "diamond_drift":
        triangle = 1 - abs(1 - 2 * (row_i % 10) / 10)
        center = cx + (triangle - .5) * track_w * .5
        return abs(x - center) > track_w * .18 or row_i % 5 == 4
    if kind == "pinwheel_pass":
        return row_i % 3 == 0 or abs(x - cx) > track_w * .32
    return True


def _build_drop_pegs(kind, peg_rng, left, right, top_y, finish_y, h, racer_radius, peg_radius):
    """Staggered pegs with playable gates and rail-attached edge bumpers.

    Free peg gaps remain over 3.2 racer radii even after jitter, wider
    than a rotating square's 2.4-radius diagonal. Complete gate pairs
    interrupt straight paths while retaining room to bounce through.
    """
    track_w = right - left
    cx = (left + right) / 2
    row_spacing = racer_radius * 5.5
    # The outside pegs overlap the rail: a falling body can only meet their
    # inward face, never enter a narrow gravity pocket between peg and rail.
    edge_offset = racer_radius*.35
    columns = math.ceil((track_w-2*edge_offset)/(racer_radius*5))+1
    col_spacing = (track_w-2*edge_offset)/(columns-1)
    y_start = top_y + h * 0.24
    y_end = finish_y - h * 0.14
    pegs = []
    row_ys = [y_start+i*row_spacing for i in range(max(0, math.ceil((y_end-y_start)/row_spacing)))]
    gates = _drop_gate_rows(kind, row_ys, top_y, finish_y, track_w, racer_radius, peg_radius)
    base_x = left+edge_offset
    for row_i, y in enumerate(row_ys):
        progress = 0.0 if y_end <= y_start else (y - y_start) / (y_end - y_start)
        # Alternate the *retained* sparse rows, not the discarded rows.
        phase = gates.get(row_i, (row_i//2 if kind in ("blade_storm", "orbit_run") else row_i) % 2)
        x = base_x + phase*col_spacing/2
        col_i = 0
        while x <= right-edge_offset+1e-6:
            if row_i in gates or _drop_peg_keep(kind, row_i, col_i, x, cx, track_w, col_spacing, progress):
                jx = peg_rng.uniform(-peg_radius * 0.35, peg_radius * 0.35)
                jy = peg_rng.uniform(-peg_radius * 0.35, peg_radius * 0.35)
                px, py = x + jx, y + jy
                # Leave a full racer-width lane around the blade sweep.
                # A rotating solid blade must not crush racers into pegs.
                clearance = peg_radius * 1.8 + racer_radius * 2.5
                if all(math.hypot(px - (left + track_w * offset[0] if offset else cx),
                                  py - (top_y + (finish_y - top_y) * frac))
                       >= track_w * length / 2 + clearance
                       for frac, length, *offset in DROP_ARENA_SPINNERS[kind]):
                    palette = DROP_ARENA_STYLES[kind]
                    color = _mix_color(palette["obstacle"], palette["accent"], .25 if len(pegs) % 2 else 0)
                    pegs.append((px, py, color))
            x += col_spacing
            col_i += 1
    return pegs


def simulate_drop(w, h, seed, fps=24, max_seconds=22, min_seconds=8, n_racers=None,
                  forced_racers=None, arena_kind=None):
    """Gravity-driven descent: no target/steering state per racer at all —
    each physics step is just space.step(dt) plus bookkeeping. Camera later
    follows whichever racer is currently furthest down, the same 'leader'
    idea build_race_clip already uses for its own camera."""
    _validate_simulation(w, h, fps, max_seconds, min_seconds, n_racers, forced_racers)
    if arena_kind is not None and arena_kind not in DROP_ARENA_KINDS:
        raise ValueError(f"Unknown drop arena: {arena_kind}")
    rng = random.Random(seed)

    if forced_racers is not None:
        racers = [dict(r) for r in forced_racers]
        n_racers = len(racers)
    else:
        if n_racers is None:
            n_racers = rng.choice([3, 4, 5])
        racers = [dict(r) for r in rng.sample(RACER_POOL, n_racers)]
    # Keep each character's signature colour and emblem across modes.

    border_w = w * 0.06
    left, right = border_w, w - border_w
    track_w = right - left
    # Fixed small-marble sizing (independent of n_racers) — a radius sized
    # off n_racers alone (as race/battle's cell sizing does) made racers
    # WIDER than the gap between adjacent pegs at low racer counts, wedging
    # them permanently between two pegs instead of threading the Plinko
    # field. Peg spacing below is sized in racer-radius units specifically
    # to keep every gap comfortably wider than a racer's diameter.
    racer_radius = track_w * 0.042
    peg_radius = racer_radius * 0.5

    top_y = h * 0.16
    track_h = h * 3.4
    finish_y = top_y + track_h

    space = pymunk.Space()
    space.gravity = (0, DROP_GRAVITY)
    space.damping = 0.999

    for x in (left, right):
        seg = pymunk.Segment(space.static_body, (x, top_y - h * 0.1), (x, finish_y + h * 0.05), 6)
        seg.elasticity = DROP_WALL_ELASTICITY
        seg.friction = 0.15
        seg.collision_type = WALL_TYPE
        space.add(seg)

    # Board layout: picked per-seed from DROP_ARENA_KINDS, see there for
    # what each one looks like.
    peg_rng = random.Random(hashlib.sha256((str(seed) + "pegs").encode()).hexdigest())
    # Consume the same choice for explicit and automatic selection so a
    # recorded seed + arena ID reproduces its exact obstacle placement.
    selected_kind = peg_rng.choice(DROP_ARENA_KINDS)
    arena_kind = selected_kind if arena_kind is None else arena_kind
    arena_style = DROP_ARENA_STYLES[arena_kind]
    pegs = _build_drop_pegs(arena_kind, peg_rng, left, right, top_y, finish_y, h, racer_radius, peg_radius)
    # Peg rows stagger from the left rail and blades alternate one spin
    # direction, which favoured the leftmost lane (classic_plinko, blade_storm).
    # Mirroring half the boards cancels that bias without changing any layout.
    mirror = random.Random(f"{seed}:mirror").random() < 0.5
    if mirror:
        pegs = [(left + right - px, py, pcolor) for (px, py, pcolor) in pegs]
    for (px, py, _pcolor) in pegs:
        shape = pymunk.Circle(space.static_body, peg_radius, offset=(px, py))
        shape.elasticity = DROP_PEG_ELASTICITY
        shape.friction = 0.1
        shape.collision_type = WALL_TYPE
        space.add(shape)

    # Spinning kinematic blades for extra chaos partway down — pymunk
    # auto-integrates a kinematic body's angle from angular_velocity every
    # space.step, so no manual per-frame rotation bookkeeping needed.
    blades = []
    for bi, (frac, len_frac, *offset) in enumerate(DROP_ARENA_SPINNERS[arena_kind]):
        by = top_y + track_h * frac
        bx = left + track_w * offset[0] if offset else (left + right) / 2
        blen = track_w * len_frac
        bbody = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        bbody.position = (left + right - bx if mirror else bx, by)
        bbody.angular_velocity = (1 if bi % 2 == 0 else -1) * peg_rng.uniform(1.4, 2.2)
        bbody.angular_velocity *= DROP_ARENA_SPIN_SPEED.get(arena_kind, 1.0) * (-1 if mirror else 1)
        bshape = pymunk.Segment(bbody, (-blen / 2, 0), (blen / 2, 0), peg_radius * 0.8)
        bshape.elasticity = DROP_PEG_ELASTICITY
        bshape.friction = 0.1
        bshape.collision_type = WALL_TYPE
        space.add(bbody, bshape)
        blades.append({"body": bbody, "len": blen, "thickness": peg_radius * 0.8,
                        "color": arena_style["accent"]})

    finish_shape = pymunk.Segment(space.static_body, (left, finish_y), (right, finish_y), 4)
    finish_shape.sensor = True
    finish_shape.collision_type = FINISH_TYPE
    space.add(finish_shape)

    bodies, shapes = [], []
    half = racer_radius * 0.85
    spacing = track_w / (n_racers + 1)
    spawn_jitter = []
    for i in range(n_racers):
        jx, jy = rng.uniform(-8, 8), rng.uniform(-6, 6)
        spawn_jitter.append((jx, jy))
        cx = left + spacing * (i + 1) + jx
        cy = top_y + jy
        mass = racers[i]["weight"]
        body = pymunk.Body(mass=mass, moment=pymunk.moment_for_box(mass, (half * 2, half * 2)))
        body.position = (cx, cy)
        body.angle = rng.uniform(-0.3, 0.3)
        shape = pymunk.Poly(body, [(-half, -half), (half, -half), (half, half), (-half, half)])
        shape.elasticity = DROP_RACER_ELASTICITY
        shape.friction = 0.2
        shape.collision_type = RACER_TYPE_BASE + i
        space.add(body, shape)
        bodies.append(body)
        shapes.append(shape)

    if n_racers > 8 or any(space.shape_query(shape) for shape in shapes):
        # Larger rosters need multiple rows. Keep valid established starts
        # unchanged, but also repair actual overlap in small video sizes.
        # Include rotation and jitter in the clearance; draw the grid with
        # a separate RNG so roster order never reserves its front row.
        reach = half * (math.cos(0.3) + math.sin(0.3))
        capacity = max(1, min(8, int(track_w / (2 * reach + 2 * 8 + 1)) - 1))
        row_count = math.ceil(n_racers / capacity)
        starts = []
        for row in range(row_count):
            count = (n_racers + row_count - row - 1) // row_count
            spacing = track_w / (count + 1)
            offset = spacing * (0.25 if row % 2 else -0.25)
            starts.extend((left + spacing * (col + 1) + offset,
                           top_y + row * (2 * reach + 2 * 6 + 1)) for col in range(count))
        random.Random(f'{seed}:drop-starting-grid').shuffle(starts)
        for body, (cx, cy), (jx, jy) in zip(bodies, starts, spawn_jitter):
            body.position = (cx + jx, cy + jy)
            space.reindex_shapes_for_body(body)

    finished = [False] * n_racers
    active = [True] * n_racers
    winner_idx_box = [None]
    finish_log = []
    bump_log = []
    obstacle_contacts = [set() for _ in range(n_racers)]
    motion_impacts = ImpactRecorder(n_racers, RACER_TYPE_BASE, racer_radius, PHYSICS_HZ)
    step_counter = {"n": 0}

    def on_begin(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        if FINISH_TYPE in (ct1, ct2):
            other = ct2 if ct1 == FINISH_TYPE else ct1
            idx = other - RACER_TYPE_BASE
            if 0 <= idx < n_racers and not finished[idx]:
                finished[idx] = True
                active[idx] = False
                finish_log.append((step_counter["n"], idx, bodies[idx].position.x, bodies[idx].position.y))
                if winner_idx_box[0] is None:
                    winner_idx_box[0] = idx
        return True

    def on_post_solve(arbiter, space_, data):
        ct1, ct2 = arbiter.shapes[0].collision_type, arbiter.shapes[1].collision_type
        impulse = arbiter.total_impulse.length
        if impulse < 0.5:
            return
        cps = arbiter.contact_point_set.points
        if not cps:
            return
        motion_impacts.record(arbiter, step_counter["n"])
        cx_, cy_ = cps[0].point_a.x, cps[0].point_a.y
        intensity = min(1.0, impulse / 300.0)
        # Contact telemetry distinguishes an actual obstacle course from a
        # clear side lane. Rails and racer-vs-racer bumps do not count.
        if impulse >= 40:
            for shape, other in (arbiter.shapes, tuple(reversed(arbiter.shapes))):
                idx = shape.collision_type-RACER_TYPE_BASE
                if (0 <= idx < n_racers and other.collision_type == WALL_TYPE and
                    (isinstance(other, pymunk.Circle) or other.body.body_type == pymunk.Body.KINEMATIC)):
                    obstacle_contacts[idx].add(other)
        if ct1 == WALL_TYPE or ct2 == WALL_TYPE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "wall"))
        elif ct1 >= RACER_TYPE_BASE and ct2 >= RACER_TYPE_BASE:
            if len(bump_log) < 4000:
                bump_log.append((step_counter["n"], cx_, cy_, intensity, "racer"))

    space.on_collision(begin=on_begin, post_solve=on_post_solve)

    dt = 1.0 / PHYSICS_HZ
    steps_per_frame = max(1, PHYSICS_HZ // fps)
    max_steps = int(max_seconds * PHYSICS_HZ)

    frames = []
    finish_frame_flags = {}
    bump_frame_flags = {}
    frame_idx = 0
    last_frame_step = 0

    while step_counter["n"] < max_steps:
        step_counter["n"] += 1
        _step_and_order_finishes(space, dt, shapes, active, finish_log, winner_idx_box,
                                finish_shape.bb.bottom)
        _remove_inactive(space, bodies, shapes, active)

        decisive = not any(active) or bool(finish_log)
        if (step_counter["n"] % steps_per_frame == 0
                or step_counter["n"] == max_steps or decisive):
            pos = []
            for i in range(n_racers):
                if active[i]:
                    b = bodies[i]
                    pos.append((b.position.x, b.position.y, -math.degrees(b.angle)))
                else:
                    pos.append(None)
            frames.append({"pos": pos, "active": list(active), "finished": list(finished), "n_finished": len(finish_log), "step": step_counter["n"],
                            "blade_angles": [-math.degrees(bl["body"].angle) for bl in blades]})
            frame_idx += 1

            if finish_log and finish_log[-1][0] > last_frame_step:
                events = [(fl[1], fl[2], fl[3]) for fl in finish_log if fl[0] > last_frame_step]
                if events:
                    finish_frame_flags[frame_idx - 1] = events

            recent_bumps = [b for b in bump_log if b[0] > last_frame_step]
            if recent_bumps:
                best = max(recent_bumps, key=lambda b: b[3])
                bump_frame_flags[frame_idx - 1] = (best[1], best[2], best[3], best[4])

            last_frame_step = step_counter["n"]
            if decisive:
                break

    if winner_idx_box[0] is not None:
        winner_idx = winner_idx_box[0]
    else:
        # Nobody reached the finish within max_seconds (rare) — whoever got
        # furthest down (largest y, our 'leader' axis) is the winner.
        winner_idx = max(range(n_racers), key=lambda i: bodies[i].position.y)

    finished_order_list = [fl[1] for fl in finish_log]
    remaining = sorted((i for i in range(n_racers) if i not in finished_order_list),
                        key=lambda i: -bodies[i].position.y)
    full_ranking = finished_order_list + remaining
    if winner_idx not in full_ranking:
        full_ranking = [winner_idx] + [i for i in full_ranking if i != winner_idx]

    finale_frames = math.ceil(VICTORY_SECONDS * fps)
    if frames:
        last = dict(frames[-1])
        last["pos"] = list(last["pos"])
        for _ in range(finale_frames):
            frames.append(dict(last))

    return {
        "frames": frames,
        "finish_frame_flags": finish_frame_flags,
        "bump_frame_flags": bump_frame_flags,
        "motion_impacts": tuple(motion_impacts.events),
        "racers": racers,
        "n_racers": n_racers,
        "winner_idx": winner_idx,
        "winner_name": racers[winner_idx]["name"],
        "winner_finished": winner_idx in finished_order_list,
        "result_reason": "finish" if finished_order_list else "timeout",
        "finish_order": finished_order_list,
        "n_finished_total": len(finish_log),
        "full_ranking": full_ranking,
        "pegs": pegs,
        "peg_radius": peg_radius,
        "blades": blades,
        "racer_radius": racer_radius,
        "left": left,
        "right": right,
        "top_y": top_y,
        "track_h": track_h,
        "finish_y": finish_y,
        "fps": fps,
        "w": w,
        "h": h,
        "theme": {"floor": arena_style["floor"], "particle": arena_style["accent"],
                  "accent": arena_style["accent"]},
        "finale_start": len(frames) - finale_frames,
        "seed": seed,
        "arena_kind": arena_kind,
        "arena_name": arena_style["name"],
        "obstacle_contacts": [len(contacts) for contacts in obstacle_contacts],
    }


def draw_drop_background(race):
    """Bake the complete static track once; frames only rotate the blades."""
    w, h = race["w"], race["h"]
    left, right = race["left"], race["right"]
    top_y, finish_y = race["top_y"], race["finish_y"]
    kind = race.get("arena_kind", "classic_plinko")
    style = DROP_ARENA_STYLES[kind]
    floor, rail, accent = style["floor"], style["rail"], style["accent"]
    image_h = int(math.ceil(finish_y+h*.15))
    img = Image.new("RGBA", (w, image_h), (*floor, 255))
    d = ImageDraw.Draw(img)
    gutter = _mix_color(floor, rail, .16)
    d.rectangle((0, 0, left, image_h), fill=(*gutter, 255))
    d.rectangle((right, 0, w, image_h), fill=(*gutter, 255))
    marking = _mix_color(floor, rail, .10)
    # Restrained floor markings distinguish rotor chambers from colliders.
    for bl in race["blades"]:
        bx, by = bl["body"].position
        radius = bl["len"]/2 + race["racer_radius"]*.55
        d.ellipse((bx-radius, by-radius, bx+radius, by+radius),
                  outline=(*marking, 255), width=max(1, round(w*.002)))
        if kind == "orbit_run":
            d.ellipse((bx-radius*.82, by-radius*.82, bx+radius*.82, by+radius*.82),
                      outline=(*marking, 255), width=max(1, round(w*.001)))
    # Progress ticks sit outside the travel lane, never looking like pegs.
    for i in range(1, 10):
        y = top_y + race["track_h"]*i/10
        for a, b in ((left*.45, left*.85), (right+(w-right)*.15, right+(w-right)*.55)):
            d.line((a, y, b, y), fill=(*rail, 255), width=max(1, round(w*.002)))

    radius = race["racer_radius"]
    start_fill = _mix_color(floor, accent, .22)
    d.rectangle((left, top_y-radius*1.3, right, top_y+radius*1.5), fill=(*start_fill, 255))
    d.text(((left+right)/2, top_y-radius*3.5), style["name"].upper(), anchor="mt",
           font=get_font(max(10, int(w*.036))), fill=(*rail, 255))
    d.text(((left+right)/2, top_y-radius*1.95), "START GATE", anchor="mt",
           font=get_font(max(8, int(w*.018))), fill=(*rail, 255))
    d.line((left, top_y+radius*1.5, right, top_y+radius*1.5),
           fill=(*_mix_color(floor, accent, .65), 255), width=max(2, round(w*.003)))

    pr = race["peg_radius"]
    depth = max(1, round(pr*.22))
    shadow = _mix_color(floor, rail, .28)
    for px, py, color in race["pegs"]:
        d.ellipse((px-pr+depth, py-pr+depth, px+pr+depth, py+pr+depth), fill=(*shadow, 255))
        d.ellipse((px-pr, py-pr, px+pr, py+pr), fill=(*color, 255),
                  outline=(*rail, 255), width=max(1, round(pr*.10)))
        d.arc((px-pr*.72, py-pr*.72, px+pr*.72, py+pr*.72), 205, 310,
              fill=(*_mix_color(color, (255,255,255), .55), 255), width=max(1, round(pr*.16)))

    d.rectangle((left, finish_y, right, image_h), fill=(27, 116, 91, 255))
    _draw_finish_stripe(d, left, right, finish_y, max(10, w*.035), w*.055)
    d.text(((left+right)/2, finish_y+h*.025), "FINISH", anchor="mt",
           font=get_font(max(12, int(w*.05))), fill=(244, 255, 250, 255))
    rail_width = max(3, round(w*.009))
    for x in (left, right):
        d.line((x+rail_width*.25, 0, x+rail_width*.25, image_h),
               fill=(*shadow, 255), width=rail_width+max(1, rail_width//3))
        d.line((x, 0, x, image_h), fill=(*rail, 255), width=rail_width)
        d.line((x-rail_width*.25, 0, x-rail_width*.25, image_h),
               fill=(*_mix_color(rail, (255,255,255), .28), 255), width=max(1, rail_width//4))
    return img


def build_drop_clip(race):
    """Renders simulate_drop's output. Camera/HUD/intro/win-banner scaffold
    mirrors build_race_clip; the maze image is replaced by a procedurally
    cached peg field + side walls. Only spinning blades and racers are
    drawn afresh for each frame."""
    from moviepy import VideoClip

    w, h, fps = race["w"], race["h"], race["fps"]
    frames = race["frames"]
    racers = race["racers"]
    n = race["n_racers"]
    finale_start = race["finale_start"]
    n_frames = len(frames)
    left, right = race["left"], race["right"]
    top_y, track_h, finish_y = race["top_y"], race["track_h"], race["finish_y"]
    blades = race["blades"]
    racer_radius = race["racer_radius"]
    arena_style = DROP_ARENA_STYLES[race.get("arena_kind", "classic_plinko")]

    ICON_SIZE = int(racer_radius * 2.4)
    icons = [make_racer_icon(r["color"], ICON_SIZE, name=r["name"]) for r in racers]

    HUD_MARGIN = _video_hud_height(w, h)
    viewport_h = h - HUD_MARGIN
    track_img = _with_shorts_footer(draw_drop_background(race), viewport_h)
    track_img_h = track_img.height

    # Falling racers chase from above: holding the leader lower in frame
    # keeps ~70% of the field on screen instead of ~58% (40-seed audit).
    camera_tops = _camera_positions(race, track_img_h, viewport_h, lead_frac=0.6, average=False)
    motion = VideoMotion(race, camera_tops, viewport_h, PHYSICS_HZ)
    views = motion.presentation(_presentation_states(race, camera_tops, viewport_h))
    accent = arena_style["accent"]

    ambient_particles = _make_ambient_particles(race["seed"], 14, w, h)

    def _draw_track(crop_top, crop_bottom, blade_angles):
        img = track_img.crop((0, crop_top, w, crop_bottom))
        d = ImageDraw.Draw(img, "RGBA")
        for bl, ang in zip(blades, blade_angles):
            bx, by = bl["body"].position
            ry = by - crop_top
            half_len = bl["len"] / 2
            if ry+half_len < 0 or ry-half_len > img.height:
                continue
            rad = math.radians(-ang)
            dx, dy = math.cos(rad) * half_len, math.sin(rad) * half_len
            bcolor = bl["color"]
            bdark = arena_style["rail"]
            depth = max(1, round(bl["thickness"]*.3))
            d.line([(bx-dx+depth, ry-dy+depth), (bx+dx+depth, ry+dy+depth)],
                   fill=(*_mix_color(arena_style["floor"], bdark, .3), 255),
                   width=max(1, int(bl["thickness"]*2)))
            d.line([(bx - dx, ry - dy), (bx + dx, ry + dy)], fill=(*bcolor, 255),
                   width=max(1, int(bl["thickness"] * 2)))
            for sign in (-1, 1):
                d.ellipse([bx + sign * dx - bl["thickness"], ry + sign * dy - bl["thickness"], bx + sign * dx + bl["thickness"], ry + sign * dy + bl["thickness"]],
                          fill=(*bdark, 255))
            hub = bl["thickness"]*.8
            d.ellipse((bx-hub, ry-hub, bx+hub, ry+hub), fill=(*bdark, 255),
                      outline=(244,249,255,255), width=max(1, depth))
        return img

    def make_frame(t):
        in_intro = t < INTRO_SECONDS
        idx = 0 if in_intro else min(n_frames - 1, int((t-INTRO_SECONDS)*fps + 1e-6))
        st = frames[idx]
        cam_top = camera_tops[0] if in_intro else camera_tops[idx]

        crop_top = int(cam_top)
        crop_bottom = min(track_img_h, crop_top + viewport_h)
        track_slice = _draw_track(crop_top, crop_bottom, st.get("blade_angles", [0, 0]))
        img = Image.new("RGBA", (w, h), (*arena_style["floor"], 255))
        img.paste(track_slice, (0, HUD_MARGIN))

        d = ImageDraw.Draw(img, "RGBA")

        for p in ambient_particles:
            twinkle = 0.5 + 0.5 * math.sin(t * 1.6 + p["phase"])
            r = min(p["r"], w*.003)
            # Cosmetic glints stay in the gutters. A bright dot inside the
            # track can otherwise be mistaken for a physical peg.
            fraction = (p["x"] % (w/2))/(w/2)
            px = left*(.2+.5*fraction) if p["x"] < w/2 else right+(w-right)*(.3+.5*fraction)
            color = _mix_color(arena_style["floor"], (255,255,255), .35+.3*twinkle)
            d.ellipse([px-r, p["y"]-r, px+r, p["y"]+r], fill=(*color, 255))

        motion.paint(img, idx, crop_top, HUD_MARGIN, icons, in_intro)

        if not in_intro:
            motion.apply_camera(img, idx, crop_top, HUD_MARGIN)
            _draw_race_events(img, race, idx, crop_top, HUD_MARGIN, views[idx])
        _draw_video_hud(img, race, st, "MARBLE DROP", accent, in_intro, idx >= finale_start and not in_intro, views[idx])
        if in_intro:
            _draw_countdown(img, t, accent)
        elif idx >= finale_start:
            _draw_result_card(img, race, (idx - finale_start) / (fps * 0.3), accent,
                              (idx - finale_start) / fps)

        return np.array(img.convert("RGB"))

    duration = INTRO_SECONDS + n_frames / fps
    clip = VideoClip(make_frame, duration=duration)
    clip.fps = fps
    return clip


# --- Wording variety --------------------------------------------------

WIN_TEXT_TEMPLATES = ["{name} WINS!", "{name} TAKES THE MAZE!", "{name} FINDS THE WAY!", "{name} CROSSES FIRST!"]
# Used instead of WIN_TEXT_TEMPLATES when time simply runs out with nobody
# having actually crossed the finish line (can happen with a longer maze/
# more racers) — the normal templates all assert a finish-line crossing
# that didn't happen, which read as a broken/contradictory video next to
# a "FINISHED: 0/N" counter still showing zero.
TIMEOUT_WIN_TEXT_TEMPLATES = ["{name} LEADS AT TIME-OUT!", "TIME'S UP! {name} LEADS!", "{name} GOES FARTHEST!"]
BATTLE_WIN_TEXT_TEMPLATES = ["{name} SURVIVES!", "{name} IS LAST STANDING!", "{name} WINS THE ARENA!", "{name} TAKES IT ALL!"]
FIGHT_WORD_TEMPLATES = ["GO!", "RACE!", "RUN!", "MOVE!"]


def _pick_variant(seed, salt, templates):
    rng = random.Random(hashlib.sha256((str(seed) + salt).encode()).hexdigest())
    return rng.choice(templates)


_TEXT_PROBE = ImageDraw.Draw(Image.new("RGB", (1, 1)))


def _fit_text_font(text, font, max_w):
    """Shrinks a font (by re-fetching smaller sizes from get_font's cache)
    until `text` fits within max_w — a win-banner template with a longer
    racer name, or one of the longer TIMEOUT_WIN_TEXT_TEMPLATES, can
    otherwise render wider than the frame and get clipped off both edges."""
    while _TEXT_PROBE.textlength(text, font=font) > max_w and font.size > 8:
        font = get_font(max(8, font.size - 2))
    return font


SHORTS_FOOTER_FRAC = 0.25  # YouTube Shorts covers the bottom of the frame with its caption


def _with_shorts_footer(track_img, viewport_h, fill=None):
    """Extend the track below its finish (a solid fill, or its last row
    repeated) so the camera can lift the finish line clear of the Shorts
    caption overlay."""
    pad = int(viewport_h * SHORTS_FOOTER_FRAC)
    out = Image.new(track_img.mode, (track_img.width, track_img.height + pad),
                    (*fill, 255) if fill else 0)
    out.paste(track_img, (0, 0))
    if not fill:
        edge = track_img.crop((0, track_img.height - 1, track_img.width, track_img.height))
        out.paste(edge.resize((track_img.width, pad)), (0, track_img.height))
    return out


def _camera_positions(race, world_h, viewport_h, lead_frac=0.36, average=False):
    """Follow visible action, then hold the finish when its body disappears."""
    tops, previous = [], None
    finish_y = None
    finishers = set()
    required = race.get("qualifier_count", 1)
    smoothing = 1 - (1 - 0.06) ** (60 / race["fps"])
    for idx, frame in enumerate(race["frames"]):
        events = race.get("finish_frame_flags", {}).get(idx, [])
        finishers.update(event[0] for event in events)
        if events and finish_y is None and len(finishers) >= required:
            finish_y = events[-1][2]
        points = [p[1] for p in frame["pos"] if p is not None]
        lead = (sum(points) / len(points) if average else max(points)) if points else previous
        if average and points and max(points) - min(points) > viewport_h * .7:
            # A mean between distant groups can show an entirely empty maze.
            # Follow the largest visible group; stay with the current group
            # when equally sized packs split to avoid alternating camera cuts.
            ordered = sorted(points)
            groups = [[y for y in ordered if start <= y <= start + viewport_h * .7]
                      for start in ordered]
            group = max(groups, key=lambda ys: (len(ys), -abs(sum(ys)/len(ys) - (previous if previous is not None else lead))))
            lead = sum(group) / len(group)
        if finish_y is not None:
            lead = finish_y
        if lead is None:
            lead = 0.0
        previous = lead if previous is None else previous + smoothing * (lead - previous)
        top = max(0.0, min(previous - viewport_h * lead_frac, max(0.0, world_h - viewport_h)))
        focus = points if finish_y is None else [finish_y]
        if focus and not any(top <= y <= top + viewport_h for y in focus):
            # Reframe if a followed group disappears or a deciding finish
            # would otherwise happen outside the camera's current view.
            previous = min(focus, key=lambda y: abs(y-previous))
            top = max(0.0, min(previous - viewport_h * lead_frac, max(0.0, world_h - viewport_h)))
        tops.append(top)
    return tops


def _video_hud_height(w, h):
    return int(h * (.16 if h >= w else .20))


def _presentation_states(race, camera_tops, viewport_h):
    """Build frame-local places and visibility, using only events so far."""
    places = [None] * race["n_racers"]
    count = 0
    states = []
    radius = race["geo"].racer_radius if "geo" in race else race.get("racer_radius", 0)
    for fi, (frame, top) in enumerate(zip(race["frames"], camera_tops)):
        for racer_idx, _, _ in race.get("finish_frame_flags", {}).get(fi, []):
            if places[racer_idx] is None:
                count += 1
                places[racer_idx] = count
        directions = []
        for active, position in zip(frame["active"], frame["pos"]):
            if not active or position is None:
                directions.append(None)
            elif position[1] + radius < top:
                directions.append("above")
            elif position[1] - radius > top + viewport_h:
                directions.append("below")
            else:
                directions.append(None)
        states.append({"places": tuple(places), "directions": tuple(directions)})
    return states


def _draw_race_events(img, race, idx, camera_top, hud_height, view):
    """Readable event labels with the same lifetime at every rendering FPS."""
    lifetime = .85
    fps = race["fps"]
    events = []
    for kind, key in (("finish", "finish_frame_flags"), ("out", "elim_frame_flags")):
        for fi in range(max(0, idx-math.ceil(lifetime*fps)), idx+1):
            age = (idx-fi)/fps
            if age >= lifetime:
                continue
            for racer_idx, x, y in race.get(key, {}).get(fi, []):
                events.append((fi, kind, racer_idx, x, y, age))
    if not events:
        return
    overlay = Image.new("RGBA", img.size)
    d = ImageDraw.Draw(overlay)
    w, h = img.size
    pad = max(3, int(min(w, h)*.014))
    used = []
    # HUD states retain every result; avoid covering the arena with a pile
    # of labels when several racers are eliminated on the same frame.
    for _, kind, racer_idx, x, y, age in sorted(events, key=lambda e:e[0], reverse=True)[:4]:
        name = race["racers"][racer_idx]["name"]
        place = view["places"][racer_idx]
        if kind == "out":
            reason = race.get("elimination_reasons", {}).get(racer_idx, "impact").upper()
            label, color = f"{name} OUT / {reason}", (255,136,143)
        elif race.get("qualifier_count", 1) > 1 and place is not None and place <= race["qualifier_count"]:
            label, color = f"{name} QUALIFIED / #{place}", (99,239,188)
        else:
            label, color = f"{name} FINISHED / #{place}", (237,247,255)
        font = _fit_text_font(label, get_font(max(10, int(h*.020))), w*.90-2*pad)
        bounds = d.textbbox((0,0), label, font=font)
        box_w = d.textlength(label, font=font)+2*pad
        box_h = bounds[3]-bounds[1]+2*pad
        camera = view.get("camera")
        if camera:
            cx, cy, cw, ch = camera
            x, y = (x-cx)*w/cw, (y-cy)*(h-hud_height)/ch+camera_top
        left = max(pad, min(x-box_w/2, w-pad-box_w))
        base_y = y-camera_top+hud_height-age*h*.035
        for offset in (0,-1,1,-2,2,-3,3,-4,4):
            top = max(hud_height+pad, min(base_y+offset*(box_h+pad), h-pad-box_h))
            rect = (left, top, left+box_w, top+box_h)
            if not any(rect[0] < r[2]+pad and rect[2] > r[0]-pad and
                       rect[1] < r[3]+pad and rect[3] > r[1]-pad for r in used):
                break
        used.append(rect)
        opacity = max(0, 1-age/lifetime)
        d.rounded_rectangle(rect, radius=pad, fill=(15,20,31,int(235*opacity)))
        d.text((left+pad,top+pad),label,anchor="lt",font=font,fill=(*color,int(255*opacity)))
    img.alpha_composite(overlay)


@lru_cache(maxsize=256)
def _hud_portrait(name, color, size):
    return make_racer_icon(color, size, name=name)


def _draw_video_hud(img, race, frame, mode, accent, in_intro=False, is_final=False, view=None):
    w, h = img.size
    height, pad = _video_hud_height(w, h), int(min(w, h) * 0.035)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, height), fill=(15, 20, 31, 255))
    status = "GET READY" if in_intro else "RESULT" if is_final else "LIVE"
    qualifiers = race.get("qualifier_count", 1)
    rule = "FINISH OR SURVIVE" if mode == "BATTLE ROYALE" else (
        f"TOP {qualifiers} ADVANCE" if qualifiers > 1 else "FIRST TO FINISH")
    d.text((pad, height * .06), f"{status}  /  {rule}", anchor="lt",
           font=get_font(max(8, int(height * .10))), fill=(157, 173, 194, 255))
    title = race.get("heat_title") or race.get("arena_name", mode)
    title_font = _fit_text_font(title, get_font(int(height * .23)), w * .68)
    d.text((pad, height * .22), title, anchor="lt", font=title_font, fill=(245, 248, 255, 255))
    elapsed = 0 if in_intro else frame.get("step", 0) / PHYSICS_HZ
    if mode == "BATTLE ROYALE":
        until_storm = max(0, race["max_seconds"] * BATTLE_ZONE_SHRINK_START_FRAC - elapsed)
        exposed = sum(active and exposure > 0 for active, exposure in
                      zip(frame["active"], frame.get("storm_exposure", [])))
        storm = f"STORM IN {until_storm:.1f}s" if until_storm > 0 else (
            f"{exposed} IN STORM" if exposed else "STORM ACTIVE")
        detail = f"{frame.get('n_alive', race['n_racers'])} IN PLAY  /  {storm}"
    elif qualifiers > 1:
        qualified = min(qualifiers, frame.get("n_finished", 0))
        remaining = qualifiers-qualified
        next_spot = f"{remaining} SPOT{'S' if remaining != 1 else ''} LEFT" if remaining else "HEAT COMPLETE"
        detail = f"{qualified}/{qualifiers} QUALIFIED  /  {next_spot}"
    else:
        detail = f"{frame.get('n_finished', 0)} FINISHED  /  {race['n_racers']} RACERS"
    detail_font = _fit_text_font(detail, get_font(max(8, int(height * .11))), w-pad*2)
    d.text((pad, height * .49), detail, anchor="lt", font=detail_font, fill=(*accent, 255))
    timer = f"{elapsed:04.1f}s"
    font = get_font(max(12, int(height * .20)))
    tw = d.textlength(timer, font=font)
    box = (w - tw - pad * 1.6, height * .18, w - pad, height * .44)
    d.rounded_rectangle(box, radius=max(4, height * 0.07), fill=(29, 39, 55, 255))
    d.text(((box[0]+box[2])/2, (box[1]+box[3])/2), timer, anchor="mm", font=font, fill=(239, 246, 255, 255))

    columns = min(race["n_racers"], 4 if h >= w else 8)
    rows = math.ceil(race["n_racers"] / columns)
    gap = max(2, int(w * .008))
    cell_w = (w - 2*pad - (columns-1)*gap) / columns
    cell_h = height * .32 / rows
    for i, racer in enumerate(race["racers"]):
        x = pad + (i % columns) * (cell_w + gap)
        y = height * .64 + (i // columns) * cell_h
        alive = frame["active"][i]
        finished = frame.get("finished", [False] * race["n_racers"])[i]
        exposure = frame.get("storm_exposure", [0] * race["n_racers"])[i]
        in_danger = alive and exposure > 0 and not in_intro
        fill = (29, 39, 55, 255) if alive or finished else (22, 27, 38, 255)
        if in_danger:
            fill = (87, 30, 45, 255)
        d.rounded_rectangle((x, y, x+cell_w, y+cell_h-gap), radius=max(2,cell_h*.15), fill=fill)
        size = max(8, int(cell_h-gap-2))
        portrait = _hud_portrait(racer["name"], tuple(racer["color"]), size)
        img.alpha_composite(portrait, (int(x+2), int(y+1)))
        label = racer["name"]
        text_x = x+size+gap+2
        available_w = x+cell_w-text_x-gap
        badge_x = x+cell_w-gap
        direction = view["directions"][i] if view and not in_intro and not is_final else None
        if direction:
            arrow_w = max(5, int(cell_h*.23))
            arrow_y = y+(cell_h-gap)/2
            delta = arrow_w*.55 * (-1 if direction == "above" else 1)
            d.polygon([(badge_x-arrow_w/2, arrow_y+delta),
                       (badge_x-arrow_w, arrow_y-delta), (badge_x, arrow_y-delta)],
                      fill=(169,193,217,255))
            badge_x -= arrow_w+gap
            available_w -= arrow_w+gap
        place = view["places"][i] if view else None
        badge = None
        badge_color = (*accent, 255)
        if in_danger:
            remaining = math.ceil(max(0, BATTLE_STORM_KILL_SECONDS-exposure)*10)/10
            badge = f"{remaining:.1f}s"
            badge_color = (255,174,147,255)
        elif place is not None:
            badge = f"Q{place}" if qualifiers > 1 and place <= qualifiers else f"#{place}"
        if badge:
            badge_font = get_font(max(8, int(cell_h*.56)))
            available_w -= d.textlength(badge, font=badge_font) + gap
            d.text((badge_x, y+(cell_h-gap)/2), badge, anchor="rm", font=badge_font, fill=badge_color)
        font = _fit_text_font(label, get_font(max(9,int(min(cell_h*.72,height*.13)))), available_w)
        d.text((text_x, y+(cell_h-gap)/2), label, anchor="lm", font=font,
               fill=(239,246,255,255) if alive or finished else (106,119,140,255))
        if not alive and not finished:
            d.line((x+2,y+2,x+size,y+size),fill=(255,111,118,255),width=max(1,size//8))
        elif in_danger:
            end_x = x+2+(cell_w-4)*min(1, exposure/BATTLE_STORM_KILL_SECONDS)
            d.line((x+2,y+cell_h-gap,end_x,y+cell_h-gap),fill=(255,94,110,255),width=max(1,size//8))
        elif finished:
            d.line((x+2,y+cell_h-gap,x+cell_w-2,y+cell_h-gap),fill=(*accent,255),width=max(1,size//8))
        elif frame.get("armed", [False] * race["n_racers"])[i]:
            d.line((x+2,y+cell_h-gap,x+cell_w-2,y+cell_h-gap),fill=(255,208,88,255),width=max(1,size//8))
    d.rectangle((0, height - max(2, int(h * 0.002)), w, height), fill=(*accent, 255))


def _draw_countdown(img, t, accent):
    phase = t / INTRO_SECONDS * 3
    label = "3" if phase < 1 else "2" if phase < 2 else "1" if phase < 2.6 else "GO!"
    w, h = img.size
    d = ImageDraw.Draw(img)
    radius = min(w, h) * 0.14
    cx, cy = w / 2, h * 0.48
    d.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill=(15, 20, 31, 245),
              outline=(*accent, 255), width=max(2, int(radius * 0.04)))
    d.text((cx, cy), label, anchor="mm", font=get_font(int(radius * 1.08)), fill=(255, 255, 255, 255))


def _draw_result_card(img, race, fade, accent, elapsed=0.0):
    w, h = img.size
    card_w = int(w * (0.88 if h >= w else 0.56))
    card_h = int(min(h * 0.27, card_w * 0.52))
    x, y = (w-card_w)//2, int(h * 0.43 - card_h / 2)
    card = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle((x, y, x+card_w, y+card_h), radius=int(card_h * 0.09),
                        fill=(15, 20, 31, 248), outline=(*accent, 255), width=max(2, int(w*.003)))
    qualifiers = race.get('qualifier_count', 1)
    if qualifiers > 1:
        title = 'ADVANCE TO NEXT ROUND' if race['n_finished_total'] >= qualifiers else 'ADVANCE ON PROGRESS'
        title_font = _fit_text_font(title,get_font(int(card_h*.12)),card_w*.9)
        d.text((x+card_w/2,y+card_h*.09),title,anchor='mt',font=title_font,fill=(*accent,255))
        for place, idx in enumerate(race['full_ranking'][:qualifiers]):
            racer = race['racers'][idx]
            center = x+card_w*(place+.5)/qualifiers
            size = int(card_h*.44)
            icon = victory_tile(_hud_portrait(racer["name"], tuple(racer["color"]), size),
                                racer["name"], elapsed, size)
            card.alpha_composite(icon,(int(center-size/2),int(y+card_h*.29)))
            name = f"{place+1}. {racer['name']}"
            font = _fit_text_font(name,get_font(int(card_h*.13)),card_w/qualifiers*.85)
            d.text((center,y+card_h*.77),name,anchor='mt',font=font,fill=(245,250,255,255))
        card.putalpha(card.getchannel('A').point(lambda v: int(v*min(1,max(0,fade)))))
        img.alpha_composite(card)
        return
    reason = race.get("result_reason", "finish" if race["winner_finished"] else "timeout")
    label = "TIME LIMIT LEADER" if reason == "timeout" else "WINNER"
    caption = {"finish": "FIRST ACROSS THE LINE", "last_standing": "LAST RACER STANDING",
               "timeout": "FARTHEST PROGRESS AT TIME-OUT"}[reason]
    pad = card_w * 0.06
    icon_size = int(card_h * 0.52)
    icon = victory_tile(_hud_portrait(race["winner_name"], tuple(race["racers"][race["winner_idx"]]["color"]), icon_size),
                        race["winner_name"], elapsed, icon_size)
    card.alpha_composite(icon, (int(x+pad), int(y+card_h*.32)))
    tx = x+pad+icon_size+pad*.6
    d.text((x+pad, y+card_h*.09), label, font=get_font(max(10,int(card_h*.12))), fill=(*accent,255))
    name_font = _fit_text_font(race["winner_name"], get_font(int(card_h*.26)), x+card_w-pad-tx)
    d.text((tx, y+card_h*.33), race["winner_name"], font=name_font, fill=(255,255,255,255))
    font = _fit_text_font(caption, get_font(max(10,int(card_h*.10))), x+card_w-pad-tx)
    d.text((tx, y+card_h*.70), caption, font=font, fill=(172,190,211,255))
    card.putalpha(card.getchannel("A").point(lambda v: int(v * min(1,max(0,fade)))))
    img.alpha_composite(card)


# --- Rendering ---------------------------------------------------------

def build_race_clip(race):
    from moviepy import VideoClip

    w, h, fps = race["w"], race["h"], race["fps"]
    frames = race["frames"]
    racers = race["racers"]
    n = race["n_racers"]
    geo = race["geo"]
    theme = race["theme"]
    maze_img = race["maze_img"].convert("RGBA")
    finale_start = race["finale_start"]
    n_frames = len(frames)

    ICON_SIZE = int(geo.racer_radius * 2.6)
    icons = [make_racer_icon(r["color"], ICON_SIZE, name=r["name"]) for r in racers]

    HUD_MARGIN = _video_hud_height(w, h)
    viewport_h = h - HUD_MARGIN
    maze_img = _with_shorts_footer(maze_img, viewport_h, theme["border_a"])
    maze_img_h = maze_img.height

    camera_tops = _camera_positions(race, maze_img_h, viewport_h, average=False)
    motion = VideoMotion(race, camera_tops, viewport_h, PHYSICS_HZ)
    views = motion.presentation(_presentation_states(race, camera_tops, viewport_h))
    accent = theme["accent"]

    ambient_particles = _make_ambient_particles(race["seed"], 14, w, h)

    def make_frame(t):
        in_intro = t < INTRO_SECONDS
        idx = 0 if in_intro else min(n_frames - 1, int((t-INTRO_SECONDS)*fps + 1e-6))
        st = frames[idx]
        cam_top = camera_tops[0] if in_intro else camera_tops[idx]

        img = Image.new("RGBA", (w, h), (*theme["floor"], 255))
        crop_top = int(cam_top)
        crop_bottom = min(maze_img_h, crop_top + viewport_h)
        maze_slice = maze_img.crop((0, crop_top, w, crop_bottom))
        img.paste(maze_slice, (0, HUD_MARGIN))

        d = ImageDraw.Draw(img, "RGBA")

        for p in ambient_particles:
            twinkle = 0.5 + 0.5 * math.sin(t * 1.6 + p["phase"])
            r = p["r"]
            alpha = int(30 + 70 * twinkle)
            d.ellipse([p["x"] - r, p["y"] - r, p["x"] + r, p["y"] + r], fill=(*theme["particle"], alpha))

        motion.paint(img, idx, crop_top, HUD_MARGIN, icons, in_intro)

        if not in_intro:
            motion.apply_camera(img, idx, crop_top, HUD_MARGIN)
            _draw_race_events(img, race, idx, crop_top, HUD_MARGIN, views[idx])
        _draw_video_hud(img, race, st, "MAZE RACE", accent, in_intro, idx >= finale_start and not in_intro, views[idx])
        if in_intro:
            _draw_countdown(img, t, accent)
        elif idx >= finale_start:
            _draw_result_card(img, race, (idx - finale_start) / (fps * 0.3), accent,
                              (idx - finale_start) / fps)

        return np.array(img.convert("RGB"))

    duration = INTRO_SECONDS + n_frames / fps
    clip = VideoClip(make_frame, duration=duration)
    clip.fps = fps
    return clip


def build_battle_clip(race):
    """Battle-mode counterpart to build_race_clip: same camera/HUD/intro/
    result-card/motion scaffolding, adapted for a closed arena — camera
    tracks the alive-racer centroid instead of 'furthest along', HUD shows
    ALIVE count, a shrinking red zone-tint overlay replaces the finish
    stripe, weapon pickups are drawn until collected, and elimination
    pop-ups replace finish pop-ups. Racer icons are precomputed in both
    armed/unarmed variants (2 per racer) so the per-frame armed badge is a
    cheap variant swap instead of a fresh icon render (which would redo the
    shadow blur every frame)."""
    from moviepy import VideoClip

    w, h, fps = race["w"], race["h"], race["fps"]
    frames = race["frames"]
    racers = race["racers"]
    n = race["n_racers"]
    geo = race["geo"]
    theme = race["theme"]
    maze_img = race["maze_img"].convert("RGBA")
    finale_start = race["finale_start"]
    n_frames = len(frames)
    zone_state_fn = race["zone_state_fn"]
    zone_top, zone_bottom = race["zone_bounds"]

    ICON_SIZE = int(geo.racer_radius * 2.6)
    icons_unarmed = [make_racer_icon(r["color"], ICON_SIZE, armed=False, name=r["name"]) for r in racers]
    icons_armed = [make_racer_icon(r["color"], ICON_SIZE, armed=True, name=r["name"]) for r in racers]
    WEAPON_ICON_SIZE = int(geo.racer_radius * 1.6)
    weapon_icon = _make_weapon_icon(WEAPON_ICON_SIZE)

    HUD_MARGIN = _video_hud_height(w, h)
    viewport_h = h - HUD_MARGIN
    maze_img = _with_shorts_footer(maze_img, viewport_h, theme["border_a"])
    maze_img_h = maze_img.height

    camera_tops = _camera_positions(race, maze_img_h, viewport_h, average=True)
    motion = VideoMotion(race, camera_tops, viewport_h, PHYSICS_HZ)
    views = motion.presentation(_presentation_states(race, camera_tops, viewport_h))
    accent = (255, 157, 94)


    ambient_particles = _make_ambient_particles(race["seed"], 14, w, h)

    def make_frame(t):
        in_intro = t < INTRO_SECONDS
        idx = 0 if in_intro else min(n_frames - 1, int((t-INTRO_SECONDS)*fps + 1e-6))
        st = frames[idx]
        cam_top = camera_tops[0] if in_intro else camera_tops[idx]

        img = Image.new("RGBA", (w, h), (*theme["floor"], 255))
        crop_top = int(cam_top)
        crop_bottom = min(maze_img_h, crop_top + viewport_h)
        maze_slice = maze_img.crop((0, crop_top, w, crop_bottom))
        img.paste(maze_slice, (0, HUD_MARGIN))

        d = ImageDraw.Draw(img, "RGBA")

        for p in ambient_particles:
            twinkle = 0.5 + 0.5 * math.sin(t * 1.6 + p["phase"])
            r = p["r"]
            alpha = int(30 + 70 * twinkle)
            d.ellipse([p["x"] - r, p["y"] - r, p["x"] + r, p["y"] + r], fill=(*theme["particle"], alpha))

        if not in_intro:
            # Closing-zone tint: solid red fill over the whole arena extent
            # with a transparent hole punched out for the current safe
            # funnel (bounded above by the closing top wall, open all the
            # way down to the finish) — cut on a plain (non-blending) draw
            # context so the punch is a real overwrite-to-transparent
            # rather than a 0-alpha no-op blend.
            t_phys = st["step"] / PHYSICS_HZ
            top_y, s_left, s_right, _vy, _vx = zone_state_fn(t_phys)
            # Tint uses the same boundary as exposure detection. There is
            # no hidden solid wall or offset between visuals and physics.
            wt_margin = 0
            danger = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dd = ImageDraw.Draw(danger)
            arena_top_sy = max(HUD_MARGIN, zone_top - crop_top + HUD_MARGIN)
            arena_bottom_sy = min(h, zone_bottom - crop_top + HUD_MARGIN)
            if arena_bottom_sy > arena_top_sy:
                dd.rectangle([0, arena_top_sy, w, arena_bottom_sy], fill=(200, 30, 30, 85))
            safe_sy0 = max(HUD_MARGIN, top_y - wt_margin - crop_top + HUD_MARGIN)
            if arena_bottom_sy > safe_sy0:
                dd.rectangle([s_left - wt_margin, safe_sy0, s_right + wt_margin, arena_bottom_sy], fill=(0, 0, 0, 0))
            img.alpha_composite(danger)
            d = ImageDraw.Draw(img, "RGBA")
            boundary_y = top_y - crop_top + HUD_MARGIN
            # The camera follows racers below an advancing storm; once it
            # leaves the frame, a warning edge keeps the threat visible.
            storm_rows_above = (max(1, round((crop_top - top_y) / geo.cell))
                                if boundary_y <= HUD_MARGIN and top_y > zone_top + 1 else None)
            if HUD_MARGIN < boundary_y < h:
                d.line((s_left, boundary_y, s_right, boundary_y), fill=(255, 93, 90, 255),
                       width=max(2, int(w * 0.005)))
                label_font = get_font(max(10, int(h * 0.018)))
                label_y = max(HUD_MARGIN + 5, boundary_y - h * 0.031)
                d.text((s_left + w * 0.018, label_y), "STORM / FIND SAFE PASSAGE", font=label_font,
                       fill=(255, 245, 235, 255), stroke_width=2, stroke_fill=(111, 24, 34, 255))

            for k, (px, py) in enumerate(race["pickup_pos"]):
                collect_step = race["pickup_collect_step"][k]
                if collect_step is not None and st["step"] >= collect_step:
                    continue
                ry = py - crop_top + HUD_MARGIN
                bob = math.sin(t * 3.0 + k * 1.3) * geo.cell * 0.06
                img.alpha_composite(weapon_icon, (int(px - weapon_icon.width / 2),
                                                    int(ry + bob - weapon_icon.height / 2)))

        motion.paint(img, idx, crop_top, HUD_MARGIN, icons_unarmed, in_intro, icons_armed, angle_sign=-1)
        for i in range(n):
            pos = st["pos"][i]
            if pos is None:
                continue
            x, y, ang = pos
            ry = y - crop_top + HUD_MARGIN
            if ry < HUD_MARGIN - ICON_SIZE or ry > h + ICON_SIZE:
                continue
            exposure = st.get("storm_exposure", [0] * n)[i]
            if exposure > 0 and not in_intro:
                radius = ICON_SIZE * 0.68
                d.arc((x-radius, ry-radius, x+radius, ry+radius), start=-90,
                      end=-90 + 360 * min(1, exposure/BATTLE_STORM_KILL_SECONDS),
                      fill=(255, 70, 76, 255), width=max(2, int(w*.004)))

        if not in_intro:
            motion.apply_camera(img, idx, crop_top, HUD_MARGIN)
            if storm_rows_above:
                band = int(h * 0.045)
                glow = Image.new("RGBA", (w, band), (0, 0, 0, 0))
                gd = ImageDraw.Draw(glow)
                for row in range(band):
                    gd.line((0, row, w, row), fill=(200, 30, 30, int(150 * (1 - row / band) ** 1.6)))
                img.alpha_composite(glow, (0, HUD_MARGIN))
                ImageDraw.Draw(img, "RGBA").text(
                    (w / 2, HUD_MARGIN + band * 0.42),
                    f"▲ STORM {storm_rows_above} ROW{'S' if storm_rows_above != 1 else ''} ABOVE",
                    font=get_font(max(10, int(h * 0.016))), anchor="mm", fill=(255, 245, 235, 255),
                    stroke_width=2, stroke_fill=(111, 24, 34, 255))
            _draw_race_events(img, race, idx, crop_top, HUD_MARGIN, views[idx])
        _draw_video_hud(img, race, st, "BATTLE ROYALE", accent, in_intro, idx >= finale_start and not in_intro, views[idx])
        if in_intro:
            _draw_countdown(img, t, accent)
        elif idx >= finale_start:
            _draw_result_card(img, race, (idx - finale_start) / (fps * 0.3), accent,
                              (idx - finale_start) / fps)

        return np.array(img.convert("RGB"))

    duration = INTRO_SECONDS + n_frames / fps
    clip = VideoClip(make_frame, duration=duration)
    clip.fps = fps
    return clip


def hook_window(race, seconds=COLD_OPEN_SECONDS):
    """Choose action from the first two thirds, strictly before any finish.

    The choice never consults winner_idx. A moving collision preview gives
    context without revealing the eventual winner or showing a result card.
    """
    fps = race["fps"]
    end = min(race["finale_start"]-1, int(race["finale_start"]*.65))
    if race["finish_frame_flags"]:
        end = min(end, min(race["finish_frame_flags"])-1)
    end = max(0,end)
    span = min(max(1,int(seconds*fps)),end)
    bumps = [(fi,event[2]) for fi,event in race["bump_frame_flags"].items()
             if span <= fi <= end]
    peak = max(bumps,key=lambda p:p[1])[0] if bumps else end//2
    start = max(0,min(end-span,peak-int(span*.45)))
    return start, end


def _build_action_hook(race, builder, label, seconds):
    from moviepy import VideoClip
    source = builder(race)
    start, end = hook_window(race,seconds)
    w,h,fps = race["w"],race["h"],race["fps"]

    def make_frame(t):
        frame_index = min(end,start+int(t*fps))
        img = Image.fromarray(source.get_frame(INTRO_SECONDS+frame_index/fps)).convert("RGB")
        d = ImageDraw.Draw(img)
        height = _video_hud_height(w, h)
        d.rectangle((0,0,w,height),fill=(15,20,31))
        font = _fit_text_font(label,get_font(int(height*.29)),w*.9)
        d.text((w/2,height*.27),label,anchor="mt",font=font,fill=(255,221,104))
        d.text((w/2,height*.70),"RACE PREVIEW",anchor="mt",font=get_font(max(9,int(height*.12))),fill=(157,180,207))
        return np.array(img)

    clip = VideoClip(make_frame,duration=seconds)
    clip.fps = fps
    return clip


def build_cold_open_clip(race, seconds=COLD_OPEN_SECONDS):
    return _build_action_hook(race,build_race_clip,"ONE EXIT. WHO WINS?",seconds)


def build_battle_cold_open_clip(race, seconds=COLD_OPEN_SECONDS):
    return _build_action_hook(race,build_battle_clip,"PICK YOUR SURVIVOR",seconds)


def build_drop_cold_open_clip(race, seconds=COLD_OPEN_SECONDS):
    return _build_action_hook(race,build_drop_clip,"WHO BEATS GRAVITY?",seconds)


# --- Sound synthesis --------------------------------------------------

SR = 44100


def _hook_sting():
    """A short punchy sting for the action preview — a low thump plus a
    quick rising sweep, distinct from every in-race sound so the very first
    thing a viewer hears reads as 'something is about to happen'."""
    dur = 0.35
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    thump = np.sin(2 * np.pi * 85 * t) * np.exp(-t * 12) * 0.8
    sweep_freq = 300 + 900 * np.clip(t / 0.18, 0, 1)
    sweep = np.sin(2 * np.pi * sweep_freq * t) * np.exp(-t * 7) * 0.5
    noise = np.random.default_rng(7).uniform(-1, 1, n) * np.exp(-t * 40) * 0.25
    return np.tanh(thump + sweep + noise).astype(np.float32)


def build_cold_open_sfx(seconds=COLD_OPEN_SECONDS):
    """Stereo float32 array matching build_cold_open_clip's exact duration —
    the sting lands on the first action frame at t=0."""
    n_samples = int(seconds * SR)
    buf = np.zeros(n_samples, dtype=np.float32)
    sting = _hook_sting()
    end = min(n_samples, len(sting))
    if end > 0:
        buf[:end] += sting[:end]
    peak = np.max(np.abs(buf)) or 1.0
    buf = (buf / peak) * 0.85
    return np.stack([buf, buf], axis=1)


def _bump_sound(intensity, kind="wall"):
    intensity = max(0.15, min(1.0, intensity))
    dur = 0.09 + 0.03 * intensity
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    base_freq = 340 if kind == "wall" else 260
    env = np.exp(-t * 55)
    tone = sum(np.sin(2 * np.pi * f * t) for f in (base_freq, base_freq * 1.6)) / 2
    noise = np.random.default_rng(int(intensity * 999)).uniform(-1, 1, n) * np.exp(-t * 70) * 0.35
    sfx = (tone * 0.65 + noise) * env * intensity
    return sfx.astype(np.float32)


def _beep(freq, dur=0.12, vol=0.5):
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    env = np.exp(-t * 9)
    return (np.sin(2 * np.pi * freq * t) * env * vol).astype(np.float32)


def _go_horn():
    a = _beep(560, 0.22, 0.75)
    b = _beep(980, 0.26, 0.6)
    n = max(len(a), len(b))
    out = np.zeros(n, dtype=np.float32)
    out[: len(a)] += a
    out[: len(b)] += b
    return out


def _finish_ding():
    dur = 0.30
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    env = np.exp(-t * 6)
    tone = np.sin(2 * np.pi * 1100 * t) * 0.6 + np.sin(2 * np.pi * 1650 * t) * 0.3
    return (tone * env * 0.5).astype(np.float32)


def _elim_sound():
    """Short descending-pitch 'knockout' zap plus a noise crack — distinct
    from _finish_ding's bright rising chime, for battle mode's eliminations."""
    dur = 0.28
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    env = np.exp(-t * 7)
    f0, f1 = 650.0, 120.0
    freq = f0 + (f1 - f0) * (t / dur)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    tone = np.sin(phase) * env * 0.6
    noise = np.random.default_rng(3).uniform(-1, 1, n) * np.exp(-t * 20) * 0.3
    return (tone + noise).astype(np.float32)


def _victory_chime():
    parts = []
    thump_dur = 0.18
    tn = int(SR * thump_dur)
    tt = np.linspace(0, thump_dur, tn, endpoint=False)
    thump = np.sin(2 * np.pi * 70 * tt) * np.exp(-tt * 16) * 0.9
    parts.append((0.0, thump))

    notes = [523.25, 659.25, 783.99, 1046.50]
    t_cursor = 0.05
    for f in notes:
        dur = 0.26
        n = int(SR * dur)
        t = np.linspace(0, dur, n, endpoint=False)
        env = np.exp(-t * 3.2)
        tone = (np.sin(2 * np.pi * f * t) * 0.7 + np.sin(2 * np.pi * f * 2 * t) * 0.2 + np.sin(2 * np.pi * f * 3 * t) * 0.1)
        parts.append((t_cursor, tone * env * 0.45))
        t_cursor += 0.11

    chord_dur = 0.6
    cn = int(SR * chord_dur)
    ct = np.linspace(0, chord_dur, cn, endpoint=False)
    cenv = np.exp(-ct * 2.0)
    chord = sum(np.sin(2 * np.pi * f * ct) for f in notes[:3]) / 3
    parts.append((t_cursor, chord * cenv * 0.5))

    total_dur = max(start + len(p) / SR for start, p in parts)
    n_total = int(total_dur * SR) + 1
    out = np.zeros(n_total, dtype=np.float32)
    for start, p in parts:
        pos = int(start * SR)
        end = min(n_total, pos + len(p))
        if end > pos:
            out[pos:end] += p[: end - pos]
    return np.tanh(out * 1.1).astype(np.float32)


def build_duck_envelope(n_samples, sr, bump_times, depth=0.35, attack=0.03, release=0.35):
    env = np.ones(n_samples, dtype=np.float32)
    a_n, r_n = max(1, int(attack * sr)), max(1, int(release * sr))
    attack_ramp = np.linspace(1.0, depth, a_n, dtype=np.float32)
    release_ramp = np.linspace(depth, 1.0, r_n, dtype=np.float32)
    for t in bump_times:
        pos = int(t * sr)
        a0, a1 = max(0, pos), min(n_samples, pos + a_n)
        if a1 > a0:
            env[a0:a1] = np.minimum(env[a0:a1], attack_ramp[: a1 - a0])
        r0, r1 = max(0, pos + a_n), min(n_samples, pos + a_n + r_n)
        if r1 > r0:
            env[r0:r1] = np.minimum(env[r0:r1], release_ramp[: r1 - r0])
    return env


def build_sfx_array(race):
    fps = race["fps"]
    T0 = INTRO_SECONDS
    n_frames = len(race["frames"])
    duration = T0 + n_frames / fps
    n_samples = int(duration * SR) + SR
    buf = np.zeros(n_samples, dtype=np.float32)

    def _add(t, sfx, vol=1.0):
        pos = int(t * SR)
        end = min(n_samples, pos + len(sfx))
        if end > pos:
            buf[pos:end] += sfx[: end - pos] * vol

    quarter = INTRO_SECONDS / 3
    for i in range(3):
        _add(i * quarter, _beep(700, 0.10, 0.55))
    _add(INTRO_SECONDS * 2.6 / 3, _go_horn())

    for frame_idx, (bx, by, intensity, kind) in race["bump_frame_flags"].items():
        t = T0 + frame_idx / fps
        _add(t, _bump_sound(intensity, kind), vol=0.8 if kind == "racer" else 0.55)

    for frame_idx, events in race.get("finish_frame_flags", {}).items():
        t = T0 + frame_idx / fps
        for _ in events:
            _add(t, _finish_ding(), vol=0.7)
    if "elim_frame_flags" in race:
        for frame_idx, events in race["elim_frame_flags"].items():
            t = T0 + frame_idx / fps
            for _ in events:
                _add(t, _elim_sound(), vol=0.75)

    finale_t = T0 + race["finale_start"] / fps
    _add(finale_t, _victory_chime(), vol=0.9)

    peak = np.max(np.abs(buf)) or 1.0
    buf = (buf / peak) * 0.85
    stereo = np.stack([buf, buf], axis=1)
    return stereo, SR


def race_bump_times(race):
    fps = race["fps"]
    return [INTRO_SECONDS + fi / fps for fi in race["bump_frame_flags"].keys()]


# --- Thumbnail -----------------------------------------------------------

def generate_thumbnail(race, output_path, w=1280, h=720, caption="WHO FINISHES FIRST?",
                        banner_color=(60, 180, 90), badge_text=None):
    theme = race["theme"]
    racers = race["racers"]
    n = race["n_racers"]

    grad = np.zeros((h, w, 3), dtype=np.uint8)
    for ch in range(3):
        grad[:, :, ch] = int(theme["floor"][ch])
    img = Image.fromarray(grad, mode="RGB").convert("RGBA")

    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([w * 0.25, -h * 0.3, w * 0.75, h * 0.7], fill=(*theme["particle"], 90))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, h * 0.78, w, h], fill=(*banner_color, 255))

    icon_size = int(h * (0.30 if n <= 6 else 0.24))
    gap = w * 0.015
    max_row_w = w * 0.94
    while icon_size * n + gap * (n - 1) > max_row_w and icon_size > 30:
        icon_size -= 4
    icons = [make_racer_icon(r["color"], icon_size, name=r["name"]) for r in racers]
    total_w = sum(ic.width for ic in icons) + gap * (n - 1)
    x = (w - total_w) / 2
    for ic in icons:
        img.alpha_composite(ic, (int(x), int(h * 0.42 - ic.height / 2)))
        x += ic.width + gap

    badge_font = get_font(int(h * 0.09))
    badge_text = badge_text or f"{n}-WAY MAZE RACE"
    bw = d.textlength(badge_text, font=badge_font)
    d.text((w / 2 - bw / 2, h * 0.05), badge_text, font=badge_font, fill=(255, 215, 60, 255),
           stroke_width=6, stroke_fill=(0, 0, 0, 255))

    title_font = get_font(int(h * 0.08))
    title_text = caption
    tw = d.textlength(title_text, font=title_font)
    d.text((w / 2 - tw / 2, h * 0.85), title_text, font=title_font, fill=(255, 255, 255, 255),
           stroke_width=5, stroke_fill=(0, 0, 0, 255))

    img.convert("RGB").save(output_path, "JPEG", quality=92)
    return output_path
