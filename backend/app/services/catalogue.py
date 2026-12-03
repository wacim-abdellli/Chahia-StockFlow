"""Article catalogue management, Excel/CSV import, and RapidFuzz matching."""

import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd
from rapidfuzz import fuzz, process
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.catalogue import Article, Section
from app.schemas.catalogue import (
    ArticleMatchCandidate,
    ArticleMatchResponse,
    ArticleRead,
    CatalogueImportErrorRow,
    CatalogueImportSummary,
)

FUZZY_MIN_SCORE = 50.0
FUZZY_HIGH_CONFIDENCE_THRESHOLD = 85.0

COLUMN_ALIASES: dict[str, set[str]] = {
    "code": {"code", "code_article", "article_code", "ref", "reference", "itmref"},
    "designation": {"designation", "libelle", "nom", "description", "article", "itmdes1"},
    "unit": {"unit", "unite", "u", "us", "uv", "uom"},
    "movement_family": {"movement_family", "famille", "famille_mouvement", "family"},
    "is_active": {"is_active", "actif", "active", "statut"},
}


def normalize_article_code(raw_code: str) -> str:
    """Normalize an article code by uppercasing and stripping non-alphanumeric separators."""
    cleaned = unicodedata.normalize("NFKC", raw_code).strip().upper()
    return re.sub(r"[^A-Z0-9]", "", cleaned)


def _normalize_header(col: object) -> str:
    text = unicodedata.normalize("NFKD", str(col)).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return text


def _map_columns(columns: list[object]) -> dict[str, str]:
    """Map dataframe column names to canonical catalogue fields."""
    mapped: dict[str, str] = {}
    for col in columns:
        norm = _normalize_header(col)
        for canonical, aliases in COLUMN_ALIASES.items():
            if norm in aliases and canonical not in mapped:
                mapped[canonical] = str(col)
                break
    return mapped


def _parse_bool(value: object, default: bool = True) -> bool:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    text = str(value).strip().lower()
    if text in {"", "nan", "none"}:
        return default
    if text in {"0", "false", "non", "no", "n", "inactif", "inactive"}:
        return False
    if text in {"1", "true", "oui", "yes", "y", "actif", "active"}:
        return True
    return default


def _clean_cell(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


@dataclass(frozen=True)
class CatalogueImportOutcome:
    """Result of importing an article catalogue."""

    summary: CatalogueImportSummary


def import_articles_from_bytes(
    db: Session,
    *,
    content: bytes,
    filename: str,
    source_version: str | None = None,
) -> CatalogueImportOutcome:
    """Parse an Excel (.xlsx/.xlsm) or CSV file and upsert articles deterministically."""
    lower_name = filename.lower()
    if lower_name.endswith((".xlsx", ".xlsm")):
        df = pd.read_excel(io.BytesIO(content), engine="openpyxl", dtype=str)
    elif lower_name.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(content), dtype=str)
    else:
        raise ValueError("Unsupported catalogue format; expected .xlsx, .xlsm, or .csv")

    col_map = _map_columns(list(df.columns))
    missing = [req for req in ("code", "designation") if req not in col_map]
    if missing:
        raise ValueError(f"Missing required catalogue columns: {', '.join(missing)}")

    version_tag = source_version or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    existing_by_code = {
        art.code: art for art in db.scalars(select(Article)).all()
    }

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors: list[CatalogueImportErrorRow] = []

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # Excel header is row 1
        raw_code = _clean_cell(row[col_map["code"]])
        designation = _clean_cell(row[col_map["designation"]])
        if not raw_code or not designation:
            skipped_count += 1
            errors.append(
                CatalogueImportErrorRow(
                    row_number=row_num,
                    reason="Missing required 'code' or 'designation'",
                )
            )
            continue

        code = raw_code.strip()
        normalized_code = normalize_article_code(code)
        if not normalized_code:
            skipped_count += 1
            errors.append(
                CatalogueImportErrorRow(
                    row_number=row_num,
                    reason=f"Code '{code}' contains no alphanumeric characters",
                )
            )
            continue

        unit = _clean_cell(row[col_map["unit"]]) if "unit" in col_map else ""
        unit = unit or "UN"
        movement_family = (
            _clean_cell(row[col_map["movement_family"]]) if "movement_family" in col_map else ""
        ) or None
        is_active = (
            _parse_bool(row[col_map["is_active"]], default=True)
            if "is_active" in col_map
            else True
        )

        existing = existing_by_code.get(code)
        if existing is None:
            article = Article(
                code=code,
                normalized_code=normalized_code,
                designation=designation,
                unit=unit,
                movement_family=movement_family,
                is_active=is_active,
                source_version=version_tag,
            )
            db.add(article)
            existing_by_code[code] = article
            created_count += 1
        else:
            existing.normalized_code = normalized_code
            existing.designation = designation
            existing.unit = unit
            existing.movement_family = movement_family
            existing.is_active = is_active
            existing.source_version = version_tag
            updated_count += 1

    db.flush()
    return CatalogueImportOutcome(
        summary=CatalogueImportSummary(
            filename=filename,
            source_version=version_tag,
            total_rows=len(df),
            created_count=created_count,
            updated_count=updated_count,
            skipped_count=skipped_count,
            errors=errors,
        )
    )


