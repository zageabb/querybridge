/* QB-13: client-side draft only. Server remains authoritative. */
(function () {
  "use strict";
  const ATTRS = ["technical_key", "display_name", "data_type", "nullable",
                 "ordinal_position", "description", "expression"];
  const text = value => value === null || value === undefined ? "" : String(value);
  function convert(attribute, value) {
    if (attribute === "nullable") {
      if (value === "") return null;
      if (value === "true") return true;
      if (value === "false") return false;
      throw new Error("Invalid nullability.");
    }
    if (attribute === "ordinal_position") {
      if (!/^\d+$/.test(value) || Number(value) > 2147483647)
        throw new Error("Enter a valid nonnegative field position.");
      return Number(value);
    }
    if (attribute === "technical_key") {
      if (!value.trim()) throw new Error("Technical names cannot be blank.");
      return value;
    }
    return value === "" ? null : value;
  }
  // Compare rendered control values, not normalized original strings. Unchanged
  // controls never rewrite an original null, empty string or newline convention.
  function buildDraft(original, baseline, current) {
    const draft = {expected_revision: original.object.revision, field_edits: []};
    if (baseline.name !== current.name)
      draft.technical_key = convert("technical_key", current.name);
    for (const field of original.fields) {
      const before = baseline.fields[field.id], after = current.fields[field.id];
      const changes = {};
      for (const attr of ATTRS) {
        if (before[attr] !== after[attr]) {
          const value = convert(attr, after[attr]);
          if (value !== field[attr]) changes[attr] = value;
        }
      }
      if (Object.keys(changes).length)
        draft.field_edits.push({field_id: field.id, expected_revision: field.revision, changes});
    }
    return draft;
  }
  function diffRows(plan) {
    const rows = [];
    function add(label, before, after, attributes) {
      for (const attr of attributes) {
        if (before[attr] !== after[attr])
          rows.push([label + " / " + attr, before[attr], after[attr]]);
      }
    }
    add("Table " + plan.object.before.technical_key, plan.object.before,
        plan.object.after, ["technical_key"]);
    for (const item of plan.fields)
      add("Field " + item.before.technical_key, item.before, item.after, ATTRS);
    return rows;
  }
  const display = value => value === null ? "(unknown / null)" :
    value === "" ? "(empty string)" : String(value);
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {buildDraft, diffRows, convert, display};
  }
  if (typeof document === "undefined") return;
  const root = document.getElementById("qb13-authoring");
  if (!root) return;
  const byId = id => document.getElementById(id);
  const original = JSON.parse(byId("qb13-original").textContent);
  const fieldset = byId("qb13-edit-fields"), name = byId("qb13-table-name");
  const previewButton = byId("qb13-preview"), save = byId("qb13-save"),
        discard = byId("qb13-discard"), reload = byId("qb13-reload"),
        status = byId("qb13-edit-status"), diff = byId("qb13-diff"),
        tbody = byId("qb13-diff-rows");
  const controls = new Map();
  for (const group of root.querySelectorAll("[data-field-id]")) {
    controls.set(group.dataset.fieldId,
      new Map(Array.from(group.querySelectorAll("[data-attribute]"),
        el => [el.dataset.attribute, el])));
  }
  function resetValues() {
    name.value = original.object.technical_key;
    for (const field of original.fields)
      for (const attr of ATTRS) controls.get(field.id).get(attr).value = text(field[attr]);
  }
  function readValues() {
    return {name: name.value, fields: Object.fromEntries(
      Array.from(controls, ([id, entries]) => [id, Object.fromEntries(
        Array.from(entries, ([attr, el]) => [attr, el.value]))]))};
  }
  resetValues();
  const baseline = readValues();
  let ready = false, busy = false, committed = false, dirty = false;
  let csrf = null, reviewed = null;
  function refresh() {
    dirty = !committed && JSON.stringify(readValues()) !== JSON.stringify(baseline);
    fieldset.disabled = !ready || busy || committed;
    previewButton.disabled = !ready || busy || committed || !dirty;
    discard.disabled = !ready || busy || committed || !dirty;
    save.disabled = !ready || busy || committed || !reviewed;
  }
  function message(value) { status.textContent = value; }
  function invalidate() {
    reviewed = null;
    diff.hidden = true;
    tbody.replaceChildren();
  }
  function errorMessage(response) {
    if (response === 401 || response === 403) return "Access changed. Reload and sign in again.";
    if (response === 409) return "Metadata changed or conflicts with another record. Your draft is retained. Reload and review before trying again.";
    if (response === 400 || response === 415) return "Invalid metadata. Review the draft values.";
    return "Request failed. Your draft is retained.";
  }
  async function request(url, body) {
    const resolved = new URL(url, window.location.href);
    if (resolved.origin !== window.location.origin) throw new Error("Invalid route.");
    const options = {credentials:"same-origin", cache:"no-store", redirect:"error"};
    if (body !== undefined) Object.assign(options, {
      method:"POST", headers:{"Content-Type":"application/json", "X-CSRF-Token":csrf},
      body:JSON.stringify(body)
    });
    const response = await fetch(resolved.href, options);
    if (!response.ok) throw new Error(errorMessage(response.status));
    return response.json();
  }
  root.addEventListener("input", () => {
    invalidate();
    refresh();
    message(dirty ? "Unsaved draft. Preview before saving." : "No unsaved changes.");
  });
  discard.addEventListener("click", () => {
    if (!window.confirm("Discard the unsaved metadata draft?")) return;
    resetValues();
    invalidate();
    refresh();
    message("Draft discarded. Stored metadata is unchanged.");
  });
  previewButton.addEventListener("click", async () => {
    if (busy || !ready) return;
    invalidate();
    try {
      const draft = buildDraft(original, baseline, readValues());
      busy = true; refresh(); message("Validating changes…");
      const result = await request(root.dataset.previewUrl, draft);
      const rows = diffRows(result.plan);
      if (!rows.length) { message("No effective changes to save."); return; }
      for (const values of rows) {
        const tr = document.createElement("tr");
        for (const value of values) {
          const td = document.createElement("td");
          td.textContent = display(value); tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
      reviewed = {draft, digest:result.preview_digest};
      diff.hidden = false;
      message("Preview validated. Review the before and after values, then save.");
      byId("qb13-diff-title").focus();
    } catch (error) {
      invalidate();
      message(error.message || "Preview failed.");
    } finally { busy = false; refresh(); }
  });
  save.addEventListener("click", async () => {
    if (!reviewed || busy || !ready) return;
    const accepted = reviewed;
    try {
      const current = buildDraft(original, baseline, readValues());
      if (JSON.stringify(current) !== JSON.stringify(accepted.draft)) {
        invalidate(); message("Draft changed. Preview again."); return;
      }
      busy = true; refresh(); message("Saving reviewed changes…");
      const result = await request(root.dataset.commitUrl, {
        ...accepted.draft, preview_digest:accepted.digest
      });
      committed = true;
      invalidate();
      reload.hidden = false;
      message("Saved: " + (result.object_changed ? "table renamed; " : "") +
              result.changed_fields + " field(s) updated. Reload to see current revisions.");
    } catch (error) {
      invalidate();
      reload.hidden = false;
      message((error.message || "Save failed.") +
              " If the response was interrupted, reload to verify whether the save completed.");
    } finally { busy = false; refresh(); }
  });
  reload.addEventListener("click", () => window.location.reload());
  window.addEventListener("beforeunload", event => {
    if (dirty || busy) { event.preventDefault(); event.returnValue = ""; }
  });
  refresh();
  request(root.dataset.sessionUrl).then(result => {
    if (result.can_write !== true || typeof result.csrf_token !== "string")
      throw new Error("Editing is not permitted.");
    csrf = result.csrf_token; ready = true; message("No unsaved changes.");
  }).catch(error => message(error.message || "Editor unavailable.")).finally(refresh);
})();
