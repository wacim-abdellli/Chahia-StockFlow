"""Typed representation of the versioned Sage X3 UI map and knowledge layer."""

from typing import Literal

from pydantic import BaseModel, Field

LocatorStrategy = Literal["role", "label", "placeholder", "test_id", "css"]


class LocatorSpec(BaseModel):
    """Semantic-first locator specification stored in `sage_ui_map.json`."""

    strategy: LocatorStrategy
    value: str = ""
    role: str | None = None
    name: str | None = None
    frame_selector: str | None = None
    exact: bool = True
    verified: bool = False
    notes: str = ""


class PageMap(BaseModel):
    """Verified UI map for a single Sage X3 page/module."""

    url_pattern: str = ""
    ready_indicator: LocatorSpec | None = None
    busy_indicator_css: str = ""
    locators: dict[str, LocatorSpec] = Field(default_factory=dict)


class SageUiMap(BaseModel):
    """Version-controlled Sage X3 knowledge layer populated during live discovery."""

    schema_version: str = "1.0"
    verified: bool = False
    pending_live_discovery: bool = True
    sage_version: str = "unknown"
    save_vs_register_notes: str = (
        "UNVERIFIED: Must inspect live Sorties diverses save vs final Enregistrer behavior before automation."
    )
    pages: dict[str, PageMap] = Field(default_factory=dict)
    known_errors: dict[str, str] = Field(default_factory=dict)
