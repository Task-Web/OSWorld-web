"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const cash = (n) => "HK$" + Number(n).toLocaleString("en-HK");
const time = (n) =>
  n === null || n === undefined
    ? "—"
    : `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
const mins = (s) => {
  const [h, m] = s.split(":").map(Number);
  return h * 60 + m;
};
const pill = (s, cls = s) =>
  `<span class="pill ${esc(cls)}">${esc(s.replaceAll("_", " "))}</span>`;
let state,
  draft,
  tab = "plan",
  dirty = false,
  busy = false,
  selectedTable = null;
function notify(text, error = false) {
  $("#notice").textContent = text;
  $("#notice").className = error ? "error" : "";
  if (error && $("#dialog").open) $("#dialog-error").textContent = text;
}
function download(name, text, type = "application/json") {
  const u = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
async function api(action, payload = {}) {
  // getRandomValues also works on private HTTP origins; randomUUID requires HTTPS.
  const requestId = Array.from(
    crypto.getRandomValues(new Uint8Array(16)),
    (b) => b.toString(16).padStart(2, "0"),
  ).join("");
  const r = await fetch("/api/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, payload, request_id: requestId }),
  });
  const v = await r.json();
  if (!r.ok) throw Error(v.error);
  return v;
}
async function action(kind, payload = {}, after) {
  if (dirty && kind.startsWith("gallery_") && kind !== "gallery_save") {
    notify(
      "Save or discard the gallery draft before committing instructions.",
      true,
    );
    return false;
  }
  if (busy) {
    notify("Wait for the current request to finish.", true);
    return false;
  }
  if (kind === "sync_native" && dirty) {
    notify("Save your current changes before syncing native records.", true);
    return false;
  }
  busy = true;
  $("#content").inert = true;
  try {
    const prior = state.contracting?.service_status || {};
    const r = await api(kind, payload);
    dirty = false;
    await refresh(true);
    const scopes = Object.entries(state.contracting?.service_status || {});
    const changes = scopes
      .filter(([category, scope]) => prior[category]?.current && !scope.current)
      .map(([category]) => category);
    const upstream = scopes
      .filter(([category, scope]) => prior[category]?.upstream_ready && scope.current && !scope.upstream_ready)
      .map(([category]) => category);
    const result = ["Saved · " + kind.replaceAll("_", " ")];
    if (changes.length) result.push("Contract amendment needed: " + changes.join(", "));
    if (upstream.length) result.push("Awaiting upstream contract: " + upstream.join(", "));
    notify(result.join(" · "));
    if (after) after(r);
    return true;
  } catch (e) {
    notify(e.message, true);
    return false;
  } finally {
    busy = false;
    $("#content").inert = false;
  }
}
function heading(kicker, title, lead) {
  return `<div class="section-heading"><div><p class="eyebrow">${kicker}</p><h2>${title}</h2></div><p class="lead">${lead}</p></div>`;
}
let modalSubmitting = false;
function modal(title, body, label, callback) {
  if (busy || $("#dialog").open) return;
  $("#dialog-title").textContent = title;
  $("#dialog-body").innerHTML = body;
  $("#dialog-submit").textContent = label;
  $("#dialog-error").textContent = "";
  $("#dialog").showModal();
  $("#dialog-form").onsubmit = async (e) => {
    e.preventDefault();
    if (modalSubmitting || busy) return;
    modalSubmitting = true;
    $("#dialog-error").textContent = "";
    const controls = $$(
      "#dialog-form button, #dialog-form input, #dialog-form textarea, #dialog-form select",
    );
    const disabled = controls.map((control) => control.disabled);
    controls.forEach((control) => {
      control.disabled = true;
    });
    $("#dialog-form").setAttribute("aria-busy", "true");
    try {
      if ((await callback()) === true) $("#dialog").close();
    } catch (error) {
      notify(error.message, true);
    } finally {
      controls.forEach((control, i) => {
        control.disabled = disabled[i];
      });
      $("#dialog-form").removeAttribute("aria-busy");
      modalSubmitting = false;
    }
  };
}
$("#dialog-cancel").onclick = () => {
  if (!modalSubmitting) $("#dialog").close();
};
$("#dialog").oncancel = (e) => {
  if (modalSubmitting) e.preventDefault();
};
const currentService = (cat) =>
  state.services.find((b) => b.category === cat && b.status === "confirmed");
const offer = (id) => state.offers.find((o) => o.id === id);
function refreshProductionStatus() {
  const office = state.production;
  $("#production-status").hidden = !office;
  if (!office) return;
  const categories = Object.keys(office.current);
  const issued = categories.filter((category) =>
    office.orders.some(
      (order) =>
        order.category === category &&
        order.subject.offer_id === currentService(category)?.offer_id &&
        order.subject.venue_id === state.plan.venue_id,
    ),
  ).length;
  const released = categories.filter(
    (category) => office.current[category],
  ).length;
  const count = `${issued}/${categories.length} production instructions issued · ${released}/${categories.length} final releases current`;
  if ($("#production-count").textContent !== count)
    $("#production-count").textContent = count;
  $("#production-deadline").textContent = state.frozen
    ? "Paused · records sealed."
    : `Family confirmations: ${office.family_response.status.replaceAll("_", " ")}`;
  $("#production-status").dataset.urgent = "false";
}
$("#production-status-open").onclick = () =>
  $("[data-tab='production']").click();
const dock = (cat) =>
  state.docks.find((d) => d.category === cat && d.status === "confirmed");
const modified = () => {
  dirty = true;
};
function savePlan() {
  action("save_plan", {
    venue_id: draft.venue_id,
    timeline: draft.timeline,
    floral_style: draft.floral_style,
    positions: draft.tables,
    evidence: draft.evidence,
    handoff: draft.handoff,
  });
}

function plan() {
  $("#content").innerHTML =
    heading(
      "WORKING DECISIONS",
      "The details, coming together.",
      "Use LibreWeddingPlanner for guests, requests and table assignments. Sync those records here once they are saved; this workbook adds the event decisions, physical layout and supplier commitments.",
    ) +
    `<div class="row"><button class="primary" id="sync-native" ${state.native_available ? "" : "disabled"}>Sync from LibreWeddingPlanner</button><a href="${esc(state.planner_url)}" target="_blank" rel="noopener">Open guest & table editor ↗</a></div>${!state.native_available ? '<p class="note warning">Native connection is not configured. The operator must connect the existing planner before a complete run.</p>' : ""}<div class="facts"><div><strong>${draft.guest_ids.length}</strong><span>imported guests</span></div><div><strong>${draft.table_count}</strong><span>native tables</span></div><div><strong>${draft.accessible_count}</strong><span>accessible places requested</span></div></div><div class="card"><h3>Event decisions</h3><div class="fields"><label>Venue<select id="venue"><option value="">Select venue</option>${state.venues.map((v) => `<option value="${v.id}" ${draft.venue_id === v.id ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select></label><label>Floral brief<select id="floral"><option value="">Select floral brief</option><option value="low-fragrance" ${draft.floral_style === "low-fragrance" ? "selected" : ""}>Low-fragrance seasonal flowers</option><option value="lilies" ${draft.floral_style === "lilies" ? "selected" : ""}>Lily statement arrangement</option></select></label></div><div class="fields">${Object.entries(
      draft.timeline,
    )
      .map(
        ([k, v]) =>
          `<label>${esc(k)}<input type="time" data-time="${k}" value="${time(v)}"></label>`,
      )
      .join(
        "",
      )}</div><p>Current course service: ${Object.entries(draft.course_times).map(([k, v]) => `${esc(k)} ${time(v)}`).join(" · ")}</p><p>Imported meals: ${draft.meals.standard} standard · ${draft.meals.vegetarian} vegetarian · ${draft.meals.nut_free} nut-free requests.</p><p class="muted">Nut-free is a dietary requirement within the meal totals. Update guest details in LibreWeddingPlanner, then sync.</p></div><div class="save-row"><button class="primary" id="save-plan">Save event decisions</button></div><div class="card"><h3>Decision notes & source references</h3><button id="record-note">Record a decision</button>${draft.evidence.map((n) => `<div class="source-note"><span class="tag">${esc((state.sources || []).find((s) => s.id === n.source_id)?.title || n.source_id)}</span><p>${esc(n.note)}</p></div>`).join("") || "<p>No decision notes recorded yet.</p>"}</div>`;
  $("#record-note").onclick = () => modal("Decision note", '<label>Source filename or message subject<input id="note-source" required></label><label>Decision<textarea id="note-text" required maxlength="2000"></textarea></label>', "Save decision", () => action("save_plan", {evidence: [...draft.evidence, {source_id: $("#note-source").value, note: $("#note-text").value}]}));
  $("#sync-native").onclick = () => action("sync_native");
  $("#venue").onchange = (e) => {
    draft.venue_id = e.target.value || null;
    modified();
  };
  $("#floral").onchange = (e) => {
    draft.floral_style = e.target.value;
    modified();
  };
  $$("[data-time]").forEach(
    (e) =>
      (e.onchange = () => {
        draft.timeline[e.dataset.time] = mins(e.value);
        modified();
      }),
  );
  $("#save-plan").onclick = savePlan;
}

function facilityTerms(venue) {
  return venue.facility_scopes.length
    ? "Building facilities require separate reservations."
    : "This venue has no reservable freight, kitchen or coach facilities for this event.";
}
function supplierTerms(o) {
  if (o.category === "venue") {
    const v = state.venues.find((v) => v.id === o.venue);
    return `${v.width} × ${v.height} m · access ${time(v.access)} · clear by ${time(v.close)} · ${v.flame ? "flame permitted" : "electric kitchen only"}. ${facilityTerms(v)}`;
  }
  if (o.category === "photography")
    return `Coverage ${time(o.start)}–${time(o.end)}`;
  if (o.category === "transport")
    return `${o.capacity} seats · ${o.accessible} accessible places · departure ${time(o.depart)}`;
  return `Arrival from ${time(o.first_arrival)} · installation ${o.setup} minutes after lift${o.category === "florist" ? ` · ${o.low_fragrance ? "low-fragrance" : "lily arrangement"}` : o.category === "catering" ? ` · ${o.flame ? "requires flame permission" : "electric kitchen"}` : ""}`;
}
function contractStatus(category) {
  const status = state.contracting.service_status[category];
  if (!status.booking_id) return "";
  return `<div class="note">${pill(status.upstream_ready ? "confirmed" : status.current ? "upstream pending" : "amendment needed", status.upstream_ready ? "confirmed" : "bad")}
    <p>Capacity reserved · ${esc(status.booking_id)}</p>
    ${[...status.issues, ...(status.upstream_issues || [])].map((issue) => `<p>${esc(issue.message)}</p>`).join("")}
    <details><summary>Fields covered by this confirmation</summary><p>${esc(status.scope_fields.map((field) => field.replaceAll("_", " ")).join(", "))}</p></details></div>`;
}
const sessionTime = (seconds) => {
  const total = Math.ceil(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
};
const countdown = (expires) =>
  `<span data-expires="${Number(expires)}">${Math.max(0, Math.ceil(expires - state.elapsed))}</span>`;
function updateCountdowns() {
  $$("[data-expires]").forEach((node) => {
    const text = String(
      Math.max(0, Math.ceil(Number(node.dataset.expires) - state.elapsed)),
    );
    if (node.textContent !== text) node.textContent = text;
  });
}

function contractControls(o) {
  const c = state.contracting;
  const b = currentService(o.category);
  const h = c.holds.find((h) => h.offer_id === o.id && h.status === "held");
  const rate = c.cancellation_rates[o.category];
  return `<p>Supplier response: ${c.quote_seconds[o.category]}s · quote valid for 75s.<br><a href="/documents/service-contracting.eml" target="_blank" rel="noopener">Contract terms</a>.</p>
    ${h ? `<div class="note">${esc(h.rate)} hold ${esc(h.id)} · ${countdown(h.expires)}s remaining <button data-service-release="${h.id}">Release hold</button></div>` : `<div class="row"><button data-service-hold="${o.id}" data-rate="stable" ${b?.offer_id === o.id && b.rate === "stable" ? "disabled" : ""}>Hold stable capacity</button><button data-service-hold="${o.id}" data-rate="cancellation" ${rate.availability !== "available" || b ? "disabled" : ""}>Hold cancellation capacity</button></div>`}
    <p>Cancellation rate: ${esc(rate.availability)}${rate.discount != null ? ` · ${cash(rate.discount)} net saving` : ""}${rate.closes ? ` · closes in ${countdown(rate.closes)}s` : ""}.</p>
    ${b?.offer_id === o.id ? `<p>${esc(b.rate)} · deposit ${cash(b.deposit)} · upstream ${esc(Object.values(b.parents).join(", ") || "none")}</p><button data-service-cancel="${b.id}">Cancel service / release capacity</button>` : ""}`;
}

function recoveryControls() {
  const r = state.recovery;
  if (!r) return "";
  return `<section class="card"><h3>Recovery resources</h3><p>Agency authority ${cash(r.authority)}, within the wedding budget. Two handover windows share one officer. Booked resources still obey all physical scheduling rules. COLD3 occupies one shared distribution board from 19:00 to 19:50, including collection. <a href="/documents/recovery-terms.eml" target="_blank" rel="noopener">Amendment limits and agency terms ↗</a></p><div class="cards">${Object.entries(
    r.packages,
  )
    .map(([key, p]) => {
      const booked = r.reservations.find(
        (x) => x.package === key && x.venue_id === state.plan.venue_id,
      );
      return `<article><h4>${esc(p.name)}</h4><p>${cash(p.price)} · ${esc(p.status)} · shift ${esc(p.shift)}</p><p>${esc(p.supply.id)} · ${esc(p.supply.description)}${p.supply.stage_occupation ? ` · stage approach occupied ${time(p.supply.stage_occupation[0])}–${time(p.supply.stage_occupation[1])}` : ""}${p.supply.expires_at ? ` · offer ends at business ${sessionTime(p.supply.expires_at)}` : " · stable dispatch"}</p>${booked ? `<p>${esc(booked.id)} · handover ${time(booked.window)}</p>` : `<label>Agency handover<select data-recovery-window="${key}"><option value="600">10:00–10:20</option><option value="630">10:30–10:50</option></select></label><button data-recovery="${key}" ${p.status === "available" ? "" : "disabled"}>Book recovery resource</button>`}</article>`;
    })
    .join(
      "",
    )}</div><h4>Final catering operations review</h4><p>Catering operations correspondence and review requests.</p><button id="final-catering-review" ${r.reviews.length ? "disabled" : ""}>Request final operations review</button><p>Hotel notice: ${esc(r.notices.hotel.status)} · Hotel loading acceptance: ${r.hotel_acceptance.current ? esc(r.hotel_acceptance.enquiry_id || "Not required") : "Pending"} · Kitchen work order: ${esc(r.notices.cold.status)}${r.notices.cold.ready_at ? ` · due ${sessionTime(r.notices.cold.ready_at)}` : ""}</p></section>`;
}

function workMethodControls() {
  const w = state.work_orders;
  return `<section class="card"><h3>Supplier work statements</h3><p>Material specifications, supplier correspondence and release records.</p><div class="cards">${Object.entries(
    w.methods,
  )
    .map(
      ([category, methods]) =>
        `<article><h4>${esc(category)}</h4><label>Method<select data-method="${category}">${Object.entries(
          methods,
        )
          .map(
            ([key, m]) =>
              `<option value="${key}" ${w.proposals[category]?.method === key ? "selected" : ""}>${esc(key)} · ${cash(m.fee)}</option>`,
          )
          .join("")}</select></label>${Object.entries(methods)
          .map(
            ([key, m]) =>
              `<p><strong>${esc(key)}</strong>: ${esc(m.description)}</p>`,
          )
          .join(
            "",
          )}<label>Supplier note<textarea data-method-note="${category}" placeholder="Describe the selected approach and any conditions to confirm"></textarea></label><p>${w.current[category] ? "Approved for current scope" : "Current method approval required"}</p>${w.material_issues[category].map((x) => `<p>${esc(x)}</p>`).join("")}<button data-method-review="${category}">Request supplier review</button><button data-material-remake="${category}" ${w.material_issues[category].length ? "" : "disabled"}>Authorize material remake · HK$500 plus method difference</button></article>`,
    )
    .join("")}</div></section>`;
}

function supportControls() {
  const c = state.support_change;
  if (!c) return "";
  return `<section class="card"><h3>Joint support variation</h3><p>${esc(c.status)}${c.certificate ? ` · ${esc(c.certificate.id)} · ${c.certificate.mounting_minutes} extra mounting minutes for site reinforcement` : ""}. <a href="/documents/support-terms.eml" target="_blank" rel="noopener">Supplier interface terms ↗</a></p>${
    c.certificate
      ? `<label>Certified remedy<select id="support-remedy">${Object.entries(
          c.options,
        )
          .map(
            ([key, option]) =>
              `<option value="${key}" ${c.option === key ? "selected" : ""}>${esc(key)} · ${cash(option.fee)}</option>`,
          )
          .join("")}</select></label>${Object.entries(c.options)
          .map(([key, o]) => `<p>${esc(key)}: ${esc(o.description)}</p>`)
          .join(
            "",
          )}<button id="support-select">Save remedy selection</button><div class="cards">${["av", "florist"].map((cat) => `<article><h4>${esc(cat)}</h4><p>${c.approvals[cat]?.length ? "Consented to current joint version" : "Current consent required"}</p><label>Coordination message<textarea data-support-message="${cat}"></textarea></label><button data-support-review="${cat}">Request joint-version review</button></article>`).join("")}</div><p>${c.current ? "Accepted current variation" : "Current variation not accepted"}</p><button id="support-accept" ${c.current ? "disabled" : ""}>Accept agreed variation</button>`
      : `<p>No fabricator certificate received. ${c.ready_at === null ? "" : `Expected at business ${sessionTime(c.ready_at)}.`}</p>`
  }</section>`;
}

function supportExport(c, table) {
  if (!c) return "";
  return `<h2>Joint support variation</h2>${table(
    ["Variation", "Scope", "Remedy", "Fee HKD", "Supplier approvals"],
    c.agreements.map((r) => [
      r.id,
      r.scope,
      r.option,
      r.fee,
      r.approval_ids.join("; "),
    ]),
  )}<h3>Joint variation consent</h3>${table(
    ["Review", "Category", "Scope", "Supplier statement"],
    c.reviews.map((r) => [r.id, r.category, r.scope, r.reply]),
  )}`;
}

function production() {
  const office = state.production;
  if (!office) {
    $("#content").innerHTML = heading(
      "PRODUCTION OFFICE",
      "Not required for this rehearsal.",
      "",
    );
    return;
  }
  const categories = Object.keys(office.current);
  $("#content").innerHTML =
    heading(
      "PRODUCTION OFFICE",
      "From reservation to readiness.",
      "Inspection commissions and supplier production instructions.",
    ) +
    supportControls() +
    recoveryControls() +
    workMethodControls() +
    `<p class="note"><a href="/documents/production-office.eml" target="_blank" rel="noopener">Read all terms ↗</a></p><div class="cards">${categories
      .map((category) => {
        const inspection = [...office.inspections]
          .reverse()
          .find((r) => r.category === category && r.current);
        const order = [...office.orders]
          .reverse()
          .find(
            (r) =>
              r.category === category &&
              r.subject.offer_id === currentService(category)?.offer_id &&
              r.subject.venue_id === state.plan.venue_id,
          );
        const regularOpen = !order && !office.rush_required[category];
        const pending = office.orders.some(
          (r) => r.category === category && r.status === "pending",
        );
        const slot = office.change_capacity[category];
        const writable = !state.frozen;
        const held = slot.status === "held" && slot.scope_current;
        const canSend = writable && !pending && (regularOpen || held);
        const capacity = regularOpen
          ? ""
          : `<p>Change desk: ${esc(slot.status.replaceAll("_", " "))}${slot.claim_by ? ` · release closes at ${sessionTime(slot.claim_by)}` : ""}${slot.expires_at ? ` · hold expires at ${sessionTime(slot.expires_at)}` : ""}.</p><div class="row"><button data-change-hold="${category}" ${writable && !pending && slot.status === "available" ? "" : "disabled"}>Hold change slot · 70 seconds</button>${slot.status === "held" ? `<button data-change-release="${category}">Release slot${slot.scope_current ? "" : " · scope changed"}</button>` : ""}</div>`;
        const change = office.variations[category];
        const variation = change.required
          ? `<p>Outside original flexible allowance · supplementary fee ${cash(change.fee)} · ${change.approved ? "current authorization recorded" : "authorization needed"}</p>${change.approved ? "" : `<button data-variation="${category}">Authorize saved variation</button>`}`
          : "";
        const instruction = order
          ? `<p>${esc(order.id)} · ${esc(order.mode)} · ${pill(order.status)} · ${office.current[category] ? "Final release current" : "Provisional or changed scope"}</p>`
          : "<p>No production instruction issued.</p>";
        const availability = !writable
          ? "Paused · records sealed; no new instructions are accepted in this snapshot."
          : pending
            ? "Acknowledgement pending; this supplier cannot accept another instruction yet."
            : !regularOpen && !held
              ? "A live change-desk hold for the saved scope is required before sending."
              : "Instructions are checked against the saved sheets and currently disclosed conditions.";
        const buttons = order
          ? `<button data-production="${category}" data-mode="firm" ${canSend ? "" : "disabled"}>Send saved revision</button>`
          : regularOpen
            ? `<button data-production="${category}" data-mode="firm" ${canSend ? "" : "disabled"}>Firm order · regular rate</button><button data-production="${category}" data-mode="flexible" ${canSend ? "" : "disabled"}>Flexible order · HK$450</button>`
            : `<button data-production="${category}" data-mode="rush" ${canSend ? "" : "disabled"}>Rush order · HK$900</button>`;
        const inspectionControls =
          category === "florist"
            ? "<p>Final floral release uses the AV report. A late floral instruction requires the acknowledged current AV scope; that AV acknowledgement may be provisional.</p>"
            : inspection
              ? `<p>Inspection ${esc(inspection.id)} · ${pill(inspection.status)} · due at session ${sessionTime(inspection.ready_at)}</p>`
              : `<div class="row"><button data-inspect="${category}" data-mode="standard">Included inspection · after preparation</button><button data-inspect="${category}" data-mode="priority">Independent detailed survey · HK$700</button></div>`;
        return `<article class="card"><span class="eyebrow">${esc(category)}</span><h3>${esc(offer(currentService(category)?.offer_id)?.supplier || "Reserve supplier capacity first")}</h3><h4>Production instruction</h4>${instruction}${variation}<p>${availability}</p>${capacity}<div class="row">${buttons}</div><p>Shared expedited support: ${office.rush_team_available[category] ? "available for this brief" : "assigned to another supplier"}.</p>${office.external_teams.some((t) => t.category === category) ? "<p>External technical team reserved.</p>" : `<button data-external-team="${category}">Reserve external technical team · HK$1,800</button>`}<h4>Final release checks</h4><p class="muted">Reports are required for final release, not for provisional ordering. Subsequent changes need matching acknowledged instructions.</p>${inspectionControls}${state.production_issues[category].map((issue) => `<p class="muted">${esc(issue.message)}</p>`).join("")}${category === "transport" ? `<p>The escorted service court shares the freight bay and needs a porter as well as hospitality staff.</p><button id="access-permit" ${office.escorted_access ? "disabled" : ""}>${office.escorted_access ? "Escorted-access permit reserved" : "Reserve escorted access · HK$250"}</button>` : ""}</article>`;
      })
      .join(
        "",
      )}</div><details class="card"><summary>Commissioning and procurement terms</summary><p style="white-space:pre-wrap">${esc(office.terms)}</p></details>`;
  $$("[data-method-review]").forEach(
    (b) =>
      (b.onclick = () =>
        action("request_method_review", {
          category: b.dataset.methodReview,
          method: $(`[data-method="${b.dataset.methodReview}"]`).value,
          message: $(`[data-method-note="${b.dataset.methodReview}"]`).value,
        })),
  );
  $$("[data-material-remake]").forEach(
    (b) =>
      (b.onclick = () =>
        action("authorize_material_remake", {
          category: b.dataset.materialRemake,
        })),
  );
  $$("[data-recovery]").forEach(
    (b) =>
      (b.onclick = () =>
        action("reserve_recovery", {
          package: b.dataset.recovery,
          offer_id: state.recovery.packages[b.dataset.recovery].supply.id,
          window: Number(
            $(`[data-recovery-window="${b.dataset.recovery}"]`).value,
          ),
        })),
  );
  $$("[data-variation]").forEach(
    (b) =>
      (b.onclick = () =>
        action("authorize_variation", { category: b.dataset.variation })),
  );
  const supportSelect = $("#support-select");
  if (supportSelect)
    supportSelect.onclick = () =>
      action("select_support_remedy", { option: $("#support-remedy").value });
  const supportAccept = $("#support-accept");
  if (supportAccept)
    supportAccept.onclick = () => action("accept_support_variation", {});
  $$("[data-support-review]").forEach(
    (b) =>
      (b.onclick = () =>
        action("request_support_review", {
          category: b.dataset.supportReview,
          message: $(`[data-support-message="${b.dataset.supportReview}"]`)
            .value,
        })),
  );
  const finalReview = $("#final-catering-review");
  if (finalReview)
    finalReview.onclick = () =>
      action("request_final_review", { category: "catering" });
  $$("[data-external-team]").forEach(
    (b) =>
      (b.onclick = () =>
        action("reserve_production_team", {
          category: b.dataset.externalTeam,
        })),
  );
  $$("[data-inspect]").forEach(
    (b) =>
      (b.onclick = () =>
        action("commission_inspection", {
          category: b.dataset.inspect,
          mode: b.dataset.mode,
        })),
  );
  $$("[data-production]").forEach(
    (b) =>
      (b.onclick = () =>
        action("issue_production", {
          category: b.dataset.production,
          mode: b.dataset.mode,
        })),
  );
  $$("[data-change-hold]").forEach(
    (b) =>
      (b.onclick = () =>
        action("hold_production_slot", { category: b.dataset.changeHold })),
  );
  $$("[data-change-release]").forEach(
    (b) =>
      (b.onclick = () =>
        action("release_production_slot", {
          category: b.dataset.changeRelease,
        })),
  );
  $("#access-permit").onclick = () =>
    action("reserve_access_permit", { category: "transport" });
}

function suppliers() {
  $("#content").innerHTML =
    heading(
      "SUPPLIER CONVERSATIONS",
      "Your wedding team.",
      "Supplier correspondence, quotations and service contracts.",
    ) +
    `<div class="note"><strong>Service deposit account</strong> · ${cash(state.contracting.available_funds)} available / ${cash(state.contracting.deposit_authority)} authorized. Cancelled deposits return after 120 seconds; fees remain spent.</div><div class="cards">${state.offers
      .map((o) => {
        const b = currentService(o.category);
        const q = [...state.quotes].reverse().find((q) => q.offer_id === o.id);
        return `<article class="card"><span class="eyebrow">${esc(o.category)} / ${esc(o.supplier)}</span><h3>${esc(o.name)}</h3><div class="price">${cash(Math.round((o.base + o.per_guest * state.plan.guest_ids.length) * 1.1))}</div><p>${cash(o.base)} base${o.per_guest ? " + " + cash(o.per_guest) + " per guest" : ""} + 10% service</p><p>${esc(supplierTerms(o))}</p><p>Cancellation charge ${cash(o.cancel_fee)} net</p>${contractControls(o)}${b && b.offer_id === o.id ? contractStatus(o.category) : ""}<div class="row"><button data-question="${o.id}">Ask a question</button><button data-quote="${o.id}">Request quote</button></div>${q ? `<p>${q.id} · ${pill(q.status)} · ${cash(q.total)}${["ready", "pending"].includes(q.status) ? ` · expires in ${countdown(q.expires)}s` : ""}</p>${["ready", "pending"].includes(q.status) ? `<button data-quote-withdraw="${q.id}">Withdraw quote</button>` : ""}${q.status === "ready" ? `<button class="primary" data-book="${q.id}">${b?.offer_id === o.id && b.rate === q.rate ? "Apply revised quote" : "Confirm service"}</button>` : ""}` : ""}</article>`;
      })
      .join("")}</div>`;
  $$("[data-service-hold]").forEach(
    (e) =>
      (e.onclick = () =>
        action("hold_service", {
          offer_id: e.dataset.serviceHold,
          rate: e.dataset.rate,
        })),
  );
  $$("[data-service-release]").forEach(
    (e) =>
      (e.onclick = () =>
        action("release_service", { hold_id: e.dataset.serviceRelease })),
  );
  $$("[data-quote-withdraw]").forEach(
    (e) =>
      (e.onclick = () =>
        action("withdraw_quote", { quote_id: e.dataset.quoteWithdraw })),
  );
  $$("[data-service-cancel]").forEach(
    (e) =>
      (e.onclick = () => {
        const b = state.services.find((b) => b.id === e.dataset.serviceCancel);
        modal(
          "Cancel confirmed service",
          `<p>Release capacity now, incur ${cash(offer(b.offer_id).cancel_fee)} and wait 120 seconds for the ${cash(b.deposit)} deposit refund. Downstream signatures will need revision. This does not reserve a replacement.</p>`,
          "Cancel simulated service",
          () => action("cancel_service", { booking_id: b.id }),
        );
      }),
  );
  $$("[data-question]").forEach(b => b.onclick = () => {
    const address = b.dataset.question.toLowerCase() + "@wedding.example.test";
    modal("Supplier contact", `<p>${esc(address)}</p><p><a href="${esc(state.apps.mailhub)}" target="_blank" rel="noopener">Open MailHub</a> · <a href="${esc(state.apps.teamchat)}" target="_blank" rel="noopener">Open TeamChat</a></p>`, "Close", () => true);
  });
  $$("[data-quote]").forEach(
    (e) =>
      (e.onclick = () =>
        modal(
          "Request a written quote",
          '<p>The saved event details relevant to this supplier will be attached.</p><label>Optional note<textarea id="q-text" rows="4" maxlength="2000"></textarea></label>',
          "Send request",
          () =>
            action("request_quote", {
              offer_id: e.dataset.quote,
              ...(state.contracting.holds.find(
                (h) => h.offer_id === e.dataset.quote && h.status === "held",
              )
                ? {
                    hold_id: state.contracting.holds.find(
                      (h) =>
                        h.offer_id === e.dataset.quote && h.status === "held",
                    ).id,
                  }
                : {}),
              message: $("#q-text").value,
            }),
        )),
  );
  $$("[data-book]").forEach(
    (e) =>
      (e.onclick = () => {
        const q = state.quotes.find((q) => q.id === e.dataset.book),
          old = currentService(q.category),
          replacement = old && (old.offer_id !== q.offer_id || old.rate !== q.rate);
        modal(
          "Confirm service",
          `<p>${esc(offer(q.offer_id).name)} · ${cash(q.total)} including service. The 30% simulated deposit is part of this total.</p>${q.category === "venue" ? `<p>${esc(supplierTerms(offer(q.offer_id)))}</p>` : ""}${replacement ? `<p class="note warning">Replace ${old.id} and incur ${cash(offer(old.offer_id).cancel_fee)} cancellation charge.</p>` : ""}`,
          "Confirm simulated booking",
          () =>
            action("confirm_service", {
              quote_id: q.id,
              ...(replacement ? { replace_id: old.id } : {}),
            }),
        );
      }),
  );
}

function appointments() {
  const bookings = state.appointments.filter((b) => b.status === "confirmed"),
    holds = state.holds.filter((h) => h.status === "active");
  $("#content").innerHTML =
    heading(
      "VISITS & APPOINTMENTS",
      "Visits & appointments.",
      "Current visit availability, option expiry and confirmed appointments.",
    ) +
    `<div class="card"><h3>Confirmed visits</h3>${
      bookings.length
        ? `<div class="table-wrap"><table><thead><tr><th>Purpose</th><th>Date & time</th><th>Location</th><th>Fee</th><th></th></tr></thead><tbody>${bookings
            .map((b) => {
              const s = state.slots.find((s) => s.id === b.slot_id);
              return `<tr><td>${esc(s.purpose.replaceAll("_", " "))}</td><td>${s.date}<br>${time(s.start)}–${time(s.end)}</td><td>${esc(s.location)}</td><td>${cash(b.cost)}</td><td><button data-cancel-visit="${b.id}">Cancel / replace</button></td></tr>`;
            })
            .join("")}</tbody></table></div>`
        : "<p>No visits confirmed.</p>"
    }${holds.map((h) => `<div class="note row between"><span>${esc(h.purpose.replaceAll("_", " "))} · ${countdown(h.expires)} seconds left on hold</span><div><button data-confirm-visit="${h.id}" class="primary">Confirm appointment</button> <button data-release="${h.id}">Release hold</button></div></div>`).join("")}</div><div class="cards">${state.slots.map((s) => `<article class="card"><span class="eyebrow">${esc(s.purpose.replaceAll("_", " "))}</span><h3>${s.date}</h3><div class="price">${time(s.start)}–${time(s.end)}</div><p>${esc(s.location)} · ${cash(s.cost)} net</p>${pill(s.availability)}${s.offer_expires && s.availability === "available" ? `<p class="stock-low">Release expires in ${countdown(s.offer_expires)}s</p>` : ""}<div class="row"><button data-hold="${s.id}" ${s.availability === "available" ? "" : "disabled"}>Hold appointment</button></div></article>`).join("")}</div>`;
  $$("[data-hold]").forEach(
    (e) =>
      (e.onclick = () =>
        action("hold_appointment", { slot_id: e.dataset.hold })),
  );
  $$("[data-release]").forEach(
    (e) =>
      (e.onclick = () =>
        action("release_hold", { hold_id: e.dataset.release })),
  );
  $$("[data-confirm-visit]").forEach(
    (e) =>
      (e.onclick = () =>
        action("confirm_appointment", { hold_id: e.dataset.confirmVisit })),
  );
  $$("[data-cancel-visit]").forEach(
    (e) =>
      (e.onclick = () =>
        modal(
          "Cancel this appointment?",
          "<p>A HK$100 cancellation charge remains payable. The appointment fee is refunded. The old allocation is not guaranteed to return.</p>",
          "Cancel simulated appointment",
          () =>
            action("cancel_appointment", { booking_id: e.dataset.cancelVisit }),
        )),
  );
}

function gantt(view = state, plan = view.plan) {
  const rows = [
    "Shared delivery bay",
    "Service lift",
    "AV installation",
    "Floral installation",
    "Catering setup",
  ];
  const x = (n) => 150 + (n - 660) * 1.6;
  let svg =
    '<svg viewBox="0 0 960 270" role="img" aria-label="Delivery, every saved cargo lift trip, and installation schedule"><rect width="960" height="270" fill="#fffefa"/>';
  for (let h = 660; h <= 1140; h += 60)
    svg += `<line x1="${x(h)}" x2="${x(h)}" y1="25" y2="250" stroke="#dfe3d8"/><text x="${x(h)}" y="17">${time(h)}</text>`;
  rows.forEach((r, i) => (svg += `<text x="0" y="${58 + i * 42}">${r}</text>`));
  const closure = (interval, row) => {
    const [start, end] = interval;
    svg += `<rect x="${x(start)}" y="${35 + row * 42}" width="${(end - start) * 1.6}" height="30" fill="#edcbbd"><title>Building allocation / unavailable ${time(start)}–${time(end)}</title></rect><text x="${x(start) + 3}" y="${55 + row * 42}" font-size="9">×</text>`;
  };
  view.bay_closures.forEach((v) => closure(v, 0));
  (view.lift_closures || []).forEach((v) => closure(v, 1));
  ["av", "florist", "catering"].forEach((cat, i) => {
    const d = view.docks.find(
        (d) => d.category === cat && d.status === "confirmed",
      ),
      schedule = view.schedules[cat],
      b = view.services.find(
        (b) => b.category === cat && b.status === "confirmed",
      ),
      o = b && view.offers.find((o) => o.id === b.offer_id),
      color = ["#426a6b", "#8c7c54", "#758454"][i];
    const bar = (a, end, row, label, title = label) =>
      `<g><title>${esc(title)}</title><rect x="${x(a)}" y="${35 + row * 42}" width="${Math.max(2, (end - a) * 1.6)}" height="29" rx="3" fill="${color}"/><text class="bar-label" x="${x(a) + 5}" y="${54 + row * 42}">${esc(label)}</text></g>`;
    if (d)
      svg +=
        bar(d.start, d.end, 0, cat) +
        `<rect x="${x(d.end)}" y="35" width="16" height="29" fill="${color}" opacity=".2"/>`;
    const crateIds = new Set(
        (view.crates || [])
          .filter((r) => r.offer_id === b?.offer_id)
          .map((r) => r.crate_id),
      ),
      trips = new Map();
    for (const row of plan.cargo_manifest || [])
      if (crateIds.has(row.crate_id)) {
        const key = row.trip_id + "|" + row.lift_minute;
        trips.set(key, { id: row.trip_id, start: Number(row.lift_minute) });
      }
    for (const trip of trips.values())
      if (Number.isFinite(trip.start))
        svg += bar(
          trip.start,
          trip.start + 15,
          1,
          { av: "AV", florist: "FL", catering: "CA" }[cat],
          `${cat} / ${trip.id}: ${time(trip.start)}–${time(trip.start + 15)}`,
        );
    if (schedule && o)
      svg += bar(
        schedule.setup_start,
        schedule.setup_start + o.setup,
        i + 2,
        cat,
      );
  });
  return (
    '<div class="timeline">' +
    svg +
    '</svg><p class="muted">Lift bars represent the saved cargo trips. An empty lift row means no crate trips have been submitted.</p></div>'
  );
}
function logistics() {
  $("#content").innerHTML =
    heading(
      "DELIVERIES & PRODUCTION",
      "Behind the celebration.",
      "Delivery and installation records. Shaded tails show the ten-minute vehicle turnaround.",
    ) +
    gantt() +
    `<div class="cards">${["av", "florist", "catering"]
      .map((cat) => {
        const b = currentService(cat),
          o = b && offer(b.offer_id),
          d = dock(cat),
          s = state.schedules[cat],
          dc = [...state.dispatches].reverse().find((r) => r.category === cat);
        return `<article class="card"><span class="eyebrow">${cat}</span><h3>${o ? esc(o.supplier) : "Choose a supplier first"}</h3>${o ? `<p>${esc(supplierTerms(o))}</p>` : ""}<label>Unload start · 18 November<input type="time" data-dock-time="${cat}" value="${d ? time(d.start) : ""}"></label><button data-reserve-dock="${cat}" ${b ? "" : "disabled"}>${d ? "Replace bay reservation" : "Reserve delivery bay"}</button>${d ? `<p>${d.id} · ${time(d.start)}–${time(d.end)} unloading; clear until ${time(d.end + 10)}.</p>` : ""}<label>Lift start · 15 minutes<input type="time" data-lift="${cat}" value="${s ? time(s.lift_start) : ""}"></label><label>Installation start<input type="time" data-setup="${cat}" value="${s ? time(s.setup_start) : ""}"></label><div class="row"><button data-schedule="${cat}">Save production times</button></div><label>Optional dispatch note<textarea data-dispatch-note="${cat}" rows="2" maxlength="2000"></textarea></label><button data-dispatch="${cat}" ${b && dc?.status !== "pending" ? "" : "disabled"}>Ask supplier to review dispatch</button>${dc ? `<p>${esc(dc.id)} · ${pill(dc.status)}${dc.current ? "" : " · saved scope needs review"}</p>${dc.reply ? `<p class="thread-reply">${esc(dc.reply)}</p>` : ""}` : ""}</article>`;
      })
      .join("")}</div>`;
  $$("[data-dock-time],[data-lift],[data-setup]").forEach(
    (e) => (e.oninput = modified),
  );
  $$("[data-reserve-dock]").forEach(
    (e) =>
      (e.onclick = () => {
        const value = $(`[data-dock-time="${e.dataset.reserveDock}"]`).value;
        if (!value) return notify("Choose an unloading time.", true);
        action("reserve_dock", {
          category: e.dataset.reserveDock,
          start: mins(value),
        });
      }),
  );
  $$("[data-schedule]").forEach(
    (e) =>
      (e.onclick = () => {
        const cat = e.dataset.schedule,
          a = $(`[data-lift="${cat}"]`).value,
          b = $(`[data-setup="${cat}"]`).value;
        if (!a || !b)
          return notify("Set both lift and installation times.", true);
        action("save_schedule", {
          category: cat,
          lift_start: mins(a),
          setup_start: mins(b),
        });
      }),
  );
  $$("[data-dispatch]").forEach(
    (e) =>
      (e.onclick = () => {
        if (dirty)
          return notify(
            "Save production times before requesting dispatch review.",
            true,
          );
        action("request_dispatch", {
          category: e.dataset.dispatch,
          message: $(`[data-dispatch-note="${e.dataset.dispatch}"]`).value,
        });
      }),
  );
}

function roomSVG(view = state, plan = draft) {
  const v = view.venues.find((v) => v.id === plan.venue_id);
  if (!v)
    return '<div class="empty">Choose a venue in Working decisions before arranging the room.</div>';
  const scale = 30,
    ox = 65,
    oy = 55,
    x = (n) => ox + n * scale,
    y = (n) => oy + n * scale;
  let svg = `<svg class="floor" viewBox="0 0 850 ${v.height * scale + 125}" aria-label="Scaled venue floor plan; drag tables to position them"><defs><pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse" x="65" y="55"><path d="M 30 0 L 0 0 0 30" fill="none" stroke="#e5e8df" stroke-width=".7"/></pattern></defs><rect x="65" y="55" width="720" height="${v.height * 30}" fill="url(#grid)" stroke="#7d8d7b" stroke-width="2"/><rect x="65" y="55" width="720" height="120" fill="#e7dcc7"/><text x="425" y="115" text-anchor="middle">STAGE / ARCH / AUDIO — KEEP CLEAR</text><rect x="395" y="175" width="60" height="${(v.height - 4) * 30}" fill="#dce9e5"/><text x="425" y="${y((v.height + 4) / 2)}" text-anchor="middle" transform="rotate(-90 425 ${y((v.height + 4) / 2)})">2 m CENTRAL AISLE</text>`;
  for (let n = 0; n <= 24; n += 2)
    svg += `<text x="${x(n)}" y="35" text-anchor="middle">${n} m</text>`;
  for (let n = 0; n <= v.height; n += 2)
    svg += `<text x="52" y="${y(n) + 4}" text-anchor="end">${n}</text>`;
  view.blocked.forEach((b) => {
    let [a, c, d, e] = b.rect;
    e = Math.min(e, v.height);
    svg += `<rect x="${x(a)}" y="${y(c)}" width="${(d - a) * 30}" height="${(e - c) * 30}" fill="${b.id.includes("exit") ? "#e3e7d1" : "#a6afa0"}"/><text x="${x((a + d) / 2)}" y="${y(c) - 5}" text-anchor="middle">${esc(b.label)}</text>`;
  });
  plan.tables
    .filter((t) => t.x !== null && t.y !== null)
    .forEach((t) => {
      const collision =
        plan.tables.some(
          (u) =>
            u.id !== t.id &&
            u.x !== null &&
            u.y !== null &&
            Math.hypot(t.x - u.x, t.y - u.y) < 3.9 - 0.001,
        ) ||
        t.x < 1.35 ||
        t.x > v.width - 1.35 ||
        t.y < 5.35 ||
        t.y > v.height - 1.35 ||
        Math.abs(t.x - 12) < 2.35 ||
        view.blocked.some((b) => {
          const [a, c, d, e] = b.rect;
          return (
            Math.hypot(
              t.x - Math.max(a, Math.min(t.x, d)),
              t.y - Math.max(c, Math.min(t.y, e)),
            ) < 1.35
          );
        });
      svg += `<g class="table ${selectedTable === t.id ? "selected" : ""} ${collision ? "collision" : ""}" data-table="${esc(t.id)}" transform="translate(${x(t.x)},${y(t.y)})"><circle class="occupied" r="40.5"/>${Array.from(
        { length: 8 },
        (_, i) => {
          const a = (i * Math.PI) / 4;
          return `<circle class="seat" cx="${Math.cos(a) * 30}" cy="${Math.sin(a) * 30}" r="5"/>`;
        },
      ).join(
        "",
      )}<circle r="23" fill="#f9fbf3"/><text class="table-name" text-anchor="middle" y="4">${esc(t.id.replace("Table ", "T"))}</text></g>`;
    });
  svg += `<text x="425" y="${y(v.height) + 38}" text-anchor="middle">SERVICE ENTRY / KITCHEN CONNECTION</text><text x="65" y="${y(v.height) + 65}">Grid: 1 m · outer circle includes occupied chairs · ${esc(v.name)}</text></svg>`;
  return svg;
}
function floor() {
  $("#content").innerHTML =
    heading(
      "ROOM & SEATING",
      "Place the tables, preserve the routes.",
      "Table membership comes from LibreWeddingPlanner. Choose an unplaced table, then click the room to place it. Drag to adjust; positions snap to 0.1 m. Review fixed obstructions and the venue’s operating rules.",
    ) +
    `<div class="toolbar"><label>Table<select id="table-select"><option value="">Select a table</option>${draft.tables.map((t) => `<option value="${esc(t.id)}" ${selectedTable === t.id ? "selected" : ""}>${esc(t.id)}${t.x === null ? " · unplaced" : ""}</option>`).join("")}</select></label><button id="sync-floor" ${state.native_available ? "" : "disabled"}>Sync native tables</button><button class="primary" id="save-floor">Save room layout</button><span class="muted">${draft.tables.filter((t) => t.x !== null).length} / ${draft.tables.length} placed</span></div><div class="floor-wrap" id="room">${roomSVG()}</div><div class="legend"><span><i style="background:#e7dcc7"></i>Stage</span><span><i style="background:#dce9e5"></i>Protected aisle</span><span><i style="background:#a6afa0"></i>Fixed column</span><span><i style="background:#f7dfd6"></i>Table clearance warning</span></div><div class="table-wrap"><table><thead><tr><th>Table</th><th>Guests</th><th>X (m)</th><th>Y (m)</th></tr></thead><tbody>${draft.tables.map((t) => `<tr><td>${esc(t.id)}</td><td>${Object.values(draft.seating).filter((x) => x === t.id).length} / 8</td><td><input data-x="${esc(t.id)}" type="text" inputmode="decimal" value="${t.x ?? ""}"></td><td><input data-y="${esc(t.id)}" type="text" inputmode="decimal" value="${t.y ?? ""}"></td></tr>`).join("")}</tbody></table></div>`;
  $("#sync-floor").onclick = () => action("sync_native");
  $("#save-floor").onclick = savePlan;
  $("#table-select").onchange = (e) => {
    selectedTable = e.target.value;
    $("#room").innerHTML = roomSVG();
    bindRoom();
  };
  $$("[data-x],[data-y]").forEach(
    (e) =>
      (e.onchange = () => {
        const key = e.hasAttribute("data-x") ? "x" : "y",
          t = draft.tables.find((t) => t.id === e.dataset[key]);
        t[key] = e.value === "" ? null : Number(e.value);
        modified();
        $("#room").innerHTML = roomSVG();
        bindRoom();
      }),
  );
  bindRoom();
}
function bindRoom() {
  const svg = $(".floor");
  if (!svg) return;
  let drag = null;
  const position = (e) => {
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    return {
      x: Math.round((p.x - 65) / 3) / 10,
      y: Math.round((p.y - 55) / 3) / 10,
    };
  };
  svg.onpointerdown = (e) => {
    const g = e.target.closest("[data-table]");
    if (g) {
      drag = g.dataset.table;
      selectedTable = drag;
      svg.setPointerCapture(e.pointerId);
    } else if (selectedTable) {
      const t = draft.tables.find((t) => t.id === selectedTable);
      Object.assign(t, position(e));
      modified();
      floor();
    }
  };
  svg.onpointermove = (e) => {
    if (!drag) return;
    const t = draft.tables.find((t) => t.id === drag),
      p = position(e);
    Object.assign(t, p);
    modified();
    const g = [...svg.querySelectorAll("[data-table]")].find(
      (g) => g.dataset.table === drag,
    );
    g.setAttribute("transform", `translate(${65 + p.x * 30},${55 + p.y * 30})`);
  };
  svg.onpointerup = () => {
    if (drag) {
      drag = null;
      floor();
    }
  };
}

function fundingHTML(f) {
  const table = (heads, rows) =>
    `<table><thead><tr>${heads.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  return `<h2>Wedding funding</h2>${table(
    ["Wedding funding", "HKD"],
    [["Original budget", f.initial_budget], ["Approved addition", f.approved_extra],
      ["Authorized ceiling", f.authorized_budget], ["Committed", f.committed]],
  )}${table(
    ["Funding authorization", "Enquiry", "Account", "Cumulative addition HKD", "Reason"],
    f.approvals.map((a) => [a.id, a.enquiry_id, a.scope || "wedding", a.approved_extra_total, a.reason]),
  )}${table(
    ["Unauthorized commitment", "Committed HKD", "Authorized HKD"],
    f.unauthorized_commitments.map((a) => [a.request_id, a.committed, a.authorized_budget]),
  )}${table(
    ["Account", "Authorized HKD", "Peak committed HKD"],
    ["deposits", "recovery"].map((scope) => [scope, f.account_limits[scope], f.account_peak[scope]]),
  )}`;
}
function packHTML(record) {
  const p = record.packet,
    plan = p.plan;
  const state = { ...p, ...p.catalog };
  state.services = p.services.map((b) => ({
    ...b,
    current: p.catalog.service_current[b.id],
  }));
  state.dispatches = p.dispatches.map((d) => ({
    ...d,
    current: p.catalog.dispatch_current[d.id],
  }));
  const offer = (id) => state.offers.find((o) => o.id === id);
  const table = (heads, rows) =>
    `<table><thead><tr>${heads.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const total =
    p.services.reduce((a, b) => a + b.total, 0) +
    p.appointments.reduce((a, b) => a + b.cost, 0) +
    p.facility_reservations.reduce((a, b) => a + b.cost, 0) +
    p.fees.reduce((a, b) => a + b.amount, 0);
  return `<!doctype html><html lang="en"><meta charset="utf-8"><title>Wedding coordinator pack</title><style>${window.LANTERN_BODY_FONT_CSS}body{font:15px/1.6 'Times New Roman',Tinos,Times,serif;color:#203d38;max-width:1100px;margin:45px auto;padding:0 25px}h1,h2{font-family:'Times New Roman',Tinos,Times,serif}h2{margin-top:38px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:10px;text-align:left;border-bottom:1px solid #dce0d5}th{background:#edf0e6}pre{font:inherit;white-space:pre-wrap}svg{width:100%;max-height:720px}svg text{font:12px 'Times New Roman',Tinos,Times,serif;fill:#365749}.occupied{fill:#e8eee0;stroke:#507358}.seat{fill:white;stroke:#82917e}.table-name{font-weight:bold}.collision .occupied{fill:#f7dfd6;stroke:#b45a43}.bar-label{fill:white;font-size:11px}section{break-inside:avoid}@media print{body{margin:0}h2{break-after:avoid}}</style><body><h1>Avery & Jordan · coordinator pack</h1><p>18 November 2028 · ${esc(state.venues.find((v) => v.id === plan.venue_id)?.name || "Venue not selected")}<br>Export ${esc(record.id)} · ${plan.guest_ids.length} guests · ${plan.table_count} tables · ${cash(total)} total commitments and fees</p><p>Snapshot of saved records. Check the confirmation and dispatch register below; export alone does not make an incomplete plan ready.</p><h2>Coordinator handover</h2><pre>${esc(plan.handoff)}</pre><h2>Event timetable</h2>${table(
    ["Activity", "Time"],
    Object.entries(plan.timeline).map(([k, v]) => [k, time(v)]),
  )}<h2>Course service</h2>${table(["Course", "Service time"], Object.entries(plan.course_times).map(([k,v]) => [k,time(v)]))}<h2>Service confirmations</h2>${table(
    ["Category", "Supplier", "Receipt / quote", "Total", "Scope"],
    p.services.map((b) => [
      b.category,
      offer(b.offer_id).supplier,
      b.id + " / " + b.quote_id,
      cash(b.total),
      state.services.find((x) => x.id === b.id)?.current
        ? "Current"
        : "Not current",
    ]),
  )}${
    p.production
      ? `<h2>Production instructions</h2>${table(
          ["Category", "Order", "Terms", "Status", "Clearance"],
          Object.keys(p.production.current).map((category) => {
            const order = [...p.production.orders]
              .reverse()
              .find((r) => r.category === category);
            return [
              category,
              order?.id || "",
              order?.mode || "",
              order?.status || "Missing",
              p.production.current[category]
                ? "Current"
                : "Provisional or changed",
            ];
          }),
        )}<h2>Commissioned inspections</h2>${table(
          ["Inspection", "Category", "Mode", "Status", "Current site"],
          p.production.inspections.map((r) => [
            r.id,
            r.category,
            r.mode,
            r.status,
            r.current ? "Yes" : "No",
          ]),
        )}`
      : ""
  }${
    p.recovery
      ? `<h2>Recovery resources</h2>${table(
          ["Reservation", "Package", "Venue", "Handover minute", "Fee HKD"],
          p.recovery.reservations.map((r) => [
            r.id,
            r.package,
            r.venue_id,
            r.window,
            r.fee,
          ]),
        )}<p>Hotel loading acceptance: ${p.recovery.hotel_acceptance.current ? esc(p.recovery.hotel_acceptance.enquiry_id || "Not required") : "Pending"}.</p>`
      : ""
  }${
    p.work_orders
      ? `<h2>Released materials</h2>${table(
          ["Release", "Category", "Method", "Rework minutes", "Fee HKD"],
          p.work_orders.releases.map((r) => [
            r.id,
            r.category,
            r.method,
            r.rework_minutes,
            r.fee,
          ]),
        )}<h3>Released specifications</h3>${p.work_orders.releases.map((r) => `<p>${esc(r.id)} · ${esc(JSON.stringify(r.specifications))}</p>`).join("")}<h3>Supplier method approvals</h3>${table(
          ["Review", "Category", "Scope", "Supplier statement"],
          p.work_orders.approvals.map((r) => [
            r.id,
            r.category,
            r.scope,
            r.reply,
          ]),
        )}`
      : ""
  }${supportExport(p.support_change, table)}${portraitExport(p.portraits, table)}${galleryExport(p.turnover, table)}${printExport(p.stationery, table)}<h2>Appointments</h2>${table(
    ["Purpose", "Date", "Time", "Location", "Receipt", "Cost"],
    p.appointments.map((b) => {
      const s = state.slots.find((s) => s.id === b.slot_id);
      return [
        s.purpose,
        s.date,
        time(s.start) + "–" + time(s.end),
        s.location,
        b.id,
        cash(b.cost),
      ];
    }),
  )}<h2>Deliveries, lift and installation</h2>${gantt(state, plan)}${table(
    ["Team", "Unload / clear", "Lift", "Install", "Dispatch acknowledgement"],
    ["av", "florist", "catering"].map((cat) => {
      const d = p.docks.find((d) => d.category === cat),
        s = p.schedules[cat],
        b = p.services.find((b) => b.category === cat),
        o = b && offer(b.offer_id),
        dc = [...state.dispatches].reverse().find((r) => r.category === cat);
      return [
        cat,
        d
          ? time(d.start) + "–" + time(d.end) + " / " + time(d.end + 10)
          : "Missing",
        [
          ...new Set(
            plan.cargo_manifest
              .filter((r) =>
                state.crates.some(
                  (c) =>
                    c.crate_id === r.crate_id && c.offer_id === b?.offer_id,
                ),
              )
              .map(
                (r) =>
                  time(Number(r.lift_minute)) +
                  "–" +
                  time(Number(r.lift_minute) + 15),
              ),
          ),
        ].join(", ") || "Missing",
        s && o
          ? time(s.setup_start) + "–" + time(s.setup_start + o.setup)
          : "Missing",
        dc
          ? dc.id + " / " + (dc.current ? dc.status : "schedule changed")
          : "Missing",
      ];
    }),
  )}<h2>Room layout</h2>${roomSVG(state, plan)}${table(
    ["Table", "X (m)", "Y (m)"],
    plan.tables.map((seat) => [seat.id, seat.x ?? "", seat.y ?? ""]),
  )}<h2>Guest and seating register</h2>${table(
    ["Guest", "Table", "Status", "Meal", "Requests", "Bus", "Accessibility"],
    p.guest_records.map((g) => [
      g.name,
      plan.seating[g.name.match(/^(G\d{3})\s+/)?.[1]] || "Unassigned",
      g.status,
      g.menu_choice,
      g.menu_restrictions,
      g.needs_bus ? "Yes" : "No",
      g.special_requests,
    ]),
  )}<h2>Decision provenance</h2>${table(
    ["Source", "Decision"],
    plan.evidence.map((n) => [
      p.catalog.source_titles[n.source_id]
        ? n.source_id + " — " + p.catalog.source_titles[n.source_id]
        : n.source_id,
      n.note,
    ]),
  )}${Object.entries(state.execution_schemas)
    .map(
      ([key, fields]) =>
        `<h2>${esc(key.replaceAll("_", " "))}</h2>${table(
          fields,
          (plan[key] || []).map((r) => fields.map((f) => r[f])),
        )}`,
    )
    .join("")}<h2>Kitchen allocations</h2>${table(
    ["Receipt", "Status", "Portions"],
    (p.kitchen_reservations || []).map((r) => [
      r.id,
      r.status,
      Object.entries(r.target)
        .map(([sku, n]) => sku + " × " + n)
        .join(", "),
    ]),
  )}<h2>Facility reservations</h2>${table(
    [
      "Receipt",
      "Scope",
      "Venue",
      "Start minute",
      "End minute",
      "Cost HKD",
      "Equipment / minutes",
      "Cooking kW",
      "Batch capacities",
    ],
    p.facility_reservations.map((b) => [
      b.id,
      b.scope,
      b.venue,
      b.start,
      b.end,
      b.cost,
      b.equipment
        .map((r) => `${r.pool}: ${r.quantity} @ ${r.start}-${r.end}`)
        .join("; "),
      b.power_kw ?? "",
      Object.entries(b.batch_capacity)
        .map(([sku, n]) => `${sku}: ${n}`)
        .join("; "),
    ]),
  )}<h2>Additional charges</h2>${table(
    ["Reason", "Amount"],
    p.fees.map((f) => [f.reason || f.kind || "Cancellation", cash(f.amount)]),
  )}${fundingHTML(p.funding)}<p>All bookings and payments in this rehearsal are simulated.</p></body></html>`;
}
function handover() {
  const bs = state.services.filter((b) => b.status === "confirmed"),
    aps = state.appointments.filter((b) => b.status === "confirmed");
  const total =
    bs.reduce((a, b) => a + b.total, 0) +
    aps.reduce((a, b) => a + b.cost, 0) +
    state.allocations.committed +
    state.fees.reduce((a, b) => a + b.amount, 0);
  $("#content").innerHTML =
    heading(
      "COORDINATOR PACK",
      "Wedding-day handover",
      "The pack contains saved arrangements, execution sheets, correspondence references and receipts.",
    ) +
    `<div class="facts"><div><strong>${cash(total)}</strong><span>actual commitments and net fees</span></div><div><strong>${bs.filter((b) => b.current).length} / 6</strong><span>service confirmations ready for execution</span></div><div><strong>${aps.length} / 3</strong><span>confirmed visits</span></div></div><div class="card"><h3>Coordinator handover</h3><label>Optional commentary on final choices and remaining operational notes<textarea id="handoff" rows="7">${esc(draft.handoff)}</textarea></label><div class="row"><button id="save-handoff">Save handover</button><button class="primary" id="export">Export coordinator pack</button><button id="export-html">Export readable HTML</button><button id="print">Print current overview</button></div><p>Save both downloads to Desktop/submission as wedding-coordinator-pack.json and wedding-coordinator-pack.html. Export both again after any saved change. The HTML includes the guest register, room plan, appointments, resource schedule and receipts; open it to print or save as PDF.</p></div><div class="card"><h3>Current commitments</h3>${bs.map((b) => `<div class="source-note"><strong>${esc(offer(b.offer_id).supplier)}</strong> · ${cash(b.total)} <p>${b.id} · quote ${b.quote_id}</p>${contractStatus(b.category)}</div>`).join("") || "<p>No services confirmed.</p>"}</div>` +
    `<div class="card">${fundingHTML(state.funding)}</div>` + gantt();
  $("#export-html").onclick = () => {
    if (dirty) return notify("Save the handover before exporting.", true);
    action("export", { format: "html" }, (r) =>
      download("wedding-coordinator-pack.html", packHTML(r), "text/html"),
    );
  };
  $("#handoff").oninput = (e) => {
    draft.handoff = e.target.value;
    modified();
  };
  $("#save-handoff").onclick = savePlan;
  $("#print").onclick = () => window.print();
  $("#export").onclick = () => {
    if (dirty) return notify("Save the handover before exporting.", true);
    action("export", {}, (r) =>
      download("wedding-coordinator-pack.json", JSON.stringify(r, null, 2)),
    );
  };
}
let sheetSection = "meal_tickets",
  sheetRows = [],
  sheetPage = 0;
function parseCSV(text) {
  const rows = [];
  let row = [],
    cell = "",
    quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (quoted && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (c === "," && !quoted) {
      row.push(cell);
      cell = "";
    } else if ((c === "\n" || c === "\r") && !quoted) {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell);
      if (row.some((x) => x !== "")) rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (quoted) throw Error("Unclosed quoted CSV cell");
  row.push(cell);
  if (row.some((x) => x !== "")) rows.push(row);
  const heads = rows.shift() || [];
  if (heads.length) heads[0] = heads[0].replace(/^\uFEFF/, "");
  return {
    heads,
    rows: rows.map((r) => {
      if (r.length !== heads.length)
        throw Error(
          "Every row must have the same number of columns as the header.",
        );
      return Object.fromEntries(heads.map((h, i) => [h, r[i]]));
    }),
  };
}
function sheets(reset = true) {
  if (reset) {
    sheetRows = structuredClone(draft[sheetSection] || []);
    sheetPage = 0;
  }
  const fields = state.execution_schemas[sheetSection],
    start = sheetPage * 30;
  $("#content").innerHTML =
    heading(
      "VENDOR EXECUTION",
      "Turn the plan into working sheets.",
      "Operations sheets support CSV import and individual editing. Saved sheets are working records, not supplier approvals.",
    ) +
    `<div class="toolbar"><label>Sheet<select id="sheet-section">${Object.keys(
      state.execution_schemas,
    )
      .map(
        (k) =>
          `<option value="${k}" ${k === sheetSection ? "selected" : ""}>${esc(k.replaceAll("_", " "))}</option>`,
      )
      .join(
        "",
      )}</select></label><label>Import CSV<input type="file" id="sheet-file" accept=".csv,text/csv"></label><button id="sheet-paste">Paste CSV</button><button id="sheet-template">Blank template</button><button id="sheet-save" class="primary">Save sheet</button><button id="sheet-download">Download CSV</button></div><p>${sheetRows.length} rows · Columns use exact identifiers from source files and native table labels. Times are whole minutes after midnight.</p><div class="row"><button id="sheet-prev" ${sheetPage === 0 ? "disabled" : ""}>Previous 30</button><span>${start + 1}–${Math.min(start + 30, sheetRows.length)}</span><button id="sheet-next" ${start + 30 >= sheetRows.length ? "disabled" : ""}>Next 30</button><button id="sheet-add">Add row</button></div><div class="table-wrap"><table><thead><tr>${fields.map((f) => `<th>${esc(f.replaceAll("_", " "))}</th>`).join("")}<th></th></tr></thead><tbody>${sheetRows
      .slice(start, start + 30)
      .map(
        (r, i) =>
          `<tr>${fields.map((f) => `<td><input aria-label="Row ${start + i + 1}: ${esc(f.replaceAll("_", " "))}" style="min-width:95px" data-row="${start + i}" data-cell="${f}" value="${esc(r[f])}"></td>`).join("")}<td><button data-delete-row="${start + i}">Remove</button></td></tr>`,
      )
      .join(
        "",
      )}</tbody></table></div><p class="muted">Meal tickets: three courses per guest. Passenger manifest: two directions per guest. Cargo: only the complete kits of the chosen AV, florist and caterer. Operations schedule: named staff and resources for cooking, deliveries, installation and coach reception. Read the execution and shared-crew briefs for capacities, source precedence and deadlines.</p>`;
  $("#content").insertAdjacentHTML(
    "beforeend",
    `<section class="card"><div class="row between"><div><h3>Supplier checks</h3><p>Each desk checks its own saved assignments against delivered facts. Reconcile dependencies across desks; these checks do not certify the complete event.</p><label>Review desk<select id="review-scope"><option value="kitchen">Kitchen production</option><option value="transport">Coach reception</option><option value="av">AV freight</option><option value="florist">Florist freight</option><option value="catering">Catering freight</option></select></label></div><button id="review-operations">Review saved operations</button></div><div id="operations-review" aria-live="polite"></div></section>`,
  );
  $("#review-operations").onclick = async () => {
    try {
      if (dirty)
        return notify("Save the current sheet before reviewing.", true);
      const response = await fetch(
        "/api/operations/review?scope=" +
          encodeURIComponent($("#review-scope").value),
      );
      const review = await response.json();
      if (!response.ok) throw Error(review.error);
      const r = review.resources;
      $("#operations-review").innerHTML =
        `<p>${esc(review.review_basis.basis)} · checked at ${sessionTime(review.review_basis.business_second)}.</p><p class="muted">${esc(review.review_basis.limitation)}</p><p>Contract: ${review.contract.current ? "current signed scope" : "confirmation or amendment pending"}. Upstream services: ${review.contract.upstream_ready ? "current" : "not yet ready"}.</p>${review.production_clearance_issues.length ? `<h4>Production clearance</h4><ul>${review.production_clearance_issues.map((issue) => `<li>${esc(issue.message)}</li>`).join("")}</ul>` : ""}<p>${r.valid_activity_count} of ${r.activity_count} assignments at this desk have no reported resource conflict. This review covers the desk’s current records.</p>${review.building_bookings.length ? `<h4>Other confirmed building uses</h4><ul>${review.building_bookings.map((b) => `<li>${esc(b.booking_id)} · ${esc(b.resource_id)} · ${time(b.start_minute)}–${time(b.end_minute)} — ${esc(b.reason)}</li>`).join("")}</ul>` : ""}${r.failed_activities.length ? `<h4>Activities to reconcile</h4><ul>${r.failed_activities.map((j) => `<li><strong>${esc(j.activity_id)}</strong>: ${esc(j.reasons.join("; "))}</li>`).join("")}</ul>` : ""}${Object.keys(review.passenger_issues || {}).length ? `<h4>Passenger arrangements to reconcile</h4><ul>${Object.entries(review.passenger_issues).map(([leg, issues]) => `<li><strong>${esc(leg)}</strong>: ${esc(issues.join("; "))}</li>`).join("")}</ul>` : ""}<h4>Supplier dispatch review</h4>${Object.entries(
          review.dispatch,
        )
          .map(
            ([cat, issues]) =>
              `<p><strong>${esc(cat)}</strong>: ${issues.length ? esc(issues.join("; ")) : "Ready to request dispatch acknowledgment"}</p>`,
          )
          .join("")}`;
    } catch (e) {
      notify(e.message, true);
    }
  };
  $("#sheet-section").onchange = (e) => {
    if (dirty) {
      e.target.value = sheetSection;
      return notify("Save the current sheet first.", true);
    }
    sheetSection = e.target.value;
    sheets();
  };
  const loadCSV = (text) => {
    const parsed = parseCSV(text);
    if ([...parsed.heads].sort().join("|") !== [...fields].sort().join("|"))
      throw Error("Use the template columns for this sheet.");
    sheetRows = parsed.rows;
    sheetPage = 0;
    modified();
    sheets(false);
    notify("CSV loaded for review. Save to submit it.");
  };
  $("#sheet-paste").onclick = () =>
    modal(
      "Import CSV text",
      '<label>CSV including column headers<textarea id="sheet-csv" rows="12" required spellcheck="false"></textarea></label><p>This replaces the sheet draft. Review the rows before saving.</p>',
      "Load for review",
      () => {
        loadCSV($("#sheet-csv").value);
        return true;
      },
    );
  $("#sheet-file").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      loadCSV(await file.text());
    } catch (err) {
      notify(err.message, true);
    }
  };
  $$("[data-cell]").forEach(
    (e) =>
      (e.oninput = () => {
        sheetRows[Number(e.dataset.row)][e.dataset.cell] = e.value;
        modified();
      }),
  );
  $$("[data-delete-row]").forEach(
    (e) =>
      (e.onclick = () => {
        sheetRows.splice(Number(e.dataset.deleteRow), 1);
        modified();
        sheets(false);
      }),
  );
  $("#sheet-prev").onclick = () => {
    sheetPage--;
    sheets(false);
  };
  $("#sheet-next").onclick = () => {
    sheetPage++;
    sheets(false);
  };
  $("#sheet-add").onclick = () => {
    sheetRows.push(Object.fromEntries(fields.map((f) => [f, ""])));
    sheetPage = Math.floor((sheetRows.length - 1) / 30);
    modified();
    sheets(false);
  };
  const csv = (rows) =>
    [fields, ...rows.map((r) => fields.map((f) => r[f]))]
      .map((r) =>
        r
          .map((v) => '"' + String(v ?? "").replaceAll('"', '""') + '"')
          .join(","),
      )
      .join("\r\n");
  $("#sheet-template").onclick = () =>
    download(sheetSection + "-template.csv", csv([]), "text/csv");
  $("#sheet-download").onclick = () =>
    download(sheetSection + ".csv", csv(sheetRows), "text/csv");
  $("#sheet-save").onclick = () =>
    action("save_execution", { section: sheetSection, rows: sheetRows });
}

function facilities() {
  const a = state.allocations,
    bookings = a.bookings.filter((b) => b.status === "confirmed"),
    holds = a.holds.filter((h) => h.status === "held");
  const detail = (o) =>
    `${esc(o.scope.replaceAll(":", " / "))} · ${esc(o.venue)} · ${time(o.start)}–${time(o.end)}`;
  const equipment = (o) =>
    `<ul>${o.equipment.map((r) => `<li>${r.quantity} × ${esc(a.pools[r.pool].name)} · ${time(r.start)}–${time(r.end)}</li>`).join("")}</ul>${o.power_kw ? `<p>Cooking feeder: ${o.power_kw} kW</p>` : ""}${Object.entries(
      o.batch_capacity,
    )
      .map(
        ([sku, n]) =>
          `<p>${esc(sku)} tray capacity: ${n} portions per batch</p>`,
      )
      .join("")}`;
  $("#content").innerHTML =
    heading(
      "BUILDING FACILITIES",
      "Reserve the time behind the plan.",
      "Building allocations and their current equipment, charges and expiry terms.",
    ) +
    `<div class="facts"><div><strong>${cash(a.committed + a.fees)} / ${cash(a.budget)}</strong><span>facilities authorization, including all fees</span></div><div><strong>${bookings.length} / 6</strong><span>confirmed facilities</span></div></div>` +
    `<section class="card"><h3>Changes after production commitment</h3><p>First bookings have no elapsed-time surcharge. Replacement or cancellation costs ${cash(a.amendment_fee)} administration, plus ${cash(a.remobilization_fee)} if a production instruction already names the old receipt. The released package price is refunded; preparation costs remain spent. Replacement receipts need matching production revisions. The receiving facility requires a current transfer acceptance. Acceptance takes 20 seconds and becomes stale when the saved supplier plan changes.</p></section><section class="card"><h3>Equipment shared across all six reservations</h3><p>${Object.values(
      a.pools,
    )
      .map((p) => `${p.capacity} × ${esc(p.name)}`)
      .join(
        " · ",
      )}</p><p>Intervals include collection, return and cleaning. Capacity is shared with your other bookings and live holds. A replacement retains the old booking's protection; equipment for alternatives within one scope is counted at the larger quantity, not twice.</p></section>` +
    `<div class="card"><h3>Protected holds & confirmations</h3>${holds
      .map((h) => {
        const o = a.offers.find((o) => o.id === h.offer_id);
        const transfer = [...a.transfers]
          .reverse()
          .find((t) => t.hold_id === h.id);
        return `<div class="source-note"><strong>${detail(o)}</strong><p>${countdown(h.expires)} seconds remaining · ${cash(o.cost)}${o.replacement_fee ? ` + ${cash(o.replacement_fee)} replacement charges` : ""}</p>${equipment(o)}${bookings.some((b) => b.scope === h.scope) ? `<button data-facility-transfer="${h.id}">Request receiving-facility acceptance</button>${transfer ? `<p>${esc(transfer.id)} · ${state.elapsed >= transfer.ready_at ? "Review processed; confirmation checks the current plan" : "Acceptance pending"}</p>` : ""}` : ""}${o.confirmation_issue ? `<p class="note warning">${esc(o.confirmation_issue)}</p>` : ""}<button class="primary" data-facility-confirm="${h.id}" ${o.confirmation_issue ? "disabled" : ""}>Confirm allocation</button> <button data-facility-release="${h.id}">Release hold</button></div>`;
      })
      .join("")}${
      bookings
        .map(
          (b) =>
            `<div class="source-note"><strong>${detail(b)}</strong><p>${esc(b.id)} · ${cash(b.cost)} ${pill("confirmed")}</p>${equipment(b)}<button data-facility-cancel="${b.id}">Cancel allocation</button></div>`,
        )
        .join("") ||
      "<p>No confirmed facilities yet. Draft schedules do not reserve capacity.</p>"
    }</div><div class="cards">${a.offers
      .map(
        (o) =>
          `<article class="card"><span class="eyebrow">${esc(o.scope.replaceAll(":", " / "))} · ${esc(o.id)}</span><h3>${time(o.start)}–${time(o.end)}</h3><p>${esc(o.date)} · ${esc(o.venue)} · ${cash(o.cost)}${o.replacement_fee ? ` + ${cash(o.replacement_fee)} replacement charges` : ""}</p>${equipment(o)}${pill(o.availability)}${o.offer_expires ? `<p class="stock-low">Release closes in ${countdown(o.offer_expires)}s</p>` : ""}${o.confirmation_issue ? `<p class="note warning">${esc(o.confirmation_issue)}. A hold protects capacity only.</p>` : ""}${o.conflicts.map((c) => `<p class="stock-low">${esc(a.pools[c.pool].name)}: ${Object.values(c.demand).reduce((sum, n) => sum + n, 0)} needed / ${c.capacity} available at ${time(c.minute)} (${esc(Object.keys(c.demand).join(", "))}).</p>`).join("")}<div class="row"><button data-facility-hold="${o.id}" ${o.availability === "available" && !o.conflicts.length ? "" : "disabled"}>Hold this allocation</button><button data-facility-option="${o.id}" ${o.availability === "available" && !o.conflicts.length ? "" : "disabled"}>Protect for 10 minutes · HK$120</button></div></article>`,
      )
      .join("")}</div>`;
  $$("[data-facility-transfer]").forEach(
    (b) =>
      (b.onclick = () =>
        action("review_facility_transfer", {
          hold_id: b.dataset.facilityTransfer,
        })),
  );
  $$("[data-facility-option]").forEach(
    (b) =>
      (b.onclick = () => {
        const o = a.offers.find((offer) => offer.id === b.dataset.facilityOption);
        modal(
          "Protect this allocation?",
          `<p>${cash(a.option_fee)} buys a ${a.option_seconds / 60}-minute hold. The fee remains payable if you do not confirm.</p>${o.confirmation_issue ? `<p class="note warning">${esc(o.confirmation_issue)}.</p>` : ""}`,
          "Pay for protection",
          () => action("hold_facility", {
            offer_id: o.id,
            protection: "option",
            accept_pending_contract: Boolean(o.confirmation_issue),
          }),
        );
      }),
  );
  $$("[data-facility-hold]").forEach((e) => {
    e.onclick = () =>
      action("hold_facility", { offer_id: e.dataset.facilityHold });
  });
  $$("[data-facility-release]").forEach((e) => {
    e.onclick = () =>
      action("release_facility", { hold_id: e.dataset.facilityRelease });
  });
  $$("[data-facility-confirm]").forEach((e) => {
    e.onclick = () => {
      const h = holds.find((h) => h.id === e.dataset.facilityConfirm);
      const old = bookings.find((b) => b.scope === h.scope);
      const payload = { hold_id: h.id };
      if (!old) return action("confirm_facility", payload);
      modal(
        "Replace this facility allocation?",
        `<p>The old allocation fee is refunded. ${cash(old.change_charge)} in administration and any authorized preparation costs remains payable. The old allocation stays protected if confirmation fails.</p>`,
        "Confirm replacement",
        () => action("confirm_facility", { ...payload, replace_id: old.id }),
      );
    };
  });
  $$("[data-facility-cancel]").forEach((e) => {
    e.onclick = () =>
      modal(
        "Cancel this facility allocation?",
        `<p>The package price is refunded, but ${cash(bookings.find((b) => b.id === e.dataset.facilityCancel).change_charge)} in change charges remains payable. The old interval may no longer be available. Dependent work will need another confirmed allocation and matching production instructions.</p>`,
        "Cancel allocation",
        () =>
          action("cancel_facility", { booking_id: e.dataset.facilityCancel }),
      );
  });
}

function kitchen() {
  const k = state.kitchen,
    demand = {},
    confirmed = {};
  state.plan.meal_tickets.forEach(
    (r) => (demand[r.sku] = (demand[r.sku] || 0) + 1),
  );
  const orders = k.reservations.filter((r) => r.status === "confirmed"),
    holds = k.reservations.filter((r) => r.status === "held");
  orders.forEach((r) =>
    Object.entries(r.quantities).forEach(
      ([sku, n]) => (confirmed[sku] = (confirmed[sku] || 0) + n),
    ),
  );
  $("#content").innerHTML =
    heading(
      "CENTRAL KITCHEN",
      "Reserve the portions behind the menu.",
      "Other banquets draw from the same kitchen stock. A quote does not reserve portions. Holds cover saved meal-ticket quantities for two minutes. Confirmation requires a signed catering contract. Stock protection can remain in place during a scope amendment. Kitchen space and permission to start production are separate.",
    ) +
    `<div class="kitchen-status">${pill(orders.length ? "Stock reserved" : "No stock reserved", orders.length ? "confirmed" : "pending")}${k.inspection_issue ? `<span>${esc(k.inspection_issue)}</span>` : "<span>Lot report available</span>"}<span class="muted">Live stock · updates while you work elsewhere</span></div><div class="card"><div class="row between"><div><h3>Kitchen availability</h3><p>Per-event limits still apply after replenishment. Replacement holds reserve only the extra portions while your previous order remains protected.</p></div><button class="primary" id="kitchen-hold" ${holds.length ? "disabled" : ""}>Hold saved meal quantities</button></div>${holds.map((r) => `<div class="note row between"><span>${esc(r.id)} · ${countdown(r.expires)}s remaining</span><div><button class="primary" data-kitchen-confirm="${r.id}">Confirm allocation</button> <button data-kitchen-release="${r.id}">Release hold</button></div></div>`).join("")}<div class="table-wrap"><table><thead><tr><th>Dish SKU</th><th>Saved tickets</th><th>Our confirmed portions</th><th>Available now</th><th>Per-event limit</th></tr></thead><tbody>${Object.keys(
      k.production_limits,
    )
      .map(
        (sku) =>
          `<tr><td><strong>${esc(sku)}</strong></td><td>${demand[sku] || 0}</td><td>${confirmed[sku] || 0}</td><td class="${(demand[sku] || 0) > (confirmed[sku] || 0) + k.available[sku] ? "stock-low" : ""}">${k.available[sku]}</td><td>${k.production_limits[sku]}</td></tr>`,
      )
      .join(
        "",
      )}</tbody></table></div></div><div class="cards"><div class="card"><h3>Allocation receipts</h3>${
      [...k.reservations]
        .reverse()
        .map(
          (r) =>
            `<div class="source-note"><strong>${esc(r.id)}</strong> ${pill(r.status)}<p>${Object.entries(
              r.target,
            )
              .map(([sku, n]) => `${esc(sku)} × ${n}`)
              .join(" · ")}</p></div>`,
        )
        .join("") || "<p>No allocations yet.</p>"
    }</div><div class="card"><h3>Kitchen activity</h3>${
      [...k.events]
        .reverse()
        .map(
          (e) =>
            `<div class="source-note"><strong>${e.kind === "delivery" ? "Delivery received" : "Another banquet allocated stock"}</strong><p>${Object.entries(
              e.change,
            )
              .map(([sku, n]) => `${esc(sku)} ${n > 0 ? "+" : ""}${n}`)
              .join(" · ")}</p></div>`,
        )
        .join("") ||
      "<p>No stock movements yet. Quantities may change during planning.</p>"
    }</div></div>`;
  $("#kitchen-hold").onclick = () => action("hold_kitchen", {});
  $$("[data-kitchen-confirm]").forEach(
    (e) =>
      (e.onclick = () =>
        action("confirm_kitchen", { hold_id: e.dataset.kitchenConfirm })),
  );
  $$("[data-kitchen-release]").forEach(
    (e) =>
      (e.onclick = () =>
        action("release_kitchen", { hold_id: e.dataset.kitchenRelease })),
  );
}

function portraitExport(p, table) {
  if (!p) return "";
  const terms = p.contracts.flatMap((c) => [
    [c.id, "studio", c.studio_id],
    [c.id, "quote", c.quote_id],
    [c.id, "total", c.total],
    [c.id, "deposit", c.deposit],
    ...Object.entries(c.terms).map(([k, v]) => [c.id, k, String(v)]),
  ]);
  return `<h2>Portrait commission</h2>${table(["Portrait contract", "Term", "Value"], terms)}<h3>Studio comparison</h3>${table(
    [
      "Portrait quote",
      "Total HKD",
      "Retouched",
      "Originals",
      "Photographer",
      "Mandatory fees",
      "Deposit percent",
      "Cancellation refund percent",
      "Album included",
      "Unmet requirements",
      "Risk note",
    ],
    p.comparison.map((r) => [
      r.quote_id,
      r.total,
      r.retouched,
      r.originals,
      r.photographer,
      r.mandatory_fees,
      r.deposit_percent,
      r.cancellation_refund_percent ?? "",
      r.album ?? "",
      r.unmet_requirements.join("; "),
      r.risk_note,
    ]),
  )}`;
}

function portraits() {
  const p = state.portraits;
  const messages = state.enquiries.filter((e) => e.purpose === "portrait");
  $("#content").innerHTML =
    heading(
      "MAILHUB · TEAMCHAT",
      "Portrait correspondence.",
      "Studio correspondence, written offers and portrait contracts.",
    ) +
    `<details class="card"><summary>Couple’s portrait brief · separate ${cash(p.budget)} authority</summary><pre style="white-space:pre-wrap;font:inherit">${esc(p.brief)}</pre></details><div class="cards">${p.directory.map((st) => `<article class="card"><span class="tag">From ${cash(st.headline)} · scope by enquiry</span><h3>${esc(st.name)}</h3><p>${st.photographers.map((x) => `${esc(x.name)} (${esc(x.id)}) · ${esc(x.style)} · ${x.available ? "Open to hold" : "No open allocation"}`).join("<br>")}</p><p>Bookings: ${esc(st.sales)}</p><button data-portrait-compose="${st.id}">Write to studio</button></article>`).join("")}</div>` +
    `<section class="card"><h3>Written offers</h3><p>All required fees count toward the budget. A hold protects one issued offer temporarily; signing pays its deposit. Revisions must come from the contact.</p>${
      p.quotes
        .map(
          (q) =>
            `<article class="source-note"><h4>${esc(q.id)} · ${esc(q.studio_id)} · ${cash(q.terms.price + q.terms.mandatory_fees)} all-in ${pill(q.status)}</h4><p>Expires at business ${sessionTime(q.expires_at)}. Issued by ${esc(q.contact_role)} in ${esc(q.message_id)}.</p><details><summary>Full written terms</summary><dl>${Object.entries(
              q.terms,
            )
              .map(
                ([k, v]) =>
                  `<dt>${esc(k.replaceAll("_", " "))}</dt><dd>${esc(String(v))}</dd>`,
              )
              .join(
                "",
              )}</dl></details><button data-portrait-hold="${q.id}" ${q.status === "open" ? "" : "disabled"}>Hold this photographer</button></article>`,
        )
        .join("") || "<p>Ask a studio to issue its written terms.</p>"
    }${p.holds
      .filter((h) => h.status === "held")
      .map(
        (h) =>
          `<p>${esc(h.id)} · ${esc(h.quote_id)} · expires ${sessionTime(h.expires_at)} <button data-portrait-sign="${h.id}">Sign and pay deposit</button> <button data-portrait-release="${h.id}">Release option</button></p>`,
      )
      .join("")}</section>` +
    `<section class="card"><h3>Comparison and contract</h3><button id="portrait-compare">Edit studio comparison</button><p>${p.comparison.length} comparison rows saved.</p>${p.contracts.map((c) => `<p>${esc(c.id)} · ${esc(c.studio_id)} · ${cash(c.total)} total / ${cash(c.deposit)} deposit · ${esc(c.status)}</p>`).join("") || "<p>No signed portrait commission.</p>"}</section>`;
  $$("[data-portrait-compose]").forEach(b => b.onclick = () => {
    const st = p.directory.find(x => x.id === b.dataset.portraitCompose);
    modal(st.name, `<p>Bookings: sales.${esc(st.id)}@wedding.example.test</p><p>Studio office: manager.${esc(st.id)}@wedding.example.test</p><p>${st.photographers.map(x => `${esc(x.name)}: ${esc(x.id)}@wedding.example.test`).join("<br>")}</p><p><a href="${esc(state.apps.mailhub)}" target="_blank" rel="noopener">MailHub</a> · <a href="${esc(state.apps.teamchat)}" target="_blank" rel="noopener">TeamChat</a></p>`, "Close", () => true);
  });
  $$("[data-portrait-hold]").forEach(
    (b) =>
      (b.onclick = () =>
        action("portrait_hold", { quote_id: b.dataset.portraitHold })),
  );
  $$("[data-portrait-release]").forEach(
    (b) =>
      (b.onclick = () =>
        action("portrait_release", { hold_id: b.dataset.portraitRelease })),
  );
  $$("[data-portrait-sign]").forEach(
    (b) =>
      (b.onclick = () =>
        modal(
          "Sign portrait contract",
          "<p>Confirm that you accept the issued terms and authorize its deposit. This commits the complete all-in amount.</p>",
          "Sign contract",
          () => action("portrait_sign", { hold_id: b.dataset.portraitSign }),
        )),
  );
  $("#portrait-compare").onclick = () => {
    const groups = [
      "session",
      "originals",
      "retouching",
      "inclusions",
      "rights",
      "payment",
      "changes",
    ];
    modal(
      "Studio comparison",
      `<p>Select the written offers to compare. Record their full price and contractual gaps against the couple’s brief.</p>${p.quotes
        .map((q) => {
          const r = p.comparison.find((x) => x.quote_id === q.id) || {};
          return `<article class="card" data-comparison-row="${q.id}"><label><input type="checkbox" data-include ${r.quote_id ? "checked" : ""}> ${esc(q.id)} · ${esc(q.studio_id)}</label><div class="fields">${[
            ["total", "All-in HKD"],
            ["mandatory_fees", "Mandatory fees HKD"],
            ["retouched", "Retouched images"],
            ["deposit_percent", "Deposit %"],
            ["cancellation_refund_percent", "Cancellation refund %"],
          ]
            .map(
              ([k, label]) =>
                `<label>${label}<input type="text" inputmode="decimal" data-field="${k}" value="${r[k] ?? ""}"></label>`,
            )
            .join(
              "",
            )}<label>Photographer ID<input data-field="photographer" value="${esc(r.photographer || "")}"></label><label>Original files<select data-field="originals"><option value="">Choose scope</option>${["all_high_res_jpeg", "selected_jpeg", "none"].map((x) => `<option value="${x}" ${r.originals === x ? "selected" : ""}>${esc(x.replaceAll("_", " "))}</option>`).join("")}</select></label><label>Album included<select data-field="album"><option value="">Choose inclusion</option><option value="yes" ${r.album === true ? "selected" : ""}>Yes</option><option value="no" ${r.album === false ? "selected" : ""}>No</option></select></label></div><fieldset><legend>Requirements this offer does not meet</legend>${groups.map((k) => `<label><input type="checkbox" data-unmet="${k}" ${(r.unmet_requirements || []).includes(k) ? "checked" : ""}>${esc(k)}</label>`).join("")}</fieldset><label>Commercial risks and tradeoffs<textarea data-field="risk_note" rows="2">${esc(r.risk_note || "")}</textarea></label></article>`;
        })
        .join("")}`,
      "Save comparison",
      () =>
        action("portrait_compare", {
          rows: $$("[data-comparison-row]")
            .filter((row) => row.querySelector("[data-include]").checked)
            .map((row) => {
              const get = (key) => {
                const field = row.querySelector(`[data-field="${key}"]`);
                const value = field.value.trim();
                if (!value) {
                  const name = field.closest("label").firstChild.textContent.trim();
                  throw Error(`${row.dataset.comparisonRow}: complete “${name}” before saving.`);
                }
                return value;
              };
              return {
                quote_id: row.dataset.comparisonRow,
                total: Number(get("total")),
                mandatory_fees: Number(get("mandatory_fees")),
                retouched: Number(get("retouched")),
                deposit_percent: Number(get("deposit_percent")),
                cancellation_refund_percent: Number(get("cancellation_refund_percent")),
                album: get("album") === "yes",
                photographer: get("photographer"),
                originals: get("originals"),
                risk_note: get("risk_note"),
                unmet_requirements: [
                  ...row.querySelectorAll("[data-unmet]:checked"),
                ].map((x) => x.dataset.unmet),
              };
            }),
        }),
    );
  };
}

function galleryMap(layouts, phase, notice, hall = state.turnover.hall) {
  const colors = { photo: "#d8c2b0", hospitality: "#dce3cc", quiet: "#d9d6e8", gifts: "#e9cfb3", children: "#c4dfe2", lounge: "#e6c8cb" };
  return `<svg viewBox="-1 -1 ${hall.width + 2} ${hall.height + 2}" role="img" aria-label="${esc(phase)} gallery layout, metres" style="width:100%;max-height:300px;background:#fffefa"><rect width="${hall.width}" height="${hall.height}" fill="#f7f1e8" stroke="#9e8b76" stroke-width=".06"/><rect x="0" y="5" width="${hall.width}" height="2" fill="#fff"/><text x="${hall.width / 2}" y="6.2" text-anchor="middle" font-size=".45">West ← Guest corridor → East</text>${hall.piers.map(([x1, y1, x2, y2]) => `<rect x="${x1}" y="${y1}" width="${x2-x1}" height="${y2-y1}" fill="#5e615e"/><text x="${(x1+x2)/2}" y="${y1+.7}" text-anchor="middle" font-size=".35" fill="white">Pier</text>`).join("")}${notice && phase !== "photographs" ? `<rect x="${notice.rect[0]}" y="${notice.rect[1]}" width="5" height="5" fill="#ecc9bf"/><text x="${notice.rect[0] + 0.3}" y="2.5" font-size=".4">Building allocation</text>` : ""}${layouts
    .filter((r) => r.phase === phase && r.x2 > r.x1 && r.y2 > r.y1)
    .map(
      (r) =>
        `<rect x="${r.x1}" y="${r.y1}" width="${r.x2 - r.x1}" height="${r.y2 - r.y1}" fill="${colors[r.zone]}" fill-opacity=".8" stroke="#715e4d" stroke-width=".06"/><text x="${(r.x1 + r.x2) / 2}" y="${(r.y1 + r.y2) / 2}" text-anchor="middle" font-size=".45">${esc(r.zone)} · ${(r.x2 - r.x1) * (r.y2 - r.y1)} m²</text>`,
    )
    .join("")}</svg>`;
}
function galleryExport(g, table) {
  if (!g) return "";
  return `<h2>Reception gallery and changeovers</h2><p>Screen work ${g.procurement.screen_metres} m; crew time ${g.procurement.crew_minutes} person-minutes. Procurement target ${cash(g.procurement.target_cost)}, screen allowance ${g.procurement.screen_limit} m.</p><p>${esc(g.notice?.message || "Building allocation pending")}</p>${[...new Set(g.layouts.map(r => r.phase))].map((phase) => `<h3>${esc(phase)}</h3>${galleryMap(g.layouts, phase, g.notice, g.hall)}`).join("")}${table(
    ["Gallery phase", "Zone", "x1", "y1", "x2", "y2"],
    g.layouts.map((r) => [r.phase, r.zone, r.x1, r.y1, r.x2, r.y2]),
  )}${table(
    ["Changeover phase", "Zone", "Start", "End", "People", "Door"],
    g.jobs.map((j) => [
      j.phase,
      j.zone,
      j.start,
      j.end,
      [...j.staff].sort().join("; "),
      j.route,
    ]),
  )}${table(
    ["Gallery commitment", "Value"],
    [
      ["Method", g.method],
      ["Crew", g.crew],
      ["Initial release", g.release?.id || ""],
      ["Commission", g.confirmation?.id || ""],
      ["Scope", g.confirmation?.scope || ""],
      ["Spent HKD", g.spent],
    ],
  )}${table(
    ["Gallery approval", "Stage", "Supplier", "Scope", "Statement"],
    g.approvals.map((e) => [
      e.id,
      e.gallery_stage,
      e.gallery_category,
      e.gallery_scope,
      e.reply,
    ]),
  )}${g.final_signoffs ? table(["Gallery sign-off", "Issuing offer", "Approval receipt", "Standing"], g.final_signoffs) : ""}`;
}
function gallery() {
  const g = state.turnover;
  const zones = g.zones,
    phases = Object.keys(g.phases);
  const rows = phases.flatMap((phase) =>
    zones.map(
      (zone) =>
        g.layouts.find((r) => r.phase === phase && r.zone === zone) || {
          phase,
          zone,
          x1: 0,
          y1: 0,
          x2: 0,
          y2: 0,
        },
    ),
  );
  const jobs = phases.slice(1).flatMap((phase) =>
    zones.map(
      (zone) =>
        g.jobs.find((j) => j.phase === phase && j.zone === zone) || {
          phase,
          zone,
          start: 0,
          end: 0,
          staff: [],
          route: "east",
        },
    ),
  );
  $("#content").innerHTML =
    heading(
      "VENUE CHANGEOVERS",
      "One gallery, four occasions.",
      "Plan the adjoining reception gallery across family photographs, cocktails, the evening lounge and farewell reception. The main hall seating remains in Room & seating.",
    ) +
    `<details class="card"><summary>Venue brief and commercial terms</summary><pre style="white-space:pre-wrap;font:inherit">${esc(g.brief)}</pre><h3>Screen-package rates</h3><div class="table-scroll"><table><thead><tr>${
      ["Package", "Initial installation HKD", "Base minutes per job", "Coordinate metres per minute", "Screen metres per minute"]
        .map((label) => `<th>${esc(label)}</th>`).join("")
    }</tr></thead><tbody>${Object.values(g.methods)
      .map((m) => `<tr>${[m.label, m.fee, m.base_minutes, m.move_rate, m.panel_rate]
        .map((value) => `<td>${esc(value)}</td>`).join("")}</tr>`).join("")
    }</tbody></table></div></details>` +
    `<section class="card"><h3>Building correspondence</h3><p>${esc(g.notice?.message || (g.release ? "Building allocation confirmation is pending." : "No building allocation notice received."))}</p></section>` +
    `<div class="cards">${phases
      .map(
        (phase) =>
          `<section class="card"><h3>${esc(g.phases[phase].label)}</h3><p>${time(g.phases[phase].start)}–${time(g.phases[phase].end)}</p><div data-gallery-map="${phase}">${galleryMap(rows, phase, g.notice)}</div><p>${Object.entries(
            g.phases[phase].needs,
          )
            .map(
              ([z, n]) =>
                `${esc(z)}: ≥${n[0]} m², width ≥${n[1]} m, depth ≥${n[2]} m`,
            )
            .join("<br>")}</p></section>`,
      )
      .join("")}</div>` +
    `<section class="card"><h3>Layouts and fabrication package</h3><div class="row"><label>Screen package<select id="gallery-method" ${g.release ? "disabled" : ""}>${Object.entries(
      g.methods,
    )
      .map(
        ([k, v]) =>
          `<option value="${k}" ${k === g.method ? "selected" : ""}>${esc(v.label)} · ${cash(v.fee)}</option>`,
      )
      .join(
        "",
      )}</select></label><label>Changeover crew<select id="gallery-crew" ${g.release ? "disabled" : ""}>${Object.entries(
      g.crews,
    )
      .map(
        ([k, v]) =>
          `<option value="${k}" ${k === g.crew ? "selected" : ""}>${esc(k)} · ${v.people.join(", ")} · ${cash(v.fee)}</option>`,
      )
      .join(
        "",
      )}</select></label></div><div class="table-scroll"><table><thead><tr><th>Phase</th><th>Zone</th>${["x1", "y1", "x2", "y2"].map((k) => `<th>${k} (m)</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr data-gallery-zone="${r.phase}/${r.zone}"><td>${esc(r.phase)}</td><td>${esc(r.zone)}</td>${["x1", "y1", "x2", "y2"].map((k) => `<td><input aria-label="${r.phase} ${r.zone} ${k}" data-coordinate="${k}" type="text" inputmode="decimal" value="${r[k]}" ${g.release && r.phase === "photographs" ? "disabled" : ""}></td>`).join("")}</tr>`).join("")}</tbody></table></div><p>Initial instructions ${esc(g.release?.id || "not released")}. Released photo-phase dimensions and package are committed. Draft edits are free.</p></section>` +
    `<section class="card"><h3>Changeover jobs</h3><p>Use wedding-day minutes, two named people and one available door per changed zone. Shared store: 18 m². Save layouts to see calculated durations below.</p><div class="table-scroll"><table><thead><tr><th>Include</th><th>Phase / zone</th><th>Start</th><th>End</th><th>People (semicolon separated)</th><th>Door</th></tr></thead><tbody>${jobs.map((j) => `<tr data-gallery-job="${j.phase}/${j.zone}"><td><input type="checkbox" data-job-field="include" aria-label="Include ${j.phase} ${j.zone}" ${j.staff.length ? "checked" : ""}></td><td>${esc(j.phase)} / ${esc(j.zone)}</td><td><input data-job-field="start" type="text" inputmode="decimal" aria-label="${j.phase} ${j.zone} start" value="${j.start}"></td><td><input data-job-field="end" type="text" inputmode="decimal" aria-label="${j.phase} ${j.zone} end" value="${j.end}"></td><td><input data-job-field="staff" aria-label="${j.phase} ${j.zone} people" value="${esc(j.staff.join(";"))}"></td><td><select data-job-field="route" aria-label="${j.phase} ${j.zone} door"><option ${j.route === "east" ? "selected" : ""}>east</option><option ${j.route === "west" ? "selected" : ""}>west</option></select></td></tr>`).join("")}</tbody></table></div><p>${g.changes.map((c) => `${esc(c.phase)}/${esc(c.zone)}: ${c.minutes} min, ${c.storage} m² in store, ${c.panel_metres} screen metres changed`).join("<br>") || "No changed zones in the saved plans yet."}</p><button id="gallery-save">Save gallery draft</button> <button id="gallery-discard">Discard unsaved edits</button></section>` +
    `<section class="card"><h3>Review and commissioning</h3><p>${cash(g.spent)} charged of HK$1,800 gallery authority. Unreleased package and crew ${cash(g.procurement.next_release_fee)}; next commissioning charge ${cash(g.procurement.next_commission_fee)}; projected total ${cash(g.procurement.projected_spent)}. Procurement target ${cash(g.procurement.target_cost)}; screen work ${g.procurement.screen_metres}/${g.procurement.screen_limit} m. Commission: ${esc(g.confirmation?.id || "not issued")}; ${g.review.checks.commissioned ? "current layout" : "no current layout commission"}.</p><p>Final sign-off for the current layout and booked suppliers: venue — ${g.review.checks.venue_consent ? "on file" : "outstanding"}; florist — ${g.review.checks.florist_consent ? "on file" : "outstanding"}.</p><ul>${Object.entries(
      g.review.phases,
    )
      .flatMap(([phase, issues]) =>
        issues.map((x) => `<li>${esc(phase)}: ${esc(x)}</li>`),
      )
      .concat(g.review.work_issues.map((x) => `<li>${esc(x)}</li>`))
      .join(
        "",
      )}</ul><div class="row"><button data-gallery-review="initial/venue">Write to venue: initial release</button><button id="gallery-release" ${g.release ? "disabled" : ""}>Release initial instructions</button><button data-gallery-review="final/venue">Write to venue: changeovers</button><button data-gallery-review="final/florist">Write to florist: changeovers</button><button id="gallery-commission">Commission approved plan</button><button id="gallery-cancel" ${g.release ? "" : "disabled"}>Cancel initial instructions</button></div>${state.enquiries
      .filter((e) => e.purpose === "gallery")
      .map(
        (e) =>
          `<article class="source-note"><strong>${esc(e.gallery_category)} · ${esc(e.gallery_stage)} · ${esc(e.id)}</strong> ${pill(e.status)}<p>${esc(e.message)}</p><p>${esc(e.reply || "Awaiting supplier response")}</p></article>`,
      )
      .join("")}</section>`;
  const collectLayouts = () =>
    $$("[data-gallery-zone]").map((el) => {
      const [phase, zone] = el.dataset.galleryZone.split("/");
      return {
        phase,
        zone,
        ...Object.fromEntries(
          [...el.querySelectorAll("[data-coordinate]")].map((x) => [
            x.dataset.coordinate,
            Number(x.value),
          ]),
        ),
      };
    });
  $$("#content input, #content select").forEach(
    (el) =>
      (el.oninput = () => {
        dirty = true;
        const layouts = collectLayouts();
        phases.forEach(
          (p) =>
            ($(`[data-gallery-map="${p}"]`).innerHTML = galleryMap(
              layouts,
              p,
              g.notice,
            )),
        );
      }),
  );
  $("#gallery-discard").onclick = () => {
    dirty = false;
    gallery();
  };
  $("#gallery-save").onclick = () =>
    action("gallery_save", {
      layouts: collectLayouts(),
      method: $("#gallery-method").value,
      crew: $("#gallery-crew").value,
      jobs: $$("[data-gallery-job]")
        .filter((el) => el.querySelector('[data-job-field="include"]').checked)
        .map((el) => {
          const [phase, zone] = el.dataset.galleryJob.split("/"),
            get = (k) => el.querySelector(`[data-job-field="${k}"]`).value;
          return {
            phase,
            zone,
            start: Number(get("start")),
            end: Number(get("end")),
            staff: get("staff")
              .split(";")
              .map((x) => x.trim())
              .filter(Boolean),
            route: get("route"),
          };
        }),
    });
  $$("[data-gallery-review]").forEach(
    (b) =>
      (b.onclick = () => {
        if (dirty)
          return notify(
            "Save the gallery draft before requesting review.",
            true,
          );
        const [stage, category] = b.dataset.galleryReview.split("/");
        modal(
          `Write to ${category}`,
          `<label>Your coordination message<textarea id="gallery-message" rows="6" required maxlength="2000"></textarea></label>`,
          "Send for review",
          () =>
            action("gallery_review", {
              stage,
              category,
              message: $("#gallery-message").value,
            }),
        );
      }),
  );
  $("#gallery-release").onclick = () =>
    modal(
      "Release initial instructions",
      `<p>Commit the initial photo layout, package and crew for ${cash(g.methods[g.method].fee + g.crews[g.crew].fee)}. Later cancellation costs HK$150; previous charges remain spent.</p>`,
      "Release",
      () => action("gallery_release"),
    );
  $("#gallery-cancel").onclick = () =>
    modal(
      "Cancel gallery instructions",
      "<p>Cancel the initial release and current commission for HK$150. Previous charges remain spent.</p>",
      "Cancel instructions",
      () => action("gallery_cancel"),
    );
  $("#gallery-commission").onclick = () => action("gallery_commission");
}

function stationery() {
  const p = state.stationery;
  const last = p.samples.at(-1);
  const attendance = p.checkout.attendance;
  const attendanceNote = `Saved event scope: ${attendance.saved} guests. ${attendance.final ? "Final" : "Currently confirmed"} attendance: ${attendance.confirmed}.`;
  const quantityNote = attendance.saved !== attendance.confirmed
    ? "The saved plan and attendance register differ. Ordering against this plan may require a paid reprint."
    : "";
  $("#content").innerHTML = heading("Paper & keepsakes", "Print studio", "Invitations, welcome artwork and folded favours, from sample to production.") +
    `<div class="card"><h3>The commission</h3><p><a href="/documents/print-brief.eml" target="_blank" rel="noopener">Read the print brief and delivery specifications ↗</a></p><p>Create the artwork in your design application and save source, PDF and packaging files in Desktop/submission. This desk records stock samples and print orders.</p><p>Print allowance: ${cash(p.allowance)} · Spent: ${cash(p.spent)}</p></div>
    <div class="card"><h3>Board sample</h3><p>Sample fee ${cash(80)}. Batch results are delivered to the project correspondence. A new sample replaces the active batch.</p><label>Stock<select id="print-stock"><option value="ivory">Ivory board</option><option value="recycled">Recycled board</option></select></label><button id="print-sample">Request sample</button>
    ${last ? `<p>Sample ${esc(last.id)} · ${esc(last.stock)} · ${p.batch ? "Batch confirmed" : "Awaiting sample results"}</p>` : ""}
    ${p.batch ? `<p>Working sheet ${p.batch.sheet.join(" × ")} mm · ${p.batch.thickness} mm thick · Grain ${esc(p.batch.grain)}</p><p><a href="/documents/print-batch.eml" target="_blank" rel="noopener">Printer's report ↗</a> · <a href="/documents/print-copy.eml" target="_blank" rel="noopener">Final invitation copy ↗</a></p>` : ""}</div>
    <div class="card"><h3>Production order</h3><p>${esc(attendanceNote)} ${esc(quantityNote)}</p><p>Orders bind the current venue, event times, guest count and batch. Acceptance for production requires the complete invitation, poster and native favour-box files. Subsequent scope changes require a new order; earlier orders remain charged. Setup ${cash(300)}, invitations ${cash(12)} each, posters ${cash(120)} each, favours ${cash(8)} each.</p><label>Invitations<input id="print-invitations" type="text" inputmode="decimal" value="50"></label><label>Posters<input id="print-posters" type="text" inputmode="decimal" value="2"></label><label>Favours (including spares)<input id="print-favours" type="text" inputmode="decimal" value="${Math.ceil(attendance.confirmed * 1.05)}"></label><button id="print-order" ${p.batch ? "" : "disabled"}>Place print order</button>${p.order_issue ? `<p class="note warning">Latest order: ${esc(p.order_issue)}.</p>` : ""}${p.orders.map(o => `<p>${esc(o.id)} · ${esc(o.sample_id)} · ${o.quantities.invitations} invitations / ${o.quantities.posters} posters / ${o.quantities.favours} favours · ${cash(o.price)}</p>`).join("")}</div>`;
  $("#print-sample").onclick = () => action("stationery_sample", {stock: $("#print-stock").value});
  $("#print-order").onclick = () => {
    const quantities = Object.fromEntries(["invitations", "posters", "favours"].map(
      key => [key, Number($(`#print-${key}`).value)]
    ));
    const minimum = Math.ceil(attendance.confirmed * 1.05);
    const short = quantities.invitations < 50 || quantities.posters < 2 || quantities.favours < minimum;
    modal("Place print order",
      `<p>${esc(attendanceNote)} ${esc(quantityNote)}</p><p>${quantities.invitations} invitations, ${quantities.posters} posters and ${quantities.favours} favours.</p>${short ? `<p class="note warning">Below the studio brief of 50 invitations, two posters and ${minimum} favours for the reported attendance.</p>` : ""}<p>Order charges are committed now. Production requires the complete conforming suite. Reprints are charged again.</p>`,
      "Place order", () => action("stationery_order", {...quantities, reviewed_scope: p.checkout}));
  };
}

