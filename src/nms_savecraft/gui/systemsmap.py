"""The Systems map window: one galaxy's visited systems seen from above (systemsmap), each
a star of its colour, and the route between them in the order the player arrived, an arrow on
each hop. Opened by Show on map on a visited system in Assets, at that system's galaxy; the one
open already shows it instead. The wheel zooms, a drag moves, a click on a star tells it."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import present, systemsmap, visited
from .widgets import centre_over, closes_on_escape, px

TITLE = "Systems map"
HINT = "Wheel: zoom    Drag: move    Click a star: what it is"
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
        self._drag: tuple | None = None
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

    def fit(self) -> None:
        """Zoom to the galaxy's systems, the core in view."""
        self.update_idletasks()
        w, h = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        xs = [s.x for s in self.spots] + [0.0]
        ys = [s.y for s in self.spots] + [0.0]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 0.02)
        self.centre = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
        self.scale = min(w, h) * 0.9 / span
        self.draw()

    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        return (w / 2 + (x - self.centre[0]) * self.scale,
                h / 2 + (y - self.centre[1]) * self.scale)

    def draw(self) -> None:
        c = self.canvas
        c.delete("all")
        r = px(self, STAR_R)
        cx, cy = self._to_screen(0.0, 0.0)
        c.create_oval(cx - 2 * r, cy - 2 * r, cx + 2 * r, cy + 2 * r, fill=CORE, outline="")
        c.create_text(cx, cy + 3 * r, text="Core", fill=CORE, anchor="n")
        width = max(1, px(self, 1.5))
        arrow = (px(self, 8), px(self, 9), px(self, 3))
        for a, b in self.hops:
            ax, ay = self._to_screen(a.x, a.y)
            bx, by = self._to_screen(b.x, b.y)
            mx, my = ax + (bx - ax) * 0.6, ay + (by - ay) * 0.6
            # the arrow past the hop's middle, toward where it goes: a hop back over the same
            # pair has its own on the other side
            c.create_line(ax, ay, mx, my, fill=ROUTE, width=width, arrow="last",
                          arrowshape=arrow)
            c.create_line(mx, my, bx, by, fill=ROUTE, width=width)
        for s in self.spots:
            x, y = self._to_screen(s.x, s.y)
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
        self.centre = (cx - (e.x - x0) / self.scale, cy - (e.y - y0) / self.scale)
        self.draw()

    def _release(self, e) -> None:
        self._drag = None
        if not self._moved:
            self.pick_at(e.x, e.y)

    def pick_at(self, x: float, y: float) -> None:
        """Tell the star nearest the canvas point (x, y), if one is near enough."""
        best, best_d = None, px(self, PICK_R)
        for s in self.spots:
            sx, sy = self._to_screen(s.x, s.y)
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
        # the map point under the pointer stays under it
        mx = self.centre[0] + (e.x - w / 2) / self.scale
        my = self.centre[1] + (e.y - h / 2) / self.scale
        self.scale = new
        self.centre = (mx - (e.x - w / 2) / new, my - (e.y - h / 2) / new)
        self.draw()
