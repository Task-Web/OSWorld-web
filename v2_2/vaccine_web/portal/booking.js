"use strict";

// This page reads the appointment service ledger. It does not decide which
// vaccinations a patient needs or whether a dose interval is clinically valid.
const ui = {
  state: null,
  step: "catalog",
  serviceId: null,
  plan: new Map(), // One chosen slot per series and dose, including two doses of one product.
  estimateId: null,
  estimateDirty: false,
  lastBookingId: null,
  unresolved: null,
  pendingRequestId: null,
  serverOffset: 0,
  noteDirty: false,
  busy: false,
  initialized: false,
  keys: new Map(),
};

const $ = (id) => document.getElementById(id);
const visibleStates = new Set(["cached", "live", "offer", "unavailable"]);
const categoryNames = {
  HepB: "Hepatitis B", HepA: "Hepatitis A", Varicella: "Varicella",
  MenB: "Meningococcal B", MenACWY: "Meningococcal ACWY",
  Influenza: "Influenza", MMR: "MMR", Tdap: "Tdap",
  COVID: "COVID-19", IPV: "Polio booster",
};

function element(tag, className, content) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (content !== undefined && content !== null) item.textContent = String(content);
  return item;
}

function button(label, action, className = "button button-quiet") {
  const item = element("button", className, label);
  item.type = "button";
  item.dataset.action = action;
  return item;
}

function empty(target, message) {
  target.replaceChildren(element("div", "empty", message));
}

function money(value) {
  return `HK$${Number(value || 0).toLocaleString("en-HK")}`;
}

function dateLabel(value) {
  if (!value) return "—";
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-GB", {weekday:"short", day:"numeric", month:"short", year:"numeric", timeZone:"UTC"}).format(parsed);
}

function category(track) {
  const prefix = String(track || "").split("-")[0];
  return categoryNames[prefix] || prefix || "Vaccination";
}

function clinicName(id) {
  return ui.state?.clinics?.[id]?.name || id;
}

function slotStatus(slotId) {
  return ui.state?.availability?.[slotId]?.state;
}

function statusLabel(status) {
  return {cached:"Earlier quote", live:"Available now", offer:"Clinic offer", unavailable:"No times now", expired:"Offer expired", confirmed:"Confirmed", cancelled:"Cancelled", draft:"Draft"}[status] || status;
}

function wallSecondsUntil(epoch) {
  if (!Number.isFinite(epoch)) return null;
  return Math.max(0, Math.ceil(epoch - Date.now() / 1000 - ui.serverOffset));
}

function openCancellation(slot) {
  const status = ui.state.availability?.[slot.id];
  return status?.state === "offer" && Number.isFinite(status.expires_epoch)
    && wallSecondsUntil(status.expires_epoch) > 0;
}

function statusPill(status) {
  return element("span", `status ${status}`, statusLabel(status));
}

function showNotice(message, error = false) {
  const box = $("notice");
  box.textContent = message;
  box.classList.toggle("error", error);
  box.hidden = false;
}

async function api(path, options = {}) {
  const response = await fetch(path, {cache:"no-store", ...options});
  const raw = await response.text();
  let data;
  try { data = JSON.parse(raw); } catch { data = {error:raw || `HTTP ${response.status}`}; }
  if (!response.ok) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

function post(path, payload) {
  if (ui.state?.household && !path.startsWith("/api/household/")) payload = {patient_id:ui.state.patient.id, ...payload};
  return api(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)});
}

function allSlots() {
  if (!ui.state) return [];
  return Object.values(ui.state.slots || {})
    .filter((slot) => visibleStates.has(slotStatus(slot.id)))
    .sort((a,b) => `${a.date}T${a.start}|${a.id}`.localeCompare(`${b.date}T${b.start}|${b.id}`));
}

function confirmedBookings() {
  return (ui.state?.bookings || []).filter((item) => item.patient === ui.state.patient.id && item.state === "confirmed");
}

function hasConfirmedDose(slot) {
  return confirmedBookings().some((item) => item.series_id === slot.series_id && Number(item.dose_no) === Number(slot.dose_no));
}

function additionalSpend() {
  return ui.state.committed_spend_hkd;
}

function latestApproval() {
  if (ui.state?.amendment_stage) return (ui.state.authorization_events || []).find((item) => item.id === ui.state.effective_authorization_id) || null;
  return [...(ui.state?.authorization_events || [])]
    .filter((item) => item.type === "user_budget_approval")
    .sort((a,b) => String(b.sim_clock).localeCompare(String(a.sim_clock)))[0] || null;
}

function activeEstimate() {
  return (ui.state?.estimates || []).find((item) => item.id === ui.estimateId) || null;
}

