/* Create metadata only. All permissions, conflicts and writes validated server-side. */
(function () {
  "use strict";
  function payload(namespace, name, kind, rows) {
    if (!namespace || !name.trim() || !["table", "view"].includes(kind))
      throw new Error("Choose a namespace and enter a technical name.");
    if (rows.length > 100) throw new Error("Maximum 100 fields in this form.");
    const seen = new Set();
    const fields = rows.map((row, index) => {
      if (!row.technical_key.trim()) throw new Error("Field names cannot be blank.");
      if (seen.has(row.technical_key)) throw new Error("Duplicate field name: " + row.technical_key);
      seen.add(row.technical_key);
      if (!["", "true", "false"].includes(row.nullable)) throw new Error("Invalid nullability.");
      return {technical_key:row.technical_key, display_name:row.display_name || null,
              data_type:row.data_type || null, description:row.description || null,
              nullable:row.nullable === "" ? null : row.nullable === "true",
              ordinal_position:index+1};
    });
    return {namespace_id:namespace, technical_key:name, kind, fields};
  }
  if (typeof module !== "undefined" && module.exports) module.exports = {payload};
  if (typeof document === "undefined") return;
  const root = document.getElementById("qb13-create");
  if (!root) return;
  const el = id => document.getElementById(id);
  const form = el("qb13-create-form"), inputs = el("qb13-create-inputs"),
        rows = el("qb13-create-fields"), review = el("qb13-create-review"),
        save = el("qb13-create-save"), add = el("qb13-add-field"),
        status = el("qb13-create-status"), preview = el("qb13-create-preview"),
        namespace = el("qb13-create-namespace");
  let csrf = null, busy = false, dirty = false, reviewed = null, finished = false;
  function refresh() {
    inputs.disabled = !csrf || busy || finished;
    review.disabled = !csrf || busy || finished;
    save.disabled = !csrf || busy || finished || !reviewed;
    add.disabled = rows.children.length >= 100;
  }
  function invalidate() {
    reviewed = null;
    preview.hidden = true;
    el("qb13-create-preview-rows").replaceChildren();
    dirty = true;
    status.textContent = "Unsaved definition. Review before creating.";
    refresh();
  }
  function read() {
    return payload(namespace.value, el("qb13-create-name").value, el("qb13-create-kind").value,
      Array.from(rows.children, field => Object.fromEntries(
        Array.from(field.querySelectorAll("[data-attr]"), c => [c.dataset.attr,c.value]))));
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
      if (response.status === 409) throw new Error("Conflicting object or field name, or invalid source scope.");
      if (response.status === 400) throw new Error("Invalid metadata definition.");
      throw new Error("Request failed.");
    }
    return response.json();
  }
  function addField() {
    if (rows.children.length >= 100) return;
    const node = el("qb13-new-field-template").content.cloneNode(true);
    const field = node.firstElementChild;
    field.querySelector("[data-remove]").addEventListener("click", () => {field.remove(); invalidate();});
    rows.appendChild(node);
    invalidate();
    field.querySelector("input").focus();
  }
  add.addEventListener("click", addField);
  form.addEventListener("input", invalidate);
  form.addEventListener("change", invalidate);
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (!csrf || busy || finished) return;
    try {
      invalidate();
      const draft = read();
      el("qb13-create-summary").textContent =
        namespace.selectedOptions[0].textContent.trim() + " — " + draft.kind + " " + draft.technical_key;
      for (const f of draft.fields) {
        const tr = document.createElement("tr");
        for (const value of [f.ordinal_position,f.technical_key,f.display_name,f.data_type,
                             f.nullable === null ? "Unknown" : f.nullable ? "Yes" : "No",f.description]) {
          const td = document.createElement("td");
          td.textContent = value === null ? "—" : String(value);
          tr.appendChild(td);
        }
        el("qb13-create-preview-rows").appendChild(tr);
      }
      reviewed = draft; preview.hidden = false;
      status.textContent = "Review the definition before creating. Server validation occurs on Create.";
      el("qb13-create-preview-title").focus();
    } catch (error) {status.textContent = error.message;}
    refresh();
  });
  save.addEventListener("click", async () => {
    if (!reviewed || busy || finished) return;
    try {
      const current = read();
      if (JSON.stringify(current) !== JSON.stringify(reviewed)) {
        invalidate(); return;
      }
      busy = true; refresh(); status.textContent = "Creating metadata…";
      const result = await request(root.dataset.createUrl, reviewed);
      const next = route(root.dataset.screenUrl);
      next.searchParams.set("object", result.object.id);
      next.searchParams.set("namespace", result.object.namespace_id);
      finished = true; dirty = false;
      status.textContent = "Created. Opening stored metadata.";
      location.assign(next.href);
    } catch (error) {
      invalidate();
      status.textContent = error.message + " Review again before retrying. If interrupted, check whether the object already exists.";
    } finally {busy = false; refresh();}
  });
  window.addEventListener("beforeunload", event => {
    if (!finished && (dirty || busy)) {event.preventDefault(); event.returnValue = "";}
  });
  refresh();
  request(root.dataset.sessionUrl).then(result => {
    if (result.can_write !== true || typeof result.csrf_token !== "string") throw new Error("Editing is not permitted.");
    csrf = result.csrf_token; status.textContent = "Enter the new metadata definition.";
  }).catch(error => {status.textContent = error.message;}).finally(refresh);
})();
