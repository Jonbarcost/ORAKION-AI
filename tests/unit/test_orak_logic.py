"""ORAK sem interface gráfica: máquina de estados, olhar, catálogo de ajuda e preferências."""

import math

from orakion.command.orak.gaze import MAX_DX, MAX_DY, clamp_ellipse, smooth, target_offset
from orakion.command.orak.help import TOPICS, suggestion_for_error, topics_for
from orakion.command.orak.state import SUCCESS_HOLD_S, WARNING_HOLD_S, OrakState, OrakStateMachine
from orakion.command.settings import UiSettings


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def run(sm, *evs):
    for e in evs:
        sm.on_core_event(e)
    return sm.state


# ------------------------------------------------------------------ estados ligados a eventos reais
def test_full_successful_task_cycle():
    c = Clock()
    sm = OrakStateMachine(c)
    seen = []
    sm.listeners.append(lambda s: seen.append(s.state))
    assert sm.state == OrakState.IDLE
    assert run(sm, {"type": "task", "task_id": "t1"}) == OrakState.OBSERVING
    assert run(sm, {"type": "route", "task_id": "t1", "model": "X"}) == OrakState.OBSERVING
    assert run(sm, {"type": "delta", "task_id": "t1", "text": "a"}) == OrakState.PROCESSING
    assert run(sm, {"type": "done", "task_id": "t1", "status": "succeeded"}) == OrakState.SUCCESS
    c.t += SUCCESS_HOLD_S + 0.01
    sm.tick()
    assert sm.state == OrakState.IDLE
    distinct = [x for i, x in enumerate(seen) if i == 0 or seen[i - 1] != x]  # rota só muda o detalhe
    assert distinct == [OrakState.OBSERVING, OrakState.PROCESSING, OrakState.SUCCESS, OrakState.IDLE]


def test_reasoning_is_processing_without_exposing_content():
    sm = OrakStateMachine(Clock())
    run(sm, {"type": "task", "task_id": "t"}, {"type": "reasoning", "task_id": "t", "chars": 400})
    snap = sm.snapshot()
    assert snap.state == OrakState.PROCESSING and "Raciocinando" in snap.detail


def test_cancel_returns_to_idle_immediately():
    sm = OrakStateMachine(Clock())
    run(sm, {"type": "task", "task_id": "t"}, {"type": "delta", "task_id": "t"})
    assert run(sm, {"type": "done", "task_id": "t", "status": "cancelled"}) == OrakState.IDLE


def test_error_warns_then_expires_and_ack_clears():
    c = Clock()
    sm = OrakStateMachine(c)
    run(sm, {"type": "task", "task_id": "t"})
    assert run(sm, {"type": "error", "task_id": "t", "code": "ORK_NO_MODEL", "message": "x"}) == OrakState.WARNING
    assert "ORK_NO_MODEL" in sm.snapshot().detail
    c.t += WARNING_HOLD_S + 0.01
    sm.tick()
    assert sm.state == OrakState.IDLE
    sm.warn("falha de integridade")
    sm.acknowledge()
    assert sm.state == OrakState.IDLE


def test_stale_events_from_other_task_are_ignored():
    sm = OrakStateMachine(Clock())
    run(sm, {"type": "task", "task_id": "new"})
    assert run(sm, {"type": "done", "task_id": "old", "status": "failed"}) == OrakState.OBSERVING
    assert run(sm, {"type": "delta", "task_id": "old"}) == OrakState.OBSERVING
    sm2 = OrakStateMachine(Clock())  # sem tarefa ativa: eventos soltos não mudam nada
    assert run(sm2, {"type": "delta", "task_id": "x"}) == OrakState.IDLE


def test_priorities_disabled_warning_task_guiding():
    c = Clock()
    sm = OrakStateMachine(c)
    sm.set_guiding(True)
    assert sm.state == OrakState.GUIDING
    run(sm, {"type": "task", "task_id": "t"})
    assert sm.state == OrakState.OBSERVING  # tarefa real tem prioridade sobre a ajuda
    run(sm, {"type": "verification", "task_id": "t", "status": "fail"})
    assert sm.state == OrakState.WARNING
    sm.set_disabled(True)
    assert sm.state == OrakState.DISABLED
    sm.set_disabled(False)
    run(sm, {"type": "done", "task_id": "t", "status": "succeeded"})
    assert sm.state == OrakState.WARNING  # sucesso não apaga um alerta real de citação