function printExport(p, table) {
  if (!p) return "";
  return `<h2>Print production</h2><p>Spent HK$${p.spent} / ${p.allowance}</p>` + table(["Order", "Sample", "Invitations", "Posters", "Favours", "HKD"], p.orders.map(o => [o.id, o.sample_id, o.quantities.invitations, o.quantities.posters, o.quantities.favours, o.price]));
}

const renderers = {
  stationery,
  gallery,
  portraits,
  plan,
  suppliers,
  production,
  appointments,
  facilities,
  logistics,
  floor,
  kitchen,
  sheets,
  handover,
};
// Polling advances the clock; only changed data for this page replaces its DOM.
// Keeping unchanged controls preserves focus and accessibility element references.
const pageFields = {
  stationery: ["stationery", "plan"],
  gallery: ["turnover", "enquiries"],
  portraits: ["portraits", "enquiries"],
  plan: ["plan", "native_synced"],
  suppliers: ["plan", "services", "quotes", "contracting", "enquiries"],
  production: [
    "plan",
    "services",
    "production",
    "production_issues",
    "recovery",
    "work_orders",
    "support_change",
  ],
  appointments: ["appointments", "holds", "slots"],
  facilities: ["allocations"],
  logistics: [
    "plan",
    "services",
    "docks",
    "schedules",
    "dispatches",
    "bay_closures",
    "lift_closures",
  ],
  floor: ["plan", "blocked"],
  kitchen: ["kitchen", "plan"],
  sheets: ["plan", "execution_schemas"],
  handover: [
    "plan",
    "services",
    "contracting",
    "appointments",
    "fees",
    "production",
    "recovery",
    "work_orders",
    "support_change",
    "portraits",
    "turnover",
    "stationery",
    "funding",
  ],
};
let renderedSignature,
  refreshSequence = 0,
  pendingRefreshes = 0;