def search_articles(
    db: Session,
    *,
    query: str,
    limit: int = 10,
    include_inactive: bool = False,
) -> list[Article]:
    """Search articles using exact/substring match first, then RapidFuzz ranking."""
    cleaned = query.strip()
    stmt = select(Article)
    if not include_inactive:
        stmt = stmt.where(Article.is_active.is_(True))
    if not cleaned:
        return list(db.scalars(stmt.order_by(Article.code).limit(limit)).all())

    norm_q = normalize_article_code(cleaned)
    direct = list(
        db.scalars(
            stmt.where(
                or_(
                    Article.code.ilike(f"%{cleaned}%"),
                    Article.normalized_code.ilike(f"%{norm_q}%"),
                    Article.designation.ilike(f"%{cleaned}%"),
                )
            )
            .order_by(Article.code)
            .limit(limit)
        ).all()
    )
    if len(direct) >= limit:
        return direct[:limit]

    all_articles = list(db.scalars(stmt).all())
    seen_ids = {a.id for a in direct}
    choices = {
        a.id: f"{a.code} {a.designation}"
        for a in all_articles
        if a.id not in seen_ids
    }
    if not choices:
        return direct

    fuzzy_hits = process.extract(
        cleaned,
        choices,
        scorer=fuzz.WRatio,
        limit=max(1, limit - len(direct)),
        score_cutoff=FUZZY_MIN_SCORE,
    )
    by_id = {a.id: a for a in all_articles}
    for _text, _score, article_id in fuzzy_hits:
        direct.append(by_id[article_id])
    return direct[:limit]


def match_article_candidates(
    db: Session,
    *,
    code_query: str | None = None,
    designation_query: str | None = None,
    limit: int = 5,
) -> ArticleMatchResponse:
    """Rank article candidates for OCR extraction; never auto-confirms fuzzy/normalized hits."""
    raw_code = (code_query or "").strip()
    raw_des = (designation_query or "").strip()
    articles = list(db.scalars(select(Article).where(Article.is_active.is_(True))).all())

    if not articles or (not raw_code and not raw_des):
        return ArticleMatchResponse(
            query_code=raw_code or None,
            query_designation=raw_des or None,
            best_match_type="unmatched",
            needs_review=True,
            candidates=[],
        )

    candidates: list[ArticleMatchCandidate] = []
    seen_ids = set()

    # 1. Exact code match (case-trimmed)
    if raw_code:
        for art in articles:
            if art.code.strip().upper() == raw_code.upper():
                candidates.append(
                    ArticleMatchCandidate(
                        article=ArticleRead.model_validate(art),
                        match_type="exact",
                        score=100.0,
                        needs_review=False,
                    )
                )
                seen_ids.add(art.id)

    # 2. Normalized code match (e.g., stripped dashes/spaces; still requires human review)
    norm_query = normalize_article_code(raw_code) if raw_code else ""
    if norm_query:
        for art in articles:
            if art.id in seen_ids:
                continue
            if art.normalized_code == norm_query:
                candidates.append(
                    ArticleMatchCandidate(
                        article=ArticleRead.model_validate(art),
                        match_type="normalized",
                        score=96.0,
                        needs_review=True,
                    )
                )
                seen_ids.add(art.id)

    # 3. Fuzzy matching across code + designation
    if len(candidates) < limit:
        remaining = {
            art.id: art for art in articles if art.id not in seen_ids
        }
        scored: list[tuple[float, Article]] = []
        for art in remaining.values():
            code_score = (
                fuzz.WRatio(norm_query, art.normalized_code)
                if norm_query
                else 0.0
            )
            des_score = (
                fuzz.WRatio(raw_des.upper(), art.designation.upper())
                if raw_des
                else 0.0
            )
            combined = max(code_score, des_score * 0.9)
            if combined >= FUZZY_MIN_SCORE:
                scored.append((float(combined), art))

        scored.sort(key=lambda item: (-item[0], item[1].code))
        for score, art in scored[: max(0, limit - len(candidates))]:
            candidates.append(
                ArticleMatchCandidate(
                    article=ArticleRead.model_validate(art),
                    match_type="fuzzy",
                    score=round(score, 2),
                    needs_review=True,
                )
            )

    best_type = candidates[0].match_type if candidates else "unmatched"
    needs_review = candidates[0].needs_review if candidates else True
    return ArticleMatchResponse(
        query_code=raw_code or None,
        query_designation=raw_des or None,
        best_match_type=best_type,
        needs_review=needs_review,
        candidates=candidates[:limit],
    )


def list_active_sections(db: Session) -> list[Section]:
    """Return active factory sections ordered by code."""
    return list(
        db.scalars(select(Section).where(Section.is_active.is_(True)).order_by(Section.code)).all()
    )
