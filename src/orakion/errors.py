"""Códigos de erro estáveis (contrato público: não renomear códigos existentes)."""

from __future__ import annotations


class OrakionError(Exception):
    code = "ORK_INTERNAL"
    http_status = 500

    def __init__(self, message: str, *, code: str | None = None, detail: dict | None = None):
        super().__init__(message)
        if code:
            self.code = code
        self.message = message
        self.detail = detail or {}

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "detail": self.detail}


class NotFound(OrakionError):
    code = "ORK_NOT_FOUND"
    http_status = 404


class InvalidRequest(OrakionError):
    code = "ORK_INVALID_REQUEST"
    http_status = 400


class NotImplementedCapability(OrakionError):
    """Capacidade planejada, ainda não implementada. Nunca simular."""

    code = "ORK_NOT_IMPLEMENTED"
    http_status = 501


class ModelError(OrakionError):
    code = "ORK_MODEL_ERROR"
    http_status = 409


class ModelIntegrityError(ModelError):
    code = "ORK_MODEL_INTEGRITY"


class NoModelAvailable(ModelError):
    code = "ORK_NO_MODEL"


class InsufficientResources(ModelError):
    code = "ORK_INSUFFICIENT_RESOURCES"
    http_status = 507


class EngineError(OrakionError):
    code = "ORK_ENGINE_ERROR"
    http_status = 503


class EngineUnavailable(EngineError):
    code = "ORK_ENGINE_UNAVAILABLE"


class EngineCrashed(EngineError):
    code = "ORK_ENGINE_CRASHED"


class BudgetExceeded(OrakionError):
    code = "ORK_BUDGET_EXCEEDED"
    http_status = 408


class InvalidTransition(OrakionError):
    code = "ORK_INVALID_TRANSITION"
    http_status = 409


class PolicyDenied(OrakionError):
    code = "ORK_POLICY_DENIED"
    http_status = 403


class EgressBlocked(PolicyDenied):
    code = "ORK_EGRESS_BLOCKED"


class Unauthorized(OrakionError):
    code = "ORK_UNAUTHORIZED"
    http_status = 401
