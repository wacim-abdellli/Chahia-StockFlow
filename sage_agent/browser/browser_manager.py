"""Playwright browser context manager with isolated storage state support."""

import os
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright


class BrowserManager:
    """Manages Playwright browser and isolated context lifecycle without leaking secrets."""

    def __init__(
        self,
        *,
        headless: bool = True,
        storage_state_path: str | Path | None = None,
        channel: str | None = None,
        slow_mo_ms: int = 0,
    ) -> None:
        self.headless = headless
        self.storage_state_path = Path(storage_state_path) if storage_state_path else None
        self.channel = channel
        self.slow_mo_ms = slow_mo_ms
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None

    def start(self) -> Page:
        """Launch Chromium (or system Chrome channel) and return active Page."""
        if self._page is not None:
            return self._page
        self._pw = sync_playwright().start()
        launch_kwargs: dict[str, Any] = {
            "headless": self.headless,
            "slow_mo": self.slow_mo_ms,
        }
        if self.channel:
            launch_kwargs["channel"] = self.channel
        try:
            self._browser = self._pw.chromium.launch(**launch_kwargs)
        except Exception:
            if not self.channel:
                launch_kwargs["channel"] = "chrome"
                self._browser = self._pw.chromium.launch(**launch_kwargs)
            else:
                raise

        ctx_kwargs: dict[str, Any] = {"locale": "fr-FR"}
        if self.storage_state_path and self.storage_state_path.is_file():
            ctx_kwargs["storage_state"] = str(self.storage_state_path)
        self._context = self._browser.new_context(**ctx_kwargs)
        self._page = self._context.new_page()
        return self._page

    def save_storage_state(self, destination: str | Path | None = None) -> Path:
        """Persist authorized browser session state to a local owner-only file."""
        if self._context is None:
            raise RuntimeError("Browser context is not started")
        target = Path(destination or self.storage_state_path or "storage_state.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(target))
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        return target

    def close(self) -> None:
        """Close page, context, browser, and Playwright cleanly."""
        for handle in (self._context, self._browser):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None
