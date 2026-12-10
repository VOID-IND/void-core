from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_access_user
from src.core.config import settings
from src.core.database import get_db
from src.models.app_registry import RegistryAppArtifact, RegistryAppVersion, WorkspaceAppOffer
from src.models.user import User
from src.schemas.app_registry import (
    AppVersionResponse,
    ArtifactResponse,
    PublisherCreate,
    PublisherResponse,
    WorkspaceInstallationCreate,
    WorkspaceInstallationResponse,
    WorkspaceInstallationRevoke,
    WorkspaceInstallationTransition,
    WorkspaceInstallationEventResponse,
    WorkspaceOfferCreate,
    WorkspaceOfferResponse,
)
from src.schemas.common import ResponseEnvelope
from src.schemas.extension_manifest import MAX_MANIFEST_BYTES, parse_extension_manifest
from src.services.app_artifact import MAX_ARTIFACT_BYTES
from src.services.app_registry_service import AppRegistryService

PLATFORM_API_VERSION = "1.0.0"


def _require_registry_enabled() -> None:
    if not settings.PRIVATE_APP_REGISTRY_ENABLED:
        raise HTTPException(status_code=404, detail="Not Found")


def _service(db: Annotated[AsyncSession, Depends(get_db)]) -> AppRegistryService:
    return AppRegistryService(db)


router = APIRouter(
    prefix="/app-registry",
    tags=["Private App Registry"],
    dependencies=[Depends(_require_registry_enabled)],
)

Actor = Annotated[User, Depends(get_current_access_user)]
Registry = Annotated[AppRegistryService, Depends(_service)]
PageLimit = Annotated[int, Query(ge=1, le=100)]


def _offer_response(
    offer: WorkspaceAppOffer, release: RegistryAppVersion, artifact: RegistryAppArtifact | None = None
) -> WorkspaceOfferResponse:
    return WorkspaceOfferResponse(
        id=offer.id,
        workspace_id=offer.workspace_id,
        offered_by=offer.offered_by,
        version=AppVersionResponse.model_validate(release),
        artifact=ArtifactResponse.model_validate(artifact) if artifact is not None else None,
        created_at=offer.created_at,
    )


async def _bounded_body(request: Request, media_type: str, maximum: int) -> bytes:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != media_type:
        raise HTTPException(status_code=415, detail=f"Expected {media_type}.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > maximum:
            raise HTTPException(status_code=413, detail="Request body exceeds the registry size limit.")
        raw.extend(chunk)
    return bytes(raw)


@router.post("/publishers", response_model=ResponseEnvelope[PublisherResponse], status_code=status.HTTP_201_CREATED)
async def create_publisher(payload: PublisherCreate, actor: Actor, registry: Registry):
    publisher = await registry.create_publisher(actor, payload)
    return ResponseEnvelope(data=PublisherResponse.model_validate(publisher))


@router.get("/publishers", response_model=ResponseEnvelope[list[PublisherResponse]])
async def list_publishers(actor: Actor, registry: Registry, before: UUID | None = None, limit: PageLimit = 25):
    publishers = await registry.list_publishers(actor, before, limit)
    return ResponseEnvelope(data=[PublisherResponse.model_validate(publisher) for publisher in publishers])


@router.post(
    "/publishers/{publisher_id}/versions",
    response_model=ResponseEnvelope[AppVersionResponse],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ExtensionManifest"}}},
        },
    },
)
async def publish_app_version(publisher_id: UUID, request: Request, actor: Actor, registry: Registry):
    raw = await _bounded_body(request, "application/json", MAX_MANIFEST_BYTES)

    try:
        manifest = parse_extension_manifest(raw, platform_api_version=PLATFORM_API_VERSION)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=exc.errors(include_input=False, include_context=False, include_url=False)
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    release = await registry.publish(actor, publisher_id, manifest)
    return ResponseEnvelope(data=AppVersionResponse.model_validate(release))


@router.get("/publishers/{publisher_id}/versions", response_model=ResponseEnvelope[list[AppVersionResponse]])
async def list_app_versions(
    publisher_id: UUID, actor: Actor, registry: Registry, before: UUID | None = None, limit: PageLimit = 25
):
    releases = await registry.list_versions(actor, publisher_id, before, limit)
    return ResponseEnvelope(data=[AppVersionResponse.model_validate(release) for release in releases])


@router.put(
    "/publishers/{publisher_id}/versions/{version_id}/artifact",
    response_model=ResponseEnvelope[ArtifactResponse],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        },
    },
)
async def admit_artifact(
    publisher_id: UUID, version_id: UUID, request: Request, actor: Actor, registry: Registry,
    digest: Annotated[str, Header(alias="X-Artifact-SHA256", pattern=r"^[0-9a-f]{64}$")],
):
    raw = await _bounded_body(request, "application/zip", MAX_ARTIFACT_BYTES)
    artifact = await registry.admit_artifact(actor, publisher_id, version_id, raw, digest, PLATFORM_API_VERSION)
    return ResponseEnvelope(data=ArtifactResponse.model_validate(artifact))


