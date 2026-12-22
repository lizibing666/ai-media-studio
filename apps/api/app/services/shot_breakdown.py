"""Create and edit shot breakdowns from accepted scripts."""

from __future__ import annotations

import json
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    ArtifactVersion,
    Asset,
    ContentIdea,
    Project,
    ScriptShot,
    ShotAssetLink,
    ShotBreakdown,
    ShotMaterialRequirement,
)
from app.schemas.shot_breakdown import (
    AiShotBreakdown,
    AssetShotLinkResponse,
    LinkedAssetSummary,
    ShotAssetLinkRequest,
    ShotBreakdownRequest,
    ShotBreakdownResponse,
    ShotCreateRequest,
    ShotRequirementResponse,
    ShotResponse,
    ShotUpdateRequest,
)
from app.services.ai_adapter import (
    AiNotConfiguredError,
    AiResponseInvalidError,
    complete_chat,
    describe_ai,
)
from app.services.assets import present_asset
from app.services.prompt_files import read_prompt_from_root
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

SHOT_PROMPT_KEY = "prompts/director/shot-breakdown.md"


class ScriptNotAcceptedError(Exception):
    code = "script_not_accepted"


class ShotBreakdownNotFoundError(Exception):
    code = "shot_breakdown_not_found"


class ShotNotFoundError(Exception):
    code = "shot_not_found"


class ShotBreakdownProtectedError(Exception):
    code = "shot_breakdown_protected"


class ShotLinkedError(Exception):
    code = "shot_has_linked_assets"


class ShotAssetMismatchError(Exception):
    code = "shot_asset_mismatch"


class ShotReorderInvalidError(Exception):
    code = "shot_reorder_invalid"


class ShotUpdateEmptyError(Exception):
    code = "shot_update_empty"


def get_breakdown_for_script(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
) -> ShotBreakdownResponse | None:
    artifact = _require_script(session, workspace_id, artifact_id, accepted=False)
    breakdown = session.scalar(
        select(ShotBreakdown).where(
            ShotBreakdown.workspace_id == workspace_id,
            ShotBreakdown.script_artifact_id == artifact.id,
        )
    )
    if breakdown is None:
        return None
    return present_breakdown(session, breakdown)


def create_or_replace_breakdown(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
    payload: ShotBreakdownRequest,
    *,
    settings: Settings,
    prompt_root_fd: int,
) -> ShotBreakdownResponse:
    artifact = _require_script(session, workspace_id, artifact_id, accepted=True)
    existing = session.scalar(
        select(ShotBreakdown)
        .where(
            ShotBreakdown.workspace_id == workspace_id,
            ShotBreakdown.script_artifact_id == artifact.id,
        )
        .with_for_update()
    )
    if existing is not None and not payload.regenerate:
        return present_breakdown(session, existing)
    if existing is not None and _is_protected(session, existing) and not payload.confirm_replace:
        raise ShotBreakdownProtectedError
    if not describe_ai(settings).configured:
        raise AiNotConfiguredError

    system = read_prompt_from_root(prompt_root_fd, SHOT_PROMPT_KEY)
    raw = complete_chat(settings, system=system, user=_user_message(artifact))
    drafts = _parse_breakdown(raw)

    if existing is None:
        breakdown = ShotBreakdown(
            workspace_id=workspace_id,
            project_id=artifact.project_id,
            content_idea_id=artifact.content_idea_id,
            script_artifact_id=artifact.id,
            status="ready",
            shot_count=len(drafts.shots),
        )
        session.add(breakdown)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            loaded = session.scalar(
                select(ShotBreakdown).where(
                    ShotBreakdown.workspace_id == workspace_id,
                    ShotBreakdown.script_artifact_id == artifact.id,
                )
            )
            if loaded is None:
                raise
            return present_breakdown(session, loaded)
    else:
        breakdown = existing
        _clear_shots(session, breakdown)
        breakdown.shot_count = len(drafts.shots)
        session.flush()

    for draft in sorted(drafts.shots, key=lambda item: item.sequence_no):
        _insert_shot(
            session,
            breakdown,
            sequence_no=draft.sequence_no,
            narration=draft.narration,
            visual_description=draft.visual_description,
            scene_description=draft.scene_description,
            duration_seconds=draft.duration_seconds,
            shot_type=draft.shot_type,
            image_prompt=draft.image_prompt,
            material_name=draft.material_name,
            origin="ai",
            human_edited=False,
        )
    session.flush()
    return present_breakdown(session, breakdown)


