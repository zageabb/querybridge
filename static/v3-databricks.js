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
  const calculated = el("qb14-calculated-fields"), addCalculated = el("qb14-add-calculated");
  const sourceById = new Map(rows.map(row => [row.dataset.fieldId, row]));
  const isChain = root.dataset.upstreamLayer === "warehouse";
  const isMulti = root.dataset.multiMode === "yes";
  const upstreamObjects = Array.from(root.querySelectorAll("#qb14-multi-objects [data-object-id]"), node =>
    ({object_id:node.dataset.objectId,layer:node.dataset.objectLayer,expected_revision:Number(node.dataset.objectRevision)}));
  let csrf = null, busy = false, dirty = false, reviewed = null, finished = false;
  const checked = row => row.querySelector("[data-select]");
  const alias = row => row.querySelector("[data-alias]");
  function refresh() {
    inputs.disabled = !csrf || busy || finished;
    for (const row of rows) alias(row).disabled = !checked(row).checked;
    const count = rows.filter(row => checked(row).checked).length;
    el("qb14-count").textContent = count + " selected";
    const derivedCount = calculated.children.length;
    addCalculated.disabled = derivedCount >= 100 || count + derivedCount >= 1000;
    preview.disabled = !csrf || busy || finished || !(count + derivedCount);
    for (const card of calculated.children) {
      const children = Array.from(card.querySelector("[data-derived-inputs]").children);
      card.querySelector("[data-add-input]").disabled = children.length >= 64;
      children.forEach((child, index) => {
        child.querySelector("[data-up]").disabled = index === 0;
        child.querySelector("[data-down]").disabled = index === children.length - 1;
      });
    }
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
    const base = {namespace_id: namespace.value, technical_key: name.value, kind: kind.value,
      source_object_id: root.dataset.sourceId, expected_source_revision: Number(root.dataset.sourceRevision)};
    const derived = Array.from(calculated.children, card => {
      const get = selector => card.querySelector(selector).value;
      const technical_key = get("[data-derived-name]"), data_type = get("[data-derived-type]"),
            expression = get("[data-derived-expression]"), nullable = get("[data-derived-nullable]");
      if (![technical_key,data_type,expression].every(value => value.trim()))
        throw new Error("Enter calculated field name, result type and expression.");
      const ids = Array.from(card.querySelectorAll("[data-input-field]"), input => input.value);
      if (!ids.length || ids.some(id => !sourceById.has(id)) || new Set(ids).size !== ids.length)
        throw new Error("Choose distinct source inputs for each calculated field.");
      return {kind:"derived", technical_key, data_type, expression,
        nullable:nullable === "" ? null : nullable === "true",
        inputs:ids.map(id => ({source_field_id:id,expected_revision:Number(sourceById.get(id).dataset.revision)}))};
    });
    const names = [...selections, ...derived].map(item => item.technical_key);
    if (!names.length || names.some(value => !value.trim()))
      throw new Error("Select fields and enter their destination names.");
    if (new Set(names).size !== names.length) throw new Error("Destination names must be unique.");
    if (names.length > 1000) throw new Error("Maximum 1,000 destination fields.");
    if (!derived.length && !isChain && !isMulti) return {...base,selections};
    const mappings = selections.map(({technical_key, ...input}) => ({kind:"direct",technical_key,inputs:[input]}));
    if (isMulti) {
      const {source_object_id, expected_source_revision, ...target} = base;
      const all = [...mappings,...derived];
      const used = new Set(all.flatMap(item => item.inputs.map(input => sourceById.get(input.source_field_id).dataset.objectId)));
      if (upstreamObjects.some(obj => !used.has(obj.object_id))) throw new Error("Every declared upstream object must contribute a field.");
      return {...target,upstream_objects:upstreamObjects,mappings:all};
    }
    if (isChain) {
      const {source_object_id, expected_source_revision, ...target} = base;
      return {...target,upstream_object_id:source_object_id,expected_upstream_revision:expected_source_revision,mappings:[...mappings,...derived]};
    }
    return {...base,mappings:[...mappings,...derived]};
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
      for (const row of rows) row.hidden = !row.dataset.qualifiedName.toLowerCase().includes(filter.value.toLowerCase());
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
  function addInput(card) {
    const container = card.querySelector("[data-derived-inputs]");
    if (container.children.length >= 64) return;
    const node = el("qb14-input-template").content.cloneNode(true);
    const row = node.firstElementChild;
    row.querySelector("[data-remove-input]").addEventListener("click", () => {row.remove(); invalidate();});
    row.querySelector("[data-up]").addEventListener("click", () => {
      if (row.previousElementSibling) container.insertBefore(row, row.previousElementSibling);
      invalidate();
      row.querySelector("[data-input-field]").focus();
    });
    row.querySelector("[data-down]").addEventListener("click", () => {
      if (row.nextElementSibling) container.insertBefore(row.nextElementSibling, row);
      invalidate();
      row.querySelector("[data-input-field]").focus();
    });
    container.appendChild(node);
    invalidate();
    row.querySelector("[data-input-field]").focus();
  }
  addCalculated.addEventListener("click", () => {
    if (addCalculated.disabled) return;
    const node = el("qb14-calculated-template").content.cloneNode(true);
    const card = node.firstElementChild;
    card.querySelector("[data-remove-derived]").addEventListener("click", () => {card.remove(); invalidate();});
    card.querySelector("[data-add-input]").addEventListener("click", () => addInput(card));
    calculated.appendChild(node);
    addInput(card);
    card.querySelector("[data-derived-name]").focus();
  });
  discard.addEventListener("click", () => {
    if (!window.confirm("Discard this unsaved projection?")) return;
    namespace.value = ""; name.value = ""; kind.value = "table"; filter.value = "";
    for (const row of rows) {checked(row).checked = false; alias(row).value = row.dataset.name; row.hidden = false;}
    calculated.replaceChildren();
    invalidate("Draft discarded. Stored metadata is unchanged.");
    dirty = false; refresh();
  });
  preview.addEventListener("click", async () => {
    if (!csrf || busy) return;
    invalidate();
    try {
      const draft = read();
      busy = true; refresh(); status.textContent = "Validating mappings…";
      const mixed = Object.hasOwn(draft, "mappings");
      const result = await request(isMulti ? root.dataset.multiPreviewUrl : isChain ? root.dataset.chainPreviewUrl : mixed ? root.dataset.derivedPreviewUrl : root.dataset.previewUrl, draft);
      for (const field of result.plan.fields) {
        const tr = document.createElement("tr");
        const sourceNames = (field.inputs || [field.source]).map(input => isMulti ? sourceById.get(input.id).dataset.qualifiedName : input.technical_key).join(" → ");
        for (const value of [sourceNames,field.destination.technical_key,
          field.destination.data_type,field.destination.nullable === null ? "Unknown" : field.destination.nullable ? "Yes" : "No",
          field.kind === "derived" ? "Calculated (documentation only): " + field.destination.expression : "Direct"]) {
          const td = document.createElement("td"); td.textContent = value === null ? "Unknown" : String(value); tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
      const target = result.plan.target_namespace;
      el("qb14-review-target").textContent = target.catalog + "." + target.schema_name + " / " + result.plan.target.technical_key;
      reviewed = {draft,digest:result.preview_digest,mixed};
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
      const result = await request(isMulti ? root.dataset.multiCommitUrl : isChain ? root.dataset.chainCommitUrl : reviewed.mixed ? root.dataset.derivedCommitUrl : root.dataset.commitUrl, {...reviewed.draft,preview_digest:reviewed.digest});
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
