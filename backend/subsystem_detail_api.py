"""FastAPI routes for direct Oculus subsystem detail lookups."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import subsystem_detail_service


log = logging.getLogger("subsystem_detail_api")
router = APIRouter()


class SubsystemDetailRequest(BaseModel):
    subsystem_name: str


def _configuration_unavailable(exc):
    log.error("Oculus subsystem registry is invalid: %s", exc)
    raise HTTPException(
        status_code=503,
        detail="Oculus subsystem name registry is invalid",
    ) from exc


@router.get("/visual/subsystem-names")
def visual_subsystem_names():
    try:
        names = subsystem_detail_service.list_enabled_names()
    except subsystem_detail_service.RegistryConfigurationError as exc:
        _configuration_unavailable(exc)
    return {
        "success": True,
        "schema_version": subsystem_detail_service.REGISTRY_SCHEMA_VERSION,
        "subsystems": names,
    }


@router.post("/visual/subsystem-details")
def visual_subsystem_details(req: SubsystemDetailRequest):
    if not req.subsystem_name.strip():
        raise HTTPException(status_code=422, detail="subsystem_name must not be empty")
    try:
        result = subsystem_detail_service.lookup_subsystem(req.subsystem_name)
    except subsystem_detail_service.RegistryConfigurationError as exc:
        _configuration_unavailable(exc)
    if result is None:
        raise HTTPException(status_code=404, detail="Unknown or disabled subsystem name")
    return {"success": True, **result}