def add_shot(
    session: Session,
    workspace_id: UUID,
    breakdown_id: UUID,
    payload: ShotCreateRequest,
) -> ShotBreakdownResponse:
    breakdown = _lock_breakdown(session, workspace_id, breakdown_id)
    next_no = (
        session.scalar(
            select(func.max(ScriptShot.sequence_no)).where(ScriptShot.breakdown_id == breakdown.id)
        )
        or 0
    ) + 1
    _insert_shot(
        session,
        breakdown,
        sequence_no=next_no,
        narration=payload.narration.strip(),
        visual_description=payload.visual_description.strip(),
        scene_description=payload.scene_description.strip(),
        duration_seconds=payload.duration_seconds,
        shot_type=payload.shot_type.strip() if payload.shot_type else None,
        image_prompt=payload.image_prompt.strip(),
        material_name=(payload.material_name or f"镜头 {next_no} 图片").strip(),
        origin="manual",
        human_edited=True,
    )
    breakdown.shot_count = next_no
    session.flush()
    return present_breakdown(session, breakdown)


def update_shot(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    payload: ShotUpdateRequest,
) -> ShotResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise ShotUpdateEmptyError
    for field in (
        "narration",
        "visual_description",
        "scene_description",
        "duration_seconds",
        "shot_type",
        "image_prompt",
    ):
        if field in changes:
            value = changes[field]
            if isinstance(value, str):
                value = value.strip()
            setattr(shot, field, value)
    shot.human_edited = True
    requirement = session.scalar(
        select(ShotMaterialRequirement).where(ShotMaterialRequirement.shot_id == shot.id)
    )
    if requirement is not None:
        if "visual_description" in changes:
            requirement.visual_description = shot.visual_description
        if "image_prompt" in changes:
            requirement.image_prompt = shot.image_prompt
        if payload.material_name:
            requirement.name = payload.material_name.strip()
    session.flush()
    return present_shot(session, shot)


def reorder_shots(
    session: Session,
    workspace_id: UUID,
    breakdown_id: UUID,
    shot_ids: list[UUID],
) -> ShotBreakdownResponse:
    breakdown = _lock_breakdown(session, workspace_id, breakdown_id)
    shots = list(
        session.scalars(
            select(ScriptShot)
            .where(ScriptShot.breakdown_id == breakdown.id)
            .order_by(ScriptShot.sequence_no.asc())
        ).all()
    )
    current_ids = {shot.id for shot in shots}
    if len(shot_ids) != len(current_ids) or set(shot_ids) != current_ids:
        raise ShotReorderInvalidError
    by_id = {shot.id: shot for shot in shots}
    ordered = [by_id[shot_id] for shot_id in shot_ids]
    _renumber_shots(session, ordered, mark_edited=True)
    return present_breakdown(session, breakdown)


def delete_shot(session: Session, workspace_id: UUID, shot_id: UUID) -> ShotBreakdownResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    linked = session.scalar(
        select(func.count()).select_from(ShotAssetLink).where(ShotAssetLink.shot_id == shot.id)
    )
    if linked:
        raise ShotLinkedError
    breakdown = _lock_breakdown(session, workspace_id, shot.breakdown_id)
    session.delete(shot)
    session.flush()
    remaining = list(
        session.scalars(
            select(ScriptShot)
            .where(ScriptShot.breakdown_id == breakdown.id)
            .order_by(ScriptShot.sequence_no.asc())
        ).all()
    )
    _renumber_shots(session, remaining, mark_edited=False)
    breakdown.shot_count = len(remaining)
    session.flush()
    return present_breakdown(session, breakdown)