# ------------------------------------------------------------------ olhar
def test_gaze_dead_zone_direction_and_limits():
    assert target_offset(100, 100, 105, 103) == (0.0, 0.0)
    x, y = target_offset(100, 100, 1000, 100)
    assert x == MAX_DX and abs(y) < 1e-9
    x, y = target_offset(100, 100, 100, -5000)
    assert x == 0 and math.isclose(y, -MAX_DY)
    for ang in range(0, 360, 15):  # nunca sai da elipse, em qualquer direção e distância
        cx, cy = 100 + 3000 * math.cos(math.radians(ang)), 100 + 3000 * math.sin(math.radians(ang))
        x, y = target_offset(100, 100, cx, cy)
        assert (x / MAX_DX) ** 2 + (y / MAX_DY) ** 2 <= 1.0 + 1e-9
    near = target_offset(100, 100, 140, 100)[0]
    far = target_offset(100, 100, 400, 100)[0]
    assert 0 < near < far  # aproximação gradual, sem degrau


def test_clamp_ellipse():
    x, y = clamp_ellipse(50, 50)
    assert math.isclose((x / MAX_DX) ** 2 + (y / MAX_DY) ** 2, 1.0)


def test_smoothing_is_framerate_independent_and_never_jumps():
    tgt = (9.0, 0.0)
    a = (0.0, 0.0)
    for _ in range(60):  # 60 fps por 1 s
        a = smooth(a, tgt, 1 / 60)
    b = (0.0, 0.0)
    for _ in range(30):  # 30 fps por 1 s
        b = smooth(b, tgt, 1 / 30)
    assert abs(a[0] - b[0]) < 1e-6 and a[0] > 8.9
    one = smooth((0.0, 0.0), tgt, 1 / 60)
    assert one[0] < 1.2  # um quadro move pouco (sem salto)
    after_pause = smooth((0.0, 0.0), tgt, 5.0)  # após pausa longa, dt é limitado
    assert after_pause[0] < tgt[0]
    assert smooth((1.0, 1.0), tgt, 0) == (1.0, 1.0)


# ------------------------------------------------------------------ ajuda
def test_help_catalog_is_honest_and_page_specific():
    for page in ("chat", "history", "models", "memory", "knowledge", "infra", "settings"):
        ts = topics_for(page)
        assert ts and any(t.status == "Planejada" for t in ts)  # sempre lembra o que NÃO existe
    planned = TOPICS["planejado"]
    assert planned.target is None and planned.page is None
    for t in TOPICS.values():
        if t.status == "Implementada":
            assert "Planejad" not in t.title
    assert "PDF" in TOPICS["conhecimento"].text and "Planejados" in TOPICS["conhecimento"].text
    assert suggestion_for_error("ORK_NO_MODEL").id == "modelos"
    assert suggestion_for_error("ORK_QUALQUER") is None
    assert topics_for("chat", "modelos")[0].id == "modelos"
    assert [t.id for t in topics_for("models", "modelos")].count("modelos") == 1


def test_ui_settings_roundtrip_and_clamp(tmp_path):
    p = tmp_path / "ui.json"
    s = UiSettings.load(p)
    assert s.orak_enabled and s.orak_height == 88
    s.update(orak_height=100, orak_reduced_motion=True, campo_desconhecido=1)
    s.save(p)
    s2 = UiSettings.load(p)
    assert s2.orak_height == 100 and s2.orak_reduced_motion
    p.write_text('{"orak_height": 500}')
    assert UiSettings.load(p).orak_height == 112
    p.write_text("corrompido")
    assert UiSettings.load(p).orak_height == 88


