"""The Systems map window: one galaxy's visited systems seen from above (systemsmap), each
a star of its colour, and the route between them in the order the player arrived, an arrow on
each hop. Opened by Show on map on a visited system in Assets, at that system's galaxy; the one
open already shows it instead. The wheel zooms, a drag moves, a click on a star tells it. A
Shift+drag or a right-drag turns the map (across) and tilts it (up and down) to show each
system's height, as the turn buttons and the Tilt scale do; Top view puts it back flat."""
from __future__ import annotations

import math
import re
import tkinter as tk
from tkinter import ttk

from .. import present, systemsmap, visited
from .widgets import centre_over, closes_on_escape, px, right_buttons

TITLE = "Systems map"
HINT = ("Wheel: zoom    Drag: move    Shift+drag or right-drag: turn and tilt    "
        "Click a star: what it is    (heights drawn 4 times taller)")
VIEWS = ((systemsmap.EXPANDED, "Expanded"), (systemsmap.REAL, "Real"))
#: Space is dark in either theme; the stars wear the game's colours.
SPACE = "#0b0d17"
STAR_COLOURS = {"Yellow": "#f5d76e", "Green": "#5fd37a", "Blue": "#6aa8ff", "Red": "#ff6b5a",
                "Purple": "#b77cff"}
ROUTE = "#7fd4c1"
CORE = "#ffaa00"
PICKED = "#ffffff"
#: A star's radius and how near a click must be to pick it, in pixels at 96 dpi.
STAR_R = 4
PICK_R = 9
ZOOM_STEP = 1.25
ZOOM_MAX = 400.0
#: Turning and tilting: a button's turn, the most tilt (seen from above at 0), and how much a
#: drag turns or tilts per pixel, in degrees.
TURN_STEP = 15.0
TILT_MAX = 75.0
DRAG_DEGREES = 0.5
STEM = "#3a4466"


def drag_of(press: str) -> str:
    """The drag of a button press's sequence: "<Control-Button-1>" -> "<Control-B1-Motion>"."""
    return re.sub(r"Button-(\d)>$", r"B\1-Motion>", press)


def systems_of(copies, playthrough) -> list[visited.System]:
    """The visited systems among ``copies`` (Assets rows) of ``playthrough``, as rows for
    systemsmap, named as the list names them."""
    out = []
    for c in copies:
        f = c.asset.facts if isinstance(c.asset.facts, dict) else {}
        if c.asset.kind != "system" or c.playthrough != playthrough or not f.get("system"):
            continue
        out.append(visited.System(c.galaxy, tuple(f["system"]), name=c.asset.name or "",
                                  visit=f.get("visit")))
    return out


def open_map(app, rows: list[visited.System], galaxy: int, names: dict | None = None,
             picked: tuple | None = None) -> tk.Toplevel:
    """The Systems map of ``rows`` at ``galaxy``, ``picked`` (a (galaxy, system) key) told;
    ``names`` the shown name of a key whose row has none (the game's own)."""
    old = getattr(app, "systems_map", None)
    if old is not None and old.winfo_exists():
        old.load(rows, galaxy, names, picked)
        old.lift()
        return old
    win = MapWindow(app)
    app.systems_map = win
    win.load(rows, galaxy, names, picked)
    return win


class MapWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title(TITLE)
        p = getattr(app, "p", {})
        if p.get("bg"):
            self.configure(background=p["bg"])
        self.rows: list[visited.System] = []
        self.names: dict = {}
        self.spots: list[systemsmap.Spot] = []
        self.hops: list[tuple[systemsmap.Spot, systemsmap.Spot]] = []
        self.galaxies: list[int] = []
        self.galaxy: int | None = None
        self.picked: tuple | None = None
        self.scale = 1.0                # pixels per map unit: set by fit()
        self.centre = (0.0, 0.0)        # the map point at the canvas's middle
        self.turn = 0.0                 # degrees, clockwise, about the canvas's middle
        self._drag: tuple | None = None
        self._turning: tuple | None = None
        self._moved = False
        self.data = getattr(getattr(app, "snapshot", None), "data", None)

        bar = ttk.Frame(self, padding=(10, 8, 10, 4))
        bar.pack(fill="x")
        ttk.Label(bar, text="Galaxy:").pack(side="left")
        self.galaxy_var = tk.StringVar()
        self.galaxy_box = ttk.Combobox(bar, textvariable=self.galaxy_var, state="readonly",
                                       width=34)
        self.galaxy_box.pack(side="left", padx=(6, 14))
        self.galaxy_box.bind("<<ComboboxSelected>>", lambda e: self._galaxy_picked())
        ttk.Label(bar, text="View:").pack(side="left")
        self.view_var = tk.StringVar(value=systemsmap.EXPANDED)
        for view, words in VIEWS:
            ttk.Radiobutton(bar, text=words, value=view, variable=self.view_var,
                            command=self._relayout).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Fit", command=self.fit).pack(side="right")
        ttk.Button(bar, text="Top view", command=self.top_view).pack(side="right", padx=(0, 6))
        self.tilt_var = tk.DoubleVar(value=0.0)
        ttk.Scale(bar, from_=0.0, to=TILT_MAX, variable=self.tilt_var, length=px(self, 110),
                  command=lambda _v: self.draw()).pack(side="right", padx=(4, 10))
        ttk.Label(bar, text="Tilt:").pack(side="right")
        ttk.Button(bar, text="\u27f3", width=3,
                   command=lambda: self.turn_by(TURN_STEP)).pack(side="right", padx=(2, 10))
        ttk.Button(bar, text="\u27f2", width=3,
                   command=lambda: self.turn_by(-TURN_STEP)).pack(side="right")

        self.canvas = tk.Canvas(self, width=px(self, 760), height=px(self, 560),
                                background=SPACE, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=10)
        foot = ttk.Frame(self, padding=(10, 4, 10, 8))
        foot.pack(fill="x")
        self.told = ttk.Label(foot, text="", anchor="w")
        self.told.pack(fill="x")
        ttk.Label(foot, text=HINT, style="Muted.TLabel").pack(anchor="w")

        c = self.canvas
        c.bind("<Configure>", lambda e: self.draw())
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        # turning and tilting: Shift with the left button, or the right one as this computer
        # names it (right_buttons: a Mac's differs, and Control-click is one there)
        c.bind("<Shift-ButtonPress-1>", self._turn_press)
        c.bind("<Shift-B1-Motion>", self._turn_motion)
        c.bind("<Shift-ButtonRelease-1>", self._turn_release)
        for press in right_buttons(c):
            c.bind(press, self._turn_press)
            c.bind(drag_of(press), self._turn_motion)
            c.bind(press.replace("Button-", "ButtonRelease-"), self._turn_release)
        c.bind("<MouseWheel>", lambda e: self._zoom(e, 1 if e.delta > 0 else -1))
        c.bind("<Button-4>", lambda e: self._zoom(e, 1))     # X11 wheel
        c.bind("<Button-5>", lambda e: self._zoom(e, -1))
        closes_on_escape(self)
        centre_over(self, app)

    # what is shown

    def load(self, rows, galaxy: int, names: dict | None, picked: tuple | None) -> None:
        self.rows = rows
        self.names = names or {}
        counts: dict[int, int] = {}
        for r in rows:
            if r.galaxy is not None:
                counts[r.galaxy] = counts.get(r.galaxy, 0) + 1
        self.galaxies = sorted(counts)
        self.galaxy_box["values"] = [self._galaxy_words(g, counts[g]) for g in self.galaxies]
        self.galaxy = galaxy if galaxy in counts else (self.galaxies[0] if self.galaxies else None)
        if self.galaxy is not None:
            self.galaxy_box.current(self.galaxies.index(self.galaxy))
        self.picked = picked
        self._relayout(fit=True)

    def _galaxy_words(self, galaxy: int, n: int) -> str:
        return f"{present.galaxy_text(self.data, galaxy)} ({n} system{'s' if n != 1 else ''})"

    def _galaxy_picked(self) -> None:
        i = self.galaxy_box.current()
        if 0 <= i < len(self.galaxies):
            self.galaxy = self.galaxies[i]
            self.picked = None
            self._relayout(fit=True)

    def _relayout(self, fit: bool = True) -> None:
        self.spots = [] if self.galaxy is None else systemsmap.layout(
            self.rows, self.galaxy, self.view_var.get())
        self.hops = systemsmap.route(self.spots)
        if fit:
            self.fit()
        else:
            self.draw()
        self._tell()

    def tilt(self) -> float:
        """The tilt now, in degrees (0: seen from above)."""
        try:
            return min(max(float(self.tilt_var.get()), 0.0), TILT_MAX)
        except (tk.TclError, ValueError):
            return 0.0

    def _project(self, dx: float, dy: float, z: float = 0.0) -> tuple[float, float]:
        """A map offset from the centre (and a height) as an offset on the canvas, in map
        units: turned about the middle, then tilted (the far side up, heights up)."""
        t, a = math.radians(self.turn), math.radians(self.tilt())
        u = dx * math.cos(t) - dy * math.sin(t)
        v = dx * math.sin(t) + dy * math.cos(t)
        return u, v * math.cos(a) - z * math.sin(a)

    def _plane_offset(self, sx: float, sy: float, scale: float | None = None) \
            -> tuple[float, float]:
        """The map offset (on the galaxy's plane) a canvas offset of (sx, sy) pixels shows:
        :meth:`_project` undone at height 0."""
        scale = scale or self.scale
        t, a = math.radians(self.turn), math.radians(self.tilt())
        u, v = sx / scale, sy / (scale * math.cos(a))
        return u * math.cos(t) + v * math.sin(t), -u * math.sin(t) + v * math.cos(t)

    def fit(self) -> None:
        """Zoom to the galaxy's systems, the core in view, as turned and tilted now."""
        self.update_idletasks()
        w, h = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        shown = [self._project(s.x, s.y, s.z) for s in self.spots] + [(0.0, 0.0)]
        us, vs = [p[0] for p in shown], [p[1] for p in shown]
        span = max(max(us) - min(us), max(vs) - min(vs), 0.02)
        # the map point whose projection is the middle of what is shown
        self.centre = self._plane_offset((max(us) + min(us)) / 2, (max(vs) + min(vs)) / 2,
                                         scale=1.0)
        self.scale = min(w, h) * 0.9 / span
        self.draw()

    def _to_screen(self, x: float, y: float, z: float = 0.0) -> tuple[float, float]:
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        u, v = self._project(x - self.centre[0], y - self.centre[1], z)
        return w / 2 + u * self.scale, h / 2 + v * self.scale

    def turn_by(self, degrees: float) -> None:
        self.turn = (self.turn + degrees) % 360.0
        self.draw()

    def set_tilt(self, degrees: float) -> None:
        self.tilt_var.set(min(max(degrees, 0.0), TILT_MAX))
        self.draw()

    def top_view(self) -> None:
        """Back to the map seen from above, north up: the turn and the tilt undone."""
        self.turn = 0.0
        self.set_tilt(0.0)

    def draw(self) -> None:
        c = self.canvas
        c.delete("all")
        r = px(self, STAR_R)
        cx, cy = self._to_screen(0.0, 0.0)
        c.create_oval(cx - 2 * r, cy - 2 * r, cx + 2 * r, cy + 2 * r, fill=CORE, outline="")
        c.create_text(cx, cy + 3 * r, text="Core", fill=CORE, anchor="n")
        width = max(1, px(self, 1.5))
        arrow = (px(self, 8), px(self, 9), px(self, 3))
        tilted = self.tilt() > 0.0
        if tilted:
            # each star's height: a stem from its place on the galaxy's plane
            for s in self.spots:
                if s.z:
                    bx, by = self._to_screen(s.x, s.y)
                    sx, sy = self._to_screen(s.x, s.y, s.z)
                    c.create_line(bx, by, sx, sy, fill=STEM, width=1)
                    c.create_oval(bx - 1, by - 1, bx + 1, by + 1, fill=STEM, outline="")
        for a, b in self.hops:
            ax, ay = self._to_screen(a.x, a.y, a.z)
            bx, by = self._to_screen(b.x, b.y, b.z)
            mx, my = ax + (bx - ax) * 0.6, ay + (by - ay) * 0.6
            # the arrow past the hop's middle, toward where it goes: a hop back over the same
            # pair has its own on the other side
            c.create_line(ax, ay, mx, my, fill=ROUTE, width=width, arrow="last",
                          arrowshape=arrow)
            c.create_line(mx, my, bx, by, fill=ROUTE, width=width)
        # the far side first, so a nearer star is drawn over a farther one
        for s in sorted(self.spots, key=lambda s: self._project(s.x - self.centre[0],
                                                                 s.y - self.centre[1])[1]):
            x, y = self._to_screen(s.x, s.y, s.z)
            picked = s.key == self.picked
            rr = r * 1.6 if picked else r
            c.create_oval(x - rr, y - rr, x + rr, y + rr,
                          fill=STAR_COLOURS.get(s.star, PICKED),
                          outline=PICKED if picked else SPACE, width=2 if picked else 1)

    def _tell(self) -> None:
        s = next((s for s in self.spots if s.key == self.picked), None)
        if s is None:
            n = len(self.spots)
            self.told.configure(text=f"{n} system{'s' if n != 1 else ''}, {len(self.hops)} "
                                     f"hop{'s' if len(self.hops) != 1 else ''} in this galaxy")
            return
        name = s.name or self.names.get(s.key, "") or "(no name)"
        glyphs = present.portal_glyphs(f"0x{visited.address(s.key[0], s.key[1]):016X}")
        visit = f"Visit {s.visit:,}" if s.visit else "Not in the list of visits"
        self.told.configure(text=f"{name}    {visit}    {s.star} star    Glyphs {glyphs}")

    # the mouse

    def _press(self, e) -> None:
        self._drag = (e.x, e.y, self.centre)
        self._moved = False

    def _motion(self, e) -> None:
        if self._drag is None:
            return
        x0, y0, (cx, cy) = self._drag
        if abs(e.x - x0) + abs(e.y - y0) > 3:
            self._moved = True
        dx, dy = self._plane_offset(e.x - x0, e.y - y0)
        self.centre = (cx - dx, cy - dy)
        self.draw()

    def _release(self, e) -> None:
        self._drag = None
        if not self._moved:
            self.pick_at(e.x, e.y)

    def pick_at(self, x: float, y: float) -> None:
        """Tell the star nearest the canvas point (x, y), if one is near enough."""
        best, best_d = None, px(self, PICK_R)
        for s in self.spots:
            sx, sy = self._to_screen(s.x, s.y, s.z)
            d = ((sx - x) ** 2 + (sy - y) ** 2) ** 0.5
            if d <= best_d:
                best, best_d = s, d
        self.picked = best.key if best is not None else None
        self.draw()
        self._tell()

    def _zoom(self, e, step: int) -> None:
        """Zoom by a step about the point under the pointer."""
        f = ZOOM_STEP if step > 0 else 1 / ZOOM_STEP
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        new = min(max(self.scale * f, min(w, h) * 0.2), min(w, h) * ZOOM_MAX)
        # the map point under the pointer (on the galaxy's plane) stays under it
        dx, dy = self._plane_offset(e.x - w / 2, e.y - h / 2)
        mx, my = self.centre[0] + dx, self.centre[1] + dy
        self.scale = new
        dx, dy = self._plane_offset(e.x - w / 2, e.y - h / 2)
        self.centre = (mx - dx, my - dy)
        self.draw()

    def _turn_press(self, e) -> str:
        self._turning = (e.x, e.y, self.turn, self.tilt())
        self._moved = True              # a release without Shift then picks nothing
        return "break"                  # not a plain press: no move, no pick

    def _turn_motion(self, e) -> str:
        if self._turning is not None:
            x0, y0, turn, tilt = self._turning
            self.turn = (turn + (e.x - x0) * DRAG_DEGREES) % 360.0
            self.set_tilt(tilt + (e.y - y0) * DRAG_DEGREES)
        return "break"

    def _turn_release(self, _e) -> str:
        self._turning = None
        return "break"