def link_shot_asset(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    payload: ShotAssetLinkRequest,
) -> ShotResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    asset = session.scalar(
        select(Asset).where(Asset.id == payload.asset_id, Asset.workspace_id == workspace_id)
    )
    if asset is None or asset.status == "archived":
        raise ShotAssetMismatchError
    if asset.project_id != shot.project_id:
        raise ShotAssetMismatchError
    if asset.content_idea_id not in {None, shot.content_idea_id}:
        raise ShotAssetMismatchError
    if asset.mime_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
        raise ShotAssetMismatchError
    existing = session.scalar(select(ShotAssetLink).where(ShotAssetLink.asset_id == asset.id))
    if existing is not None:
        if existing.shot_id == shot.id:
            return present_shot(session, shot)
        raise ShotAssetMismatchError
    session.add(
        ShotAssetLink(
            workspace_id=workspace_id,
            project_id=shot.project_id,
            content_idea_id=shot.content_idea_id,
            shot_id=shot.id,
            asset_id=asset.id,
        )
    )
    asset.content_idea_id = shot.content_idea_id
    asset.shot_key = shot.shot_key
    session.flush()
    return present_shot(session, shot)


def unlink_shot_asset(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    asset_id: UUID,
) -> ShotResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    link = session.scalar(
        select(ShotAssetLink).where(
            ShotAssetLink.shot_id == shot.id,
            ShotAssetLink.asset_id == asset_id,
            ShotAssetLink.workspace_id == workspace_id,
        )
    )
    if link is None:
        raise ShotAssetMismatchError
    session.delete(link)
    asset = session.get(Asset, asset_id)
    if asset is not None and asset.shot_key == shot.shot_key:
        asset.shot_key = None
    session.flush()
    return present_shot(session, shot)


def list_asset_shots(
    session: Session,
    workspace_id: UUID,
    asset_id: UUID,
) -> list[AssetShotLinkResponse]:
    rows = session.execute(
        select(ShotAssetLink, ScriptShot, ShotBreakdown)
        .join(ScriptShot, ScriptShot.id == ShotAssetLink.shot_id)
        .join(ShotBreakdown, ShotBreakdown.id == ScriptShot.breakdown_id)
        .where(
            ShotAssetLink.workspace_id == workspace_id,
            ShotAssetLink.asset_id == asset_id,
        )
    ).all()
    return [
        AssetShotLinkResponse(
            shot_id=shot.id,
            breakdown_id=breakdown.id,
            script_artifact_id=breakdown.script_artifact_id,
            shot_key=shot.shot_key,
            sequence_no=shot.sequence_no,
            project_id=shot.project_id,
            content_idea_id=shot.content_idea_id,
        )
        for _link, shot, breakdown in rows
    ]


def present_breakdown(session: Session, breakdown: ShotBreakdown) -> ShotBreakdownResponse:
    shots = list(
        session.scalars(
            select(ScriptShot)
            .where(ScriptShot.breakdown_id == breakdown.id)
            .order_by(ScriptShot.sequence_no.asc())
        ).all()
    )
    return ShotBreakdownResponse(
        id=breakdown.id,
        project_id=breakdown.project_id,
        content_idea_id=breakdown.content_idea_id,
        script_artifact_id=breakdown.script_artifact_id,
        status="ready",
        shot_count=len(shots),
        protected=_is_protected(session, breakdown),
        shots=[present_shot(session, shot) for shot in shots],
        created_at=breakdown.created_at,
        updated_at=breakdown.updated_at,
    )