@router.post(
    "/publishers/{publisher_id}/versions/{version_id}/artifact/revoke",
    response_model=ResponseEnvelope[ArtifactResponse],
)
async def revoke_artifact(publisher_id: UUID, version_id: UUID, actor: Actor, registry: Registry):
    artifact = await registry.revoke_artifact(actor, publisher_id, version_id)
    return ResponseEnvelope(data=ArtifactResponse.model_validate(artifact))


@router.post(
    "/publishers/{publisher_id}/versions/{version_id}/offers",
    response_model=ResponseEnvelope[WorkspaceOfferResponse],
)
async def offer_app_version(
    publisher_id: UUID, version_id: UUID, payload: WorkspaceOfferCreate, actor: Actor, registry: Registry
):
    offer, release, artifact = await registry.offer(actor, publisher_id, version_id, payload.workspace_id)
    return ResponseEnvelope(data=_offer_response(offer, release, artifact))


@router.get("/workspaces/{workspace_id}/offers", response_model=ResponseEnvelope[list[WorkspaceOfferResponse]])
async def list_workspace_offers(
    workspace_id: UUID, actor: Actor, registry: Registry, before: UUID | None = None, limit: PageLimit = 25
):
    offers = await registry.list_offers(actor, workspace_id, before, limit)
    return ResponseEnvelope(data=[_offer_response(offer, release, artifact) for offer, release, artifact in offers])


@router.post("/workspaces/{workspace_id}/installations", response_model=ResponseEnvelope[WorkspaceInstallationResponse])
async def install_app(
    workspace_id: UUID, payload: WorkspaceInstallationCreate, actor: Actor, registry: Registry
):
    installation = await registry.install(actor, workspace_id, payload)
    return ResponseEnvelope(data=WorkspaceInstallationResponse.model_validate(installation))


@router.get("/workspaces/{workspace_id}/installations", response_model=ResponseEnvelope[list[WorkspaceInstallationResponse]])
async def list_workspace_installations(
    workspace_id: UUID, actor: Actor, registry: Registry, before: UUID | None = None, limit: PageLimit = 25
):
    installations = await registry.list_installations(actor, workspace_id, before, limit)
    return ResponseEnvelope(data=[
        WorkspaceInstallationResponse.model_validate(item).model_copy(update={"artifact_revoked": revoked})
        for item, revoked in installations
    ])


@router.post(
    "/workspaces/{workspace_id}/installations/{installation_id}/update",
    response_model=ResponseEnvelope[WorkspaceInstallationResponse],
)
async def update_installation(
    workspace_id: UUID, installation_id: UUID, payload: WorkspaceInstallationTransition,
    actor: Actor, registry: Registry,
):
    installation = await registry.transition(actor, workspace_id, installation_id, payload, "update")
    return ResponseEnvelope(data=WorkspaceInstallationResponse.model_validate(installation))


@router.post(
    "/workspaces/{workspace_id}/installations/{installation_id}/rollback",
    response_model=ResponseEnvelope[WorkspaceInstallationResponse],
)
async def rollback_installation(
    workspace_id: UUID, installation_id: UUID, payload: WorkspaceInstallationTransition,
    actor: Actor, registry: Registry,
):
    installation = await registry.transition(actor, workspace_id, installation_id, payload, "rollback")
    return ResponseEnvelope(data=WorkspaceInstallationResponse.model_validate(installation))


@router.post(
    "/workspaces/{workspace_id}/installations/{installation_id}/revoke",
    response_model=ResponseEnvelope[WorkspaceInstallationResponse],
)
async def revoke_installation(
    workspace_id: UUID, installation_id: UUID, payload: WorkspaceInstallationRevoke,
    actor: Actor, registry: Registry,
):
    installation, artifact_revoked = await registry.revoke_installation(
        actor, workspace_id, installation_id, payload.expected_revision
    )
    response = WorkspaceInstallationResponse.model_validate(installation).model_copy(
        update={"artifact_revoked": artifact_revoked}
    )
    return ResponseEnvelope(data=response)


@router.get(
    "/workspaces/{workspace_id}/installations/{installation_id}/events",
    response_model=ResponseEnvelope[list[WorkspaceInstallationEventResponse]],
)
async def installation_events(
    workspace_id: UUID, installation_id: UUID, actor: Actor, registry: Registry,
    before: Annotated[int | None, Query(ge=1)] = None, limit: PageLimit = 25,
):
    events = await registry.installation_events(actor, workspace_id, installation_id, before, limit)
    return ResponseEnvelope(data=[WorkspaceInstallationEventResponse.model_validate(event) for event in events])
