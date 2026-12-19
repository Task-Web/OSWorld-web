const rebookingDesk = (() => {
  let bound = false;
  let requested = null;
  const patient = () => document.body.classList.contains("dependent-workspace") ? ui.state.household.second_patient.id : ui.state.patient.id;
  const records = () => (patient() === ui.state.patient.id ? ui.state.bookings : ui.state.household.bookings)
    .filter(b => b.patient === patient() && b.state === "confirmed" && b.slot_id in ui.state.slots);
  const label = s => s.date + " " + s.start + " · " + clinicName(s.clinic) + " · " + money(s.cost_hkd) + " · " + s.id;
  function send(action, fields) { return post("/api/rebooking/" + action,{patient_id:patient(), ...fields}); }
  function fill(select, options) {
    const previous = select.value;
    select.replaceChildren(...options);
    if ([...select.options].some(o => o.value === previous)) select.value = previous;
  }
  function countdown(epoch) {
    const span = element("span");
    span.dataset.priorityDeadline = String(epoch);
    updateTimer(span);
    return span;
  }
  function updateTimer(span) {
    span.textContent = String(Math.max(0, Math.ceil(Number(span.dataset.priorityDeadline) - Date.now()/1000 - ui.serverOffset))) + " real seconds";
  }
  function renderQuote() {
    const request = ui.state.rebooking.cancellations.find(o => o.patient === patient() && o.booking_id === $("cancel-record").value);
    const valid = request?.state === "quoted";
    $("accept-quote").hidden = !valid || ui.state.amendment_stage === "complete";
    $("cancel-finances").textContent = request ? request.id + " · " + request.booking_id + " · " + request.state
      + " · committed " + money(request.commitment_hkd) + " released after processing · fee " + money(request.fee_hkd)
      + " · cash refund " + money(request.refund_hkd) + "." : "";
  }
  function open(id) {
    $("rebooking-panel").open = true;
    $("cancel-record").value = id;
    renderQuote();
    $("cancel-record").scrollIntoView({block:"center"});
    $("cancel-record").focus();
  }
  function termsLine(terms) {
    return "Listed fee " + money(terms.list_hkd) + " · credit " + money(terms.credit_hkd)
      + " for category " + terms.category + " · cancellation fee after booking " + money(terms.cancellation_fee_hkd);
  }
  function pairedOffer(id) {
    return ui.state?.rebooking?.waves.some(w => w.status !== "scheduled" && w.offers?.some(o => o.slot_id === id));
  }
  function reviewOffer(id) {
    $("rebooking-panel").open = true;
    const select = $("replacement-time");
    if ([...select.options].some(option => option.value === id)) select.value = id;
    const target = document.getElementById("notice-offer-" + id);
    if (target) {
      target.focus();
      target.scrollIntoView({block: "center"});
    }
  }
  function bind() {
    $("cancel-record").onchange = renderQuote;
    const on = (id,work) => { $(id).onclick = e => runAction(e.currentTarget,work); };
    on("waitlist-enroll",async () => {
      await send("route",{route:$("waitlist-route").value}); return "Registration saved.";
    });
    on("quote-cancel",async () => {
      const q=await send("cancel-quote",{booking_id:$("cancel-record").value,reason:$("cancel-reason").value});
      requested=q.booking_id; return "Review the booking reference and financial effects before confirming.";
    });
    on("accept-quote",async () => {
      const q=ui.state.rebooking.cancellations.find(o=>o.booking_id===$("cancel-record").value && o.patient===patient());
      await send("cancel-confirm",{booking_id:q.booking_id,request_id:q.id}); return "Cancellation submitted. The booking remains committed during processing.";
    });
    on("protect-time",async () => {
      const option=$("replacement-time").selectedOptions[0];
      if (!option) throw new Error("Choose a replacement time first.");
      const result=await send("hold",{slot_id:option.value,service_id:option.dataset.service || null,replaces_booking_id:option.dataset.replaces || null});
      return "Replacement protected: " + result.id + ". Check the expiry time before checkout.";
    });
    setInterval(() => document.querySelectorAll("[data-priority-deadline]").forEach(updateTimer), 1000);
    bound = true;
  }
  function render() {
    const r=ui.state?.rebooking;
    if (!r) return;
    if (!bound) bind();
    $("rebooking-panel").hidden=false;
    const revise=ui.state.amendment_stage==="revision";
    const locked=ui.state.amendment_stage==="complete";
    if (r.route && document.activeElement !== $("waitlist-route")) $("waitlist-route").value=r.route;
    $("replacement-desk").hidden = !revise && !locked;
    $("waitlist-enroll").disabled=!revise;
    $("waitlist-current").textContent = "Registered office: " + (r.route || "none");
    const primary = patient() === ui.state.patient.id;
    const protectedSlots = new Set(r.holds.filter(h => h.patient === patient() && h.state === "active").map(h => h.slot_id));
    const claimIssues = Object.assign({}, ...r.waves.map(w => w.claim_issues));
    const delivered = r.waves.filter(w => w.status === "open" || w.status === "closed");
    $("waitlist-rounds").replaceChildren(...delivered.map(w => {
      const section = element("section");
      section.append(element("h3", "", "Notice " + w.batch_code));
      const access = w.eligible_for_priority ? "Registration matched" : "Ordinary access";
      const status = element("p", "", access);
      if (w.status === "open") status.append(" · closes in ", countdown(w.closes_epoch));
      else status.append(" · closed");
      if (!w.offers && w.slot_id) {
        status.append(" · " + w.slot_id);
        if (primary && claimIssues[w.slot_id]) {
          status.append(" · " + claimIssues[w.slot_id]);
        }
      }
      section.append(status);
      for (const offer of w.offers || []) {
        const slot = ui.state.slots[offer.slot_id];
        const item = element("div", "panel");
        const title = element("h4", "", offer.slot_id);
        title.id = "notice-offer-" + offer.slot_id;
        title.tabIndex = -1;
        item.append(title);
        if (slot) item.append(element("p", "", slot.product + " · Dose " + slot.dose_no + " · " + slot.date + " " + slot.start + " · " + clinicName(slot.clinic) + " · " + slot.duration_min + " min"));
        item.append(element("p", "", termsLine(offer.terms)));
        const escortId = offer.terms.escort_slot_id;
        const escort = ui.state.slots[escortId];
        const visit = escort
          ? escort.date + " " + escort.start + " · " + escort.duration_min + " min · " + clinicName(escort.clinic)
          : escortId || "No separate visit";
        item.append(element("p", "", "In-person verification with accompanying adult: " + visit));
        if (revise && w.status === "open" && slot && primary) {
          if (protectedSlots.has(slot.id)) {
            item.append(element("p", "", "Already protected for this patient."));
          } else if (claimIssues[slot.id]) {
            item.append(element("p", "", claimIssues[slot.id]));
          } else {
            const protect = element("button", "button button-secondary", "Protect " + offer.slot_id);
            protect.type = "button";
            protect.onclick = () => runAction(protect, async () => {
              const old = records().find(b => b.series_id === slot.series_id && b.dose_no === slot.dose_no);
              const hold = await send("hold", {slot_id: slot.id, replaces_booking_id: old?.id || null});
              return "Replacement protected: " + hold.id;
            });
            item.append(protect);
          }
        }
        section.append(item);
      }
      return section;
    }));
    fill($("cancel-record"),records().map(b=>new Option(b.id+" · "+b.date+" "+b.start+" · "+clinicName(b.clinic),b.id)));
    if(requested && [...$("cancel-record").options].some(o=>o.value===requested)) $("cancel-record").value=requested;
    requested=null;
    $("quote-cancel").disabled=locked || !records().length;
    renderQuote();
    $("cancel-receipts").replaceChildren(...r.cancellations.filter(o=>o.patient===patient() && o.state!=="quoted").map(o=>
      element("p","",o.booking_id+" · "+o.id+" · "+o.state+" · "+money(o.commitment_hkd)+(o.state==="released"?" commitment released. Check the MailHub receipt.":" remains committed until release at "+o.release_due.replace("T"," ")))));
    const opts=[];
    for(const s of Object.values(ui.state.slots)){
      if(!["live","offer"].includes(slotStatus(s.id)) || (primary && claimIssues[s.id]))continue;
      const services=primary ? [null] : ui.state.household.services.filter(v=>v.eligible_slot_ids.includes(s.id));
      for(const service of services){
        const old=records().find(b=>service?b.service_id===service.id:b.series_id===s.series_id && b.dose_no===s.dose_no);
        const o=new Option((service?service.title:s.product+" dose "+s.dose_no)+" · "+label(s),s.id);
        o.dataset.replaces=old?.id || ""; o.dataset.service=service?.id || ""; opts.push(o);
      }
    }
    fill($("replacement-time"),opts);
    $("protect-time").disabled=!revise || !opts.length;
    $("replacement-holds").replaceChildren(...r.holds.filter(h=>h.patient===patient()).map(h=>{
      const row=element("p","",h.id+" · "+h.slot_id+" · "+h.state);
      if(h.state==="active"){
        row.append(" · protection expires in ",countdown(h.expires_epoch)," ");
        if(!locked){
          const btn=element("button","button button-quiet","Release protection");
          btn.onclick = () => runAction(btn, async () => {
            const result = await send("release-hold", {hold_id: h.id});
            return result.state === "releasing" ? "Withdrawal requested. The protection is clearing." : "Protection released.";
          });
          row.append(btn);
        }
      }
      if (h.state === "releasing") row.append(" · clears in ", countdown(h.release_due_epoch));
      return row;
    }));
  }
  return {render,open,pairedOffer,reviewOffer};
})();
