# QueryBridge — Figma Design Handoff

- **Figma file:** https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5
- **Design date:** 2026-11-12
- **Status:** DRAFT — native editable frames; synthetic sample data; not implementation-ready or user-approved.
- **Reference:** Application-Standard v1.0 screen-building, design-system, QA checklist and screen-spec templates.
- **Owner:** QueryBridge project.
- **Technical implementation:** Flask/Jinja/JavaScript; use shared components and tokens in this stack, not an assumed React migration.
- **Responsive:** desktop 1440×920, mobile 390×844 drafts; 1280/1024/768, zoom 200% not yet formally validated.
- **Theming:** Light and dark screen examples; semantic token consolidation remains implementation work.
- **Prototype:** static editable visual layouts, not functional clickable transitions; no Figma parity assertion.
- **Library:** Figma Material 3 library available, reuse its components where applicable and approved; specialist graph controls documented as custom.
- **Privacy:** only synthetic example schemas; no actual SAP/EDP or corporate data imported.

## Handoff expectations
Every approved Figma frame must link a QB-XX screen spec, component-to-code mapping, final token values and keyboard/responsive/empty/error states. A code PR must cite Figma URL, baseline screenshot and pass tests plus direct/UDA route checks. User acceptance recorded separately.

## Design frame inventory
Twelve editable desktop page frames QB-01 through QB-12; one dark Schema Map; mobile Schema Explorer, Schema Map and Query Builder; four shared state patterns. Individual frame links in `docs/SCREEN_INVENTORY.md`.

## Known gaps
Not yet verified in actual running QueryBridge. No automated browser screenshot diff or WCAG AA audit. MUI/Material 3 reuse is a design reference; application runs Flask, not a Material 3 implementation.


## V3 Source Manager (QB-13) — 2026-12-14

[Desktop 1440 × 920](https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=21-183) and [Mobile 390 × 844](https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=21-320) draft frames added to the existing design. Synthetic data only; editable Inter text and Simple Design System button/input instances. Both Figma screenshots inspected. The current CSS is the product reference, not the external library's default control colours. See [QB-13 specification](screens/QB-13.md) for mapping, state requirements and unverified gates. Owner approval, detailed preview/add states, responsive/dark/browser QA, route security, implementation and end-user manual remain outstanding. No live app or data changed.


## V3 Databricks Designer (QB-14) — 2026-12-14

[Desktop 1440 × 920](https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=24-130) and [Mobile 390 × 844](https://www.figma.com/design/EDqSijN3CkN06Q06ZM9hI5?node-id=24-304) added to the existing design. Editable Inter text and Simple Design System button/input/checkbox instances; synthetic upstream fields and target aliases only. Both rendered Figma screenshots inspected. The product CSS remains authoritative for semantic control styling. See [QB-14 specification](screens/QB-14.md) for initial direct-projection contract and later calculated/multi-input/warehouse-to-warehouse work. Owner approval, detailed chooser/preview states, backend lineage storage, actual application screenshots and browser/accessibility acceptance outstanding. No live data or app changes.
