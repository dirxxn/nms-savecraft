"""The systems map: a galaxy's visited systems (:mod:`visited`) seen from above, and the
route between them in the order the player arrived. No Tk here.

A galaxy's coordinates run from -0x7FF to 0x7FF regions on X and Z (Y, up, from -0x7F to
0x7F). Seen from above, X runs right and Z down. At that scale systems a few regions apart are
one dot, and most of a player's systems are such groups: where they arrived, a portal's
system, their bases. The "expanded" view keeps each group at its true place and spreads its
systems around it, so each one and the route between them can be told apart; the "real" view
puts each system at its true place.

Each system also keeps its height (Y), for a map turned and tilted: a galaxy is nearly flat (Y
spans a sixteenth of X's width), so heights are drawn :data:`HEIGHT_SPAN` high at most, four
times their true share, or they could not be told apart.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from . import systemgen, visited

#: The views, as :func:`layout` takes them.
REAL, EXPANDED = "real", "expanded"
#: Half a galaxy's width on X and Z, in regions.
HALF = 0x800
#: Systems closer than this (in regions) are one group in the expanded view.
GROUP_REGIONS = 64
#: Expanded view, in map units (the galaxy is 2 wide): the least gap between the systems of
#: one region, and how much farther out the group's other regions go per doubling of their
#: true distance from its centre.
MIN_SPREAD = 0.03
REGION_SPREAD = 0.03
GOLDEN_ANGLE = math.pi * (3 - math.sqrt(5))
#: Half the height range on Y, in regions, and the height it is drawn at, in map units (the
#: galaxy is 2 wide: a true share would be 0x80 / 0x800 = 0.0625).
HALF_HEIGHT = 0x80
HEIGHT_SPAN = 0.25


@dataclass(frozen=True)
class Spot:
    """A system on the map."""

    key: tuple                          # (galaxy, system) as visited.System gives them
    x: float                            # map units, -1 (left) to 1 (right); 0 is the core
    y: float                            # map units, -1 (top) to 1 (bottom)
    visit: int | None                   # visited.System.visit
    name: str
    star: str                           # systemgen's star type: "Yellow", "Red", ...
    z: float = 0.0                      # height, map units, up; HEIGHT_SPAN at the top


def signed(v: int, bits: int) -> int:
    """A coordinate as the address keeps it (two's complement in ``bits``), signed."""
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def regions(system: tuple[int, int, int, int]) -> tuple[int, int, int]:
    """X, Y, Z of ``system`` (as :func:`visited.key` gives it), in signed regions."""
    x, y, z, _index = system
    return signed(x, 12), signed(y, 8), signed(z, 12)


def star_of(galaxy: int, system: tuple[int, int, int, int]) -> str:
    """The star type the game makes for ``system`` in ``galaxy``."""
    ua = visited.address(galaxy, system)
    return systemgen.attributes(systemgen.clamped_address(ua))["Type"]["name"]


def layout(rows: Iterable[visited.System], galaxy: int, view: str = EXPANDED) -> list[Spot]:
    """The spots of ``rows`` in ``galaxy`` (rows with no galaxy are left out), in ``view``."""
    rows = [r for r in rows if r.galaxy == galaxy]
    where = {(r.galaxy, r.system): regions(r.system) for r in rows}
    if view == REAL:
        places = {k: (p[0] / HALF, p[2] / HALF) for k, p in where.items()}
    else:
        places = _expanded(where)
    return [Spot((r.galaxy, r.system), *places[(r.galaxy, r.system)], r.visit, r.name,
                 star_of(galaxy, r.system), height(where[(r.galaxy, r.system)][1]))
            for r in rows]


def height(y_regions: int) -> float:
    """A system's height on the map, from its Y in signed regions (up is positive)."""
    return y_regions / HALF_HEIGHT * HEIGHT_SPAN


def _expanded(where: dict[tuple, tuple[int, int, int]]) -> dict[tuple, tuple[float, float]]:
    keys = list(where)
    parent = list(range(len(keys)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if math.dist(where[keys[i]], where[keys[j]]) <= GROUP_REGIONS:
                parent[find(i)] = find(j)
    groups: dict[int, list[tuple]] = {}
    for i, k in enumerate(keys):
        groups.setdefault(find(i), []).append(k)
    out: dict[tuple, tuple[float, float]] = {}
    for members in groups.values():
        cx = sum(where[k][0] for k in members) / len(members)
        cz = sum(where[k][2] for k in members) / len(members)
        by_region: dict[tuple[int, int], list[tuple]] = {}
        for k in sorted(members):
            by_region.setdefault((where[k][0], where[k][2]), []).append(k)
        for (rx, rz), here in by_region.items():
            dx, dz = rx - cx, rz - cz
            d = math.hypot(dx, dz)
            push = MIN_SPREAD + REGION_SPREAD * math.log2(1 + d) if d > 0 else 0.0
            px = cx / HALF + (dx / d * push if d > 0 else 0.0)
            pz = cz / HALF + (dz / d * push if d > 0 else 0.0)
            # a region's systems on a sunflower spiral: each MIN_SPREAD or more from the next
            for n, k in enumerate(here):
                if len(here) == 1:
                    out[k] = (px, pz)
                    continue
                r = MIN_SPREAD * 0.6 * math.sqrt(n + 0.5)
                a = n * GOLDEN_ANGLE
                out[k] = (px + r * math.cos(a), pz + r * math.sin(a))
    return out


def route(spots: Iterable[Spot]) -> list[tuple[Spot, Spot]]:
    """The hops between ``spots`` in the order the player arrived: each spot with a visit to
    the next one. A hop to another galaxy and back shows as one hop here."""
    ordered = sorted((s for s in spots if s.visit is not None), key=lambda s: s.visit)
    return list(zip(ordered, ordered[1:]))
