"""分流凭据查询接口：复核员按凭据编号回查首次办理的渠道、分数与生效阈值。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import service_for

router = APIRouter(prefix="/api", tags=["分流凭据"])


@router.get("/routing/lookup/{credential_id}", response_model=dict)
def lookup_credential(credential_id: str) -> dict[str, Any]:
    service = service_for("routing")
    credential = service.find_credential(credential_id)
    if credential is None:
        raise HTTPException(status_code=404, detail=f"分流凭据 {credential_id} 不存在或已归档")
    return credential
