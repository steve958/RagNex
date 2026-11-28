from __future__ import annotations

import logging
import uuid
from typing import Literal

import anyio
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.db import get_db
from backend.app.core.deps import require_session_user
from backend.app.core.validation import Name
from backend.app.models.tenant import Tenant
from backend.app.models.user import TenantMembership, User
from backend.app.services.model_settings import (
    EmbeddingOverrides,
    LLMOverrides,
    SettingsConflict,
    SettingsError,
    merge_embedding_update,
    merge_llm_update,
    settings_view,
)
from backend.app.services.opensearch import OpenSearchService
from backend.app.tasks.purge import enqueue_workspace_purge

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tenants")


class TenantCreateRequest(BaseModel):
    name: Name()


class TenantUpdateRequest(BaseModel):
    name: Name()


@router.post("", response_model=dict)
async def create_tenant(
    req: TenantCreateRequest,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    tenant = Tenant(name=req.name, owner_user_id=current_user.id)
    db.add(tenant)
    await db.flush()

    membership = TenantMembership(tenant_id=tenant.id, user_id=current_user.id, role="owner")
    db.add(membership)

    await db.commit()

    # Ensure search index exists for this tenant (best-effort: indexing and search create it
    # on first use anyway).
    try:
        svc = OpenSearchService()
        await anyio.to_thread.run_sync(lambda: svc.ensure_index(tenant.id))
    except Exception:  # noqa: BLE001
        logger.warning("Could not create search index for new tenant %s", tenant.id, exc_info=True)

    return {"id": tenant.id, "name": tenant.name}


@router.get("", response_model=list[dict])
async def list_tenants(
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Tenant, TenantMembership.role)
        .join(TenantMembership, TenantMembership.tenant_id == Tenant.id)
        .where(
            TenantMembership.user_id == current_user.id,
            Tenant.deleted_at.is_(None),
        )
        .order_by(Tenant.created_at)
    )
    # role: the current user's role in each workspace.
    return [{"id": t.id, "name": t.name, "role": role} for t, role in res.all()]


async def _require_membership(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> TenantMembership:
    res = await db.execute(
        select(TenantMembership).where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user_id)
    )
    membership = res.scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=403, detail="Not a member of tenant")
    return membership


