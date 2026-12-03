"""Read-only interactive CLI for Phase 9a Sage X3 Sorties diverses discovery."""

import argparse
from pathlib import Path

from sage_agent.browser.browser_manager import BrowserManager
from sage_agent.discovery.sage_ui_map import LocatorSpec, PageMap, SageUiMap
from sage_agent.discovery.ui_inspector import PageInspectionReport, inspect_page_structure


def build_candidate_ui_map(report: PageInspectionReport) -> SageUiMap:
    """Convert raw discovered controls into an unverified candidate map for manual review."""
    locators: dict[str, LocatorSpec] = {}
    for idx, el in enumerate(report.elements, start=1):
        if el.disabled:
            continue
        if el.data_testid:
            locators[f"candidate_{idx}_{el.data_testid}"] = LocatorSpec(
                strategy="test_id",
                value=el.data_testid,
                verified=False,
                notes=f"Auto-discovered on frame {el.frame_url}",
            )
        elif el.label_text:
            locators[f"candidate_{idx}_label"] = LocatorSpec(
                strategy="label",
                value=el.label_text,
                verified=False,
                notes=f"tag={el.tag} frame={el.frame_url}",
            )
        elif el.role and el.accessible_name:
            locators[f"candidate_{idx}_{el.role}"] = LocatorSpec(
                strategy="role",
                role=el.role,
                name=el.accessible_name,
                verified=False,
                notes=f"tag={el.tag} frame={el.frame_url}",
            )

    return SageUiMap(
        verified=False,
        pending_live_discovery=True,
        save_vs_register_notes=(
            "CANDIDATE ONLY: Inspect Save vs Enregistrer in live Sage X3 before marking verified=true."
        ),
        pages={
            "sorties_diverses": PageMap(
                url_pattern=report.url,
                locators=locators,
            )
        },
    )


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
    parser.add_argument(
        "--candidate-map",
        default="sage_agent/artifacts/sage_ui_map.candidate.json",
        help="Output path for unverified candidate Sage UI map",
    )
    args = parser.parse_args()

    browser = BrowserManager(headless=False, storage_state_path=args.storage_state)
    try:
        page = browser.start()
        page.goto(args.url, wait_until="domcontentloaded")
        print(
            "\n[Phase 9a Discovery]\n"
            "1. Sign in interactively with your authorized Sage X3 account.\n"
            "2. Navigate to the 'Sorties diverses' screen (DO NOT post stock movements).\n"
        )
        input("Press ENTER here once 'Sorties diverses' is visible to capture its DOM map...")
        browser.save_storage_state(args.storage_state)
        report = inspect_page_structure(page)

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

        candidate = build_candidate_ui_map(report)
        cand_path = Path(args.candidate_map)
        cand_path.write_text(candidate.model_dump_json(indent=2), encoding="utf-8")

        print(
            f"\nCaptured {len(report.elements)} controls across {report.frame_count} frame(s).\n"
            f"  - Raw discovery report : {out_path}\n"
            f"  - Candidate UI map     : {cand_path}\n"
            "\nNext: Verify Save vs Enregistrer semantics per docs/sage-discovery-checklist.md."
        )
    finally:
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