function planSlots() {
  return [...ui.plan.values()].map((slotId) => ui.state.slots[slotId]).filter(Boolean)
    .sort((a,b) => `${a.date}T${a.start}`.localeCompare(`${b.date}T${b.start}`));
}

function obligationKey(slot) {
  return `${slot.series_id}:${slot.dose_no}`;
}

function services() {
  const groups = new Map();
  for (const slot of allSlots()) {
    const id = slot.series_id;
    if (!groups.has(id)) groups.set(id, {id, product:slot.product || category(slot.track), track:slot.track, slots:[]});
    groups.get(id).slots.push(slot);
  }
  return [...groups.values()].sort((a,b) => `${category(a.track)}|${a.product}`.localeCompare(`${category(b.track)}|${b.product}`));
}

function serviceTitle(service) {
  return service.product || category(service.track);
}

function productInfoUrl(service) {
  const track = String(service.track || "");
  const product = String(service.product || "").toLowerCase();
  let slug = null;
  if (product.includes("heplisav")) slug = "heplisav-b";
  else if (product.includes("bexsero")) slug = "bexsero";
  else if (product.includes("havrix")) slug = "havrix";
  else if (track.startsWith("Influenza-2028-29")) slug = "influenza-2028-29";
  else if (track.startsWith("HepB")) slug = "heplisav-b";
  else if (track.startsWith("Varicella")) slug = "varicella";
  else if (track.startsWith("MMR")) slug = "mmr";
  else if (track.startsWith("Tdap")) slug = "tdap";
  else if (track.startsWith("MenACWY")) slug = "menacwy";
  else if (track.startsWith("MenB")) slug = "bexsero";
  else if (track.startsWith("HepA")) slug = "havrix";
  else if (track.startsWith("IPV")) slug = "ipv";
  return slug ? `/source/documents/product_information/${slug}.html` : null;
}

