"""Deterministic Bon de sortie line/header parser and catalogue matcher."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from statistics import median
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalogue import Article, Section
from app.ocr.engine import OcrOutput, OcrToken
from app.services.catalogue import list_active_sections, match_article_candidates

OCR_CONFIDENCE_THRESHOLD = 0.85

DATE_PATTERN = re.compile(r"\b(\d{1,2})\s*[/\-.\s]\s*(\d{1,2})\s*[/\-.\s]\s*(20\d{2}|\d{2})\b")
ISO_DATE_PATTERN = re.compile(r"\b(20\d{2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})\b")
BON_NUM_PATTERN = re.compile(
    r"(?:BON\s*(?:N[°o]?|#)?|N[°o]\s*BON|BS|DEMANDE\s+D['’]?APPROVISIONNEMENT)\s*[:\-/]?\s*([A-Z0-9\-\/]{3,24})",
    re.IGNORECASE,
)
ALPHA_NUM_CODE_PATTERN = re.compile(r"^[A-Z]{1,6}[-_/]?\d{2,6}[A-Z0-9\-]*$")
NUMERIC_CODE_PATTERN = re.compile(r"^\d{3,10}[A-Z0-9\-]*$")
LOT_PATTERN = re.compile(r"^(?:LOT[-_/]?\w{2,20}|L\d{3,10})$", re.IGNORECASE)
KNOWN_UNITS = {
    "KG",
    "G",
    "L",
    "ML",
    "CL",
    "UN",
    "U",
    "PC",
    "PCS",
    "RL",
    "BOITE",
    "CARTON",
    "SAC",
    "PAQUET",
    "M",
    "CM",
}
QTY_PATTERN = re.compile(r"^(\d+(?:[.,]\d{1,3})?)(?:\s*([A-Z]{1,10}))?$")

IGNORE_KEYWORDS = {
    "BON",
    "SORTIE",
    "CHAHIA",
    "DEMANDE",
    "DEMANDEE",
    "APPROVISIONNEMENT",
    "DAPPROVISIONNEMENT",
    "D",
    "L",
    "N",
    "DATE",
    "HEURE",
    "SECTION",
    "DEPARTEMENT",
    "SIGNATURE",
    "ARTICLE",
    "CODE",
    "QUANTITE",
    "QTE",
    "SERVI",
    "SERVIE",
    "SERVIT",
    "UNITE",
    "UN",
    "DESIGNATION",
    "LOT",
    "NO",
    "DE",
    "NOM",
    "ET",
    "PRENOM",
    "CHEF",
    "EQUIPE",
    "DEQUIPE",
    "MAGASINIER",
    "TOTAL",
}


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


@dataclass(frozen=True)
class ParsedBonLine:
    """Extracted line candidate prior to persistence; never invents missing values."""

    line_index: int
    raw_ocr_code: str | None
    raw_ocr_designation: str | None
    raw_ocr_qty: str | None
    article_id: UUID | None
    entered_article_code: str | None
    quantity: Decimal | None
    quantity_requested: Decimal | None
    unit: str | None
    lot_number: str | None
    match_type: str
    ocr_confidence: float | None
    match_score: float | None
    needs_review: bool


@dataclass(frozen=True)
class ParsedBonResult:
    """Complete deterministic extraction for one Bon de sortie."""

    paper_bon_number: str | None
    bon_date: date | None
    section_id: int | None
    has_signature: bool | None
    lines: list[ParsedBonLine] = field(default_factory=list)
    needs_correction: bool = True


def _cluster_rows(tokens: list[OcrToken]) -> list[list[OcrToken]]:
    """Group OCR tokens into visual horizontal rows ordered top-to-bottom, left-to-right."""
    if not tokens:
        return []
    with_bbox = [t for t in tokens if t.bbox]
    heights = [t.height for t in with_bbox if t.height > 0]
    row_tol = max(14.0, (median(heights) if heights else 20.0) * 0.75)

    # Preserve original order for bbox-less tokens as independent rows
    if len(with_bbox) < len(tokens) and not with_bbox:
        return [[t] for t in tokens]

    sorted_tokens = sorted(tokens, key=lambda t: (t.center_y, t.min_x))
    rows: list[list[OcrToken]] = []
    row_ys: list[float] = []

    for token in sorted_tokens:
        if not rows or not token.bbox:
            rows.append([token])
            row_ys.append(token.center_y)
            continue
        if abs(token.center_y - row_ys[-1]) <= row_tol:
            rows[-1].append(token)
            row_ys[-1] = sum(t.center_y for t in rows[-1]) / len(rows[-1])
        else:
            rows.append([token])
            row_ys.append(token.center_y)

    for row in rows:
        row.sort(key=lambda t: t.min_x)
    return rows


def _parse_date_from_text(text: str) -> date | None:
    iso_m = ISO_DATE_PATTERN.search(text)
    if iso_m:
        try:
            return date(int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3)))
        except ValueError:
            pass
    fr_m = DATE_PATTERN.search(text)
    if fr_m:
        day, month, year_str = int(fr_m.group(1)), int(fr_m.group(2)), fr_m.group(3)
        year = int(year_str) if len(year_str) == 4 else 2000 + int(year_str)
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def _parse_date(rows: list[list[OcrToken]], full_text: str) -> date | None:
    for row in rows:
        row_text = " ".join(t.text for t in row)
        if "DATE" in _strip_accents(row_text).upper():
            found = _parse_date_from_text(row_text)
            if found is not None:
                return found
    return _parse_date_from_text(full_text)


def _parse_quantity_token(text: str) -> tuple[Decimal | None, str | None]:
    cleaned = _strip_accents(text).strip().upper().replace(",", ".")
    match = QTY_PATTERN.match(cleaned)
    if not match:
        return None, None
    unit = match.group(2)
    if unit is not None and unit not in KNOWN_UNITS:
        return None, None
    try:
        qty = Decimal(match.group(1))
    except InvalidOperation:
        return None, None
    if qty <= 0:
        return None, None
    return qty, unit


def _match_section(all_text_ascii_upper: str, sections: list[Section]) -> int | None:
    for sec in sections:
        code = _strip_accents(sec.code).upper()
        name = _strip_accents(sec.name).upper()
        if len(code) <= 4:
            if re.search(rf"\b{re.escape(code)}\b", all_text_ascii_upper):
                return sec.id
        elif code in all_text_ascii_upper:
            return sec.id
        if name and name in all_text_ascii_upper:
            return sec.id
    return None


def _is_article_code_candidate(tok_upper: str, *, idx: int, seen_designation_or_unit: bool) -> bool:
    if ALPHA_NUM_CODE_PATTERN.match(tok_upper):
        return True
    if not seen_designation_or_unit and idx <= 1 and NUMERIC_CODE_PATTERN.match(tok_upper):
        return True
    return False


def _detect_signature(full_ascii_upper: str) -> bool | None:
    match = re.search(r"SIGNATURE\s*[:\-]\s*([A-Z0-9]{2,})", full_ascii_upper)
    if match:
        val = match.group(1)
        if val not in {"CHEF", "MAGASINIER", "HEURE", "NOM"}:
            return True
    return None


def parse_ocr_output(db: Session, ocr_output: OcrOutput) -> ParsedBonResult:
    """Deterministically parse OCR tokens into header fields and matched article lines."""
    rows = _cluster_rows(ocr_output.tokens)
    full_text = "\n".join(" ".join(t.text for t in row) for row in rows)
    full_ascii_upper = _strip_accents(full_text).upper()

    bon_date = _parse_date(rows, full_text)
    paper_bon_number: str | None = None
    for match in BON_NUM_PATTERN.finditer(full_ascii_upper):
        cand = match.group(1).strip()
        if any(ch.isdigit() for ch in cand) and cand not in IGNORE_KEYWORDS:
            paper_bon_number = cand
            break

    sections = list_active_sections(db)
    section_id = _match_section(full_ascii_upper, sections)
    has_signature = _detect_signature(full_ascii_upper)

    # Preload active articles ONCE instead of querying per line
    active_articles = list(db.scalars(select(Article).where(Article.is_active.is_(True))).all())

    parsed_lines: list[ParsedBonLine] = []
    for row in rows:
        row_text = " ".join(t.text for t in row).strip()
        row_ascii_upper = _strip_accents(row_text).upper()
        words_upper = set(re.findall(r"[A-Z]+", row_ascii_upper))

        if words_upper and words_upper.issubset(IGNORE_KEYWORDS):
            continue
        if ("DEMANDE" in words_upper and "APPROVISIONNEMENT" in words_upper) or (
            "BON" in words_upper and "SORTIE" in words_upper
        ):
            continue
        if words_upper & {"MAGASINIER", "SIGNATURE"} or (
            "CHEF" in words_upper and "EQUIPE" in words_upper
        ):
            continue
        if (
            _parse_date_from_text(row_text) is not None
            or "HEURE" in words_upper
            or "SECTION" in words_upper
        ) and not any(
            ALPHA_NUM_CODE_PATTERN.match(_strip_accents(p).strip().upper())
            for tok in row
            for p in tok.text.split()
        ):
            continue
        if BON_NUM_PATTERN.search(row_ascii_upper) and len(row) <= 2:
            continue

        code_token: OcrToken | None = None
        lot_token: str | None = None
        qty_tokens: list[tuple[OcrToken, Decimal, str | None]] = []
        unit_tokens: list[str] = []
        designation_parts: list[str] = []

        sub_tokens: list[OcrToken] = []
        for tok in row:
            parts = tok.text.strip().split()
            if len(parts) <= 1:
                sub_tokens.append(tok)
            else:
                for p in parts:
                    sub_tokens.append(OcrToken(text=p, confidence=tok.confidence, bbox=tok.bbox))

        idx = 0
        seen_designation_or_unit = False
        while idx < len(sub_tokens):
            tok = sub_tokens[idx]
            tok_ascii_upper = _strip_accents(tok.text).strip().upper()

            if LOT_PATTERN.match(tok_ascii_upper) and (code_token is not None or qty_tokens):
                lot_token = tok_ascii_upper
                idx += 1
                continue

            if code_token is None and _is_article_code_candidate(
                tok_ascii_upper,
                idx=idx,
                seen_designation_or_unit=seen_designation_or_unit,
            ):
                code_token = tok
                idx += 1
                continue

            parsed_q, parsed_u = _parse_quantity_token(tok.text)
            if parsed_q is not None:
                unit_found = parsed_u
                if unit_found is None and idx + 1 < len(sub_tokens):
                    next_u = _strip_accents(sub_tokens[idx + 1].text).strip().upper()
                    if next_u in KNOWN_UNITS and next_u not in {"L", "UN"}:
                        unit_found = next_u
                        idx += 1
                    elif next_u in KNOWN_UNITS and not qty_tokens:
                        unit_found = next_u
                        idx += 1
                qty_tokens.append((tok, parsed_q, unit_found))
                seen_designation_or_unit = True
                idx += 1
                continue

            if tok_ascii_upper in KNOWN_UNITS and (
                tok_ascii_upper not in {"L", "N", "UN"} or code_token is not None or designation_parts
            ):
                unit_tokens.append(tok_ascii_upper)
                seen_designation_or_unit = True
                idx += 1
                continue

            cleaned_word = re.sub(r"[^A-Z]", "", tok_ascii_upper)
            if cleaned_word not in IGNORE_KEYWORDS:
                designation_parts.append(tok.text.strip())
                seen_designation_or_unit = True
            idx += 1

        # On Chahia's form (CODE | DESIGNATION | UN | QTE DEMANDE | QTE SERVIT | N° DE LOT),
        # prefer the 2nd quantity (QTE SERVIT) and store the 1st as `quantity_requested`.
        qty_token: OcrToken | None = None
        qty_val: Decimal | None = None
        qty_req_val: Decimal | None = None
        unit_val: str | None = unit_tokens[0] if unit_tokens else None
        multiple_quantities = False

        if len(qty_tokens) == 1:
            qty_token, qty_val, u = qty_tokens[0]
            unit_val = unit_val or u
        elif len(qty_tokens) >= 2:
            qty_req_val = qty_tokens[0][1]
            qty_token, qty_val, u = qty_tokens[1]
            unit_val = unit_val or qty_tokens[0][2] or u
            multiple_quantities = qty_req_val != qty_val
            if len(qty_tokens) >= 3 and lot_token is None:
                lot_token = qty_tokens[2][0].text.strip().upper()

        if code_token is None and qty_token is None:
            continue

        raw_code = code_token.text.strip() if code_token else None
        raw_des = " ".join(designation_parts).strip() or None
        raw_qty = qty_token.text.strip() if qty_token else None

        match_res = match_article_candidates(
            db,
            code_query=raw_code,
            designation_query=raw_des,
            limit=3,
            preloaded_articles=active_articles,
        )
        best = match_res.candidates[0] if match_res.candidates else None
        confs = [t.confidence for t in (code_token, qty_token) if t is not None]
        line_conf = round(min(confs), 4) if confs else None

        matched_article_id = best.article.id if best and best.match_type == "exact" else None
        entered_code = best.article.code if best and best.match_type == "exact" else raw_code
        resolved_unit = unit_val or (best.article.unit if best else None)

        needs_review = (
            best is None
            or best.needs_review
            or qty_val is None
            or raw_code is None
            or multiple_quantities
            or (line_conf is not None and line_conf < OCR_CONFIDENCE_THRESHOLD)
        )

        parsed_lines.append(
            ParsedBonLine(
                line_index=len(parsed_lines) + 1,
                raw_ocr_code=raw_code,
                raw_ocr_designation=raw_des,
                raw_ocr_qty=raw_qty,
                article_id=matched_article_id,
                entered_article_code=entered_code,
                quantity=qty_val,
                quantity_requested=qty_req_val,
                unit=resolved_unit,
                lot_number=lot_token,
                match_type=match_res.best_match_type,
                ocr_confidence=line_conf,
                match_score=best.score if best else None,
                needs_review=needs_review,
            )
        )

    needs_correction = (
        len(parsed_lines) == 0
        or any(line.needs_review for line in parsed_lines)
        or section_id is None
    )

    return ParsedBonResult(
        paper_bon_number=paper_bon_number,
        bon_date=bon_date,
        section_id=section_id,
        has_signature=has_signature,
        lines=parsed_lines,
        needs_correction=needs_correction,
    )