# ------------------------------------------------------------------ gesto de apontar (GUIDING)
def test_pose_starts_identical_to_art_and_aims_where_asked():
    from orakion.command.orak import pose

    for side in ("esq", "dir"):
        src, dst = pose.triangles(side, 0.0, 14.0)
        pairs = [(a, b) for p, q in zip(src, dst, strict=True) for a, b in zip(p, q, strict=True)]
        assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in pairs)
        for elev in (pose.ELEV_MIN, 0.0, 14.0, pose.ELEV_MAX):
            src, dst = pose.triangles(side, 1.0, elev)
            px, py = pose.meta()[side]["pivo"]
            tx, ty = dst[2]
            got = math.degrees(math.atan2(-(ty - py), (px - tx) if side == "esq" else (tx - px)))
            assert math.isclose(got, elev, abs_tol=1e-6)
            assert dst[0] == src[0]  # ombro fixo sob a gola
            a, b, c, d, e, f = pose.affine(src, dst)
            for (x, y), (u, v) in zip(src, dst, strict=True):
                assert math.isclose(a * x + c * y + e, u, abs_tol=1e-6)
                assert math.isclose(b * x + d * y + f, v, abs_tol=1e-6)


def test_pose_stays_inside_margin_and_below_head_ring():
    from orakion.command.orak import pose
    from orakion.command.orak.widget import ART_W, SIDE_MARGIN

    for side in ("esq", "dir"):
        for k in range(11):
            for elev in (pose.ELEV_MIN, 6.0, pose.ELEV_MAX):
                _, dst = pose.triangles(side, k / 10, elev)
                tx, ty = dst[2]
                assert -SIDE_MARGIN + 3 <= tx <= ART_W + SIDE_MARGIN - 3
                # a ponta nunca invade o anel da cabeça (centro (144,148), raio externo ~137)
                assert math.hypot(tx - 144, ty - 148) > 137


def test_pose_aim_and_animation():
    from orakion.command.orak import pose

    assert pose.aim((100, 100), None) == ("esq", pose.ELEV_DEFAULT)
    assert pose.aim((100, 100), (0, 100))[0] == "esq"
    assert pose.aim((100, 100), (300, 90))[0] == "dir"
    assert pose.aim((100, 100), (90, -1000))[1] == pose.ELEV_MAX  # alvo quase vertical: limitado
    an = pose.PoseAnimator()
    an.set_goal(True, "esq", 10)
    t = 0.0
    while an.progress < 1.0 and t < 2:
        an.step(1 / 60)
        t += 1 / 60
    assert math.isclose(t, pose.RAISE_S, abs_tol=0.03)
    an.set_goal(True, "dir", 5)  # troca de lado: baixa primeiro
    for _ in range(int(pose.LOWER_S * 60) + 2):
        an.step(1 / 60)
    assert an.progress <= 0.05 or an.side == "dir"
    for _ in range(60):
        an.step(1 / 60)
    assert an.side == "dir" and an.progress == 1.0 and not an.animating or abs(an.elev - 5) < 0.1
    an.set_goal(False)
    an.step(0, instant=True)
    assert an.progress == 0.0


def test_official_logo_vectorization_fidelity_record():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    rep = json.loads((root / "src/orakion/command/assets/brand/extracao.json").read_text(encoding="utf-8"))
    f = rep["fidelidade"]
    assert f["anel_iou"] >= 0.98 and f["ponto_iou"] >= 0.98 and f["wordmark_iou"] >= 0.99
    assert rep["anel"]["desvio_borda_px"][0] < 1 and rep["anel"]["desvio_borda_px"][1] < 1  # círculos reais
    svg = (root / "src/orakion/command/assets/brand/orakion_simbolo.svg").read_text(encoding="utf-8")
    assert rep["cores"]["marfim"] in svg and rep["cores"]["vermelho"] in svg


def test_memory_notice_and_incomplete_reactions():
    sm = OrakStateMachine(Clock())
    run(sm, {"type": "task", "task_id": "t"}, {"type": "memory", "task_id": "t", "action": "corrected"})
    assert sm.snapshot().detail == "Memória corrigida"
    run(sm, {"type": "notice", "task_id": "t", "kind": "summarized", "text": "x"})
    assert "resumida" in sm.snapshot().detail
    st = run(sm, {"type": "done", "task_id": "t", "status": "succeeded", "metrics": {"incomplete": True}})
    assert st == OrakState.WARNING and "incompleta" in sm.snapshot().detail
