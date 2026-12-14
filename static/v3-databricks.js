/* Direct projection draft. The server owns the validation and transaction. */
(function () {
  "use strict";
  const root = document.getElementById("qb14-projection");
  if (!root) return;
  const el = id => document.getElementById(id);
  const rows = Array.from(root.querySelectorAll("[data-field-id]"));
  const inputs = el("qb14-inputs"), namespace = el("qb14-namespace"),
        name = el("qb14-name"), kind = el("qb14-kind"), filter = el("qb14-filter"),
        preview = el("qb14-preview"), save = el("qb14-save"), discard = el("qb14-discard"),
        status = el("qb14-status"), review = el("qb14-review"), tbody = el("qb14-review-rows");
  let csrf = null, busy = false, dirty = false, reviewed = null, finished = false;
  const checked = row => row.querySelector("[data-select]");
  const alias = row => row.querySelector("[data-alias]");
  function refresh() {
    inputs.disabled = !csrf || busy || finished;
    for (const row of rows) alias(row).disabled = !checked(row).checked;
    const count = rows.filter(row => checked(row).checked).length;
    el("qb14-count").textContent = count + " selected";
    preview.disabled = !csrf || busy || finished || !count;
    save.disabled = !csrf || busy || finished || !reviewed;
    discard.disabled = !csrf || busy || finished || !dirty;
  }
  function invalidate(message = "Unsaved draft. Preview before saving.") {
    reviewed = null;
    review.hidden = true;
    tbody.replaceChildren();
    dirty = true;
    status.textContent = message;
    refresh();
  }
  function read() {
    if (!namespace.value || !name.value.trim()) throw new Error("Choose a target namespace and enter a technical name.");
    const selections = rows.filter(row => checked(row).checked).map(row => ({
      source_field_id: row.dataset.fieldId, expected_revision: Number(row.dataset.revision),
      technical_key: alias(row).value
    }));
    if (!selections.length || selections.some(s => !s.technical_key.trim()))
      throw new Error("Select fields and enter their destination names.");
    if (new Set(selections.map(s => s.technical_key)).size !== selections.length)
      throw new Error("Destination names must be unique.");
    return {namespace_id: namespace.value, technical_key: name.value, kind: kind.value,
      source_object_id: root.dataset.sourceId, expected_source_revision: Number(root.dataset.sourceRevision), selections};
  }
  function route(url) {
    const target = new URL(url, location.href);
    if (target.origin !== location.origin) throw new Error("Invalid route.");
    return target;
  }
  async function request(url, body) {
    const options = {credentials:"same-origin", cache:"no-store", redirect:"error"};
    if (body !== undefined) Object.assign(options, {method:"POST",
      headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(body)});
    const response = await fetch(route(url), options);
    if (!response.ok) {
      if ([401,403].includes(response.status)) throw new Error("Access denied. Reload and sign in again.");
      if (response.status === 409) throw new Error("Metadata changed or conflicts. Reload and review the draft.");
      if (response.status === 400) throw new Error("Invalid mapping definition.");
      throw new Error("Request failed.");
    }
    return response.json();
  }
  root.addEventListener("input", event => {
    if (event.target === filter) {
      for (const row of rows) row.hidden = !row.dataset.name.toLowerCase().includes(filter.value.toLowerCase());
      return;
    }
    invalidate();
  });
  root.addEventListener("change", event => {if (event.target !== filter) invalidate();});
  function selectVisible(value) {
    for (const row of rows) if (!row.hidden) checked(row).checked = value;
    invalidate();
  }
  el("qb14-select").addEventListener("click", () => selectVisible(true));
  el("qb14-clear").addEventListener("click", () => selectVisible(false));
  discard.addEventListener("click", () => {
    if (!window.confirm("Discard this unsaved projection?")) return;
    namespace.value = ""; name.value = ""; kind.value = "table"; filter.value = "";
    for (const row of rows) {checked(row).checked = false; alias(row).value = row.dataset.name; row.hidden = false;}
    invalidate("Draft discarded. Stored metadata is unchanged.");
    dirty = false; refresh();
  });
  preview.addEventListener("click", async () => {
    if (!csrf || busy) return;
    invalidate();
    try {
      const draft = read();
      busy = true; refresh(); status.textContent = "Validating mappings…";
      const result = await request(root.dataset.previewUrl, draft);
      for (const field of result.plan.fields) {
        const tr = document.createElement("tr");
        for (const value of [field.source.technical_key,field.destination.technical_key,
          field.destination.data_type,field.destination.nullable === null ? "Unknown" : field.destination.nullable ? "Yes" : "No"]) {
          const td = document.createElement("td"); td.textContent = value === null ? "Unknown" : String(value); tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
      const target = result.plan.target_namespace;
      el("qb14-review-target").textContent = target.catalog + "." + target.schema_name + " / " + result.plan.target.technical_key;
      reviewed = {draft,digest:result.preview_digest};
      review.hidden = false; status.textContent = "Validated. Review and save.";
      el("qb14-review-title").focus();
    } catch(error) {invalidate(error.message || "Preview failed.");}
    finally {busy = false; refresh();}
  });
  save.addEventListener("click", async () => {
    if (!reviewed || busy) return;
    try {
      if (JSON.stringify(read()) !== JSON.stringify(reviewed.draft)) {invalidate(); return;}
      busy = true; refresh(); status.textContent = "Saving projection…";
      const result = await request(root.dataset.commitUrl, {...reviewed.draft,preview_digest:reviewed.digest});
      const next = route(root.dataset.screenUrl); next.searchParams.set("object",result.object.id);
      finished = true; dirty = false; status.textContent = "Saved. Opening stored lineage.";
      location.assign(next.href);
    } catch(error) {invalidate((error.message || "Save failed.") + " If interrupted, verify stored metadata before retrying.");}
    finally {busy = false; refresh();}
  });
  window.addEventListener("beforeunload", event => {
    if (!finished && (dirty || busy)) {event.preventDefault(); event.returnValue = "";}
  });
  refresh();
  request(root.dataset.sessionUrl).then(result => {
    if (result.can_write !== true || typeof result.csrf_token !== "string") throw new Error("Editing is not permitted.");
    csrf = result.csrf_token; status.textContent = "Choose the target and fields.";
  }).catch(error => {status.textContent = error.message;}).finally(refresh);
})();
