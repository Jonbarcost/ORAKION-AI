"""Vida ociosa do ORAK (ADR-0017): cenas automáticas só em repouso."""

from __future__ import annotations

import pytest

from orakion.command.orak.idle import SCENES, IdleDirector, params


def test_scenes_start_only_in_idle_and_stop_on_real_events():
    d = IdleDirector(seed=1)
    assert d.update(1.0, idle=True) is None  # calma inicial
    sc = d.update(6.0, idle=True)
    assert sc is not None and sc.name in SCENES
    assert d.update(6.1, idle=False) is None  # evento real interrompe na hora
    assert d.update(7.0, idle=True) is None  # e adia a próxima cena


def test_director_varies_scenes_and_never_repeats_back_to_back():
    d = IdleDirector(seed=7)
    seen, last, t = [], None, 0.0
    while t < 2000 and len(seen) < 60:
        sc = d.update(t, idle=True)
        if sc and (not seen or seen[-1] is not sc):
            assert sc.name != last
            last = sc.name
            seen.append(sc)
        t += 0.1
    assert len({s.name for s in seen}) >= 8


@pytest.mark.parametrize("name", list(SCENES))
def test_every_scene_returns_to_rest_at_the_end(name):
    d = IdleDirector()
    sc = d.force(name, 0.0)
    end = params(sc, sc.duration)
    assert abs(end.rise) < 1e-6 and abs(end.scale_x - 1.0) < 1e-6
    assert abs(end.head_rot) in (0.0, 360.0)
    mid = params(sc, sc.duration / 2)
    assert mid.expression in (None, "helpful", "sad", "angry", "surprised", "sleep")


def test_signature_moves():
    d = IdleDirector()
    assert params(d.force("giro_cabeca", 0), 0.9 * SCENES["giro_cabeca"][0]).head_rot > 300
    assert params(d.force("giro", 0), 0.5 * SCENES["giro"][0]).scale_x < 0  # de costas no meio do giro
    assert params(d.force("subir", 0), 2.5).rise > 0.9
    assert params(d.force("cochilo", 0), 4.5).expression == "sleep"
    assert params(d.force("olhar_cima", 0), 1.7).look[1] < -7


def test_splash_director_chains_scenes_without_rising():
    d = IdleDirector(seed=3, gap=(0.6, 1.6), first=0.8, exclude=frozenset({"subir"}))
    names, t = set(), 0.0
    while t < 300:
        sc = d.update(t, idle=True)
        if sc:
            names.add(sc.name)
        t += 0.1
    assert "subir" not in names and len(names) >= 8