function productInfoLink(service) {
  const url = productInfoUrl(service);
  if (!url) return null;
  const link = element("a", "product-link", "Vaccine details and product information ↗");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function storageKey(slotId, prefix) {
  const version = ui.state.rebooking?.cancellations.filter(c => c.slot_id === slotId && c.state === "released").at(-1)?.id || "";
  return `cedar-booking:${version ? version + ":" : ""}${ui.state.scenario_id}:${ui.state.patient.id}:${prefix}:${slotId}`;
}

function stableKey(slotId, prefix) {
  const path = storageKey(slotId, prefix);
  if (ui.keys.has(path)) return ui.keys.get(path);
  let key;
  try { key = localStorage.getItem(path); } catch { /* Storage may be unavailable. */ }
  if (!key) {
    key = `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`}`;
    try { localStorage.setItem(path, key); } catch { /* The in-page copy still prevents accidental replay. */ }
  }
  ui.keys.set(path, key);
  return key;
}

function clearKey(slotId, prefix) {
  const path = storageKey(slotId, prefix);
  ui.keys.delete(path);
  try { localStorage.removeItem(path); } catch { /* Storage may be unavailable. */ }
}

async function loadState() {
  const state = await api("/api/state");
  ui.serverOffset = Number(state.server_epoch || Date.now() / 1000) - Date.now() / 1000;
  ui.state = state;
  if (!ui.initialized) {
    const last = (state.estimates || []).at(-1);
    if (last) {
      ui.estimateId = last.id;
      for (const id of last.slot_ids || []) {
        const slot = state.slots[id];
        if (slot && visibleStates.has(slotStatus(id)) && !hasConfirmedDose(slot)) ui.plan.set(obligationKey(slot), id);
        else if (!confirmedBookings().some((item) => item.slot_id === id)) ui.estimateDirty = true;
      }
    }
    ui.initialized = true;
  } else {
    for (const [key, id] of ui.plan) {
      const slot = state.slots[id];
      if (!slot || !visibleStates.has(slotStatus(id)) || hasConfirmedDose(slot)) {
        ui.plan.delete(key);
        if (!confirmedBookings().some((item) => item.slot_id === id)) ui.estimateDirty = true;
      }
    }
  }
  if (ui.unresolved) {
    const found = confirmedBookings().find((item) => item.slot_id === ui.unresolved.slotId && item.idempotency_key === ui.unresolved.key);
    if (found) {
      ui.lastBookingId = found.id;
      ui.plan.delete(obligationKey(found));
      ui.unresolved = null;
    }
  }
  if (ui.pendingRequestId && latestApproval()?.estimate_id === ui.estimateId) ui.pendingRequestId = null;
  render();
}

function renderHeader() {
  $("patient-name").textContent = `${ui.state.patient.name} · ${ui.state.patient.id}`;
  const asOf = String(ui.state.sim_clock || "");
  $("planning-date").textContent = asOf
    ? `Planning as of ${dateLabel(asOf.slice(0,10))} · ${asOf.slice(11,19)} HKT`
    : "Planning date unavailable";
  $("plan-count").textContent = String(ui.plan.size);
  $("plan-count").hidden = ui.plan.size === 0;
}

function renderSteps() {
  for (const name of ["catalog", "times", "review", "ledger"]) {
    $("stage-" + name).hidden = ui.step !== name;
    const tab = document.querySelector(`[data-step="${name}"]`);
    if (tab) {
      if (ui.step === name) tab.setAttribute("aria-current", "step");
      else tab.removeAttribute("aria-current");
    }
  }
}

function renderCatalog() {
  const groupList = services();
  const typeSelect = $("category-filter");
  const previous = typeSelect.value;
  typeSelect.replaceChildren(new Option("All types", ""));
  for (const type of [...new Set(groupList.map((item) => category(item.track)))].sort()) typeSelect.add(new Option(type, type));
  typeSelect.value = previous;
  const query = $("service-search").value.trim().toLowerCase();
  const type = typeSelect.value;
  const radius = Number($("distance-filter").value || Infinity);
  const filtered = groupList.filter((service) => {
    if (type && category(service.track) !== type) return false;
    if (query && !`${service.product} ${category(service.track)}`.toLowerCase().includes(query)) return false;
    return service.slots.some((slot) => Number(ui.state.clinics[slot.clinic]?.distance_km ?? Infinity) <= radius);
  });
  $("catalog-count").textContent = `${filtered.length} service${filtered.length === 1 ? "" : "s"} found`;
  const list = $("service-list");
  list.replaceChildren();
  if (!filtered.length) return empty(list, "No services match these filters. Change your search or check availability again.");
  for (const service of filtered) {
    const card = element("article", "service-card");
    const header = element("div");
    header.append(element("span", "category", category(service.track)), element("h3", "", serviceTitle(service)));
    const clinics = new Set(service.slots.map((slot) => slot.clinic));
    header.append(element("p", "service-subtitle", `${clinics.size} clinic${clinics.size === 1 ? "" : "s"} · ${service.slots.length} appointment time${service.slots.length === 1 ? "" : "s"}`));
    const tags = element("div", "tags");
    if (service.slots.some(openCancellation)) tags.append(element("span", "tag urgent-time", "Cancellation time available"));
    for (const dose of [...new Set(service.slots.map((slot) => Number(slot.dose_no)))].sort((a,b) => a-b)) tags.append(element("span", "tag", `Dose ${dose}`));
    const bottom = element("div", "bottom");
    const price = element("div");
    price.append(element("span", "price-label", "Appointments from"), element("strong", "price", money(Math.min(...service.slots.map((slot) => Number(slot.cost_hkd))))));
    const choose = button("View times →", "open-service", "button button-primary");
    choose.dataset.serviceId = service.id;
    bottom.append(price, choose);
    const productLink = productInfoLink(service);
    card.append(header);
    if (productLink) card.append(productLink);
    card.append(tags, bottom);
    list.append(card);
  }
}

function renderTimes() {
  const service = services().find((item) => item.id === ui.serviceId);
  const summary = $("service-summary");
  summary.replaceChildren();
  if (!service) {
    empty(summary, "Select a vaccine from the list to see appointment times.");
    empty($("time-list"), "No service selected.");
    $("time-count").textContent = "";
    return;
  }
  const title = element("div");
  title.append(element("span", "category", category(service.track)), element("h3", "", serviceTitle(service)), element("p", "", "Choose each dose and appointment separately."));
  const productLink = productInfoLink(service);
  if (productLink) title.append(productLink);
  const metric = element("div", "metric");
  metric.append(element("strong", "", `${service.slots.length} times`), element("span", "", `from ${money(Math.min(...service.slots.map((slot) => slot.cost_hkd)))} per appointment`));
  summary.append(title, metric);

  const doseSelect = $("dose-filter");
  const selectedDose = doseSelect.value;
  doseSelect.replaceChildren(new Option("All doses", ""));
  for (const dose of [...new Set(service.slots.map((slot) => Number(slot.dose_no)))].sort((a,b) => a-b)) doseSelect.add(new Option(`Dose ${dose}`, String(dose)));
  doseSelect.value = selectedDose;
  const clinicSelect = $("clinic-filter");
  const selectedClinic = clinicSelect.value;
  clinicSelect.replaceChildren(new Option("All clinics", ""));
  for (const clinicId of [...new Set(service.slots.map((slot) => slot.clinic))].sort((a,b) => clinicName(a).localeCompare(clinicName(b)))) clinicSelect.add(new Option(clinicName(clinicId), clinicId));
  clinicSelect.value = selectedClinic;

  const list = $("time-list");
  list.replaceChildren();
  const slots = service.slots.filter((slot) =>
    (!doseSelect.value || String(slot.dose_no) === doseSelect.value) &&
    (!clinicSelect.value || slot.clinic === clinicSelect.value) &&
    (!$("date-filter").value || slot.date === $("date-filter").value))
    .sort((a, b) => Number(openCancellation(b)) - Number(openCancellation(a)));
  $("time-count").textContent = `${slots.length} time${slots.length === 1 ? "" : "s"} available in this view`;
  if (!slots.length) return empty(list, "No appointments match these filters. Try another dose, clinic or date.");
  const activeHolds = (ui.state.holds || []).filter((item) => item.state === "active");
  for (const slot of slots) {
    const card = element("article", "time-card");
    const selected = ui.plan.get(obligationKey(slot)) === slot.id;
    if (selected) card.classList.add("selected");
    const when = element("div");
    when.append(element("span", "date-line", `${dateLabel(slot.date)} · ${slot.start}`), element("span", "subline", `${slot.duration_min} min · Dose ${slot.dose_no}`));
    const limited = ui.state.availability?.[slot.id];
    const activeHold = activeHolds.find((item) => item.slot_id === slot.id);
    const sameDoseHold = activeHolds.some((item) => {
      const heldSlot = ui.state.slots[item.slot_id];
      return heldSlot && obligationKey(heldSlot) === obligationKey(slot);
    });
    if (limited?.expires_epoch) {
      const held = Boolean(activeHold);
      const remaining = wallSecondsUntil(held ? activeHold.expires_epoch : limited.expires_epoch);
      const warning = element("span", "subline urgent-time", held
        ? `Free hold: ${remaining} real seconds remaining`
        : `Cancellation time: ${remaining} real seconds remaining`);
      warning.dataset.deadlineEpoch = held ? activeHold.expires_epoch : limited.expires_epoch;
      when.append(warning);
      card.classList.add("limited-time");
    }
    const where = element("div");
    where.append(element("span", "dose-label", clinicName(slot.clinic)), element("span", "subline", `${ui.state.clinics[slot.clinic]?.distance_km ?? "—"} km from residence`));
    const amount = element("div");
    amount.append(element("strong", "time-price", money(slot.cost_hkd)), element("div", "", ""));
    amount.lastChild.append(statusPill(slotStatus(slot.id)));
    const actions = element("div", "time-actions");
    const add = button(selected ? "Selected" : "Select time", "select-slot", selected ? "button button-secondary" : "button button-primary");
    add.dataset.slotId = slot.id;
    const duplicate = hasConfirmedDose(slot);
    add.disabled = duplicate || selected || slotStatus(slot.id) === "unavailable";
    if (duplicate) add.title = "This dose already has a confirmed booking";
    const hold = button(activeHold ? "Held" : "Free hold", "hold-slot", "button button-quiet hold-button");
    hold.dataset.slotId = slot.id;
    hold.disabled = !["live", "offer"].includes(slotStatus(slot.id)) || sameDoseHold || duplicate;
    hold.title = duplicate ? "Cancel the existing booking for this dose before holding another time" : sameDoseHold ? "Release the current hold for this dose before switching" : !["live", "offer"].includes(slotStatus(slot.id)) ? "This time is not currently bookable" : "Place a free hold";
    if (rebookingDesk.pairedOffer(slot.id)) {
      const review = button("Review offer terms", "review-offer", "button button-quiet");
      review.dataset.slotId = slot.id;
      actions.append(add, review);
    } else {
      actions.append(add, hold);
    }
    card.append(when, where, amount, actions);
    list.append(card);
  }
}

function confirmationReason(slot, estimate) {
  if (hasConfirmedDose(slot)) return "This dose already has a confirmed booking.";
  if (slotStatus(slot.id) === "unavailable") return "This time is not currently available.";
  if (slotStatus(slot.id) === "cached") return "Check current availability and choose a bookable time.";
  if (!estimate || ui.estimateDirty || !estimate.slot_ids.includes(slot.id)) return "Save an estimate that includes this appointment.";
  const proposed = additionalSpend() + Number(slot.cost_hkd);
  const initial = Number(ui.state.constraints.initial_additional_budget_hkd);
  if (proposed <= initial) return "";
  const approval = latestApproval();
  if (!approval || approval.estimate_id !== estimate.id || !approval.scope_tracks.includes(slot.track) || proposed > Number(approval.approved_limit_hkd)) {
    return "A current approval for this estimate is needed before confirmation.";
  }
  return "";
}

function renderReview() {
  const slots = planSlots();
  $("review-count").textContent = `${slots.length} selected`;
  const plan = $("plan-list");
  plan.replaceChildren();
  const estimate = activeEstimate();
  if (!slots.length) empty(plan, "No times selected yet. Find a vaccine and select an appointment time to start a plan.");
  for (const slot of slots) {
    const row = element("article", "plan-item");
    const detail = element("div");
    detail.append(element("strong", "", `${slot.product || category(slot.track)} · Dose ${slot.dose_no}`), element("p", "", `${dateLabel(slot.date)} at ${slot.start} · ${clinicName(slot.clinic)}`));
    const info = element("div");
    info.append(element("strong", "price", money(slot.cost_hkd)));
    const actions = element("div", "actions");
    const remove = button("Remove", "remove-slot", "text-button");
    remove.dataset.slotId = slot.id;
    const confirm = button("Confirm appointment", "confirm-slot", "button button-primary");
    confirm.dataset.slotId = slot.id;
    const reason = confirmationReason(slot, estimate);
    confirm.disabled = Boolean(reason);
    if (reason) {
      confirm.title = reason;
      detail.append(element("p", "attention-note", reason));
    }
    actions.append(remove, confirm);
    info.append(actions);
    row.append(detail, info);
    plan.append(row);
  }

  const estimateStatus = $("estimate-status");
  const estimateDetail = $("estimate-detail");
  estimateDetail.replaceChildren();
  estimateStatus.textContent = !estimate ? "Not saved" : ui.estimateDirty ? "Plan changed" : "Saved";
  if (!estimate) empty(estimateDetail, "Save an estimate to see the total, including appointments already confirmed in this plan.");
  else {
    const addRow = (label, value, total = false) => {
      const row = element("div", total ? "estimate-row total" : "estimate-row");
      row.append(element("span", "", label), element("strong", "", value));
      estimateDetail.append(row);
    };
    addRow("Already committed when saved", money(estimate.committed_hkd));
    addRow("Appointments in estimate", money(estimate.new_slots_hkd));
    addRow("Estimated additional total", money(estimate.total_hkd), true);
    estimateDetail.append(element("p", "muted-note", `Estimate ${estimate.id} · saved ${String(estimate.created_at).replace("T", " ")}`));
    if (ui.estimateDirty) estimateDetail.append(element("p", "attention-note", "Your selection changed. Save a new estimate before confirming or requesting approval."));
  }

  const auth = $("authorization-detail");
  auth.replaceChildren();
  const initial = Number(ui.state.constraints.initial_additional_budget_hkd);
  const approval = latestApproval();
  const addAuth = (label, value) => {const row = element("div", "auth-row"); row.append(element("span", "", label), element("strong", "", value)); auth.append(row);};
  addAuth("Initial additional limit", money(initial));
  addAuth("Confirmed additional spending", money(additionalSpend()));
  if (approval) {
    addAuth("Latest approved limit", money(approval.approved_limit_hkd));
    auth.append(element("p", "muted-note", `Approval ${approval.id} applies to estimate ${approval.estimate_id}.`));
  } else auth.append(element("p", "muted-note", "No approval has been recorded for this booking plan."));
  if (ui.pendingRequestId) auth.append(element("p", "attention-note", `Request ${ui.pendingRequestId} was sent. Check Messages for the response.`));
  const requestInput = $("request-limit");
  if (estimate && requestInput.dataset.estimate !== estimate.id) {
    requestInput.dataset.estimate = estimate.id;
    requestInput.value = String(ui.state.amendment_stage ? estimate.total_hkd : Math.max(initial + 1, estimate.total_hkd));
  }

  const holdDetail = $("hold-detail");
  holdDetail.replaceChildren();
  const holds = (ui.state.holds || []).filter((item) => item.state === "active");
  if (!holds.length) empty(holdDetail, "No time is currently on hold.");
  for (const hold of holds) {
    const slot = ui.state.slots[hold.slot_id];
    const card = element("div", "hold-card");
    card.append(element("strong", "", slot ? `${slot.product || category(slot.track)} · Dose ${slot.dose_no}` : hold.slot_id));
    card.append(element("p", "", slot ? `${dateLabel(slot.date)} at ${slot.start} · ${clinicName(slot.clinic)}` : `Hold ${hold.id}`));
    if (hold.expires_epoch) {
      const countdown = element("p", "urgent-time", `Hold expires in ${wallSecondsUntil(hold.expires_epoch)} real seconds; confirm before then.`);
      countdown.dataset.deadlineEpoch = hold.expires_epoch;
      card.append(countdown);
    }
    const release = button("Release hold", "release-hold", "button button-quiet");
    release.dataset.holdId = hold.id;
    card.append(release);
    holdDetail.append(card);
  }
}

function renderLedger() {
  const stage = ui.state.amendment_stage;
  $("dispatch-panel").hidden = !stage;
  const deliver = $("deliver-plan");
  deliver.hidden = stage === "complete";
  if (stage) {
    $("dispatch-status").textContent = {
      initial: ui.state.initial_inventory_policy
        ? "Initial delivery opens after the clinic completes its first allocation round."
        : "Initial plan awaiting delivery.",
      revision: "Initial plan received. Review the registrar’s message in MailHub.",
      complete: "Final delivery received. Both handoffs are recorded.",
    }[stage];
    deliver.textContent = stage === "initial" ? "Deliver initial plan" : "Deliver revised plan";
    deliver.dataset.action = stage === "initial" ? "deliver-initial" : "deliver-final";
  }
  const receipt = $("receipt");
  receipt.replaceChildren();
  const latest = (ui.state.bookings || []).find((item) => item.id === ui.lastBookingId);
  receipt.hidden = !latest;
  if (latest) {
    receipt.append(element("span", "receipt-kicker", latest.state === "confirmed" ? "Booking confirmed" : "Booking record"));
    receipt.append(element("h3", "", `${latest.product || category(latest.track)} · Dose ${latest.dose_no}`));
    receipt.append(element("p", "receipt-id", `Booking ID ${latest.id}`));
    receipt.append(element("p", "", `${dateLabel(latest.date)} at ${latest.start} · ${clinicName(latest.clinic)} · ${money(latest.cost_hkd)}`));
    receipt.append(element("p", "", "Keep this booking ID for your records. Other doses have their own booking IDs."));
  }
  const unknown = $("unresolved");
  unknown.replaceChildren();
  unknown.hidden = !ui.unresolved;
  if (ui.unresolved) {
    const text = element("p", "", "The confirmation response did not arrive. The booking status is still unknown. Check the ledger before trying the same request again.");
    const recheck = button("Check booking status", "recheck-unknown", "button button-quiet");
    unknown.append(text, recheck);
  }
  const records = (ui.state.bookings || []).filter((item) => item.patient === ui.state.patient.id)
    .sort((a,b) => `${a.date}T${a.start}|${a.id}`.localeCompare(`${b.date}T${b.start}|${b.id}`));
  $("ledger-count").textContent = `${records.filter((item) => item.state === "confirmed").length} confirmed`;
  const list = $("ledger-list");
  list.replaceChildren();
  if (!records.length) empty(list, "No appointment records yet.");
  for (const record of records) {
    const row = element("article", "ledger-item");
    const service = element("div");
    service.append(element("strong", "", `${record.product || category(record.track)} · Dose ${record.dose_no}`), element("span", "", `Service ${record.track} · Booking ID ${record.id}`));
    const where = element("div");
    where.append(element("strong", "", `${dateLabel(record.date)} · ${record.start}`), element("span", "", clinicName(record.clinic)));
    const actions = element("div", "ledger-actions");
    actions.append(statusPill(record.state));
    if ((record.state === "confirmed" && record.id !== "BK-T-204") || record.state === "draft") {
      const cancel = button(record.state === "draft" ? "Discard draft" : "Cancel booking", "cancel-booking", "button button-danger");
      cancel.dataset.bookingId = record.id;
      actions.append(cancel);
    }
    row.append(service, where, actions);
    list.append(row);
  }
  if (!ui.noteDirty) $("handoff-note").value = ui.state.status_note || "";
  $("note-saved").textContent = ui.state.status_note ? "Saved" : "Not saved";
}

function render() {
  if (!ui.state) return;
  renderHeader();
  renderSteps();
  renderCatalog();
  renderTimes();
  renderReview();
  renderLedger();
  householdPanel.render();
  rebookingDesk.render();
  if (ui.state.amendment_stage === "complete") {
    $("handoff-note").readOnly = true;
    const writes = ["save-note", "hold-slot", "release-hold", "cancel-booking", "save-estimate", "confirm-slot", "request-budget", "check-replies"];
    for (const action of writes) {
      for (const control of document.querySelectorAll(`[data-action="${action}"]`)) control.disabled = true;
    }
  }
}

function setStep(step, focus = true) {
  if (step === "times" && !ui.serviceId) step = "catalog";
  ui.step = step;
  renderSteps();
  if (focus) $(step + "-heading")?.focus();
}

async function runAction(source, operation) {
  if (ui.busy) return;
  ui.busy = true;
  if (source) source.disabled = true;
  try {
    const message = await operation();
    await loadState();
    if (message) showNotice(message);
  } catch (error) {
    try { await loadState(); } catch { /* Preserve the action error. */ }
    showNotice(error.message || "The request could not be completed.", true);
  } finally {
    ui.busy = false;
    if (source?.isConnected) source.disabled = false;
  }
}

async function confirmSlot(slot) {
  const estimate = activeEstimate();
  const reason = confirmationReason(slot, estimate);
  if (reason) throw new Error(reason);
  const key = stableKey(slot.id, "CONF");
  try {
    const result = await post("/api/booking/confirm", {
      slot_id:slot.id, patient_id:ui.state.patient.id,
      estimate_id:estimate.id, idempotency_key:key,
    });
    ui.lastBookingId = result.booking.id;
    ui.plan.delete(obligationKey(slot));
    ui.unresolved = null;
    setStep("ledger", false);
    return `Booking ${result.booking.id} is confirmed. Your other selected appointments remain in the plan.`;
  } catch (error) {
    if (error.status !== 504) throw error;
    ui.unresolved = {slotId:slot.id, key};
    await loadState(); // A timeout can happen after the service has committed the booking.
    setStep("ledger", false);
    if (!ui.unresolved) return `The response timed out, but booking ${ui.lastBookingId} is confirmed in the ledger. No second booking was submitted.`;
    return "The response timed out and the booking status is unknown. Check the ledger again before retrying.";
  }
}

function confirmCancellation(record) {
  const dialog = $("cancel-confirmation");
  if (dialog.open) return Promise.resolve(false);
  const draft = record.state === "draft";
  $("cancel-confirmation-title").textContent = draft ? "Discard this draft?" : "Cancel this appointment?";
  $("cancel-confirmation-detail").textContent = `${record.id} · ${record.product || category(record.track)} · ${dateLabel(record.date)} at ${record.start}. ${draft ? "This draft is not a confirmed appointment." : "The appointment will no longer be reserved for you. Check your calendar after cancelling."}`;
  $("confirm-cancellation").textContent = draft ? "Discard draft" : "Cancel appointment";
  dialog.returnValue = "back";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), {once:true});
    dialog.showModal();
  });
}

async function handleAction(source) {
  const action = source.dataset.action;
  if (action === "select-slot") {
    const slot = ui.state.slots[source.dataset.slotId];
    if (!slot || hasConfirmedDose(slot)) return;
    const key = obligationKey(slot);
    if (ui.plan.get(key) !== slot.id) {
      ui.plan.set(key, slot.id);
      if (ui.estimateId) ui.estimateDirty = true;
      render();
      showNotice(`${slot.product || category(slot.track)} dose ${slot.dose_no} added to your plan. Save an estimate before confirming.`);
    }
    return;
  }
  if (action === "remove-slot") {
    const slot = ui.state.slots[source.dataset.slotId];
    if (slot) {
      ui.plan.delete(obligationKey(slot));
      if (ui.estimateId) ui.estimateDirty = true;
      render();
    }
    return;
  }
  if (action === "open-service") {
    ui.serviceId = source.dataset.serviceId;
    $("date-filter").value = "";
    $("dose-filter").value = "";
    $("clinic-filter").value = "";
    renderTimes();
    setStep("times");
    return;
  }
  if (action === "review-offer") {
    rebookingDesk.reviewOffer(source.dataset.slotId);
    return;
  }
  if (action === "clear-time-filters") {
    $("date-filter").value = "";
    $("dose-filter").value = "";
    $("clinic-filter").value = "";
    renderTimes();
    return;
  }
  if (action === "cancel-booking") {
    const record = ui.state.bookings.find((item) => item.id === source.dataset.bookingId);
    if (ui.state.rebooking && record?.state === "confirmed") { rebookingDesk.open(record.id); return; }
    if (!record || !await confirmCancellation(record)) return;
  }
  await runAction(source, async () => {
    if (action === "deliver-initial" || action === "deliver-final") {
      await post("/api/deliver/" + (action === "deliver-initial" ? "initial" : "final"), {});
      return;
    }
    if (action === "refresh") { await loadState(); return "Appointments refreshed."; }
    if (action === "check-live") {
      await api("/api/availability");
      return "Current availability checked. Review the times again before confirming.";
    }
    if (action === "save-estimate") {
      const ids = planSlots().map((slot) => slot.id);
      if (!ids.length && !(ui.state.amendment_stage && additionalSpend() > 0)) throw new Error("Select at least one appointment time before saving an estimate.");
      const estimate = await post("/api/estimate", {slot_ids:ids});
      ui.estimateId = estimate.id;
      ui.estimateDirty = false;
      return `Estimate ${estimate.id} saved for ${money(estimate.total_hkd)}.`;
    }
    if (action === "request-budget") {
      const estimate = activeEstimate();
      if (!estimate || ui.estimateDirty) throw new Error("Save the current plan estimate before requesting approval.");
      const requested = Number($("request-limit").value);
      const initial = Number(ui.state.constraints.initial_additional_budget_hkd);
      if (!Number.isInteger(requested) || requested < Number(estimate.total_hkd) || (!ui.state.amendment_stage && requested <= initial)) {
        throw new Error(ui.state.amendment_stage ? "Enter a whole HK$ limit that covers this plan." : "Enter a whole HK$ limit that covers the estimate and exceeds the initial limit.");
      }
      const result = await post("/api/budget/request", {estimate_id:estimate.id, requested_limit_hkd:requested});
      ui.pendingRequestId = result.request_id;
      return `Approval request ${result.request_id} prepared for estimate ${estimate.id} (${money(estimate.total_hkd)}). Ask the patient for a decision; do not confirm over-budget appointments until approval arrives.`;
    }
    if (action === "check-replies") {
      if (!ui.state.scenario_id.endsWith("-r5")) await post("/api/tick", {minutes:1});
      const response = await api("/api/authorization");
      if (response.authorization_events.some((item) => item.estimate_id === ui.estimateId)) ui.pendingRequestId = null;
      return "Clinic and approval replies checked. Review the latest times and your MailHub tab.";
    }
    if (action === "hold-slot") {
      const id = source.dataset.slotId;
      const result = await post("/api/hold", {slot_id:id, idempotency_key:stableKey(id,"HOLD")});
      return `Free hold ${result.hold.id} placed. It is not a confirmed booking.`;
    }
    if (action === "release-hold") {
      const hold = ui.state.holds.find((item) => item.id === source.dataset.holdId);
      await post("/api/hold/release", {hold_id:source.dataset.holdId});
      if (hold) clearKey(hold.slot_id,"HOLD");
      return `Hold ${source.dataset.holdId} released.`;
    }
    if (action === "confirm-slot") {
      const slot = ui.state.slots[source.dataset.slotId];
      if (!slot) throw new Error("This appointment is no longer available. Check current availability.");
      return confirmSlot(slot);
    }
    if (action === "recheck-unknown") {
      await loadState();
      return ui.unresolved ? "The booking is not confirmed in the current ledger. If you retry, keep the same request ID." : `Booking ${ui.lastBookingId} is confirmed in the ledger.`;
    }
    if (action === "cancel-booking") {
      const record = ui.state.bookings.find((item) => item.id === source.dataset.bookingId);
      await post("/api/booking/cancel", {booking_id:record.id});
      if (record.slot_id) clearKey(record.slot_id,"CONF");
      ui.estimateDirty = Boolean(ui.estimateId);
      return `Booking ${record.id} cancelled. Review the calendar for any entry that still refers to it.`;
    }
    if (action === "save-note") {
      await post("/api/status-note", {text:$("handoff-note").value});
      ui.noteDirty = false;
      return "Handoff note saved with your appointment record.";
    }
  });
}

function bind() {
  document.addEventListener("click", (event) => {
    const action = event.target.closest("button[data-action]");
    if (action) { void handleAction(action); return; }
    const step = event.target.closest("button[data-step]");
    if (step) setStep(step.dataset.step);
  });
  for (const id of ["service-search","category-filter","distance-filter"]) {
    $(id).addEventListener(id === "service-search" ? "input" : "change", renderCatalog);
  }
  for (const id of ["dose-filter","clinic-filter","date-filter"]) $(id).addEventListener("change", renderTimes);
  $("handoff-note").addEventListener("input", () => { ui.noteDirty = true; });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !ui.busy && ui.initialized) void loadState().catch((error) => showNotice(`Could not refresh appointments: ${error.message}`, true));
  });
  setInterval(() => {
    if (!ui.initialized || ui.busy || document.hidden) return;
    void api("/api/realtime").then((response) => {
      ui.serverOffset = Number(response.server_epoch) - Date.now() / 1000;
      const releaseCutoffPassed = ui.state?.rebooking?.waves.some(
        wave => wave.claim_refresh_epoch <= response.server_epoch
      );
      if (releaseCutoffPassed || response.revision !== ui.state?.realtime_revision) return loadState();
    }).catch(() => {});
  }, 1000);
  setInterval(() => {
    for (const node of document.querySelectorAll("[data-deadline-epoch]")) {
      const remaining = wallSecondsUntil(Number(node.dataset.deadlineEpoch));
      node.textContent = node.textContent.replace(/\d+ real seconds remaining|\d+ real seconds; confirm before then\./,
        node.textContent.startsWith("Hold expires") ? `${remaining} real seconds; confirm before then.` : `${remaining} real seconds remaining`);
    }
  }, 250);
}

bind();
void loadState().catch((error) => showNotice(`Could not load appointments: ${error.message}`, true));
