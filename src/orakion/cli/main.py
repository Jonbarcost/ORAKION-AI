"""CLI `orakion`. Ctrl+C durante uma resposta cancela somente a geração em curso."""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
from pathlib import Path

from orakion import PRODUCT_NAME, __version__
from orakion.errors import OrakionError


def _ctx(args, install_guard: bool = True):
    from orakion.app import create_app_context

    return create_app_context(Path(args.home) if args.home else None, install_guard=install_guard)


def _print_json(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


# ---------------------------------------------------------------- comandos
def cmd_init(args) -> int:
    from orakion.guardian.auth import load_or_create_token

    ctx = _ctx(args)
    load_or_create_token(ctx.config.secrets_dir)
    print(f"ORAKION_HOME: {ctx.config.home}")
    print(f"Banco: {ctx.config.db_path}")
    eng = ctx.config.resolve_llama_server()
    print(f"Motor llama-server: {eng or 'NÃO ENCONTRADO (ver scripts/build_llama_cpp.sh)'}")
    ctx.close()
    return 0


def cmd_hardware(args) -> int:
    from orakion.hardware.detect import detect
    from orakion.hardware.profiles import propose_profile

    hw = detect()
    prof = propose_profile(hw)
    if args.json:
        _print_json({"hardware": hw.to_dict(), "profile": prof.__dict__})
        return 0
    print(f"SO: {hw.os} {hw.os_version} ({hw.arch}) | Python {hw.python}")
    print(f"CPU: {hw.cpu_model} | {hw.cpu_physical_cores} núcleos físicos / {hw.cpu_logical_cores} lógicos")
    print(f"Instruções: {', '.join(hw.cpu_flags) or 'não verificado'}")
    print(f"RAM: {hw.ram_total_gib} GiB total, {hw.ram_available_gib} GiB disponível")
    print(f"Disco livre ({hw.disk_path}): {hw.disk_free_gib} GiB")
    for g in hw.gpus:
        print(f"GPU: {g.vendor} {g.name} VRAM={g.vram_total_gib or 'n/d'} driver={g.driver or 'n/d'} ({g.source})")
    print(f"Aceleração: {', '.join(hw.acceleration)}")
    print(f"Perfil proposto: {prof.name} — {prof.rationale}; modelos recomendados: {prof.recommended_params_b}")
    for n in hw.not_verified:
        print(f"  [não verificado] {n}")
    return 0


def cmd_models(args) -> int:
    ctx = _ctx(args)
    try:
        if args.models_cmd == "import":
            expected = args.sha256
            license_, source, rev, lic_url, redis = args.license, args.source, None, None, None
            name = args.name
            roles = args.roles.split(",") if args.roles else None
            tier = args.tier
            if args.manifest:
                man = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
                expected = expected or man.get("sha256")
                license_ = license_ or man.get("license")
                source = source or man.get("source")
                name = name or man.get("name")
                rev, lic_url, redis = man.get("source_revision"), man.get("license_url"), \
                    man.get("redistribution_allowed")
                roles = roles or man.get("roles")
                tier = tier or man.get("tier")
                if not expected:
                    print("AVISO: manifesto sem SHA-256 do arquivo; informe --sha256 publicado pela origem.",
                          file=sys.stderr)
            if not license_ or not source:
                print("Informe --license e --source (ou --manifest).", file=sys.stderr)
                return 2
            print("Verificando SHA-256 e metadados GGUF…")
            m = ctx.catalog.import_file(args.path, license=license_, source=source, name=name,
                                        expected_sha256=expected, copy=not args.link, license_url=lic_url,
                                        source_revision=rev, redistribution_allowed=redis, mmproj=args.mmproj,
                                        roles=roles, tier=tier)
            if args.manifest and man.get("sha256") == m.sha256:
                m = ctx.catalog.apply_versioned_manifest(m.id, man)  # avaliações e decisões do proprietário
            print(f"Importado: {m.id} | {m.name} | {m.architecture} {m.parameters} {m.quantization} | "
                  f"sha256={m.sha256[:16]}… | licença={m.license} | situação={ctx.catalog.product_status(m)}")
        elif args.models_cmd == "list":
            rows = ctx.catalog.list(include_removed=args.all)
            if args.json:
                _print_json(rows)
            for r in rows if not args.json else []:
                mf = r["manifest"]
                sel = "*" if r["selected"] else " "
                print(f"{sel} {r['id']}  {r['status']:<8} {mf['name']}  {mf.get('parameters')} "
                      f"{mf.get('quantization')}  {r['size_bytes'] / 1024**3:.2f} GiB  licença={mf['license']}")
            if not rows:
                print("Nenhum modelo importado.")
        elif args.models_cmd == "select":
            m = ctx.catalog.select(args.id)
            print(f"Selecionado: {m.name}")
        elif args.models_cmd == "verify":
            ids = [args.id] if args.id else [r["id"] for r in ctx.catalog.list()]
            bad = 0
            for i in ids:
                r = ctx.catalog.verify(i)
                bad += 0 if r["ok"] else 1
                print(f"{i}: {r['status']} ({'confere' if r['ok'] else 'DIVERGE'})")
            return 1 if bad else 0
        elif args.models_cmd == "remove":
            ctx.catalog.remove(args.id, delete_file=not args.keep_file)
            print(f"Removido: {args.id}")
        elif args.models_cmd == "profile":
            m = ctx.catalog.update_profile(args.id, roles=args.roles.split(",") if args.roles else None,
                                           tier=args.tier)
            print(f"{m.name}: papéis={m.roles} nível={m.tier}")
        elif args.models_cmd == "attach-eval":
            m = ctx.catalog.attach_evaluation(args.id, json.loads(Path(args.report).read_text(encoding="utf-8")))
            print(f"{m.name}: avaliação anexada ({len(m.evaluation['runs'])} execuções, status "
                  f"{m.evaluation['status']})")
        elif args.models_cmd == "authorize":
            cfg = {"reasoning_effort": args.effort} if args.effort else {}
            m = ctx.catalog.authorize_experimental(args.id, args.why, roles=args.roles.split(",") if args.roles
                                                   else None, config=cfg)
            print(f"{m.name}: autorização EXPERIMENTAL registrada (não é homologação; exige revisão independente "
                  f"e validação no hardware físico antes de homologar).")
        elif args.models_cmd == "revoke":
            m = ctx.catalog.revoke_authorization(args.id, args.why)
            print(f"{m.name}: autorização revogada ({ctx.catalog.product_status(m)})")
        elif args.models_cmd == "restrict":
            m = ctx.catalog.restrict(args.id, args.restrictions.split(","), args.why)
            print(f"{m.name}: restrições {m.governance['restrictions']}")
        elif args.models_cmd == "review":
            m = ctx.catalog.record_review(args.id, args.reviewer, args.outcome, args.notes)
            print(f"{m.name}: revisão independente registrada ({args.outcome})")
        elif args.models_cmd == "decide":
            m = ctx.catalog.decide(args.id, args.decision, args.why)
            print(f"{m.name}: {m.evaluation['status']}")
        elif args.models_cmd == "plan":
            from orakion.app import engine_has_gpu, hardware_budget
            from orakion.inference.planner import plan_launch

            m = ctx.catalog.get(args.id)
            binary = ctx.config.resolve_llama_server()
            gpu = bool(binary) and engine_has_gpu(binary)
            mm = sum(e["size_bytes"] for e in m.extra_files if e.get("kind") == "mmproj")
            _print_json(plan_launch(m.size_bytes, m.architecture_meta, hardware_budget(gpu),
                                    args.ctx or ctx.config.engine.ctx_size, extra_weights_bytes=mm).__dict__)
        elif args.models_cmd == "show":
            _print_json(ctx.catalog.get(args.id).model_dump())
        return 0
    finally:
        ctx.close()


def _run_stream(ctx, text, session_id, mode, quiet=False, seed=None) -> tuple[dict | None, str | None]:
    """Executa a geração em thread; Ctrl+C no thread principal cancela."""
    from orakion.inference.base import CancelToken

    tok = CancelToken()
    q: queue.Queue = queue.Queue()

    def worker():
        try:
            for ev in ctx.chat.chat(text, session_id=session_id, mode=mode, cancel=tok, seed=seed):
                q.put(ev)
        except OrakionError as e:
            q.put({"type": "error", "code": e.code, "message": e.message})
        except Exception as e:  # noqa: BLE001
            q.put({"type": "error", "code": "ORK_INTERNAL", "message": f"{type(e).__name__}: {e}"})
        finally:
            q.put(None)

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    done = None
    sid = session_id
    while True:
        try:
            ev = q.get(timeout=0.1)
        except queue.Empty:
            continue
        except KeyboardInterrupt:
            tok.cancel("user")
            print("\n[cancelando…]", file=sys.stderr)
            continue
        if ev is None:
            break
        t = ev["type"]
        if t == "task":
            sid = ev["session_id"]
        elif t == "delta":
            sys.stdout.write(ev["text"])
            sys.stdout.flush()
        elif t in ("notice", "status") and not quiet:
            print(f"[{ev['text']}]", file=sys.stderr)
        elif t == "route" and not quiet:
            print(f"[roteamento: {ev['reason']}]", file=sys.stderr)
        elif t == "reasoning" and not quiet:
            print(f"\r[raciocinando… {ev['chars']} caracteres]", end="", file=sys.stderr, flush=True)
        elif t == "context" and not quiet:
            cites = ", ".join(f"{c['label']}={c['title']}" for c in ev["citations"])
            print(f"[contexto: {len(ev['memories'])} memória(s); documentos: {cites or 'nenhum'}]", file=sys.stderr)
        elif t == "verification" and not quiet:
            extra = f" inválidas={ev['invalid']}" if ev["invalid"] else ""
            print(f"\n[verificação de citações: {ev['status']}; citadas={ev['cited']}{extra}]", file=sys.stderr)
        elif t == "error":
            print(f"\n[erro {ev['code']}] {ev['message']}", file=sys.stderr)
            done = ev
        elif t == "done":
            done = ev
    th.join(timeout=5)
    print()
    if done and done.get("type") == "done" and not quiet:
        mt = done.get("metrics") or {}
        print(f"[{done['status']} | {mt.get('completion_tokens')} tokens | {mt.get('tokens_per_s')} tok/s | "
              f"TTFT {mt.get('ttft_ms')} ms | modelo {mt.get('model_name')} | tarefa {done['task_id']}]",
              file=sys.stderr)
    return done, sid


def cmd_ask(args) -> int:
    ctx = _ctx(args)
    try:
        done, sid = _run_stream(ctx, args.text, args.session, args.mode, quiet=args.quiet, seed=args.seed)
        if args.json and done:
            _print_json({"session_id": sid, **done})
        return 0 if done and done.get("status") == "succeeded" else 1
    finally:
        ctx.close()


def cmd_chat(args) -> int:
    ctx = _ctx(args)
    sid = args.session
    mode = args.mode
    print(f"{PRODUCT_NAME} {__version__} — modo {mode}. Comandos: /sair, /modo <nome>, /nova. "
          "Ctrl+C cancela a resposta em curso.")
    try:
        while True:
            try:
                line = input("\nvocê › ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            if line in ("/sair", "/exit", "/quit"):
                break
            if line == "/nova":
                sid = None
                print("[nova sessão]")
                continue
            if line.startswith("/modo"):
                mode = line.split(maxsplit=1)[1] if " " in line else mode
                print(f"[modo: {mode}]")
                continue
            print("orakion › ", end="", flush=True)
            _, sid = _run_stream(ctx, line, sid, mode)
        return 0
    finally:
        ctx.close()


def cmd_memory(args) -> int:
    from orakion.storage.db import LOCAL_USER_ID as U

    ctx = _ctx(args)

    def show(m):
        extra = f" projeto={m['project']}" if m.get("project") else ""
        print(f"{m['id']}  [{m['memory_type']}/{m['kind']} v{m['version']} {m['status']} {m['verification']}"
              f"{extra}]  {m['content']}")

    try:
        c = args.memory_cmd
        if c == "add":
            r = ctx.memory.teach(U, args.text, kind=args.kind, scope=args.scope, session_id=args.session,
                                 memory_type=args.type, project=args.project, expires_at=args.expires)
            print({"saved": "Memorizado", "known": "Já conhecido (não duplicado)", "corrected": "Corrigido",
                   "pending": "Contradiz o registrado: ficou PENDENTE"}[r["action"]] + f": {r['memory']['id']}")
            if r["assessment"]["match"]:
                print(f"  relacionado: {r['assessment']['match']['id']} — {r['assessment']['match']['content']}")
        elif c in ("list", "search", "pending"):
            if c == "list":
                rows = ctx.memory.list(U, include_inactive=args.all, memory_type=args.type)
            elif c == "pending":
                rows = ctx.memory.pending(U)
            else:
                rows = ctx.memory.search(U, args.query)
            for m in rows:
                show(m)
            if not rows:
                print("Nenhuma memória.")
        elif c == "update":
            m = ctx.memory.update(args.id, U, args.text)
            print(f"Atualizado: {m['id']} (versão {m['version']}, substitui {args.id})")
        elif c == "forget":
            ctx.memory.forget(args.id, U)
            print(f"Esquecido (conteúdo apagado): {args.id}")
        elif c == "approve":
            show(ctx.memory.approve(args.id, U, verified=args.verified))
        elif c == "reject":
            show(ctx.memory.reject(args.id, U))
        elif c == "outdated":
            show(ctx.memory.mark_outdated(args.id, U))
        elif c == "history":
            for m in ctx.memory.history(args.id, U):
                show(m)
        elif c == "learn":
            show(ctx.memory.record_experience(U, args.problem, args.solution, verified=args.verified,
                                              evidence=args.evidence, project=args.project))
        elif c == "export":
            data = ctx.memory.export(U)
            Path(args.file).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{len(data['memories'])} memória(s) exportadas para {args.file}")
        elif c == "import":
            print(ctx.memory.import_(U, Path(args.file).read_text(encoding="utf-8")))
        elif c == "stats":
            print(json.dumps(ctx.memory.stats(U), ensure_ascii=False))
        return 0
    finally:
        ctx.close()


def cmd_docs(args) -> int:
    from orakion.storage.db import LOCAL_USER_ID as U

    ctx = _ctx(args)
    try:
        c = args.docs_cmd
        if c == "ingest":
            for path in args.paths:
                if Path(path).is_dir():
                    rep = ctx.knowledge.ingest_directory(U, path, recursive=not args.no_recursive)
                    print(f"{rep['directory']}: {len(rep['indexed'])} indexados, {len(rep['duplicates'])} já "
                          f"existentes, {len(rep['failed'])} com falha")
                    for f in rep["failed"]:
                        print(f"  falha: {f['file']}: {f['error']}")
                    continue
                d = ctx.knowledge.ingest_file(U, path)
                tag = " (já indexado)" if d.get("duplicate") else ""
                sem = d.get("semantic", {}).get("status", "")
                print(f"{d['id']}  {d['title']}  [{d.get('kind')}] {d['chunk_count']} fragmentos{tag}"
                      + (f"  busca semântica: {sem}" if sem else ""))
                if d.get("extract_notes"):
                    print(f"  observação: {d['extract_notes']}")
        elif c == "status":
            print(json.dumps(ctx.knowledge.status(U), ensure_ascii=False))
        elif c == "reindex":
            print(json.dumps(ctx.knowledge.embed_pending(U), ensure_ascii=False))
        elif c == "list":
            for d in ctx.knowledge.list(U):
                print(f"{d['id']}  {d['title']}  {d['chunk_count']} fragmentos  {d['size_bytes']} bytes")
        elif c == "search":
            hits = ctx.knowledge.retrieve(U, args.query, k=args.k)
            for h in hits:
                where = h.title + (f" › {h.heading}" if h.heading else "")
                sim = f", similaridade={h.similarity}" if h.similarity is not None else ""
                print(f"[{h.label}] {where} (fragmento {h.ord}, {h.method}, termos={h.matched}{sim})\n{h.content}\n")
            if not hits:
                print("Nenhum trecho relevante.")
        elif c == "remove":
            ctx.knowledge.remove(args.id, U)
            print(f"Documento removido do índice: {args.id}")
        return 0
    finally:
        ctx.close()


def cmd_sessions(args) -> int:
    from orakion.storage.db import LOCAL_USER_ID
    from orakion.util import to_local_display

    ctx = _ctx(args)
    try:
        if args.sessions_cmd == "list":
            for s in ctx.sessions.list(LOCAL_USER_ID, limit=args.limit):
                print(f"{s['id']}  {to_local_display(s['updated_at'])}  ({s['message_count']} msgs)  {s['title']}")
        elif args.sessions_cmd == "show":
            for m in ctx.sessions.messages(args.id, LOCAL_USER_ID):
                st = "" if m["status"] == "complete" else f" [{m['status']}]"
                print(f"--- {m['role']}{st} {to_local_display(m['created_at'])}\n{m['content']}")
        elif args.sessions_cmd == "search":
            for r in ctx.sessions.search(LOCAL_USER_ID, args.query):
                print(f"{r['session_id']}  {r['role']:<9} {r['snippet']}  — {r['title']}")
        elif args.sessions_cmd == "export":
            out = ctx.sessions.export(args.id, LOCAL_USER_ID, args.format)
            if args.output:
                Path(args.output).write_text(out, encoding="utf-8")
                print(f"Exportado para {args.output}")
            else:
                print(out)
        elif args.sessions_cmd == "delete":
            ctx.sessions.delete(args.id, LOCAL_USER_ID)
            ctx.audit.record(actor=LOCAL_USER_ID, action="session.delete", resource=args.id)
            print(f"Sessão removida: {args.id}")
        return 0
    finally:
        ctx.close()


def cmd_battery(args) -> int:
    """Roda a bateria de raciocínio pelo caminho real (prompt, ferramentas, ações) e salva o relatório."""
    from orakion.lab import battery

    ctx = _ctx(args)
    try:
        path = Path(args.file) if args.file else battery.default_scenarios()
        ids = tuple(x.strip() for x in (args.ids or "").split(",") if x.strip())
        rep = battery.run(ctx, path, split="all" if args.file else "holdout", mode=args.mode, ids=ids)
        label = args.label or f"bateria-{utc_label()}"
        j, m = battery.save(rep, ctx.config.logs_dir / "lab", label)
        print(battery.to_markdown(rep))
        print(f"Relatório: {m}\nDados: {j}")
        return 0
    finally:
        ctx.close()


def utc_label() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def cmd_bench(args) -> int:
    from orakion.app import hardware_budget
    from orakion.hardware.detect import detect
    from orakion.inference.base import CancelToken, ChatMessage, GenerationParams
    from orakion.inference.planner import plan_launch
    from orakion.util import utc_now

    ctx = _ctx(args)
    try:
        m = ctx.catalog.get(args.model) if args.model else ctx.catalog.selected()
        mmproj = next((e["path"] for e in m.extra_files if e.get("kind") == "mmproj"), None)
        plan = plan_launch(m.size_bytes, m.architecture_meta, hardware_budget(False), ctx.config.engine.ctx_size)
        if not plan.feasible:
            print(f"[inviável] {plan.reason}", file=sys.stderr)
            return 1
        runs = []
        with ctx.pool.acquire(m.sha256, m.file_path, plan, mmproj) as eng:
            for i in range(args.runs):
                usage = timings = None
                # prefixo distinto por execução: evita medir o cache de prompt como processamento real
                prompt = [ChatMessage("user", f"[execução {i + 1}] Escreva um parágrafo técnico sobre redes.")]
                params = GenerationParams(max_tokens=args.tokens, temperature=0.0, seed=42, thinking=False)
                for ev in eng.stream_chat(prompt, params, CancelToken()):
                    if ev.kind == "done":
                        usage, timings = ev.usage, ev.timings
                runs.append({"prompt_tokens": usage.get("prompt_tokens"), "prompt_cached": timings.get("cache_n"),
                             "prompt_tps": round(timings["prompt_per_second"], 2),
                             "gen_tps": round(timings["predicted_per_second"], 2),
                             "completion_tokens": usage["completion_tokens"]})
            version = eng.version()
        hw = detect()
        result = {"at": utc_now(), "model": m.name, "tokens": args.tokens, "runs": runs,
                  "gen_tps_mean": round(sum(r["gen_tps"] for r in runs) / len(runs), 2),
                  "engine_version": version, "device": plan.device, "ctx_size": plan.ctx_size,
                  "hardware": {"cpu": hw.cpu_model, "cores": hw.cpu_physical_cores, "ram_gib": hw.ram_total_gib,
                               "gpu": [g.name for g in hw.gpus]}}
        ctx.catalog.add_benchmark(m.id, result)
        _print_json(result)
        return 0
    finally:
        ctx.close()


def cmd_route(args) -> int:
    from orakion.app import hardware_budget
    from orakion.core.classifier import classify
    from orakion.inference.router import route

    ctx = _ctx(args)
    try:
        prof = classify(args.text, args.mode)
        d = route(ctx.catalog, ctx.config.engine.ctx_size, profile=prof, budget=hardware_budget(False), mode=args.mode,
                  manual=ctx.config.routing_mode == "manual")
        _print_json({"task": prof.__dict__, "chosen": d.model.name, "reason": d.reason, "thinking": d.thinking,
                     "plan": d.plan.__dict__, "fallback": d.fallback, "notice": d.notice, "considered": d.considered})
        return 0
    finally:
        ctx.close()


def cmd_doctor(args) -> int:
    from orakion.health.check import run_checks

    ctx = _ctx(args)
    try:
        rep = run_checks(ctx, deep=args.deep)
        if args.json:
            _print_json(rep)
        else:
            for c in rep["checks"]:
                print(f"[{c['status'].upper():4}] {c['name']:<15} {c['detail']}")
            print(f"Geral: {rep['status'].upper()}")
        return 0 if rep["status"] != "fail" else 1
    finally:
        ctx.close()


def cmd_diagnose(args) -> int:
    from orakion.health.diagnose import run_diagnosis, save, to_markdown

    ctx = _ctx(args)
    try:
        rep = run_diagnosis(ctx, engine=args.engine, deep=args.deep)
        j, m = save(rep, ctx.config.logs_dir)
        if args.json:
            _print_json(rep)
        else:
            print(to_markdown(rep))
            print(f"Relatório salvo em:\n  {m}\n  {j}")
        return 0 if rep["status"] != "fail" else 1
    finally:
        ctx.close()


def cmd_disk(args) -> int:
    from orakion.health.disk import check, to_markdown

    rep = check()
    if args.json:
        _print_json(rep)
    else:
        print("\n".join(to_markdown(rep)))
    return 0 if rep["status"] != "fail" else 1


def cmd_setup(args) -> int:
    from orakion.setup.firstrun import run_first_run

    def show(name, status, detail):
        print(f"[{status.upper():5}] {name:<12} {detail}")

    res = run_first_run(Path(args.home) if getattr(args, "home", None) else None,
                        pack=Path(args.pack) if args.pack else None, on_step=show, verify_hashes=not args.quick)
    print("Primeira execução concluída." if res.done else "Primeira execução INCOMPLETA: veja as falhas acima.")
    return 0 if res.done else 1


def cmd_pack(args) -> int:
    from orakion.setup.modelpack import build_pack, verify_pack

    def prog(name, done, total):
        print(f"  [{done}/{total}] {name}")

    if args.pack_cmd == "build":
        idx = build_pack(Path(args.out), [Path(p) for p in args.manifests], Path(args.source), link=args.link,
                         progress=prog)
        print(f"Pacote criado em {args.out}: {len(idx['models'])} modelo(s)")
        return 0
    res = verify_pack(Path(args.dir), progress=prog, quick=args.quick)
    for r in res:
        print(f"[{'OK' if r['ok'] else 'FALHA'}] {r['file']}: {r['status']}")
    return 0 if all(r["ok"] for r in res) else 1


def cmd_verify_install(args) -> int:
    from orakion.config import app_dir
    from orakion.setup.integrity import verify_install

    d = Path(args.dir) if args.dir else app_dir()
    if d is None:
        print("Use --dir: esta não é uma instalação empacotada.", file=sys.stderr)
        return 2
    bad = verify_install(d)
    for b in bad:
        print(f"[FALHA] {b['file']}: {b['status']}")
    print("Instalação íntegra." if not bad else f"{len(bad)} arquivo(s) com problema.")
    return 0 if not bad else 1


def cmd_audit(args) -> int:
    ctx = _ctx(args)
    try:
        if args.audit_cmd == "verify":
            v = ctx.audit.verify()
            print(f"{'ÍNTEGRA' if v.ok else 'ADULTERADA'}: {v.count} eventos" +
                  ("" if v.ok else f" — seq {v.first_bad_seq}: {v.reason}"))
            return 0 if v.ok else 1
        for e in reversed(ctx.audit.tail(args.limit)):
            print(f"{e['at']} {e['actor']:<10} {e['action']:<18} {e['decision']:<5} {e['resource'] or ''} "
                  f"{e['outcome'] or ''}")
        return 0
    finally:
        ctx.close()


def cmd_serve(args) -> int:
    import uvicorn

    from orakion.gateway.app import create_gateway
    from orakion.guardian.network import is_local_address

    ctx = _ctx(args)
    host = args.host or ctx.config.gateway.host
    if not is_local_address(host):
        print("Modo Standalone escuta apenas loopback. Exposição em LAN pertence ao modo Central (F7).",
              file=sys.stderr)
        return 2
    app = create_gateway(ctx)
    print(f"Gateway em http://{host}:{args.port or ctx.config.gateway.port} (token em "
          f"{ctx.config.secrets_dir / 'gateway.token'})")
    try:
        uvicorn.run(app, host=host, port=args.port or ctx.config.gateway.port, log_level="warning")
    finally:
        ctx.close()
    return 0


def cmd_desktop(args) -> int:
    from orakion.command.app import main as desktop_main

    return desktop_main(home=args.home)


# ---------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orakion", description=f"{PRODUCT_NAME} — Local Intelligence System")
    p.add_argument("--home", help="Diretório de dados (padrão: ORAKION_HOME ou diretório do usuário)")
    p.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Inicializa diretórios, banco e token local").set_defaults(fn=cmd_init)
    h = sub.add_parser("hardware", help="Inventário de hardware e perfil proposto")
    h.add_argument("--json", action="store_true")
    h.set_defaults(fn=cmd_hardware)

    m = sub.add_parser("models", help="Gerenciador de modelos")
    ms = m.add_subparsers(dest="models_cmd", required=True)
    mi = ms.add_parser("import", help="Importa um arquivo GGUF local (sem downloads)")
    mi.add_argument("path")
    mi.add_argument("--license")
    mi.add_argument("--source")
    mi.add_argument("--name")
    mi.add_argument("--sha256", help="SHA-256 esperado (recusa se divergir)")
    mi.add_argument("--manifest", help="Manifesto JSON versionado (models/manifests/*.json)")
    mi.add_argument("--link", action="store_true", help="Referenciar no local em vez de copiar")
    mi.add_argument("--mmproj", help="Projetor visual (mmproj GGUF) do mesmo modelo")
    mi.add_argument("--roles", help="Papéis separados por vírgula (general,reasoning,code,planning,document,vision)")
    mi.add_argument("--tier", choices=["lite", "standard", "professional", "enterprise"])
    mp = ms.add_parser("profile", help="Define papéis e nível do modelo")
    mp.add_argument("id")
    mp.add_argument("--roles")
    mp.add_argument("--tier", choices=["lite", "standard", "professional", "enterprise"])
    me = ms.add_parser("attach-eval", help="Anexa relatório real do ORAKION LAB")
    me.add_argument("id")
    me.add_argument("report")
    md = ms.add_parser("decide", help="Homologa/rejeita (exige dev+holdout completos e revisão independente)")
    md.add_argument("id")
    md.add_argument("decision", choices=["approved", "rejected"])
    md.add_argument("--why", required=True)
    ma = ms.add_parser("authorize", help="Autorização EXPERIMENTAL supervisionada (não homologa)")
    ma.add_argument("id")
    ma.add_argument("--why", required=True)
    ma.add_argument("--roles", help="Papéis autorizados (ex.: general,reasoning,code ou vision,fallback)")
    ma.add_argument("--effort", choices=["low", "medium", "high"], help="Esforço de raciocínio base (gpt-oss)")
    mr = ms.add_parser("revoke", help="Revoga a autorização experimental")
    mr.add_argument("id")
    mr.add_argument("--why", required=True)
    mx = ms.add_parser("restrict", help="Restringe o modelo (lab_only, no_tools)")
    mx.add_argument("id")
    mx.add_argument("restrictions")
    mx.add_argument("--why", required=True)
    mv = ms.add_parser("review", help="Registra revisão independente (requisito da homologação)")
    mv.add_argument("id")
    mv.add_argument("--reviewer", required=True)
    mv.add_argument("--outcome", choices=["approved", "changes_requested"], required=True)
    mv.add_argument("--notes", required=True)
    mpl = ms.add_parser("plan", help="Mostra o plano de execução (CPU/GPU/híbrido) neste hardware")
    mpl.add_argument("id")
    mpl.add_argument("--ctx", type=int)
    ml = ms.add_parser("list")
    ml.add_argument("--all", action="store_true")
    ml.add_argument("--json", action="store_true")
    for name in ("select", "show", "remove"):
        x = ms.add_parser(name)
        x.add_argument("id")
        if name == "remove":
            x.add_argument("--keep-file", action="store_true")
    mv = ms.add_parser("verify")
    mv.add_argument("id", nargs="?")
    m.set_defaults(fn=cmd_models)

    for name, fn in (("ask", cmd_ask), ("chat", cmd_chat)):
        a = sub.add_parser(name, help="Pergunta única" if name == "ask" else "Chat interativo")
        if name == "ask":
            a.add_argument("text")
            a.add_argument("--json", action="store_true")
            a.add_argument("--quiet", action="store_true")
            a.add_argument("--seed", type=int)
        a.add_argument("--session")
        a.add_argument("--mode", default="equilibrado")
        a.set_defaults(fn=fn)

    s = sub.add_parser("sessions", help="Histórico")
    ss = s.add_subparsers(dest="sessions_cmd", required=True)
    sl = ss.add_parser("list")
    sl.add_argument("--limit", type=int, default=30)
    for name in ("show", "delete"):
        ss.add_parser(name).add_argument("id")
    se = ss.add_parser("search")
    se.add_argument("query")
    sx = ss.add_parser("export")
    sx.add_argument("id")
    sx.add_argument("--format", choices=["md", "json"], default="md")
    sx.add_argument("--output")
    s.set_defaults(fn=cmd_sessions)

    from orakion.memory.store import KINDS, MEMORY_TYPES

    mem = sub.add_parser("memory", help="Memória permanente (tipos, curadoria, versões, exportação)")
    mems = mem.add_subparsers(dest="memory_cmd", required=True)
    ma = mems.add_parser("add", help="ensinar (avalia: nova, conhecida, contradição, correção)")
    ma.add_argument("text")
    ma.add_argument("--kind", default="fact", choices=list(KINDS))
    ma.add_argument("--type", choices=list(MEMORY_TYPES))
    ma.add_argument("--project")
    ma.add_argument("--expires", help="validade (ISO-8601 UTC)")
    ma.add_argument("--scope", default="user", choices=["user", "workspace", "session"])
    ma.add_argument("--session")
    ml = mems.add_parser("list")
    ml.add_argument("--all", action="store_true", help="incluir substituídas, pendentes, desatualizadas")
    ml.add_argument("--type", choices=list(MEMORY_TYPES))
    mems.add_parser("search").add_argument("query")
    mems.add_parser("pending", help="propostas aguardando curadoria")
    mu = mems.add_parser("update")
    mu.add_argument("id")
    mu.add_argument("text")
    for name in ("forget", "reject", "outdated", "history"):
        mems.add_parser(name).add_argument("id")
    mp = mems.add_parser("approve")
    mp.add_argument("id")
    mp.add_argument("--verified", action="store_true", help="resultado comprovado na prática")
    mlearn = mems.add_parser("learn", help="aprendizado operacional: problema → solução")
    mlearn.add_argument("problem")
    mlearn.add_argument("solution")
    mlearn.add_argument("--verified", action="store_true")
    mlearn.add_argument("--evidence")
    mlearn.add_argument("--project")
    mems.add_parser("export").add_argument("file")
    mems.add_parser("import").add_argument("file")
    mems.add_parser("stats")
    mem.set_defaults(fn=cmd_memory)

    dc = sub.add_parser("docs", help="Base documental local (busca híbrida com citações)")
    dcs = dc.add_subparsers(dest="docs_cmd", required=True)
    di = dcs.add_parser("ingest", help="arquivos ou diretórios (PDF, DOCX, XLSX, CSV, JSON, MD, TXT, logs, código)")
    di.add_argument("paths", nargs="+")
    di.add_argument("--no-recursive", action="store_true")
    dcs.add_parser("list")
    dcs.add_parser("status", help="documentos, fragmentos e vetores semânticos")
    dcs.add_parser("reindex", help="calcula vetores semânticos que faltam")
    dq = dcs.add_parser("search")
    dq.add_argument("query")
    dq.add_argument("-k", type=int, default=4)
    dcs.add_parser("remove").add_argument("id")
    dc.set_defaults(fn=cmd_docs)

    rt = sub.add_parser("route", help="Explica qual modelo seria escolhido para um pedido (sem executar)")
    rt.add_argument("text")
    rt.add_argument("--mode", default="equilibrado")
    rt.set_defaults(fn=cmd_route)

    b = sub.add_parser("bench", help="Benchmark curto do modelo selecionado")
    b.add_argument("--tokens", type=int, default=128)
    b.add_argument("--runs", type=int, default=2)
    b.add_argument("--model", help="ID do modelo (padrão: selecionado)")
    b.set_defaults(fn=cmd_bench)

    bt = sub.add_parser("battery", help="Bateria de raciocínio e honestidade pelo caminho real do produto")
    bt.add_argument("--mode", default="equilibrado")
    bt.add_argument("--ids", help="cenários separados por vírgula (ex.: rac-003,rac-004)")
    bt.add_argument("--file", help="outro arquivo de cenários .jsonl")
    bt.add_argument("--label", help="nome do relatório")
    bt.set_defaults(fn=cmd_battery)

    d = sub.add_parser("doctor", help="Diagnóstico de saúde")
    d.add_argument("--deep", action="store_true", help="Recalcula SHA-256 do modelo")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_doctor)

    dg = sub.add_parser("diagnose", help="Diagnóstico completo do computador e da instalação (gera relatório)")
    dg.add_argument("--engine", action="store_true", help="Inclui teste real do motor (carrega o modelo)")
    dg.add_argument("--deep", action="store_true", help="Recalcula o SHA-256 de todos os modelos")
    dg.add_argument("--json", action="store_true")
    dg.set_defaults(fn=cmd_diagnose)

    dk = sub.add_parser("disk", help="Saúde do disco: SMART, desgaste, erros e eventos do sistema")
    dk.add_argument("--json", action="store_true")
    dk.set_defaults(fn=cmd_disk)

    st = sub.add_parser("setup", help="Primeira execução: hardware, parâmetros, motor, modelos e diagnóstico")
    st.add_argument("--pack", help="Pasta do pacote de modelos (ORAKION-Modelos)")
    st.add_argument("--quick", action="store_true", help="Confere tamanhos em vez de recalcular SHA-256")
    st.set_defaults(fn=cmd_setup)

    pk = sub.add_parser("pack", help="Pacote local de modelos (montar/verificar)")
    pks = pk.add_subparsers(dest="pack_cmd", required=True)
    pb = pks.add_parser("build")
    pb.add_argument("out")
    pb.add_argument("--source", required=True, help="Pasta com os arquivos GGUF já baixados")
    pb.add_argument("--link", action="store_true", help="Usa links físicos em vez de copiar")
    pb.add_argument("manifests", nargs="+", help="Manifestos versionados (models/manifests/*.json)")
    pv = pks.add_parser("verify")
    pv.add_argument("dir")
    pv.add_argument("--quick", action="store_true")
    pk.set_defaults(fn=cmd_pack)

    vi = sub.add_parser("verify-install", help="Confere o SHA-256 dos arquivos instalados (manifesto do build)")
    vi.add_argument("--dir")
    vi.set_defaults(fn=cmd_verify_install)

    au = sub.add_parser("audit", help="Trilha de auditoria")
    aus = au.add_subparsers(dest="audit_cmd", required=True)
    aus.add_parser("verify")
    at = aus.add_parser("tail")
    at.add_argument("--limit", type=int, default=30)
    au.set_defaults(fn=cmd_audit)

    sv = sub.add_parser("serve", help="Gateway HTTP local (loopback)")
    sv.add_argument("--host")
    sv.add_argument("--port", type=int)
    sv.set_defaults(fn=cmd_serve)

    sub.add_parser("desktop", help="Abre o ORAKION COMMAND").set_defaults(fn=cmd_desktop)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except OrakionError as e:
        print(f"[erro {e.code}] {e.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
