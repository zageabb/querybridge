# QB-13 isolated browser acceptance

Status: AWAITING CI and subsequent operator browser acceptance. This is a synthetic local test host, not a production deployment. No actual TAIJU data, existing DB, UDA service, credentials or migration are used. The launcher creates a private temporary V3 store with three fictional source objects, plus hidden warehouse and other-model objects. It binds only to 127.0.0.1, requires explicit confirmation, generates a new random password for each of two fictional roles and a new session secret/cookie name per invocation. No debug/reloader, ProxyFix, arbitrary database or external bind option. Basic authentication is acceptable only for this disposable loopback fixture; it is NOT the production auth adapter. Do not reverse-proxy, expose to LAN, or publish the temporary credentials. Ctrl-C cleans up the temporary store on normal exit; abrupt termination may leave temporary files. No permanent test database.

## Start and reach the test host

From an accepted checkout and its existing Python environment (Flask installed):

    python3 -B -m scripts.v3_source_test_host --confirm-synthetic-only --port 5186

On the same machine open http://127.0.0.1:5186/design/sources. From another machine, use an SSH local forward to the Ubuntu host:

    ssh -N -L 127.0.0.1:5186:127.0.0.1:5186 USER@SERVER

Replace USER@SERVER with the existing SSH login/address. Open the same local URL. No service changes or firewall opening required. Use the editor credentials shown in the server terminal. Use a separate private browser session/profile (not another tab sharing cached Basic auth) for viewer. Never include the temporary passwords in screenshots or submitted results. Stop the server with Ctrl-C after testing.

## Acceptance checklist (not yet executed)

| ID | Action | Expected |
|---|---|---|
| B01 | Open Source Manager as editor; search ORDERS and select ORDERS | Three fictional objects initially, literal search, selected source scope and four fields; hidden models absent |
| B02 | Expand NET_AMOUNT; change display name and nullability; preview | Before/after values match, stored definitions unchanged until Save |
| B03 | Change a value after preview | Save disabled; requires new preview |
| B04 | Preview and save; reload stored metadata | Updated values persist; revision increments; unchanged fields unaffected |
| B05 | Change table name or field, then discard and confirm | Original draft restored, no database change |
| B06 | Try duplicate field name or blank technical name | Validation error, no partial save |
| B07 | Open same object in two independent editor sessions; edit same field, preview both, save first, then save second | Second rejected as stale; first remains stored, second draft retained |
| B08 | Open as viewer in separate profile | Search/detail works, no editing controls |
| B09 | Switch theme and navigate; keyboard Tab and Enter/Space through controls | Theme persists; focus visible and controls usable |
| B10 | Check 1440/1280/1024/768/390 CSS viewport widths and 200% zoom | No page-wide horizontal overflow; field grid scrolls internally; controls reachable |
| B11 | Check search returning no results; select table with narrow mobile layout | Empty state distinct; no clipped critical content |
| B12 | Stop host and restart | Fresh fixture and credentials; edits from previous run not retained |

Record each PASS/FAIL with browser/viewport and brief observations. Capture desktop/mobile screenshots of synthetic data for comparison with QB-13 Figma draft frames (node 21:183 and 21:320). Actual UDA prefixed-route acceptance, enterprise identity/grant provider, graphical creation, final visual and accessibility approval remain separate. Flask test-client tests exercise the fixture and authoring API but do not replace browser acceptance. No Playwright dependency added, no actual browser execution claimed by this PR.


## Automated Chromium acceptance (new increment)

Hosted QueryBridge Python Check now includes a separate browser job, running a fresh synthetic fixture over an ephemeral loopback port, with Playwright 1.57.0 pinned only for this test job. No new production dependency, no alteration of the offline ForgeBridge image. The runner starts and stops its own host and never accepts external URLs or a real database. It checks B01–B08, theme persistence and representative keyboard operation (B09), five CSS viewport widths (B10), and empty results (B11). It saves desktop/mobile screenshots and a JSON report containing only synthetic acceptance evidence. A failing group fails hosted CI; the report preserves completed groups, not-run groups are not marked passed. This does not certify actual browser zoom, full keyboard/contrast/WCAG, Figma parity, B12 manual restart or real UDA/enterprise authorization. Existing synthetic unit tests cover fresh fixture lifecycle. The browser artifact is retained seven days and contains fictional records only.

Local optional run in an isolated test virtual environment, after installing Flask and browser-test tooling:

    python -m pip install 'Flask>=3.1,<4' 'playwright==1.57.0'
    python -m playwright install chromium
    python -B -m scripts.v3_source_browser_acceptance --confirm-synthetic-only --output qb13-browser-results

The output directory must not exist. Chromium system libraries must already be installed (or install via the Playwright documented dependency command on a dedicated test host). No credentials are printed by the automated runner. No actual browser acceptance result is claimed until the exact-head job passes; visual/manual gates remain separate.


## B13 — Graphical creation