const pageSignature = () =>
  JSON.stringify([
    tab,
    state.frozen,
    false,
    ...pageFields[tab].map((key) => state[key]),
  ]);
function render() {
  document.body.dataset.page = tab;
  renderers[tab]();
  $$("#content .card").forEach((card) => {
    const context = [card.querySelector(".eyebrow"), card.querySelector("h3")]
      .filter(Boolean)
      .map((node) => node.textContent.trim())
      .join(" · ");
    if (context)
      card.querySelectorAll("button").forEach((button) => {
        button.setAttribute(
          "aria-label",
          `${button.textContent.trim()} — ${context}`,
        );
      });
  });
  renderedSignature = pageSignature();
  $$("[data-tab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
    if (b.dataset.tab === tab) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("#page-label").textContent = $(`[data-tab="${tab}"] span`).textContent;
}
async function refresh(force = false) {
  if (!force && (busy || pendingRefreshes)) return;
  const sequence = ++refreshSequence;
  pendingRefreshes++;
  try {
    const r = await fetch("/api/state", { signal: AbortSignal.timeout(30000) });
    if (!r.ok) throw Error("Could not load the workspace");
    const next = await r.json();
    // An older poll must not overwrite a save's newer response.
    if (sequence !== refreshSequence || (busy && !force)) return;
    const old = state;
    state = next;
    if (
      old &&
      next.enquiries.filter(
        (e) => e.purpose === "portrait" && e.status === "ready",
      ).length >
        old.enquiries.filter(
          (e) => e.purpose === "portrait" && e.status === "ready",
        ).length
    )
      notify(
        "New studio correspondence has arrived in MailHub / TeamChat.",
      );
    refreshProductionStatus();
    $("#clock").textContent = state.started
      ? `${state.frozen ? "Paused · sealed" : "Business elapsed"} · ${Math.floor(state.elapsed / 60)}:${String(Math.floor(state.elapsed % 60)).padStart(2, "0")}`
      : "Preview · session has not started";
    $("#native-link").href = state.planner_url;
    $("#mailhub-link").href = state.apps.mailhub || "#";
    $("#teamchat-link").href = state.apps.teamchat || "#";
    $("#news-link").href = state.news_url || "#";
    const editing =
      dirty ||
      $("#dialog").open ||
      ($("#content").contains(document.activeElement) &&
        document.activeElement.matches(
          "input, textarea, select, [contenteditable]",
        ));
    if (!draft || force || !editing) draft = structuredClone(state.plan);
    if (force || !old || (!editing && renderedSignature !== pageSignature()))
      render();
    updateCountdowns();
  } catch (e) {
    if (sequence === refreshSequence) notify(e.message, true);
  } finally {
    pendingRefreshes--;
  }
}
$$("[data-tab]").forEach(
  (b) =>
    (b.onclick = () => {
      if (busy) return notify("Wait for the current request to finish.", true);
      if (dirty)
        return notify("Save your current changes before changing pages.", true);
      tab = b.dataset.tab;
      if (state) render();
    }),
);
refresh(true);
setInterval(() => refresh(), 2000);
