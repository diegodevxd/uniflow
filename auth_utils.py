"""
auth_utils.py — Dependencias compartidas de autenticación y control de acceso por roles (RBAC).
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from database import STAFF_ROLES, normalizar_matricula, obtener_sesion_por_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Autenticación requerida. Envía el encabezado Authorization: Bearer <token>.",
        )
    sesion = obtener_sesion_por_token(credentials.credentials)
    if not sesion:
        raise HTTPException(
            status_code=401,
            detail="Token de sesión inválido o expirado. Inicia sesión nuevamente.",
        )
    return {**sesion, "token": credentials.credentials}


def require_staff(user: dict[str, Any], allowed_roles: set[str] = STAFF_ROLES) -> dict[str, Any]:
    if user.get("rol") not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: operación reservada para personal autorizado.",
        )
    return user


def require_roles_dep(*allowed_roles: str):
    """Dependencia FastAPI que valida el rol autorizado antes de validar el body."""
    roles_set = set(allowed_roles)

    def _dep(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return require_staff(user, roles_set)

    return _dep


def require_matricula_access(
    user: dict[str, Any],
    matricula: str,
    allowed_staff_roles: set[str] = STAFF_ROLES,
) -> str:
    mat = normalizar_matricula(matricula)
    rol = user.get("rol")
    if rol == "alumno":
        own_mat = normalizar_matricula(user.get("matricula") or "")
        if own_mat != mat:
            raise HTTPException(
                status_code=403,
                detail="Acceso denegado: un alumno solo puede consultar o gestionar su propia matrícula.",
            )
        return mat
    if rol not in allowed_staff_roles:
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: tu rol no tiene permisos para esta operación.",
        )
    return mat
