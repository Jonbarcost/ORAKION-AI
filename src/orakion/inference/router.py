"""Roteador multimodelos.

Ordem de decisão (qualidade antes de velocidade):
1. Candidatos: modelos prontos cujo papel cobre o tipo de tarefa (visão exige papel `vision`).
2. Qualidade: nota REAL do ORAKION LAB na categoria correspondente (mesmo estado de raciocínio, se houver);
   modelos não avaliados ficam atrás dos avaliados e são ordenados por nível (tier).
3. Viabilidade: plano de recursos (CPU/GPU/híbrido) precisa caber na RAM/VRAM disponível.
4. Modo Instantâneo aceita trocar até 10 p.p. de qualidade por velocidade medida.
5. Roteamento manual: o modelo selecionado pelo usuário tem prioridade (com fallback se não couber).
Toda perda de capacidade por fallback é informada.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from orakion.core.classifier import TaskProfile
from orakion.errors import InsufficientResources, NoModelAvailable, PolicyDenied
from orakion.hardware.profiles import SYSTEM_RESERVE_GIB
from orakion.inference.planner import HardwareBudget, LaunchPlan, plan_launch, ram_available_gib
from orakion.inference.profiles import PROFILES
from orakion.model_manager.catalog import ModelCatalog
from orakion.model_manager.manifest import ModelManifest

TASK_TO_LAB = {"code": "programacao", "reasoning": "raciocinio", "planning": "planejamento", "document": "rag",
               "general": "linguagem", "vision": None}
TIER_RANK = {"enterprise": 4, "professional": 3, "standard": 2, "lite": 1}


@dataclass
class RouteDecision:
    model: ModelManifest
    plan: LaunchPlan
    thinking: bool
    fallback: bool
    notice: str | None
    reason: str
    considered: list[dict] = field(default_factory=list)

    @property
    def mmproj(self) -> str | None:
        return next((e["path"] for e in self.model.extra_files if e.get("kind") == "mmproj"), None)


def available_gib(loaded_bytes: int = 0) -> float:
    """Memória utilizável: disponível + o que já está carregado, menos reserva do sistema (compatibilidade)."""
    return ram_available_gib() + loaded_bytes / 1024**3 - SYSTEM_RESERVE_GIB


def quality(m: ModelManifest, task_type: str, thinking: bool) -> tuple[float | None, str]:
    # só execuções completas do dev: um subconjunto (ex.: só as falhas) não mede a qualidade geral
    runs = [r for r in m.evaluation.get("runs", []) if r.get("split") == "dev" and not r.get("subset")]
    if not runs:
        return None, "não avaliado"
    same = [r for r in runs if bool(r.get("thinking")) == thinking] or runs
    best = max(same, key=lambda r: r.get("pass_rate") or 0)
    cat = TASK_TO_LAB.get(task_type)
    if cat and cat in (best.get("by_category") or {}):
        return best["by_category"][cat], f"LAB {best['label']} {cat}={best['by_category'][cat]}"
    return best.get("pass_rate"), f"LAB {best['label']} geral={best.get('pass_rate')}"


def effective_roles(m: ModelManifest) -> list[str]:
    """Com autorização experimental, valem os papéis autorizados pelo proprietário."""
    auth = m.governance.get("authorization") or {}
    return list(auth.get("roles") or m.roles)


def governance_rank(m: ModelManifest) -> int:
    """Homologado > autorizado experimentalmente > demais (avaliados ou não)."""
    if m.evaluation.get("status") == "approved":
        return 2
    return 1 if (m.governance.get("authorization") or {}).get("level") == "experimental" else 0


def _speed(m: ModelManifest) -> float:
    tps = [r.get("gen_tps_mean") or 0 for r in m.evaluation.get("runs", [])]
    return max(tps) if tps else 1.0 / max(m.size_bytes, 1)


def route(catalog: ModelCatalog, ctx_size: int, *, profile: TaskProfile | None = None,
          budget: HardwareBudget | None = None, mode: str = "equilibrado", manual: bool = False,
          resident: set[str] | None = None, loaded_sha: str | None = None,
          avail_gib: float | None = None) -> RouteDecision:
    profile = profile or TaskProfile("general", "low", False)
    resident = resident or ({loaded_sha} if loaded_sha else set())
    if budget is None:
        free = ((avail_gib + SYSTEM_RESERVE_GIB) if avail_gib is not None
                else ram_available_gib())
        budget = HardwareBudget(ram_available_gib=free)
    all_ready = catalog.ready_models()
    if not all_ready:
        catalog.selected()  # levanta NoModelAvailable com instrução de importação
    # modelos restritos ao laboratório nunca atendem o produto (decisão do proprietário)
    models = [m for m in all_ready if "lab_only" not in m.governance.get("restrictions", [])]
    try:
        preferred_id = catalog.selected().id
    except NoModelAvailable:
        preferred_id = None
    if manual and preferred_id and preferred_id not in {m.id for m in models}:
        raise PolicyDenied("O modelo selecionado está restrito ao laboratório e não pode atender o produto.")
    if not models:
        raise NoModelAvailable("Os modelos instalados estão restritos ao laboratório. Instale um modelo autorizado.")
    if profile.task_type == "vision":
        cands = [m for m in models if "vision" in effective_roles(m)]
        if not cands:
            raise NoModelAvailable("Nenhum modelo com capacidade visual instalado (importe um GGUF com --mmproj).")
    else:
        cands = [m for m in models if profile.task_type in effective_roles(m) or "general" in effective_roles(m)]
        # 'fallback': só entra quando nenhum modelo principal for viável (ver ordenação)
        cands += [m for m in models if m not in cands and "fallback" in effective_roles(m)]
        cands = cands or models

    scored = []
    for m in cands:
        fam = PROFILES.get(m.family or "default", PROFILES["default"])
        thinking = profile.needs_thinking and fam.supports_thinking
        q, why = quality(m, profile.task_type, thinking)
        mmproj_bytes = sum(e["size_bytes"] for e in m.extra_files if e.get("kind") == "mmproj")
        # modelo já residente: sua memória já está ocupada, conta como disponível para ele mesmo
        b = budget
        if m.sha256 in resident:
            b = HardwareBudget(budget.ram_available_gib + m.size_bytes / 1024**3, budget.vram_free_gib,
                               budget.gpu_backend)
        plan = plan_launch(m.size_bytes, m.architecture_meta or {}, b, ctx_size, extra_weights_bytes=mmproj_bytes)
        roles = effective_roles(m)
        primary = profile.task_type in roles or "general" in roles or (profile.task_type == "vision")
        scored.append({"model": m, "quality": q, "why": why, "plan": plan, "thinking": thinking,
                       "tier": TIER_RANK.get(m.tier or "", 0), "manual": manual and m.id == preferred_id,
                       "gov": governance_rank(m), "primary": primary})

    def rank(c):
        return (c["manual"], c["primary"], c["gov"], c["quality"] is not None, c["quality"] or 0.0, c["tier"],
                c["model"].size_bytes)

    ordered = sorted(scored, key=rank, reverse=True)
    considered = [{"model": c["model"].name, "quality": c["quality"], "basis": c["why"], "feasible": c["plan"].feasible,
                   "device": c["plan"].device, "tier": c["model"].tier} for c in ordered]
    feasible = [c for c in ordered if c["plan"].feasible]
    if not feasible:
        top = ordered[0]
        raise InsufficientResources(top["plan"].reason or "Nenhum modelo cabe nos recursos disponíveis.",
                                    detail={"considered": considered})
    choice = feasible[0]
    if mode == "instantaneo" and choice["quality"] is not None:
        fast = [c for c in feasible if c["quality"] is not None and c["quality"] >= choice["quality"] - 0.10]
        choice = max(fast, key=lambda c: _speed(c["model"]))
    best = ordered[0]
    fallback = choice is not best and best["plan"].feasible is False
    notice = None
    if fallback:
        notice = (f"'{best['model'].name}' não cabe nos recursos atuais ({best['plan'].reason}). "
                  f"Usando '{choice['model'].name}' — capacidade reduzida.")
    elif choice["plan"].notes:
        notice = "; ".join(choice["plan"].notes)
    reason = (f"tarefa={profile.task_type}/{profile.complexity}; modelo={choice['model'].name} ({choice['why']}); "
              f"execução={choice['plan'].device}; raciocínio={'sim' if choice['thinking'] else 'não'}")
    return RouteDecision(choice["model"], choice["plan"], choice["thinking"], fallback, notice, reason, considered)
