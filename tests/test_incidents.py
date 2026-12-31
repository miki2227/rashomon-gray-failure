"""The real-outage study on synthetic records: windows, evidence, verdicts and scoring."""

import random
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
import incidents as I

FULL = (1 << 15) - 1


def record(dead=lambda cc, a: 0.0, seed=0):
    """Two countries, eight networks of eight probes each; every probe is off 2% of the time by itself."""
    rng = random.Random(seed)
    panel = {str(100 * a + i): ("AA" if a <= 5 else "BB", a) for a in range(1, 9) for i in range(8)}
    windows = {}
    for d in [0, -1, -7, *range(-12, -7), *range(-6, -1)]:
        windows[str(d)] = {p: [(FULL, 0 if off else FULL)] * 3 for p, (cc, a) in panel.items()
                           for off in [rng.random() < 0.02 or (d == 0 and rng.random() < dead(cc, a))]}
    return dict(id="x", rounds=15, control=[-1, -7], calibration=[*range(-6, -1), *range(-12, -7)],
                panel=panel, windows=windows)


def said(rec, truth):
    return I.study(rec, dict(id="x", kind="network" if min(truth) < "B" else "country", truth=truth))


def test_every_window_lies_inside_the_reported_interval():
    rows, every = I.incidents("all")
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        start, rounds = I.window(r)
        assert r["t0"] < start and start + timedelta(seconds=rounds * I.STEP) <= r["t1"] and rounds >= 5
        incident, control, cal = I.days(r, every)
        assert len(cal) >= I.MIN_CAL and not set(control) & set(cal)
        assert (r["split"] == "dev") == (r["start"] < "2023-07-01")


@pytest.mark.parametrize("share", [1.0, 0.6])
def test_a_network_outage_names_the_network(share):
    s = said(record(lambda cc, a: share * (a == 3)), {"AS3"})
    assert s["visible"]
    assert I.judge(s["said"][0]["rashomon"], {"AS3"}) == (True, True)
    assert not s["said"][-1]["rashomon"] and not s["said"][-7]["rashomon"]


def test_a_country_outage_names_the_country_once():
    s = said(record(lambda cc, a: 0.6 * (cc == "AA")), {"CCAA"})
    assert I.judge(s["said"][0]["rashomon"], {"CCAA"}) == (True, True)


def test_silent_probes_count_as_cut_off():
    rec = record()
    for p, (cc, a) in rec["panel"].items():
        if a == 7:
            rec["windows"]["0"].pop(p)
    assert I.judge(said(rec, {"AS7"})["said"][0]["rashomon"], {"AS7"}) == (True, True)


def test_a_network_that_loses_one_target_is_named():
    """Virgin Media, 4 April 2023: every probe reached one root server and none reached the other two."""
    rec = record()
    for p, (cc, a) in rec["panel"].items():
        if a == 4:
            rec["windows"]["0"][p] = [(FULL, FULL), (FULL, 0), (FULL, 0)]
    s = said(rec, {"AS4"})
    assert s["visible"] and s["lost"] in "IL"
    assert I.judge(s["said"][0]["rashomon"], {"AS4"}) == (True, True)


def test_an_outage_nobody_could_see_is_not_visible():
    assert not said(record(), {"AS4"})["visible"]


def test_verdict_and_judge():
    where = {"AS1": "CCAA", "AS7": "CCBB"}
    assert I.verdict([{"CCAA"}, {"AS1"}, {"AS7"}, {"AS7->rootK"}, {"rootK"}], where) == [{"CCAA"}, {"AS7"}]
    assert I.judge([{"CCAA"}, {"AS7"}], {"CCAA"}) == (True, False)
    assert I.judge([], {"CCAA"}) == (False, False)
    assert not I.elsewhere([{"AS1"}, {"AS2"}], {"AS1"}, "AA", {**where, "AS2": "CCAA"})
    assert I.elsewhere([{"AS1"}, {"AS7"}], {"AS1"}, "AA", where)
