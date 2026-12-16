"""Run real Chromium acceptance against a fresh synthetic QB-13 fixture only."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
from threading import Thread

from werkzeug.serving import make_server
from werkzeug.middleware.dispatcher import DispatcherMiddleware

from scripts.v3_source_test_host import BASE, synthetic_host
from scripts.v3_relationship_browser_acceptance import (
    TEST_PREFIX, prepare_relationship_fixture, manual_relationship_acceptance, policy_acceptance,
)


@contextmanager
def running_host():
    with synthetic_host() as (app, passwords, fixture):
        # A trusted local WSGI mount exercises SCRIPT_NAME without relying on
        # client-supplied forwarded headers or altering the deployed proxy.
        mounted = DispatcherMiddleware(app, {TEST_PREFIX: app})
        server = make_server("127.0.0.1", 0, mounted, threaded=True)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", passwords, fixture
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()


def browser_acceptance(browser, expect, output):
    checks = {}
    with running_host() as (origin, passwords, fixture):
        repo = fixture["repo"]
        model = fixture["model"]
        contexts = []

        def context(role):
            ctx = browser.new_context(
                http_credentials={"username": role, "password": passwords[role],
                                  "origin": origin},
                viewport={"width": 1440, "height": 920})
            ctx.set_default_timeout(8000)
            contexts.append(ctx)
            return ctx

        def selected(page):
            page.goto(origin + BASE + "?object=" + fixture["orders"])
            expect(page.locator("#qb13-edit-fields")).to_be_enabled()
            expect(page.locator("#qb13-edit-status")).to_have_text("No unsaved changes.")

        def group(page):
            return page.locator('[data-field-id="' + fixture["amount"] + '"]')

        def expand(page):
            section = group(page)
            if section.get_attribute("open") is None:
                section.locator("summary").click()
            return section

        def display(page):
            return expand(page).locator('[data-attribute="display_name"]')

        def preview(page):
            page.locator("#qb13-preview").click()
            expect(page.locator("#qb13-diff")).to_be_visible()
            expect(page.locator("#qb13-save")).to_be_enabled()

        def save(page):
            page.locator("#qb13-save").click()
            expect(page.locator("#qb13-edit-status")).to_contain_text("Saved:")
            expect(page.locator("#qb13-save")).to_be_disabled()

        def discard(page):
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#qb13-discard").click()
            expect(page.locator("#qb13-edit-status")).to_contain_text("Draft discarded")
            expect(page.locator("#qb13-save")).to_be_disabled()

        def stored():
            return repo.get_field(model, fixture["amount"])

        editor = context("editor")
        page = editor.new_page()
        current = "B01_search_and_scope"
        try:
            page.goto(origin + BASE)
            expect(page.locator(".qb13-object-list li")).to_have_count(3)
            page.locator("#qb13-query").fill("ORDERS")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator(".qb13-object-list li")).to_have_count(1)
            page.locator(".qb13-object-list a").first.click()
            expect(page.locator("#qb13-edit-fields")).to_be_enabled()
            expect(page.locator("#qb13-edit-status")).to_have_text("No unsaved changes.")
            expect(page.locator("[data-field-id]")).to_have_count(4)
            assert "WAREHOUSE_ONLY" not in page.locator("body").inner_text()
            assert "OTHER_MODEL_ONLY" not in page.locator("body").inner_text()
            checks[current] = True

            current = "B02_preview_no_write"
            initial = stored()
            display(page).fill("Order value")
            group(page).locator('[data-attribute="nullable"]').select_option("false")
            preview(page)
            expect(page.locator("#qb13-diff-rows")).to_contain_text("Net amount")
            expect(page.locator("#qb13-diff-rows")).to_contain_text("Order value")
            assert stored() == initial
            checks[current] = True

            current = "B03_invalidate_preview"
            display(page).fill("Reviewed order value")
            expect(page.locator("#qb13-save")).to_be_disabled()
            expect(page.locator("#qb13-diff")).to_be_hidden()
            checks[current] = True

            current = "B04_save_and_reload"
            preview(page)
            save(page)
            page.locator("#qb13-reload").click()
            expect(page.locator("#qb13-edit-status")).to_have_text("No unsaved changes.")
            expect(display(page)).to_have_value("Reviewed order value")
            assert stored().revision == initial.revision + 1
            assert stored().nullable is False
            checks[current] = True

            current = "B05_discard"
            saved = stored()
            display(page).fill("Discard this")
            discard(page)
            expect(display(page)).to_have_value(saved.display_name)
            assert stored() == saved
            checks[current] = True

            current = "B06_validation"
            group(page).locator('[data-attribute="technical_key"]').fill("ORDER_ID")
            page.locator("#qb13-preview").click()
            expect(page.locator("#qb13-edit-status")).to_contain_text("conflict")
            expect(page.locator("#qb13-save")).to_be_disabled()
            assert stored() == saved
            discard(page)
            group(page).locator('[data-attribute="technical_key"]').fill(" ")
            page.locator("#qb13-preview").click()
            expect(page.locator("#qb13-edit-status")).to_contain_text("cannot be blank")
            expect(page.locator("#qb13-save")).to_be_disabled()
            discard(page)
            checks[current] = True

            current = "B07_concurrent_conflict"
            other = context("editor").new_page()
            selected(other)
            selected(page)
            display(page).fill("First editor")
            display(other).fill("Second editor")
            preview(page)
            preview(other)
            save(page)
            other.locator("#qb13-save").click()
            expect(other.locator("#qb13-edit-status")).to_contain_text("draft is retained")
            expect(other.locator("#qb13-save")).to_be_disabled()
            expect(display(other)).to_have_value("Second editor")
            assert stored().display_name == "First editor"
            discard(other)
            checks[current] = True

            current = "B08_viewer_read_only"
            viewer = context("viewer").new_page()
            viewer.goto(origin + BASE + "?object=" + fixture["orders"])
            expect(viewer.locator("#qb13-authoring")).to_have_count(0)
            expect(viewer.locator(".qb13-editor")).to_contain_text("First editor")
            expect(viewer.locator(".qb13-state")).to_have_text("Read-only access.")
            checks[current] = True

            current = "B09_theme_and_keyboard"
            selected(page)
            page.locator("#querybridge-theme-toggle").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            expect(page.locator("#qb13-edit-fields")).to_be_enabled()
            section = group(page)
            summary = section.locator("summary")
            summary.focus()
            expect(summary).to_be_focused()
            page.keyboard.press("Enter")
            expect(section).to_have_attribute("open", "")
            page.locator("#querybridge-theme-toggle").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            checks[current] = True

            current = "B10_responsive_widths"
            for width in (1440, 1280, 1024, 768, 390):
                page.set_viewport_size({"width": width, "height": 920 if width > 768 else 844})
                page.locator("#qb13-preview").scroll_into_view_if_needed()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (
                    "Page-wide overflow at CSS viewport width " + str(width))
                expect(page.locator("#qb13-preview")).to_be_visible()
                if width in (1440, 390):
                    page.screenshot(path=str(output / ("qb13-" + str(width) + ".png")),
                                    full_page=True)
            checks[current] = True

            current = "B11_empty_search"
            page.locator("#qb13-query").fill("NO_MATCH_IN_FIXTURE")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.locator(".qb13-directory")).to_contain_text("No matching source objects.")
            expect(page.locator("#qb13-authoring")).to_have_count(0)
            checks[current] = True

            current = "B13_create_table_and_fields"
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("link", name="Add table / view").click()
            expect(page.locator("#qb13-create-inputs")).to_be_enabled()
            options = page.locator("#qb13-create-namespace option")
            expect(options).to_have_count(2)
            page.locator("#qb13-create-namespace").select_option(index=1)
            page.locator("#qb13-create-name").fill("NEW_TABLE")
            page.locator("#qb13-add-field").click()
            first = page.locator(".qb13-new-field").nth(0)
            first.locator('[data-attr="technical_key"]').fill("ID")
            first.locator('[data-attr="data_type"]').fill("INT")
            first.locator('[data-attr="nullable"]').select_option("false")
            page.locator("#qb13-add-field").click()
            second = page.locator(".qb13-new-field").nth(1)
            second.locator('[data-attr="technical_key"]').fill("VALUE")
            page.locator("#qb13-create-review").click()
            expect(page.locator("#qb13-create-preview")).to_be_visible()
            expect(page.locator("#qb13-create-save")).to_be_enabled()
            assert repo.search_dictionary_objects(model, "source", query="NEW_TABLE") == []
            second.locator('[data-attr="display_name"]').fill("New value")
            expect(page.locator("#qb13-create-save")).to_be_disabled()
            page.locator("#qb13-create-review").click()
            expect(page.locator("#qb13-create-preview-rows")).to_contain_text("New value")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            page.locator("#qb13-create-save").click()
            expect(page.locator(".qb13-editor h2")).to_have_text("NEW_TABLE")
            created = repo.search_dictionary_objects(model, "source", query="NEW_TABLE")
            assert len(created) == 1
            fields = repo.list_fields(model, created[0].id)
            assert [f.technical_key for f in fields] == ["ID", "VALUE"]
            assert fields[0].nullable is False and fields[1].display_name == "New value"
            viewer.goto(origin + BASE)
            expect(viewer.get_by_role("link", name="Add table / view")).to_have_count(0)
            checks[current] = True

            current = "B14_scope_navigation"
            system = repo.create_system(model, "Finance demo", actor="fixture-setup")
            instance = repo.create_instance(model, system, "Sandbox", actor="fixture-setup")
            empty = repo.create_namespace(model, instance, "source", catalog="ledger",
                                          schema_name="EMPTY_SCOPE", actor="fixture-setup")
            page.get_by_role("link", name="Choose source scope").click()
            page.locator("#qb13-scope-search").fill("Finance")
            page.get_by_role("button", name="Search scopes").click()
            expect(page.locator(".qb13-object-list li")).to_have_count(1)
            page.locator(".qb13-object-list a").first.click()
            expect(page.locator("#qb13-scope-label")).to_contain_text("Finance demo")
            expect(page.locator(".qb13-directory")).to_contain_text("This source namespace has no tables or views.")
            expect(page.locator(".qb13-object-list li")).to_have_count(0)
            page.get_by_role("link", name="Add table / view").click()
            expect(page.locator("#qb13-create-inputs")).to_be_enabled()
            expect(page.locator("#qb13-create-namespace")).to_have_value(empty)
            page.get_by_role("link", name="Cancel", exact=True).click()
            expect(page.locator("#qb13-scope-label")).to_contain_text("EMPTY_SCOPE")
            page.get_by_role("link", name="All source namespaces", exact=True).click()
            expect(page.locator(".qb13-object-list li")).to_have_count(4)
            checks[current] = True

            current = "B15_direct_warehouse_projection"
            warehouse_path = "/design/databricks"
            page.goto(origin + warehouse_path)
            page.get_by_role("link", name="New warehouse object").click()
            page.locator("#qb14-source-search").fill("ORDERS")
            page.get_by_role("button", name="Search sources").click()
            expect(page.locator(".qb13-object-list li")).to_have_count(1)
            page.locator(".qb13-object-list a").first.click()
            expect(page.locator("#qb14-inputs")).to_be_enabled()
            page.locator("#qb14-namespace").select_option(fixture["warehouse_namespace"])
            page.locator("#qb14-name").fill("ORDER_SUMMARY")
            page.locator("#qb14-filter").fill("ORDER_ID")
            page.locator("#qb14-select").click()
            expect(page.locator("#qb14-count")).to_have_text("1 selected")
            page.locator("#qb14-filter").fill("")
            first = page.locator(".qb14-field").filter(has_text="ORDER_ID")
            first.locator("[data-alias]").fill("ORDER_KEY")
            second = page.locator(".qb14-field").filter(has_text="NET_AMOUNT")
            second.locator("[data-select]").check()
            second.locator("[data-alias]").fill("NET_VALUE")
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review")).to_be_visible()
            expect(page.locator("#qb14-review-rows")).to_contain_text("ORDER_KEY")
            assert repo.search_dictionary_objects(model, "warehouse", query="ORDER_SUMMARY") == []
            second.locator("[data-alias]").fill("ORDER_VALUE")
            expect(page.locator("#qb14-save")).to_be_disabled()
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review-rows")).to_contain_text("ORDER_VALUE")
            for width in (1440, 1280, 1024, 768, 390):
                page.set_viewport_size({"width": width, "height": 920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                if width in (1440, 390):
                    page.screenshot(path=str(output / ("qb14-" + str(width) + ".png")), full_page=True)
            page.locator("#qb14-save").click()
            expect(page.locator("#qb14-target-heading")).to_have_text("ORDER_SUMMARY")
            expect(page.locator("#qb14-lineage")).to_contain_text("ORDERS.ORDER_ID")
            expect(page.locator("#qb14-lineage")).to_contain_text("ORDER_VALUE")
            created = repo.search_dictionary_objects(model, "warehouse", query="ORDER_SUMMARY")
            assert len(created) == 1
            assert len(repo.list_direct_lineage(model, created[0].id)) == 2
            viewer.goto(origin + warehouse_path + "?object=" + created[0].id)
            expect(viewer.locator("#qb14-lineage")).to_contain_text("ORDER_KEY")
            expect(viewer.get_by_role("link", name="New warehouse object")).to_have_count(0)
            checks[current] = True

            current = "B16_calculated_warehouse_projection"
            page.goto(origin + warehouse_path + "/new?source=" + fixture["orders"])
            expect(page.locator("#qb14-inputs")).to_be_enabled()
            page.locator("#qb14-namespace").select_option(fixture["warehouse_namespace"])
            page.locator("#qb14-name").fill("CALCULATED_ORDERS")
            page.locator(".qb14-field").filter(has_text="ORDER_ID").locator("[data-select]").check()
            page.locator("#qb14-add-calculated").click()
            card = page.locator(".qb14-calculated").first
            card.locator("[data-derived-name]").fill("ADJUSTED_AMOUNT")
            card.locator("[data-derived-type]").fill("DECIMAL(20,2)")
            card.locator("[data-derived-expression]").fill("NET_AMOUNT + ORDER_ID")
            card.locator("[data-input-field]").first.select_option(fixture["amount"])
            source_fields = repo.list_fields(model, fixture["orders"])
            order_id = next(f.id for f in source_fields if f.technical_key == "ORDER_ID")
            card.locator("[data-add-input]").click()
            card.locator("[data-input-field]").nth(1).select_option(order_id)
            card.locator("[data-up]").nth(1).click()
            expect(card.locator("[data-input-field]").first).to_have_value(order_id)
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review-rows")).to_contain_text("documentation only")
            expect(page.locator("#qb14-save")).to_be_enabled()
            assert repo.search_dictionary_objects(model, "warehouse", query="CALCULATED_ORDERS") == []
            card.locator("[data-derived-expression]").fill("NET_AMOUNT * 2")
            expect(page.locator("#qb14-save")).to_be_disabled()
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review-rows")).to_contain_text("NET_AMOUNT * 2")
            for width in (1440, 1280, 1024, 768, 390):
                page.set_viewport_size({"width": width, "height": 920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                if width in (1440, 390):
                    page.screenshot(path=str(output / ("qb14-calculated-" + str(width) + ".png")), full_page=True)
            page.locator("#qb14-save").click()
            expect(page.locator("#qb14-target-heading")).to_have_text("CALCULATED_ORDERS")
            expect(page.locator("#qb14-lineage")).to_contain_text("NET_AMOUNT * 2")
            created = repo.search_dictionary_objects(model, "warehouse", query="CALCULATED_ORDERS")
            assert len(created) == 1
            lineage = repo.list_projection_lineage(model, created[0].id)
            derived = next(item for item in lineage if item["kind"] == "derived")
            assert [item["source_field_id"] for item in derived["inputs"]] == [order_id, fixture["amount"]]
            viewer.goto(origin + warehouse_path + "?object=" + created[0].id)
            expect(viewer.locator("#qb14-lineage")).to_contain_text("ADJUSTED_AMOUNT")
            expect(viewer.get_by_role("link", name="New warehouse object")).to_have_count(0)
            checks[current] = True

            current = "B17_warehouse_chain"
            raw = repo.search_dictionary_objects(model, "warehouse", query="ORDER_SUMMARY")[0]
            system = repo.create_system(model, "Curated Databricks", actor="fixture-setup")
            instance = repo.create_instance(model, system, "Reporting", actor="fixture-setup")
            target_ns = repo.create_namespace(model, instance, "warehouse", catalog="curated",
                                               schema_name="reporting", actor="fixture-setup")
            page.goto(origin + warehouse_path)
            page.get_by_role("link", name="New warehouse object").click()
            page.get_by_role("link", name="Databricks objects").click()
            page.locator("#qb14-source-search").fill("ORDER_SUMMARY")
            page.get_by_role("button", name="Search warehouses").click()
            expect(page.locator(".qb13-object-list li")).to_have_count(1)
            page.locator(".qb13-object-list a").first.click()
            expect(page.locator("#qb14-inputs")).to_be_enabled()
            expect(page.locator("#qb14-projection")).to_have_attribute("data-upstream-layer", "warehouse")
            page.locator("#qb14-namespace").select_option(target_ns)
            page.locator("#qb14-name").fill("CURATED_SUMMARY")
            page.locator(".qb14-field").filter(has_text="ORDER_KEY").locator("[data-select]").check()
            page.locator("#qb14-add-calculated").click()
            card = page.locator(".qb14-calculated").first
            card.locator("[data-derived-name]").fill("REPORT_VALUE")
            card.locator("[data-derived-type]").fill("DECIMAL(20,2)")
            card.locator("[data-derived-expression]").fill("ORDER_VALUE * 2")
            raw_fields = repo.list_fields(model, raw.id)
            value_id = next(f.id for f in raw_fields if f.technical_key == "ORDER_VALUE")
            card.locator("[data-input-field]").first.select_option(value_id)
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review-rows")).to_contain_text("REPORT_VALUE")
            assert repo.list_objects(model, target_ns) == []
            for width in (1440, 1280, 1024, 768, 390):
                page.set_viewport_size({"width": width, "height": 920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                if width in (1440, 390):
                    page.screenshot(path=str(output / ("qb14-chain-" + str(width) + ".png")), full_page=True)
            page.locator("#qb14-save").click()
            expect(page.locator("#qb14-target-heading")).to_have_text("CURATED_SUMMARY")
            curated = repo.search_dictionary_objects(model, "warehouse", query="CURATED_SUMMARY")[0]
            lineage = repo.list_projection_lineage(model, curated.id)
            assert all(i["source_object_id"] == raw.id for row in lineage for i in row["inputs"])
            assert curated.namespace_id == target_ns
            page.get_by_role("link", name="ORDER_SUMMARY.ORDER_VALUE", exact=True).click()
            expect(page.locator("#qb14-target-heading")).to_have_text("ORDER_SUMMARY")
            page.get_by_role("link", name="ORDERS.NET_AMOUNT", exact=True).click()
            expect(page.locator(".qb13-editor h2")).to_have_text("ORDERS")
            viewer.goto(origin + warehouse_path + "?object=" + curated.id)
            expect(viewer.locator("#qb14-lineage")).to_contain_text("REPORT_VALUE")
            expect(viewer.get_by_role("link", name="Use as upstream")).to_have_count(0)
            checks[current] = True

            current = "B18_multi_object_projection"
            page.goto(origin + warehouse_path)
            page.get_by_role("link", name="Multiple upstream objects", exact=True).click()
            page.locator("#qb14-multi-query").fill("ORDERS")
            page.get_by_role("button", name="Search objects").click()
            page.get_by_role("link", name="Add ORDERS", exact=True).click()
            expect(page.locator("#qb14-multi-count")).to_have_text("1")
            page.get_by_role("link", name="Databricks objects", exact=True).click()
            page.locator("#qb14-multi-query").fill("ORDER_SUMMARY")
            page.get_by_role("button", name="Search objects").click()
            page.get_by_role("link", name="Add ORDER_SUMMARY", exact=True).click()
            expect(page.locator("#qb14-multi-count")).to_have_text("2")
            page.get_by_role("link", name="Configure mappings", exact=True).click()
            expect(page.locator("#qb14-inputs")).to_be_enabled()
            page.locator("#qb14-namespace").select_option(target_ns)
            page.locator("#qb14-name").fill("MULTI_SUMMARY")
            order_row = page.locator(".qb14-field").filter(has_text="ORDERS.ORDER_ID")
            order_row.locator("[data-select]").check()
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-status")).to_contain_text("Every declared")
            page.locator("#qb14-add-calculated").click()
            card = page.locator(".qb14-calculated").first
            card.locator("[data-derived-name]").fill("COMBINED_VALUE")
            card.locator("[data-derived-type]").fill("DECIMAL(20,2)")
            card.locator("[data-derived-expression]").fill("ORDERS.NET_AMOUNT + ORDER_SUMMARY.ORDER_VALUE")
            card.locator("[data-input-field]").first.select_option(fixture["amount"])
            card.locator("[data-add-input]").click()
            card.locator("[data-input-field]").nth(1).select_option(value_id)
            page.locator("#qb14-preview").click()
            expect(page.locator("#qb14-review-rows")).to_contain_text("COMBINED_VALUE")
            expect(page.locator("#qb14-review-rows")).to_contain_text("ORDER_SUMMARY.ORDER_VALUE")
            assert repo.search_dictionary_objects(model, "warehouse", query="MULTI_SUMMARY") == []
            for width in (1440, 1280, 1024, 768, 390):
                page.set_viewport_size({"width":width,"height":920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                if width in (1440,390):
                    page.screenshot(path=str(output / ("qb14-multi-"+str(width)+".png")), full_page=True)
            page.locator("#qb14-save").click()
            expect(page.locator("#qb14-target-heading")).to_have_text("MULTI_SUMMARY")
            result = repo.search_dictionary_objects(model,"warehouse",query="MULTI_SUMMARY")[0]
            lineage = repo.list_projection_lineage(model,result.id)
            derived = next(item for item in lineage if item["kind"] == "derived")
            assert [i["source_field_id"] for i in derived["inputs"]] == [fixture["amount"],value_id]
            viewer.goto(origin + warehouse_path + "?object=" + result.id)
            expect(viewer.locator("#qb14-lineage")).to_contain_text("COMBINED_VALUE")
            expect(viewer.get_by_role("link", name="Multiple upstream objects", exact=True)).to_have_count(0)
            checks[current] = True

            current = "B19_relationship_api_manual"
            scope = prepare_relationship_fixture(repo, model)
            relationship_id = manual_relationship_acceptance(page, viewer, origin, scope)
            checks[current] = True

            current = "B20_relationship_api_policy_prefixed"
            policy_acceptance(page, viewer, origin, scope, relationship_id)
            checks[current] = True
        except Exception:
            checks[current] = False
            try:
                page.screenshot(path=str(output / "qb13-failure.png"), full_page=True)
            except Exception:
                pass
            raise
        finally:
            (output / "results.json").write_text(json.dumps({
                "browser": "chromium", "browser_version": browser.version,
                "synthetic_only": True, "checks": checks,
                "passed": len(checks) == 19 and all(checks.values()),
                "manual_remaining": ["actual 200% browser zoom", "full keyboard and WCAG audit",
                                     "Figma visual review", "actual UDA and enterprise auth",
                                     "operator restart B12 (covered by unit tests)"],
            }, indent=2) + "\n", encoding="utf-8")
            for ctx in reversed(contexts):
                ctx.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="New directory for synthetic screenshots and results")
    parser.add_argument("--confirm-synthetic-only", action="store_true")
    args = parser.parse_args(argv)
    if not args.confirm_synthetic_only:
        parser.error("--confirm-synthetic-only is required")
    from playwright.sync_api import sync_playwright, expect
    # Refuse reuse/overwrite of any pre-existing directory.
    args.output.mkdir(mode=0o700, parents=False, exist_ok=False)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            browser_acceptance(browser, expect, args.output)
        finally:
            browser.close()
    print("PASS: 19 automated synthetic Chromium acceptance groups")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
