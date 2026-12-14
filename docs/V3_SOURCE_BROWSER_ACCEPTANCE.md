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
