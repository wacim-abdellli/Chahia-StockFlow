"""Read-only DOM, ARIA, and iframe inspector for live Sage X3 workflow discovery."""

from typing import Any

from pydantic import BaseModel, Field


class DiscoveredElement(BaseModel):
    """Sanitized UI control metadata captured during read-only inspection."""

    frame_url: str
    tag: str
    role: str | None = None
    accessible_name: str | None = None
    label_text: str | None = None
    placeholder: str | None = None
    input_type: str | None = None
    element_name: str | None = None
    data_testid: str | None = None
    disabled: bool = False


class PageInspectionReport(BaseModel):
    """Structured snapshot of a Sage page without credentials, values, or cookies."""

    url: str
    title: str
    frame_count: int
    elements: list[DiscoveredElement] = Field(default_factory=list)


_INSPECT_SCRIPT = """
() => {
  const results = [];
  const labelFor = new Map();
  document.querySelectorAll('label[for]').forEach(lbl => {
    labelFor.set(lbl.getAttribute('for'), (lbl.innerText || '').trim());
  });
  const candidates = document.querySelectorAll(
    'button, a[href], input, select, textarea, [role="button"], [role="textbox"], [role="combobox"], [role="menuitem"], [role="tab"], [role="grid"]'
  );
  candidates.forEach(el => {
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return;
    const id = el.getAttribute('id') || '';
    const ariaLabel = el.getAttribute('aria-label');
    const wrappedLabel = el.closest('label') ? el.closest('label').innerText.trim() : null;
    const labelText = ariaLabel || (id ? labelFor.get(id) : null) || wrappedLabel || null;
    const inputType = el.getAttribute('type');
    // Never capture values of inputs (especially passwords or sensitive fields)
    results.push({
      tag: el.tagName.toLowerCase(),
      role: el.getAttribute('role'),
      accessible_name: (ariaLabel || el.innerText || el.getAttribute('title') || '').trim().slice(0, 120) || null,
      label_text: labelText ? labelText.slice(0, 120) : null,
      placeholder: el.getAttribute('placeholder'),
      input_type: inputType,
      element_name: el.getAttribute('name'),
      data_testid: el.getAttribute('data-testid'),
      disabled: Boolean(el.disabled || el.getAttribute('aria-disabled') === 'true'),
    });
  });
  return results;
}
"""


def inspect_page_structure(page: Any) -> PageInspectionReport:
    """Inspect visible semantic controls across the main frame and child iframes (read-only)."""
    discovered: list[DiscoveredElement] = []
    frames = list(getattr(page, "frames", [])) or [page.main_frame]
    for frame in frames:
        try:
            items = frame.evaluate(_INSPECT_SCRIPT)
        except Exception:
            continue
        frame_url = str(getattr(frame, "url", "")).split("?")[0]
        for item in items or []:
            discovered.append(DiscoveredElement(frame_url=frame_url, **item))

    clean_url = str(getattr(page, "url", "")).split("?")[0]
    return PageInspectionReport(
        url=clean_url,
        title=str(page.title()),
        frame_count=len(frames),
        elements=discovered,
    )