def present_shot(session: Session, shot: ScriptShot) -> ShotResponse:
    requirement = session.scalar(
        select(ShotMaterialRequirement).where(ShotMaterialRequirement.shot_id == shot.id)
    )
    if requirement is None:
        raise ShotNotFoundError
    links = list(
        session.scalars(select(ShotAssetLink).where(ShotAssetLink.shot_id == shot.id)).all()
    )
    assets: list[LinkedAssetSummary] = []
    statuses: list[str] = []
    for link in links:
        asset = session.get(Asset, link.asset_id)
        if asset is None:
            continue
        presented = present_asset(session, asset)
        assets.append(
            LinkedAssetSummary(
                id=asset.id,
                logical_name=asset.logical_name,
                preview_available=presented.preview_available,
                review_status=presented.review_status,
                shot_key=asset.shot_key,
            )
        )
        statuses.append(presented.review_status or "linked")
    status = "missing"
    if assets:
        if any(item == "accepted" for item in statuses):
            status = "accepted"
        elif any(item == "submitted" for item in statuses):
            status = "submitted"
        elif any(item == "rejected" for item in statuses):
            status = "rejected"
        else:
            status = "linked"
    return ShotResponse(
        id=shot.id,
        breakdown_id=shot.breakdown_id,
        project_id=shot.project_id,
        content_idea_id=shot.content_idea_id,
        sequence_no=shot.sequence_no,
        shot_key=shot.shot_key,
        narration=shot.narration,
        visual_description=shot.visual_description,
        scene_description=shot.scene_description,
        duration_seconds=shot.duration_seconds,
        shot_type=shot.shot_type,
        image_prompt=shot.image_prompt,
        origin=shot.origin,  # type: ignore[arg-type]
        human_edited=shot.human_edited,
        requirement=ShotRequirementResponse(
            id=requirement.id,
            name=requirement.name,
            visual_description=requirement.visual_description,
            image_prompt=requirement.image_prompt,
            material_type="image",
            required=requirement.required,
            status=status,  # type: ignore[arg-type]
            linked_assets=assets,
        ),
        created_at=shot.created_at,
        updated_at=shot.updated_at,
    )


def _require_script(
    session: Session,
    workspace_id: UUID,
    artifact_id: UUID,
    *,
    accepted: bool,
) -> ArtifactVersion:
    artifact = session.scalar(
        select(ArtifactVersion).where(
            ArtifactVersion.id == artifact_id,
            ArtifactVersion.workspace_id == workspace_id,
        )
    )
    if artifact is None or artifact.artifact_type != "script":
        raise ShotBreakdownNotFoundError
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == artifact.content_idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    project = session.scalar(
        select(Project).where(
            Project.id == artifact.project_id,
            Project.workspace_id == workspace_id,
        )
    )
    if project is None:
        raise WorkflowProjectNotFoundError
    if project.status == "archived":
        raise WorkflowProjectArchivedError
    if idea.status == "archived":
        raise WorkflowIdeaArchivedError
    if accepted and artifact.status != "accepted":
        raise ScriptNotAcceptedError
    if not artifact.body:
        raise AiResponseInvalidError("script body is empty")
    return artifact


def _parse_breakdown(raw: str) -> AiShotBreakdown:
    text = raw.strip()
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    try:
        document = json.loads(text)
        parsed = AiShotBreakdown.model_validate(document)
    except (json.JSONDecodeError, ValidationError):
        raise AiResponseInvalidError("shot breakdown is not valid JSON") from None
    sequences = [shot.sequence_no for shot in parsed.shots]
    if sequences != list(range(1, len(sequences) + 1)):
        raise AiResponseInvalidError("shot sequence is invalid")
    if any(not shot.narration or not shot.image_prompt for shot in parsed.shots):
        raise AiResponseInvalidError("shot breakdown is incomplete")
    return parsed


def _user_message(artifact: ArtifactVersion) -> str:
    return (
        f"脚本标题：{artifact.title}\n"
        f"脚本正文：\n{artifact.body}\n"
        "请只输出 JSON。"
    )


