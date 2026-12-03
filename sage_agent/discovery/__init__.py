"""Sage X3 UI discovery and versioned locator registry."""

from sage_agent.discovery.locator_registry import LocatorRegistry, UnverifiedLocatorError
from sage_agent.discovery.sage_ui_map import LocatorSpec, PageMap, SageUiMap
from sage_agent.discovery.ui_inspector import PageInspectionReport, inspect_page_structure

__all__ = [
    "LocatorRegistry",
    "LocatorSpec",
    "PageInspectionReport",
    "PageMap",
    "SageUiMap",
    "UnverifiedLocatorError",
    "inspect_page_structure",
]
