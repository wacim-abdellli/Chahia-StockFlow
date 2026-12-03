"""Playwright browser lifecycle, authorized session management, and page observation."""

from sage_agent.browser.browser_manager import BrowserManager
from sage_agent.browser.page_observer import PageObservation, PageObserver
from sage_agent.browser.session_manager import SessionManager

__all__ = ["BrowserManager", "PageObservation", "PageObserver", "SessionManager"]
