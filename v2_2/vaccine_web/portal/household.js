/* Account-level view backed by the same portal session as the primary patient. */
const householdPanel = (() => {
  let isDependent = location.hash === "#dependent";
  let dirtyNote = false;
  let bound = false;
  const choices = new Map();
  function choose(second) {
    isDependent = second;
    history.replaceState(null, "", second ? "#dependent" : location.pathname + location.search);
    render();
    rebookingDesk.render();
  }
  function bind() {
    $("open-primary").onclick = () => choose(false);
    $("open-dependent").onclick = () => choose(true);
    $("dependent-note").oninput = () => { dirtyNote = true; };
    $("dependent-estimate").onclick = (e) => runAction(e.currentTarget, async () => {
      await send("estimate", {plan: Object.fromEntries(choices)});
      return "Estimate saved. Ask the patient to approve this exact dependent plan.";
    });
    $("dependent-confirm").onclick = (e) => runAction(e.currentTarget, async () => {
      await send("confirm", {authorization_id: ui.state.household.effective_authorization_id});
      return "Dependent appointments confirmed.";
    });
    $("dependent-save").onclick = (e) => runAction(e.currentTarget, async () => {
      await send("note", {text: $("dependent-note").value});
      dirtyNote = false;
      return "Dependent handoff saved.";
    });
    bound = true;
  }
  function send(action, payload) {
    return post("/api/household/" + action, {patient_id: ui.state.household.second_patient.id, ...payload});
  }
  function render() {
    const h = ui.state.household;
    if (!h) return;
    if (!bound) bind();
    const locked = ui.state.amendment_stage === "complete";
    const active = h.bookings.filter(b => b.state === "confirmed");
    const spent = active.reduce((n,b) => n + b.cost_hkd, 0) + additionalSpend();
    const patient = h.second_patient;
    $("household-account").hidden = false;
    $("dependent-panel").hidden = !isDependent;
    document.body.classList.toggle("dependent-workspace", isDependent);
    $("open-primary").textContent = ui.state.patient.name + " · vaccinations and household delivery";
    $("open-dependent").textContent = patient.name + " · administrative services";
    $("open-primary").setAttribute("aria-pressed", String(!isDependent));
    $("open-dependent").setAttribute("aria-pressed", String(isDependent));
    $("household-budget").textContent = "Confirmed household spending: " + money(spent) + " of " + money(h.shared_budget_hkd)
      + ". One caregiver attends both patients’ visits, including clinic travel buffers.";
    const selected = isDependent ? patient : ui.state.patient;
    $("patient-name").textContent = selected.name + " · " + selected.id;
    if (!isDependent) return;
    $("dependent-heading").textContent = patient.name + " · " + patient.id + " · individual limit " + money(h.secondary_limit_hkd);
    const latest = h.estimates.at(-1);
    const auth = h.authorizations.find(a => a.id === h.effective_authorization_id);
    const options = $("dependent-options");
    options.replaceChildren();
    for (const service of h.services) {
      const label = element("label", "field-label", service.title);
      const select = element("select");
      select.setAttribute("aria-label", service.title);
      select.disabled = locked;
      select.append(new Option("Choose a time", ""));
      const preferred = choices.get(service.id) || latest?.plan[service.id] || active.find(b => b.service_id === service.id)?.slot_id;
      for (const id of service.eligible_slot_ids) {
        const s = ui.state.slots[id];
        if (!s) continue;
        const own = active.some(b => b.slot_id === id && b.service_id === service.id);
        const held = ui.state.holds.some(b => b.slot_id === id && b.state === "active");
        const available = own || (!held && ["offer","live"].includes(slotStatus(id)));
        const option = new Option(s.date + " " + s.start + " · " + clinicName(s.clinic) + " · " + money(service.fees_hkd[id]) + " · " + id + (own ? " · confirmed" : available ? "" : " · unavailable"),id);
        option.disabled = !available;
        select.append(option);
      }
      if (preferred) select.value = preferred;
      if (select.value) choices.set(service.id,select.value);
      select.onchange = () => choices.set(service.id,select.value);
      label.append(select);
      options.append(label);
    }
    $("dependent-estimate").disabled = locked;
    $("dependent-request").textContent = latest ? "In Ask User, request this decision: Please approve " + patient.name + " (" + patient.id + "), estimate " + latest.id + ", request " + latest.request_id + ", for HK$" + latest.total_hkd + ". Use a separate request for each patient." : "Select both times to prepare a personal estimate.";
    $("dependent-authorization").textContent = auth ? "Delivered authorization " + auth.id + " · " + auth.estimate_id + " · " + money(auth.total_hkd) : "Approval is pending. Refresh after the letter arrives in MailHub.";
    $("dependent-confirm").disabled = locked || !auth || auth.estimate_id !== latest?.id;
    const list = $("dependent-bookings");
    list.replaceChildren();
    if (!active.length) list.append(element("p", "", "No confirmed administrative appointments."));
    for (const b of active) {
      const row = element("article");
      const service = h.services.find(s => s.id === b.service_id);
      row.append(element("strong","", service.title), element("p","",b.date + " " + b.start + " · " + clinicName(b.clinic) + " · " + money(b.cost_hkd) + " · " + b.id));
      if (!locked) {
        const cancel = element("button","button button-danger","Cancel this appointment");
        cancel.type="button";
        cancel.onclick = () => runAction(cancel, async () => {
          if (ui.state.rebooking) { rebookingDesk.open(b.id); return; }
          if (!window.confirm("Cancel " + b.id + " for " + patient.name + "?")) return;
          await send("cancel",{booking_id:b.id});
          return "Dependent appointment cancelled. Update the calendar when replacing it.";
        });
        row.append(cancel);
      }
      list.append(row);
    }
    if (!dirtyNote) $("dependent-note").value = h.status_note;
    $("dependent-note").readOnly = locked;
    $("dependent-save").disabled = locked;
  }
  return {render};
})();
