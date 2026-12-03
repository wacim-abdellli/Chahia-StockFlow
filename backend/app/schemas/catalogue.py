"""Pydantic schemas for articles, factory sections, catalogue import, and matching."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SectionCreate(BaseModel):
    """Payload to create or register a factory department/section."""

    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    sage_section_code: str | None = Field(default=None, max_length=64)


class SectionUpdate(BaseModel):
    """Update a factory section's display name, Sage mapping code, or active flag."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    sage_section_code: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class SectionRead(BaseModel):
    """Factory section representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    sage_section_code: str | None
    is_active: bool
    created_at: datetime


class ArticleCreate(BaseModel):
    """Create or update an authorized article."""

    code: str = Field(min_length=1, max_length=64)
    designation: str = Field(min_length=1, max_length=255)
    unit: str = Field(default="UN", min_length=1, max_length=32)
    movement_family: str | None = Field(default=None, max_length=64)
    is_active: bool = True


class ArticleUpdate(BaseModel):
    """Partial update for an existing article."""

    designation: str | None = Field(default=None, min_length=1, max_length=255)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    movement_family: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class ArticleRead(BaseModel):
    """Authorized article representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    normalized_code: str
    designation: str
    unit: str
    movement_family: str | None
    is_active: bool
    source_version: str | None
    created_at: datetime
    updated_at: datetime


class ArticleMatchCandidate(BaseModel):
    """Ranked catalogue candidate for an OCR-extracted code or designation."""

    article: ArticleRead
    match_type: str
    score: float
    needs_review: bool


class ArticleMatchResponse(BaseModel):
    """Matching response containing exact/best classification and ranked candidates."""

    query_code: str | None
    query_designation: str | None
    best_match_type: str
    needs_review: bool
    candidates: list[ArticleMatchCandidate]


class CatalogueImportErrorRow(BaseModel):
    """Row-level error reported during Excel/CSV import."""

    row_number: int
    reason: str


class CatalogueImportSummary(BaseModel):
    """Summary returned after importing an article catalogue file."""

    filename: str
    source_version: str
    total_rows: int
    created_count: int
    updated_count: int
    skipped_count: int
    errors: list[CatalogueImportErrorRow]
