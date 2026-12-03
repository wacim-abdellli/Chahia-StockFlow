"""Article catalogue and factory section API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User
from app.models.catalogue import Article, Section
from app.schemas.catalogue import (
    ArticleCreate,
    ArticleMatchResponse,
    ArticleRead,
    ArticleUpdate,
    CatalogueImportSummary,
    SectionCreate,
    SectionRead,
    SectionUpdate,
)
from app.services.audit import record_audit_log
from app.services.catalogue import (
    import_articles_from_bytes,
    list_active_sections,
    match_article_candidates,
    normalize_article_code,
    search_articles,
)
from app.services.storage import read_upload_limited

router = APIRouter(prefix="/catalogue", tags=["catalogue"])

MAX_CATALOGUE_BYTES = 15 * 1024 * 1024  # 15 MB


@router.post("/import", response_model=CatalogueImportSummary)
async def import_catalogue(
    request: Request,
    file: UploadFile = File(...),
    source_version: str | None = Query(default=None, max_length=64),
    caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> CatalogueImportSummary:
    """Import or update the authorized article catalogue from Excel (.xlsx) or CSV."""
    filename = file.filename or "catalogue.xlsx"
    try:
        content = await read_upload_limited(file, MAX_CATALOGUE_BYTES)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded catalogue file is empty",
        )

    try:
        outcome = import_articles_from_bytes(
            db,
            content=content,
            filename=filename,
            source_version=source_version,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    record_audit_log(
        db,
        actor_user_id=caller.id,
        actor_type=caller.role.name,
        action="catalogue.imported",
        entity_type="article_catalogue",
        entity_id=outcome.summary.source_version,
        details={
            "filename": filename,
            "created": outcome.summary.created_count,
            "updated": outcome.summary.updated_count,
            "skipped": outcome.summary.skipped_count,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    return outcome.summary


@router.get("/articles", response_model=list[ArticleRead])
def list_or_search_articles(
    q: str = Query(default="", max_length=128),
    limit: int = Query(default=20, ge=1, le=100),
    include_inactive: bool = Query(default=False),
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ArticleRead]:
    """Search authorized articles by exact code, substring, or RapidFuzz ranking."""
    articles = search_articles(
        db,
        query=q,
        limit=limit,
        include_inactive=include_inactive,
    )
    return [ArticleRead.model_validate(a) for a in articles]


@router.get("/match", response_model=ArticleMatchResponse)
def match_article(
    code: str | None = Query(default=None, max_length=64),
    designation: str | None = Query(default=None, max_length=255),
    limit: int = Query(default=5, ge=1, le=20),
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ArticleMatchResponse:
    """Rank catalogue matches for an OCR-extracted article code or designation."""
    return match_article_candidates(
        db,
        code_query=code,
        designation_query=designation,
        limit=limit,
    )


@router.post("/articles", response_model=ArticleRead, status_code=status.HTTP_201_CREATED)
def create_article(
    payload: ArticleCreate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> ArticleRead:
    """Manually register a single authorized article."""
    code = payload.code.strip()
    existing = db.scalar(select(Article).where(Article.code == code))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Article '{code}' already exists",
        )
    norm = normalize_article_code(code)
    if not norm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Article code must contain alphanumeric characters",
        )

    article = Article(
        code=code,
        normalized_code=norm,
        designation=payload.designation.strip(),
        unit=payload.unit.strip(),
        movement_family=payload.movement_family.strip() if payload.movement_family else None,
        is_active=payload.is_active,
        source_version="manual",
    )
    db.add(article)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=caller.id,
        actor_type=caller.role.name,
        action="catalogue.article_created",
        entity_type="article",
        entity_id=str(article.id),
        details={"code": article.code},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(article)
    return ArticleRead.model_validate(article)


@router.patch("/articles/{article_id}", response_model=ArticleRead)
def update_article(
    article_id: UUID,
    payload: ArticleUpdate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> ArticleRead:
    """Update article metadata or active flag."""
    article = db.scalar(select(Article).where(Article.id == article_id))
    if article is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")

    if payload.designation is not None:
        article.designation = payload.designation.strip()
    if payload.unit is not None:
        article.unit = payload.unit.strip()
    if payload.movement_family is not None:
        article.movement_family = payload.movement_family.strip() or None
    if payload.is_active is not None:
        article.is_active = payload.is_active

    record_audit_log(
        db,
        actor_user_id=caller.id,
        actor_type=caller.role.name,
        action="catalogue.article_updated",
        entity_type="article",
        entity_id=str(article.id),
        details={"code": article.code},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(article)
    return ArticleRead.model_validate(article)


@router.get("/sections", response_model=list[SectionRead])
def get_sections(
    include_inactive: bool = Query(default=False),
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SectionRead]:
    """List factory departments/sections."""
    if include_inactive:
        rows = db.scalars(select(Section).order_by(Section.code)).all()
        return [SectionRead.model_validate(s) for s in rows]
    return [SectionRead.model_validate(s) for s in list_active_sections(db)]


@router.patch("/sections/{section_id}", response_model=SectionRead)
def update_section(
    section_id: int,
    payload: SectionUpdate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> SectionRead:
    """Update a factory section's display name, Sage mapping code, or active flag."""
    section = db.scalar(select(Section).where(Section.id == section_id))
    if section is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    if payload.name is not None:
        section.name = payload.name.strip()
    if payload.sage_section_code is not None:
        section.sage_section_code = payload.sage_section_code.strip() or None
    if payload.is_active is not None:
        section.is_active = payload.is_active

    record_audit_log(
        db,
        actor_user_id=caller.id,
        actor_type=caller.role.name,
        action="catalogue.section_updated",
        entity_type="section",
        entity_id=str(section.id),
        details={"code": section.code, "is_active": section.is_active},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(section)
    return SectionRead.model_validate(section)


@router.post("/sections", response_model=SectionRead, status_code=status.HTTP_201_CREATED)
def create_section(
    payload: SectionCreate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> SectionRead:
    """Register a factory section/department."""
    code = payload.code.strip().upper()
    existing = db.scalar(select(Section).where(Section.code == code))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Section '{code}' already exists",
        )
    section = Section(
        code=code,
        name=payload.name.strip(),
        sage_section_code=payload.sage_section_code.strip() if payload.sage_section_code else None,
        is_active=True,
    )
    db.add(section)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=caller.id,
        actor_type=caller.role.name,
        action="catalogue.section_created",
        entity_type="section",
        entity_id=str(section.id),
        details={"code": section.code, "name": section.name},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(section)
    return SectionRead.model_validate(section)
