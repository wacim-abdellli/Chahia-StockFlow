"""Loads and resolves semantic-first Playwright locators from `sage_ui_map.json`."""

import json
from pathlib import Path
from typing import Any

from sage_agent.discovery.sage_ui_map import LocatorSpec, SageUiMap

DEFAULT_UI_MAP_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "sage_ui_map.json"


class UnverifiedLocatorError(RuntimeError):
    """Raised when attempting to automate with an unverified Sage selector."""


class LocatorRegistry:
    """Resolves typed `LocatorSpec` definitions into scoped Playwright Locators."""

    def __init__(self, ui_map: SageUiMap, *, require_verified: bool = True) -> None:
        self.ui_map = ui_map
        self.require_verified = require_verified

    @classmethod
    def from_file(
        cls, path: Path | str | None = None, *, require_verified: bool = True
    ) -> "LocatorRegistry":
        map_path = Path(path) if path else DEFAULT_UI_MAP_PATH
        raw = json.loads(map_path.read_text(encoding="utf-8"))
        return cls(SageUiMap.model_validate(raw), require_verified=require_verified)

    def get_spec(self, page_name: str, key: str) -> LocatorSpec:
        page_map = self.ui_map.pages.get(page_name)
        if page_map is None:
            raise KeyError(f"Page '{page_name}' missing from sage_ui_map")
        spec = page_map.locators.get(key)
        if spec is None:
            raise KeyError(f"Locator '{page_name}.{key}' missing from sage_ui_map")
        if self.require_verified and not spec.verified:
            raise UnverifiedLocatorError(
                f"Locator '{page_name}.{key}' is unverified; run live Sage discovery first"
            )
        return spec

    def resolve(self, page: Any, page_name: str, key: str) -> Any:
        """Build a Playwright Locator scoped to optional iframe without executing coordinates."""
        spec = self.get_spec(page_name, key)
        scope = page.frame_locator(spec.frame_selector) if spec.frame_selector else page

        if spec.strategy == "role":
            if not spec.role:
                raise ValueError(f"Locator '{page_name}.{key}' requires 'role'")
            kwargs: dict[str, Any] = {}
            if spec.name is not None:
                kwargs["name"] = spec.name
                kwargs["exact"] = spec.exact
            return scope.get_by_role(spec.role, **kwargs)
        if spec.strategy == "label":
            return scope.get_by_label(spec.value, exact=spec.exact)
        if spec.strategy == "placeholder":
            return scope.get_by_placeholder(spec.value, exact=spec.exact)
        if spec.strategy == "test_id":
            return scope.get_by_test_id(spec.value)
        if spec.strategy == "css":
            return scope.locator(spec.value)
        raise ValueError(f"Unsupported locator strategy: {spec.strategy}")
