"""Official Python MCP SDK server exposing Chahia StockFlow deterministic tools."""

from decimal import Decimal
from uuid import UUID

import jwt
from mcp.server.fastmcp import FastMCP

from app.agent import tools
from app.core.security import decode_access_token, is_token_revoked
from app.db.session import SessionLocal

mcp = FastMCP("chahia-stockflow")


def _verify_mcp_actor(bearer_token: str) -> UUID:
    """Authenticate an MCP mutation strictly from a valid non-revoked StockFlow JWT."""
    try:
        claims = decode_access_token(bearer_token)
        if is_token_revoked(claims.get("jti")):
            raise PermissionError("Token has been revoked")
        return UUID(str(claims["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise PermissionError("Valid StockFlow JWT bearer_token is required") from exc


@mcp.tool()
def get_article_catalogue(limit: int = 200) -> list[dict]:
    """List active authorized Chahia articles."""
    with SessionLocal() as db:
        return [a.model_dump(mode="json") for a in tools.get_article_catalogue(db, limit=limit)]


@mcp.tool()
def search_article(query: str, limit: int = 10) -> list[dict]:
    """Search authorized articles by code or designation."""
    with SessionLocal() as db:
        return [a.model_dump(mode="json") for a in tools.search_article(db, query=query, limit=limit)]


@mcp.tool()
def validate_document(document_id: str) -> dict:
    """Validate whether a Bon de sortie has all verified lines and section."""
    with SessionLocal() as db:
        return tools.validate_document(db, document_id=UUID(document_id)).model_dump(mode="json")


@mcp.tool()
def correct_document_line(
    bearer_token: str,
    document_id: str,
    line_id: str,
    article_code: str | None = None,
    quantity: str | None = None,
    unit: str | None = None,
    reason: str | None = None,
) -> dict:
    """Record an audited human correction to a Bon line authenticated by JWT."""
    actor_id = _verify_mcp_actor(bearer_token)
    with SessionLocal() as db:
        res = tools.correct_document_line(
            db,
            actor_user_id=actor_id,
            document_id=UUID(document_id),
            line_id=UUID(line_id),
            article_code=article_code,
            quantity=Decimal(quantity) if quantity is not None else None,
            unit=unit,
            reason=reason,
        )
        return res.model_dump(mode="json")


@mcp.tool()
def confirm_document(bearer_token: str, document_id: str) -> dict:
    """Confirm a validated Bon de sortie as `verified` authenticated by JWT."""
    actor_id = _verify_mcp_actor(bearer_token)
    with SessionLocal() as db:
        return tools.confirm_document(
            db, actor_user_id=actor_id, document_id=UUID(document_id)
        ).model_dump(mode="json")


@mcp.tool()
def get_batch_summary(batch_id: str) -> dict:
    """Return batch progress, contributors, duplicate warnings, and documents."""
    with SessionLocal() as db:
        return tools.get_batch_summary(db, batch_id=UUID(batch_id)).model_dump(mode="json")


@mcp.tool()
def check_duplicates(document_id: str) -> list[dict]:
    """Check whether a Bon image matches any previously submitted document."""
    with SessionLocal() as db:
        return [
            w.model_dump(mode="json")
            for w in tools.check_duplicates(db, document_id=UUID(document_id))
        ]


@mcp.tool()
def get_sage_session_status() -> dict:
    """Check whether the authorized Sage X3 browser session and UI map are ready."""
    return tools.get_sage_session_status().model_dump(mode="json")


@mcp.tool()
def reconcile_sage_movements(batch_id: str) -> dict:
    """Reconcile StockFlow batch documents against Sage X3 preparation logs."""
    with SessionLocal() as db:
        return tools.reconcile_sage_movements(db, batch_id=UUID(batch_id)).model_dump(mode="json")


if __name__ == "__main__":
    mcp.run()