In the editor view select Add table / view, explicitly choose a source namespace, enter the technical name and table/view kind. Add or remove field rows (up to 100), choose type/nullability and optional labels/descriptions. Field position follows row order. Review new object, inspect values and create; the review is local, server validation happens on Create. Any change invalidates review. On conflict or interrupted response verify stored metadata before retrying; no overwrite. On success the stored object opens. Viewer cannot open the creation page. Namespace pages are paginated; choose the page before editing. Actual scope creation and source data are not supported. New B13 automated group and route tests pending CI. PR #44 verified 146 regression tests passed, one skipped and 11 browser groups passed; [run](https://github.com/zageabb/querybridge/actions/runs/49288355027). Full visual/manual acceptance remains separate.


## B14 — Source scope navigation

Choose source scope, search by system, instance, catalog, schema or module (literal case-sensitive substring), and select a namespace. Search tables within the selected scope; Clear removes the table search only. All source namespaces resets scope. Empty namespaces can be selected and used to create metadata. Add table / view preselects the current namespace; Cancel returns to it. Choose another namespace on the create page resets the scope selection. No namespace provisioning or multi-model switching in this increment. Reader can navigate but cannot create. Test wrong-model/layer and mismatched detail URLs separately. B14 checks mobile selection, empty state, preselection and reset; new CI pending. PR #45 passed 148 regression tests, one skipped and 12 browser groups ([run](https://github.com/zageabb/querybridge/actions/runs/49304046204)).


## B15 — Direct warehouse projection

Synthetic host now also provides /design/databricks. Use editor to select ORDERS, choose warehouse namespace, select visible ORDER_ID and NET_AMOUNT, alias, preview and save. Changes invalidate preview; saved lineage preserves upstream IDs and displays source revision status. Viewer sees stored mappings only. Hosted Chromium B15 verifies this workflow and five CSS viewport widths, capturing QB-14 desktop/mobile screenshots. Existing B01–B14 coverage unchanged; actual visual/zoom/WCAG and live UDA/identity acceptance separate.


## B16 — Calculated warehouse fields

Add a calculated field alongside a direct field, choose two source inputs, reorder them, preview and verify no write, change expression to invalidate preview, preview and save. Inspect persisted ordered lineage and expression in editor and viewer. Check five CSS widths; desktop/mobile screenshots retained. Expression is documentation only, not SQL validation. Automated acceptance does not replace full manual/visual/zoom/enterprise approval.


## B17 — Warehouse chaining

Create a curated object from ORDER_SUMMARY on another synthetic warehouse instance. Switch upstream layer to Databricks objects, select fields and calculated expression, preview without writes, save, inspect recorded immediate input IDs, follow warehouse and source links, check viewer read-only and five viewport widths. Actual design, enterprise access and UDA acceptance separate.


## B18 — Multi-object projection

Add ORDERS from Source systems and ORDER_SUMMARY from Databricks; confirm selection survives search/layer switch. Configure mappings, reject unused object, add calculated output with both input IDs, preview without writing, save, inspect ordered lineage and viewer. Check five viewport widths and capture desktop/mobile screenshots. Actual visual, zoom, accessibility, UDA and enterprise acceptance separate.


## B19–B20 — Relationship Designer protected API (no graphical screen yet)

The disposable host now registers the QB-18 JSON blueprint at `/design/relationships/api`. To inspect the session contract manually, start the same isolated host and open `http://127.0.0.1:5186/design/relationships/api/session` with temporary editor or viewer credentials. The viewer has read-only access and no mutation token. The editor receives a model/actor-bound CSRF token specific to QB-18. Do not record or share tokens or credentials. The API contract, including preview and commit requests, is in [QB-18](screens/QB-18.md). No production route is registered and this is not a replacement for the future graphical designer.

B19 uses real browser same-origin fetch calls to discover two fictional notice tables and current field revisions, preview a reviewed grouped join (OR of AND), verify no pre-commit write, reject missing/incorrect authorisation and token, explicitly commit, reject duplicates and inspect persisted predicates as viewer. B20 mounts the same local WSGI app at `/apps/querybridge` using Werkzeug DispatcherMiddleware (not forwarded headers) and verifies the prefix-aware session base. It exercises read-only candidate and policy inspection, rejects stale reviewed evidence, explicitly inherits, creates a reviewed local join that invalidates inheritance, overrides, excludes and checks that the source relationship is intact. The prefixed and direct URLs share only this disposable synthetic store. No access to the user's live UDA, database or actual records.

The existing 17 visual Source Manager/Databricks groups remain unchanged; two additional API integration groups bring the expected Chromium count to 19. The new groups record PASS/FAIL in results.json, not UI screenshots; Figma frames, actual QB-18 graphical implementation and visual/mobile/accessibility/enterprise acceptance remain separate. Local WSGI mount tests do not certify real UDA reverse proxy behaviour. Exact-head hosted CI and ForgeBridge must pass before merge.