@router.get("/{tenant_id}", response_model=dict)
async def get_tenant(
    tenant_id: uuid.UUID,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_membership(db, tenant_id, current_user.id)
    res = await db.execute(select(Tenant).where(Tenant.id == tenant_id, Tenant.deleted_at.is_(None)))
    tenant = res.scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return {"id": tenant.id, "name": tenant.name, "owner_user_id": tenant.owner_user_id}


@router.put("/{tenant_id}", response_model=dict)
async def update_tenant(
    tenant_id: uuid.UUID,
    req: TenantUpdateRequest,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await _require_membership(db, tenant_id, current_user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can update tenant")

    res = await db.execute(select(Tenant).where(Tenant.id == tenant_id, Tenant.deleted_at.is_(None)))
    tenant = res.scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    tenant.name = req.name
    await db.commit()
    return {"id": tenant.id, "name": tenant.name}


@router.delete("/{tenant_id}", response_model=dict)
async def delete_tenant(
    tenant_id: uuid.UUID,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await _require_membership(db, tenant_id, current_user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can delete tenant")

    res = await db.execute(select(Tenant).where(Tenant.id == tenant_id, Tenant.deleted_at.is_(None)))
    tenant = res.scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    # Hard delete: everything the workspace owns in the database cascades. Its search
    # indexes and file bucket are removed in the background.
    await db.execute(delete(Tenant).where(Tenant.id == tenant_id))
    await db.commit()
    enqueue_workspace_purge(tenant_id)
    return {"ok": True}


Role = Literal["member", "owner"]


class AddMemberRequest(BaseModel):
    """The user to add, by user_id or by email (exactly one). Adding an existing member
    changes their role."""

    user_id: uuid.UUID | None = None
    email: EmailStr | None = None
    role: Role = "member"

    @model_validator(mode="after")
    def _one_way_to_name_the_user(self) -> AddMemberRequest:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Give either user_id or email")
        return self


@router.get("/{tenant_id}/members", response_model=list[dict])
async def list_members(
    tenant_id: uuid.UUID,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's members: owners first, then by email. Any member may list them."""
    await _require_membership(db, tenant_id, current_user.id)
    rows = await db.execute(
        select(User.id, User.email, TenantMembership.role)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .where(TenantMembership.tenant_id == tenant_id, User.deleted_at.is_(None))
        .order_by((TenantMembership.role == "owner").desc(), func.lower(User.email))
    )
    return [{"user_id": uid, "email": email, "role": role} for uid, email, role in rows.all()]


async def _ensure_an_owner_remains(db: AsyncSession, membership: TenantMembership, new_role: str | None) -> None:
    """Refuse to remove (new_role=None) or demote the last owner: a tenant without an owner
    can't manage members, settings or API keys, and nothing could recover it."""
    if membership.role != "owner" or new_role == "owner":
        return
    owners = await db.execute(
        select(func.count())
        .select_from(TenantMembership)
        .where(TenantMembership.tenant_id == membership.tenant_id, TenantMembership.role == "owner")
    )
    if int(owners.scalar_one()) <= 1:
        action = "remove" if new_role is None else "demote"
        raise HTTPException(status_code=400, detail=f"Cannot {action} the last owner; make someone else an owner first")


@router.post("/{tenant_id}/members", response_model=dict)
async def add_member(
    tenant_id: uuid.UUID,
    req: AddMemberRequest,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    cur = await _require_membership(db, tenant_id, current_user.id)
    if cur.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can add members")

    # The user must have an account already.
    if req.email is not None:
        found = select(User).where(func.lower(User.email) == req.email.lower(), User.deleted_at.is_(None))
        not_found = "No account uses that email. They need an account first: sign-up, or ask the administrator."
    else:
        found = select(User).where(User.id == req.user_id, User.deleted_at.is_(None))
        not_found = "User not found"
    user = (await db.execute(found)).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=not_found)

    # upsert membership
    res = await db.execute(
        select(TenantMembership).where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user.id)
    )
    m = res.scalar_one_or_none()
    if m is None:
        m = TenantMembership(tenant_id=tenant_id, user_id=user.id, role=req.role)
        db.add(m)
    else:
        await _ensure_an_owner_remains(db, m, req.role)
        m.role = req.role

    await db.commit()
    return {"ok": True, "user_id": user.id, "email": user.email, "role": req.role}


@router.delete("/{tenant_id}/members/{user_id}", response_model=dict)
async def remove_member(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    cur = await _require_membership(db, tenant_id, current_user.id)
    if cur.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can remove members")

    res = await db.execute(
        select(TenantMembership).where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user_id)
    )
    m = res.scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="Membership not found")

    await _ensure_an_owner_remains(db, m, None)

    await db.execute(delete(TenantMembership).where(TenantMembership.id == m.id))
    await db.commit()
    return {"ok": True}


class UpdateMemberRequest(BaseModel):
    role: Role


@router.put("/{tenant_id}/members/{user_id}", response_model=dict)
async def update_member(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    req: UpdateMemberRequest,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    cur = await _require_membership(db, tenant_id, current_user.id)
    if cur.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can update member roles")

    res = await db.execute(
        select(TenantMembership).where(TenantMembership.tenant_id == tenant_id, TenantMembership.user_id == user_id)
    )
    m = res.scalar_one_or_none()
    if m is None:
        raise HTTPException(status_code=404, detail="Membership not found")

    await _ensure_an_owner_remains(db, m, req.role)
    m.role = req.role
    await db.commit()
    return {"ok": True}


# --- Model settings ----------------------------------------------------------------------


class ModelSettingsUpdate(BaseModel):
    """Omit a section to leave it unchanged. See services/model_settings.py for the rules."""

    llm: LLMOverrides | None = None
    embedding: EmbeddingOverrides | None = None


async def _load_live_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == tenant_id, Tenant.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.get("/{tenant_id}/model-settings", response_model=dict)
async def get_model_settings(
    tenant_id: uuid.UUID,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    """Effective LLM/embedding settings and the tenant's overrides. API keys are never returned."""
    membership = await _require_membership(db, tenant_id, current_user.id)
    tenant = await _load_live_tenant(db, tenant_id)
    return await settings_view(db, tenant, can_edit=membership.role == "owner")


@router.put("/{tenant_id}/model-settings", response_model=dict)
async def update_model_settings(
    tenant_id: uuid.UUID,
    req: ModelSettingsUpdate,
    current_user: User = Depends(require_session_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await _require_membership(db, tenant_id, current_user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only owner can change model settings")
    tenant = await _load_live_tenant(db, tenant_id)

    try:
        if req.llm is not None:
            tenant.llm_config = merge_llm_update(tenant.llm_config or {}, req.llm)
        if req.embedding is not None:
            tenant.embedding_config = await merge_embedding_update(
                db, tenant.id, tenant.embedding_config or {}, req.embedding
            )
    except SettingsConflict as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except SettingsError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e

    await db.commit()
    await db.refresh(tenant)
    return await settings_view(db, tenant, can_edit=True)