def _insert_shot(
    session: Session,
    breakdown: ShotBreakdown,
    *,
    sequence_no: int,
    narration: str,
    visual_description: str,
    scene_description: str,
    duration_seconds: int,
    shot_type: str | None,
    image_prompt: str,
    material_name: str,
    origin: str,
    human_edited: bool,
) -> ScriptShot:
    shot = ScriptShot(
        workspace_id=breakdown.workspace_id,
        project_id=breakdown.project_id,
        content_idea_id=breakdown.content_idea_id,
        breakdown_id=breakdown.id,
        sequence_no=sequence_no,
        shot_key=f"shot-{sequence_no:02d}",
        narration=narration,
        visual_description=visual_description,
        scene_description=scene_description,
        duration_seconds=duration_seconds,
        shot_type=shot_type,
        image_prompt=image_prompt,
        origin=origin,
        human_edited=human_edited,
    )
    session.add(shot)
    session.flush()
    session.add(
        ShotMaterialRequirement(
            workspace_id=breakdown.workspace_id,
            project_id=breakdown.project_id,
            shot_id=shot.id,
            name=material_name,
            visual_description=visual_description,
            image_prompt=image_prompt,
            material_type="image",
            required=True,
        )
    )
    session.flush()
    return shot


def _renumber_shots(session: Session, shots: list[ScriptShot], *, mark_edited: bool) -> None:
    for index, shot in enumerate(shots, start=1):
        shot.sequence_no = index + 1000
        shot.shot_key = f"tmp-{index:04d}"
        if mark_edited:
            shot.human_edited = True
    session.flush()
    for index, shot in enumerate(shots, start=1):
        shot.sequence_no = index
        shot.shot_key = f"shot-{index:02d}"
        if mark_edited:
            shot.human_edited = True
        links = list(
            session.scalars(select(ShotAssetLink).where(ShotAssetLink.shot_id == shot.id)).all()
        )
        for link in links:
            asset = session.get(Asset, link.asset_id)
            if asset is not None:
                asset.shot_key = shot.shot_key
    session.flush()


def _clear_shots(session: Session, breakdown: ShotBreakdown) -> None:
    shot_ids = list(
        session.scalars(select(ScriptShot.id).where(ScriptShot.breakdown_id == breakdown.id)).all()
    )
    if shot_ids:
        session.execute(delete(ShotAssetLink).where(ShotAssetLink.shot_id.in_(shot_ids)))
        session.execute(
            delete(ShotMaterialRequirement).where(ShotMaterialRequirement.shot_id.in_(shot_ids))
        )
        session.execute(delete(ScriptShot).where(ScriptShot.id.in_(shot_ids)))
        session.flush()


def _is_protected(session: Session, breakdown: ShotBreakdown) -> bool:
    edited = session.scalar(
        select(func.count())
        .select_from(ScriptShot)
        .where(ScriptShot.breakdown_id == breakdown.id, ScriptShot.human_edited.is_(True))
    )
    linked = session.scalar(
        select(func.count())
        .select_from(ShotAssetLink)
        .join(ScriptShot, ScriptShot.id == ShotAssetLink.shot_id)
        .where(ScriptShot.breakdown_id == breakdown.id)
    )
    return bool(edited or linked)


def _lock_breakdown(session: Session, workspace_id: UUID, breakdown_id: UUID) -> ShotBreakdown:
    breakdown = session.scalar(
        select(ShotBreakdown)
        .where(ShotBreakdown.id == breakdown_id, ShotBreakdown.workspace_id == workspace_id)
        .with_for_update()
    )
    if breakdown is None:
        raise ShotBreakdownNotFoundError
    return breakdown


def _lock_shot(session: Session, workspace_id: UUID, shot_id: UUID) -> ScriptShot:
    shot = session.scalar(
        select(ScriptShot)
        .where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
        .with_for_update()
    )
    if shot is None:
        raise ShotNotFoundError
    return shot
