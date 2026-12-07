"""Gateway HTTP local (FastAPI). Somente loopback no modo Standalone.

Segurança: token Bearer obrigatório, validação de Host (anti DNS-rebinding), IDs de correlação,
códigos de erro estáveis. A execução de ferramentas não é exposta (F4, subordinada ao Guardian).
"""

from __future__ import annotations

import json

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from orakion import PRODUCT_NAME, __version__
from orakion.errors import NotImplementedCapability, OrakionError, Unauthorized
from orakion.guardian.auth import check_bearer, load_or_create_token
from orakion.storage.db import LOCAL_USER_ID
from orakion.util import new_id

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=32000)
    session_id: str | None = None
    mode: str = "equilibrado"
    stream: bool = True
    seed: int | None = None
    use_memory: bool = True
    use_knowledge: bool = True


class SessionCreate(BaseModel):
    title: str = Field(default="Nova Sessão", max_length=120)


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    kind: str = Field(default="fact", pattern="^(fact|preference|instruction|note|problem|solution|procedure|"
                                             "strategy|result|correction|experience)$")
    scope: str = Field(default="user", pattern="^(user|workspace|session)$")
    session_id: str | None = None
    memory_type: str | None = Field(default=None,
                                    pattern="^(contextual|episodica|semantica|procedimental|pessoal|projeto)$")
    project: str | None = Field(default=None, max_length=200)


class MemoryUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class KnowledgeImport(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2_000_000)
    mime: str = "text/plain"


class KnowledgeSearch(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=4, ge=1, le=20)


class ModelSelect(BaseModel):
    model_id: str


class ErrorBody(BaseModel):
    code: str
    message: str
    correlation_id: str | None = None
    detail: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorBody


def _op_id(method: str, path: str) -> str:
    slug = path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
    return f"planned_{method.lower()}_{slug}"


