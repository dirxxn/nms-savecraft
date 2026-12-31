"""Every system visited in the order the player arrived (a Visit column in Assets), and the
Systems map: a galaxy's visited systems seen from above with the route between them. Made-up
saves."""
from __future__ import annotations

import math

import pytest
from nms_save_vault.core import testing

from nms_savecraft import systemsmap, visited

from .test_gui import close, open_app, pump, save, world  # noqa: F401
from .test_systems_visited import _live, _with_systems

A, B, C = (1, 2, 3, 0x10), (40, 2, 3, 0x11), (1, 2, 3, 0x12)
#: Only a teleporter says it: no list of visits holds it.
TELEPORT_ONLY = (900, 5, 900, 0x20)


def _version(time, ring, galaxy=4, evidence=()):
    return {"visited": {"base": [visited.encode(s) for s in ring]}, "current": {"base": galaxy},
            "evidence": [[visited.address(galaxy, s), "teleport"] for s in evidence],
            "names": [], "time": time}


def test_each_system_has_its_place_in_the_arrivals_oldest_first():
    # newest first, as merge takes them: the newer one dropped A and B's first arrivals
    rows = {r.system: r for r in visited.merge([_version(200, [B, C, A], evidence=[TELEPORT_ONLY]),
                                                _version(100, [A, B])])}
    assert (rows[A].visit, rows[B].visit, rows[C].visit) == (1, 2, 3)
    assert rows[TELEPORT_ONLY].visit is None


def test_a_version_saved_at_no_told_time_comes_after_the_others():
    rows = {r.system: r for r in visited.merge([_version(None, [C]), _version(100, [A])])}
    assert (rows[A].visit, rows[C].visit) == (1, 2)


def test_the_same_place_in_two_contexts_lists_is_ordered_without_failing():
    v = _version(100, [A])
    v["visited"]["expedition"] = [visited.encode(B)]
    v["current"]["expedition"] = None           # no galaxy known there: a row with none
    rows = visited.merge([v])
    assert sorted(r.visit for r in rows) == [1, 2]


def test_an_assets_row_and_its_card_tell_the_visit(tmp_path):
    from nms_savecraft import assets, present
    from nms_savecraft.gui.pages_assets import visit_order
    rows = {tuple(c.asset.facts["system"]): c for c in assets.system_copies(_live(tmp_path))}
    older, here = rows[(0x6E9, 0x01, 0x140, 0x22F)], rows[(10, 1, 30, 0x55)]
    assert (older.asset.facts["visit"], here.asset.facts["visit"]) == (1, 2)
    assert visit_order(here) == "2"
    assert dict(present.facts(here, None))["Visit"].startswith("2 ")


# --- the map's layout ----------------------------------------------------------------------------

def _rows(*systems, galaxy=4):
    return [visited.System(galaxy, s, visit=n) for n, s in enumerate(systems, 1)]


def test_the_real_view_puts_each_system_at_its_true_place_seen_from_above():
    # X 0x400 (right), Z -0x400 (as the address keeps it: 0xC00), up
    system = (0x400, 0x10, 0xC00, 1)
    (spot,) = systemsmap.layout(_rows(system), 4, systemsmap.REAL)
    assert (spot.x, spot.y) == (0.5, -0.5)
    assert spot.star in systemsmap.systemgen.STAR_TYPES


def test_the_expanded_view_spreads_the_systems_of_one_region_and_keeps_its_place():
    one_region = [(100, 0, 100, n) for n in range(12)]
    real = systemsmap.layout(_rows(*one_region), 4, systemsmap.REAL)
    assert len({(s.x, s.y) for s in real}) == 1                 # one dot at galaxy scale
    spots = systemsmap.layout(_rows(*one_region), 4)
    gaps = [math.dist((a.x, a.y), (b.x, b.y)) for i, a in enumerate(spots) for b in spots[i + 1:]]
    assert min(gaps) >= systemsmap.MIN_SPREAD * 0.5
    cx = sum(s.x for s in spots) / len(spots)
    assert abs(cx - 100 / systemsmap.HALF) < systemsmap.MIN_SPREAD * 2


def test_a_group_s_farther_region_goes_out_its_true_way():
    near, far = (100, 0, 100, 1), (130, 0, 100, 2)          # 30 regions to the right
    a, b = systemsmap.layout(_rows(near, far), 4)
    assert b.x > a.x and abs(b.y - a.y) < 1e-9


def test_the_route_follows_the_arrivals_and_leaves_out_other_galaxies():
    rows = _rows(A, B, C) + [visited.System(5, (7, 7, 7, 7), visit=4),
                             visited.System(4, TELEPORT_ONLY)]
    spots = systemsmap.layout(rows, 4)
    assert {s.key[0] for s in spots} == {4} and len(spots) == 4
    assert [(a.visit, b.visit) for a, b in systemsmap.route(spots)] == [(1, 2), (2, 3)]


# --- the window ----------------------------------------------------------------------------------

@pytest.fixture
def window(world, tmp_path):
    tk = pytest.importorskip("tkinter")
    live, settings, cache = world
    testing.write_steam_save(live, 1, _with_systems(save("First")), name="First",
                             saved_at=1_790_000_000)
    with testing.game_closed():
        try:
            win = open_app(settings=settings, folders=[live], cache_dir=cache, history=False,
                           watch=False, vault_root=tmp_path / "vault")
        except tk.TclError as exc:
            pytest.skip(f"no display: {exc}")
        try:
            win.withdraw()
            assert pump(win, lambda: win.snapshot is not None)
            yield win, win.show("assets")
        finally:
            close(win)


def test_show_on_map_opens_the_system_s_galaxy_with_it_told(window):
    from nms_savecraft.gui.pages_assets import SHOW_ON_MAP, _shown_ids
    win, page = window
    page.show_kind("system")
    win.update()
    assert "visit" in _shown_ids(page.tree)
    c = next(c for c in page.rows.values() if c.asset.facts.get("visit"))
    (show,) = [a for g in page.actions_of(c) for a in g if a.text == SHOW_ON_MAP]
    assert show.why == ""
    show.command()
    m = win.systems_map
    win.update()
    assert m.galaxy == c.galaxy and m.picked == (c.galaxy, tuple(c.asset.facts["system"]))
    assert f"Visit {c.asset.facts['visit']}" in m.told.cget("text")
    # a click away from every star tells the galaxy instead; one on a star tells it again
    m.pick_at(-1000, -1000)
    assert m.picked is None and "in this galaxy" in m.told.cget("text")
    spot = next(s for s in m.spots if s.key == (c.galaxy, tuple(c.asset.facts["system"])))
    m.pick_at(*m._to_screen(spot.x, spot.y))
    assert m.picked == spot.key
    # Show on map again: the same window
    show.command()
    assert win.systems_map is m
    page.show_kind("beacon")
    win.update()
    assert "visit" not in _shown_ids(page.tree)
