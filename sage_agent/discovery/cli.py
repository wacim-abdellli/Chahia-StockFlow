"""Read-only interactive CLI for Phase 9a Sage X3 Sorties diverses discovery."""

import argparse
import json
from pathlib import Path

from sage_agent.browser.browser_manager import BrowserManager
from sage_agent.discovery.ui_inspector import inspect_page_structure


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Playwright UI inspector for authorized Sage X3 discovery."
    )
    parser.add_argument("--url", required=True, help="Authorized Sage X3 URL")
    parser.add_argument(
        "--storage-state",
        default="sage_agent/artifacts/storage_state.json",
        help="Local gitignored path to store/reuse authorized browser session state",
    )
    parser.add_argument(
        "--out",
        default="sage_agent/artifacts/discovery_report.json",
        help="Output JSON path for sanitized DOM/ARIA inspection report",
    )
    args = parser.parse_args()

    browser = BrowserManager(headless=False, storage_state_path=args.storage_state)
    try:
        page = browser.start()
        page.goto(args.url, wait_until="domcontentloaded")
        print(
            "\n[Phase 9a Discovery] Sign in interactively in the browser and navigate to "
            "'Sorties diverses' (DO NOT post live stock movements)."
        )
        input("Press ENTER here once the target Sage screen is visible to capture its DOM map...")
        browser.save_storage_state(args.storage_state)
        report = inspect_page_structure(page)
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        print(
            f"Saved sanitized discovery report ({len(report.elements)} controls across "
            f"{report.frame_count} frames) to {out_path}"
        )
    finally:
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