def create_gateway(ctx, token: str | None = None) -> FastAPI:
    expected = token or load_or_create_token(ctx.config.secrets_dir)
    app = FastAPI(title=f"{PRODUCT_NAME} Local API", version=__version__,
                  description="API local da ORAKION AI. Contrato v1. Somente loopback no modo Standalone.",
                  responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}})

    @app.middleware("http")
    async def correlation_and_host(request: Request, call_next):
        corr = request.headers.get("x-correlation-id") or new_id("cor")
        request.state.correlation_id = corr
        raw = request.headers.get("host") or ""
        host = raw.split("]")[0] + "]" if raw.startswith("[") else raw.split(":")[0]
        if host not in ALLOWED_HOSTS:
            return JSONResponse(status_code=421, content={"error": {
                "code": "ORK_HOST_REJECTED", "message": "Host não permitido", "correlation_id": corr, "detail": {}}})
        resp = await call_next(request)
        resp.headers["X-Correlation-ID"] = corr
        return resp

    @app.exception_handler(OrakionError)
    async def orakion_error(request: Request, exc: OrakionError):
        return JSONResponse(status_code=exc.http_status, content={"error": {
            "code": exc.code, "message": exc.message, "correlation_id": getattr(request.state, "correlation_id", None),
            "detail": exc.detail}})

    def auth(authorization: str | None = Header(default=None)) -> str:
        if not check_bearer(authorization, expected):
            raise Unauthorized("Token ausente ou inválido.")
        return LOCAL_USER_ID

    # ------------------------------------------------------------ sistema
    @app.get("/v1/system/health", tags=["system"])
    def health(user: str = Depends(auth)):
        from orakion.health.check import run_checks

        return run_checks(ctx)

    @app.get("/v1/system/resources", tags=["system"])
    def resources(user: str = Depends(auth)):
        from orakion.hardware.detect import detect
        from orakion.hardware.profiles import propose_profile

        hw = detect(ctx.config.home)
        return {"hardware": hw.to_dict(), "profile": propose_profile(hw).__dict__, "engine": ctx.engine.health()}

    # ------------------------------------------------------------ modelos
    @app.get("/v1/models", tags=["models"])
    def list_models(user: str = Depends(auth)):
        return {"data": ctx.catalog.list()}

    @app.post("/v1/models/select", tags=["models"])
    def select_model(body: ModelSelect, user: str = Depends(auth)):
        return ctx.catalog.select(body.model_id, actor=user).model_dump()

    # ------------------------------------------------------------ sessões
    @app.get("/v1/sessions", tags=["sessions"])
    def list_sessions(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                      user: str = Depends(auth)):
        data = ctx.sessions.list(user, limit=limit, offset=offset)
        return {"data": data, "limit": limit, "offset": offset, "next_offset": offset + len(data)
                if len(data) == limit else None}

    @app.post("/v1/sessions", tags=["sessions"], status_code=201)
    def create_session(body: SessionCreate, user: str = Depends(auth)):
        return ctx.sessions.create(user, body.title)

    @app.get("/v1/sessions/{session_id}/messages", tags=["sessions"])
    def session_messages(session_id: str, user: str = Depends(auth)):
        return {"data": ctx.sessions.messages(session_id, user)}

    @app.get("/v1/sessions/search", tags=["sessions"])
    def search_sessions(q: str = Query(min_length=1), user: str = Depends(auth)):
        return {"data": ctx.sessions.search(user, q)}

    # ------------------------------------------------------------ memória (F3)
    @app.get("/v1/memory", tags=["memory"])
    def list_memory(q: str | None = Query(None, max_length=2000), user: str = Depends(auth)):
        return {"data": ctx.memory.search(user, q) if q else ctx.memory.list(user)}

    @app.post("/v1/memory", tags=["memory"], status_code=201)
    def create_memory(body: MemoryCreate, user: str = Depends(auth)):
        r = ctx.memory.teach(user, body.content, kind=body.kind, scope=body.scope, session_id=body.session_id,
                             memory_type=body.memory_type, project=body.project)
        return {**r["memory"], "action": r["action"], "assessment": r["assessment"]["status"]}

    @app.get("/v1/memory/pending", tags=["memory"])
    def pending_memory(user: str = Depends(auth)):
        return {"data": ctx.memory.pending(user)}

    @app.post("/v1/memory/{memory_id}/approve", tags=["memory"])
    def approve_memory(memory_id: str, verified: bool = False, user: str = Depends(auth)):
        return ctx.memory.approve(memory_id, user, verified=verified)

    @app.post("/v1/memory/{memory_id}/reject", tags=["memory"])
    def reject_memory(memory_id: str, user: str = Depends(auth)):
        return ctx.memory.reject(memory_id, user)

    @app.get("/v1/memory/{memory_id}/history", tags=["memory"])
    def memory_history(memory_id: str, user: str = Depends(auth)):
        return {"data": ctx.memory.history(memory_id, user)}

    @app.get("/v1/memory-export", tags=["memory"])
    def export_memory(user: str = Depends(auth)):
        return ctx.memory.export(user)

    @app.put("/v1/memory/{memory_id}", tags=["memory"])
    def update_memory(memory_id: str, body: MemoryUpdate, user: str = Depends(auth)):
        return ctx.memory.update(memory_id, user, body.content)

    @app.delete("/v1/memory/{memory_id}", tags=["memory"], status_code=204)
    def forget_memory(memory_id: str, user: str = Depends(auth)):
        ctx.memory.forget(memory_id, user)

    # ------------------------------------------------------------ conhecimento (F3)
    @app.get("/v1/knowledge", tags=["knowledge"])
    def list_documents(user: str = Depends(auth)):
        return {"data": ctx.knowledge.list(user)}

    @app.post("/v1/knowledge/import", tags=["knowledge"], status_code=201)
    def import_document(body: KnowledgeImport, user: str = Depends(auth)):
        return ctx.knowledge.ingest_text(user, body.text, title=body.title, mime=body.mime)

    @app.post("/v1/knowledge/search", tags=["knowledge"])
    def search_knowledge(body: KnowledgeSearch, user: str = Depends(auth)):
        hits = ctx.knowledge.retrieve(user, body.query, k=body.k)
        return {"data": [h.citation() | {"content": h.content, "score": h.score, "matched_terms": h.matched}
                         for h in hits]}

    @app.delete("/v1/knowledge/{document_id}", tags=["knowledge"], status_code=204)
    def remove_document(document_id: str, user: str = Depends(auth)):
        ctx.knowledge.remove(document_id, user)

    # ------------------------------------------------------------ chat / tarefas
    @app.post("/v1/chat", tags=["chat"],
              responses={200: {"description": "JSON (stream=false) ou text/event-stream (stream=true)"}})
    def chat(body: ChatRequest, request: Request, user: str = Depends(auth)):
        corr = request.state.correlation_id
        gen = ctx.chat.chat(body.message, session_id=body.session_id, mode=body.mode, user_id=user,
                            correlation_id=corr, seed=body.seed,
                            use_memory=body.use_memory, use_knowledge=body.use_knowledge)
        first = next(gen)  # valida a requisição antes de abrir o stream (erros viram JSON 4xx/5xx)
        if not body.stream:
            text, final = [], None
            for ev in gen:
                if ev["type"] == "delta":
                    text.append(ev["text"])
                elif ev["type"] in ("done", "error"):
                    final = ev
            if final and final["type"] == "error":
                return JSONResponse(status_code=502, content={"error": {
                    "code": final["code"], "message": final["message"], "correlation_id": corr,
                    "detail": {"task_id": final.get("task_id")}}})
            return {"session_id": first["session_id"], "task_id": first["task_id"], "content": "".join(text),
                    **{k: final[k] for k in ("status", "message_id", "metrics")}}

        def sse():
            yield f"event: task\ndata: {json.dumps(first, ensure_ascii=False)}\n\n"
            for ev in gen:
                yield f"event: {ev['type']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    @app.get("/v1/tasks/{task_id}", tags=["tasks"])
    def get_task(task_id: str, user: str = Depends(auth)):
        return ctx.tasks.get(task_id, user)

    @app.post("/v1/tasks/{task_id}/cancel", tags=["tasks"])
    def cancel_task(task_id: str, user: str = Depends(auth)):
        active = ctx.chat.cancel_task(task_id, user)
        return {"task_id": task_id, "cancel_requested": active, "state": ctx.tasks.get(task_id, user)["state"]}

    # ------------------------------------------------------------ auditoria
    @app.get("/v1/audit", tags=["audit"])
    def audit(limit: int = Query(50, ge=1, le=500), user: str = Depends(auth)):
        v = ctx.audit.verify()
        return {"chain_ok": v.ok, "count": v.count, "first_bad_seq": v.first_bad_seq, "events": ctx.audit.tail(limit)}

    # ------------------------------------------------------------ planejados (não simulados)
    planned = {
        ("GET", "/v1/agents"): "F4", ("POST", "/v1/tasks"): "F4", ("POST", "/v1/tools/execute"): "F4",
        ("POST", "/v1/approvals/{approval_id}/decision"): "F4",
        ("GET", "/v1/automations"): "F6", ("POST", "/v1/automations"): "F6",
        ("GET", "/v1/projects"): "F6", ("POST", "/v1/projects"): "F6",
        ("POST", "/v1/models/import"): "F2",
        ("GET", "/v1/integrations"): "F8", ("POST", "/v1/integrations/{integration_id}/configure"): "F8",
    }

    def make_planned(phase: str):
        def handler(user: str = Depends(auth)):
            raise NotImplementedCapability(f"Recurso planejado para a fase {phase}; não disponível nesta versão.",
                                           detail={"phase": phase})
        return handler

    for (method, path), phase in planned.items():
        app.add_api_route(path, make_planned(phase), methods=[method], tags=["planned"], status_code=501,
                          responses={501: {"model": ErrorResponse}}, summary=f"Planejado ({phase})",
                          operation_id=_op_id(method, path))
    return app
