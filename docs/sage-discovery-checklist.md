# Sage X3 `Sorties diverses` Discovery Checklist (Phase 9a)

> **Rule**: Never assume selectors, URLs, field names, or save semantics. Perform read-only inspection against the authorized Sage environment before automating document creation.

## Unknowns to Verify Live
1. **Access & Auth**: Base URL, port, folder/endpoint, SSO vs native login, idle session timeout, expiry modal DOM.
2. **UI Architecture**: Syracuse version, iframe nesting, loading/busy overlay selector, custom grid components.
3. **Navigation**: Exact menu path / function code to `Sorties diverses` and any transaction-type selection modal.
4. **Header Fields**: Mandatory fields (Site, Date, Movement Family/Motif, Department/Section, Reference/Comment for `BON-...` idempotency).
5. **Article Lines**: Row creation trigger, article code lookup/autocomplete behavior, quantity decimal format, unit rules, mandatory lot/location/status fields.
6. **Save vs Final Registration (CRITICAL)**: Exact distinction between draft/create/save/`Enregistrer`/validate. Verify whether `Sorties diverses` supports an unvalidated draft state before manager registration.
7. **Reference & Search**: Where `N° pièce` appears after save and how to search existing documents to verify timed-out creations.
8. **Error/Warning Modals**: DOM patterns for blocking errors vs confirmation dialogs.
