const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[ch]);
const rows = object => Object.values(object || {});
const gbp = pence => new Intl.NumberFormat("en-GB", {style:"currency", currency:"GBP"}).format(pence / 100);
const regions = new Intl.DisplayNames(["en-GB"], {type:"region"});
const country = code => esc(regions.of(code));
function time(value) {
  if (value == null) return "—";
  if (value === 4800) return "D10 17:00";
  const minute = value % 480;
  return `D${Math.floor(value / 480) + 1} ${String(9 + Math.floor(minute / 60)).padStart(2,"0")}:${String(minute % 60).padStart(2,"0")}`;
}
const names = {supply:"SupplySquare", trade:"TradeBoard", retail:"RetailLane",
  customs:"Customs Gateway", work:"WorkDesk", slack:"Slack", mail:"Email"};
const nav = {
  supply: ["Supplier offers", "Purchase orders", "Supplier returns"],
  trade: ["Opportunities", "Contracts", "Returns"],
  retail: ["Listings", "Customer orders", "Returns"],
  customs: ["Declarations", "Evidence"],
  work: ["Fulfilment", "Inventory", "Returns intake", "Finance"],
};
const icons = {
  supply: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9M8 5.25l8 4.5"/>',
  trade: '<path d="M4 20h16M6 15l4-4 4 2 5-7"/><path d="M15 6h4v4"/>',
  retail: '<path d="M5 8h14l1 12H4L5 8Z"/><path d="M9 9V6a3 3 0 0 1 6 0v3"/>',
  customs: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h4m-9 4h6m-6 4h6"/>',
  work: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M9 9v11"/>',
  list: '<path d="M9 6h10M9 12h10M9 18h10M5 6h.01M5 12h.01M5 18h.01"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4"/>',
  slack: '<path d="M5 5h14v11H9l-4 3Z"/><path d="M8 9h8m-8 3h6"/>',
  mail: '<rect x="4" y="6" width="16" height="12" rx="2"/><path d="m5 8 7 5 7-5"/>',
};
const glyph = name => `<svg class="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const strap = {supply:"Supplier marketplace", trade:"Business development", retail:"Merchant centre",
  customs:"Import declarations", work:"Fieldroom Goods Ltd"};
const descriptions = {
  "Supplier offers":"Compare available variants, supplier terms and confirmed batch allocations.",
  "Purchase orders":"Track committed merchandise and the batches linked to each purchase.",
  "Supplier returns":"Raise and track claims against the original purchase and its inspected batch.",
  Opportunities:"Review live buyer briefs and confirm the terms with the listed contact.",
  Contracts:"Accepted commercial commitments and fulfilment references.",
  Listings:"Manage your retail assortment and prices by exact variant.",
  "Customer orders":"Review checkout commitments, fulfilment and disbursements.",
  Returns:"Authorise a return against the original order and refund after inspection.",
  Declarations:"Review consignments, origin evidence and outstanding corrections.",
  Evidence:"Documents released by their authorised issuers.",
  Fulfilment:"Reserve inspected stock and arrange pickup before the dispatch deadline.",
  Inventory:"Receive stock and inspect batches before allocation.",
  "Returns intake":"Receive and inspect authorised returns before the retail refund.",
  Finance:"Settled cash, duty, freight, receipts and adjustments.",
};
const forms = {
  purchase:["Quantity"], set_listing:["Quantity","Unit price (GBP)"],
  allocate:["Stock lot","Quantity"], book_pickup:["Pickup"],
  file_customs:["Country of origin","Country of dispatch","Commodity code","Treatment","Origin proof"],
  open_dispute:["Quantity"], preview_time:["Operating day","Business time"],
};
let state, section, currentForm, priorHtml, notification, loadSequence = 0, appliedSequence = 0;
let search = "", category = "", offerFilter = "all", selectedLead = "";
const record = location.pathname.startsWith("/record/") ? decodeURIComponent(location.pathname.slice(8)) : null;
const storefront = location.pathname === "/store" || location.pathname.startsWith("/store/product/");
const storeProduct = storefront ? location.pathname.split("/")[3] : null;
const matched = list => record ? list.filter(row => row.id === record) : list;
const product = id => state.products?.[id];
const tag = (text, tone = "") => `<span class="tag ${tone}">${esc(text)}</span>`;
const pictured = ["STO-01-S", "STO-01-R", "KIT-01-S", "OFF-01-S", "CLE-01-S",
  "GAR-01-S", "EVE-01-S", "TRA-04-S", "PAC-01-S"];
function picture(id) {
  const entry = product(id);
  if (!entry) return "";
  const cell = pictured.indexOf(id);
  if (cell < 0) return `<img class="product product-illustration" src="/product/${encodeURIComponent(id)}.svg"
    alt="${esc(entry.category)} collection illustration" loading="lazy" width="148" height="106">`;
  const position = `${(cell % 3) * 50}% ${Math.floor(cell / 3) * 50}%`;
  return `<span class="product product-photo" role="img" aria-label="${esc(entry.name + " · " + entry.specification)}"
    style="--photo-position:${position}"></span>`;
}
const title = id => product(id) ? `${product(id).name} · ${product(id).specification}` : id;
const details = id => `<a class="id" href="/record/${encodeURIComponent(id)}">${esc(id)}</a>`;
const cross = (site, id, label) => `<a href="${state.origins[site]}/record/${encodeURIComponent(id)}">${esc(label)}</a>`;
const canOperate = () => state.operating_status === "open";
const action = (label, name, data, disabled = false) =>
  `<button class="op" data-action="${esc(name)}" data-fields="${esc(JSON.stringify(data))}" ${disabled || !canOperate() ? "disabled" : ""}>${esc(label)}</button>`;
const table = (headings, body) => body.length
  ? `<div class="table-wrap"><table><thead><tr>${headings.map(value => `<th>${esc(value)}</th>`).join("")}</tr></thead>
    <tbody>${body.map(cells => `<tr>${cells.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
  : '<p class="empty">No matching records.</p>';
const cards = items => items.length ? `<div class="cards">${items.join("")}</div>` : '<p class="empty">No matching records.</p>';
const item = (art, heading, body, footer) =>
  `<article class="card">${art}<div class="card-body"><h2>${heading}</h2>${body}<footer>${footer}</footer></div></article>`;
const metric = (label, value) => `<div><small>${esc(label)}</small><strong>${esc(value)}</strong></div>`;
const metrics = values => `<div class="market-context metrics">${values.map(([label, value]) => metric(label, value)).join("")}</div>`;
const searchBox = (label, placeholder) => `<input id="search" placeholder="${esc(placeholder)}" value="${esc(search)}" aria-label="${esc(label)}">`;
const term = (label, value) => `<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
const categorySelect = () => `<select id="category" aria-label="Category"><option value="">All categories</option>
  ${[...new Set(rows(state.products).map(row => row.category))].sort().map(value =>
    `<option ${category === value ? "selected" : ""}>${esc(value)}</option>`).join("")}</select>`;

function supplies() {
  const filters = `<div class="filters sourcing-filters"><label class="offer-search">${glyph("search")}
    ${searchBox("Search supplier offers","Product, supplier or SKU")}</label>
    ${categorySelect()}`;
  const offers = matched(rows(state.supply)).filter(row =>
    (!category || category === product(row.sku)?.category) &&
    `${row.id} ${row.sku} ${row.supplier} ${title(row.sku)}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a,b) => Number(state.minute >= a.buy_by) - Number(state.minute >= b.buy_by) || a.buy_by - b.buy_by);
  const summary = `<span class="offer-tally">${offers.length} offer${offers.length === 1 ? "" : "s"}</span></div>`;
  if (!offers.length) return filters + summary + '<p class="empty">No supplier offers match these filters.</p>';
  return '<section class="sourcing-register" aria-label="Supplier offers">'+filters+summary
    +'<div class="sourcing-list">' + offers.map(row => {
    const open = state.minute < row.buy_by && row.remaining >= row.moq;
    const checked = !row.requires_allocation || row.allocation_confirmed;
    const variant = product(row.sku);
    const titleID = `offer-title-${esc(row.id)}`;
    const availability = !open ? tag("Closed") : row.allocation_confirmed ? tag("Allocation confirmed","good")
      : checked ? "" : tag("Advertised stock","warn");
    return `<article class="sourcing-row" aria-labelledby="${titleID}">
      <div class="sourcing-reference record-meta">${details(row.id)} <span>${esc(row.sku)}</span>${availability}</div>
      <header class="sourcing-product">
        <div class="sourcing-copy"><h2 id="${titleID}">${esc(variant?.name || row.sku)}</h2>
          ${variant ? `<p class="sourcing-spec">${esc(variant.specification)}</p>` : ""}
          <p class="supplier-name">${esc(row.supplier)}</p>
        </div>
        ${pictured.includes(row.sku) ? picture(row.sku) : ""}
      </header>
      <dl class="sourcing-terms">
        ${term("Order by", time(row.buy_by))}${term("Goods ready", time(row.available_at))}
        ${term(checked ? "Available" : "Advertised", row.remaining + " units")}${term("Min. order", row.moq + " units")}</dl>
      <footer class="sourcing-purchase">
        <div class="sourcing-cost">
          <div class="offer-price"><strong>${gbp(row.unit_cost)}</strong><span> / unit</span></div>
          <p>Freight ${gbp(row.freight || 0)}</p>
        </div>
        <div class="sourcing-action">
          ${action("Place purchase order", "purchase", {supply_id:row.id, revision:row.revision}, !open || !checked)}
          ${row.contact ? `<a href="${state.origins.mail}/" title="${esc(row.contact)}">${glyph("mail")} Email supplier</a>` : ""}
        </div>
      </footer>
      <dl class="sourcing-conditions">
        ${term("Origin", country(row.origin))}${term("Ships from", country(row.dispatch_country))}
        ${term("Returns", esc(row.terms || "Documented nonconformity only"))}
        ${row.contact ? term("Supplier email", esc(row.contact)) : ""}
      </dl>
      </article>`;
  }).join("") + "</div></section>";
}
function purchases() {
  return table(["Purchase order","Source","Units","Amount","Ordered","Return terms","Next action"],
    matched(rows(state.purchases)).map(row => [details(row.id), esc(row.supply_id), row.quantity, gbp(row.paid), time(row.ordered_at),
      esc(row.terms) + (row.return_until != null ? `<br>Voluntary return before ${time(row.return_until)}` : ""),
      cross("work", row.lot_id, "Stock receipt") + " · " +
      action("Open supplier dispute","open_dispute",{purchase_id:row.id})]));
}
function disputes() {
  return table(["Case","Purchase order","Batch","Units","Status","Refund / next step"],
    matched(rows(state.disputes)).map(row => [details(row.id), esc(row.purchase_id), esc(row.lot_id),
      row.quantity, tag(row.status), row.refund != null ? gbp(row.refund) :
      action("Dispatch supplier return", "settle_dispute", {dispute_id:row.id}, row.status !== "authorised")]));
}
function offers(orderRows = []) {
  const trade = state.site === "trade";
  const available = matched(rows(state.offers));
  const isOpen = row => row.status === "open" && state.minute < row.accept_by;
  const shown = available.filter(row => {
    const matches = `${row.id} ${row.company} ${row.brief || title(row.sku)}`.toLowerCase().includes(search.toLowerCase());
    return matches && (offerFilter === "all" ||
      (offerFilter === "open" && isOpen(row)) ||
      (offerFilter === "confirmed" && row.requirements_confirmed) ||
      (offerFilter === "closed" && !isOpen(row)));
  });
  const filterBar = record ? "" : `<div class="filters">${searchBox(
    trade ? "Search opportunities" : "Search customer orders",
    trade ? "Search buyer, brief or reference" : "Search customer, item or reference")}
    <select id="offer-filter" aria-label="${trade ? "Opportunity status" : "Checkout status"}">
    ${[["all","All records"],["open","Open"],["confirmed","Buyer confirmed"],["closed","Closed"]]
      .filter(([value]) => trade || value !== "confirmed")
      .map(([value,label]) => `<option value="${value}" ${offerFilter === value ? "selected" : ""}>${label}</option>`).join("")}
    </select></div>`;
  if (trade) return filterBar + tradeRegister(shown, isOpen);
  if (!shown.length && !orderRows.length) {
    return filterBar + '<p class="empty">No customer orders match these filters.</p>';
  }
  const checkoutList = shown.length ? cards(shown.map(row => {
    const open = isOpen(row);
    const cta = action("Accept checkout", "accept_order", {offer_id:row.id, revision:row.revision}, !open);
    return item(picture(row.sku), details(row.id),
      `<p class="strong">${esc(row.company)}</p><p>${esc(row.brief || title(row.sku))}</p>
      <p>${tag(open ? "Open" : row.status === "accepted" ? "Accepted" : "Expired")}</p>
      <dl><dt>Quantity</dt><dd>${row.quantity}</dd><dt>Unit price</dt><dd>${gbp(row.unit_price)}</dd>
      <dt>Accept before</dt><dd>${time(row.accept_by)}</dd><dt>Dispatch before</dt><dd>${time(row.dispatch_by)}</dd></dl>`, cta);
  })) : '<p class="empty">No checkouts match these filters.</p>';
  if (record) return shown.length ? checkoutList : contracts(orderRows);
  return filterBar
    + `<section class="order-group" aria-labelledby="checkouts-heading">
       <header class="order-section-heading"><h2 id="checkouts-heading">Checkout requests</h2><span>${shown.length}</span></header>${checkoutList}</section>`
    + (orderRows.length
      ? `<section class="order-group" aria-labelledby="orders-heading">
         <header class="order-section-heading"><h2 id="orders-heading">Placed orders</h2><span>${orderRows.length}</span></header>${contracts(orderRows)}</section>`
      : "");
}
function tradeRegister(leads, isOpen) {
  if (!leads.length) return '<p class="empty">No buyer opportunities match these filters.</p>';
  const selected = leads.find(row => row.id === selectedLead) || leads[0];
  const open = isOpen(selected);
  const confirmed = !selected.enquiry_only && (!selected.lead || selected.requirements_confirmed);
  const stage = row => row.status === "accepted" ? "Contract accepted"
    : row.enquiry_only ? "Research only · No purchase authority"
    : !isOpen(row) ? "Expired"
    : row.lead && !row.requirements_confirmed ? "Specification pending" : "Ready to accept";
  const register = record ? "" : `<section class="trade-register" aria-label="Buyer opportunities">
    <header><strong>Buyer opportunities</strong><span>${leads.length}</span></header>
    ${leads.map(row => `<button type="button" class="trade-entry" data-lead="${esc(row.id)}"
      aria-pressed="${row.id === selected.id}"><span><strong>${esc(row.company)}</strong>
      <small>${esc(row.id)} · ${esc(stage(row))}</small></span><span aria-hidden="true">›</span></button>`).join("")}</section>`;
  const contactURL = selected.contact_channel === "mail" ? state.origins.mail + "/"
    : state.origins.slack + "/dm/dm-" + encodeURIComponent(selected.customer_id);
  const contact = selected.contact ? `<a class="quiet-button" href="${contactURL}">${esc(selected.contact)}</a>` : "";
  const button = selected.lead && !selected.unlocked
    ? action(`Unlock contact · ${gbp(state.lead_unlock_fee)}`, "unlock_lead", {offer_id:selected.id}, !open)
    : action("Accept order", "accept_order", {offer_id:selected.id, revision:selected.revision}, !confirmed || !open);
  return `<div class="trade-panel ${record ? "trade-single" : ""}">${register}<article class="trade-brief">
    <div class="record-meta">${details(selected.id)} ${tag(stage(selected), confirmed && open ? "good" : "warn")}</div>
    <h2>${esc(selected.company)}</h2>
    <p class="brief-summary">${esc(selected.brief || title(selected.sku))}</p>
    ${selected.requirements_confirmed ? `<div class="confirmed-spec">${picture(selected.sku)}
      <div><small>Confirmed specification</small><strong>${esc(title(selected.sku))}</strong></div></div>` : ""}
    <dl class="brief-terms">${term("Quantity", selected.quantity)}${term("Unit price", gbp(selected.unit_price))}
      ${term("Accept before", time(selected.accept_by))}${term("Dispatch before", time(selected.dispatch_by))}</dl>
    <div class="brief-footer"><div>${selected.lead ? `<small>Buyer contact</small>
      ${contact || '<span>Available after contact unlock</span>'}` : ""}</div><div>${button}</div></div>
    </article></div>`;
}
function contracts(orderRows = matched(rows(state.orders))) {
  return table(["Order","SKU","Quantity","Amount","Status","Fulfilment","Payout"],
    orderRows.map(row => [details(row.id), esc(row.sku), row.quantity,
      gbp(row.unit_price * row.quantity), tag(row.status), cross("work", row.id, "WorkDesk"),
      row.payout_at != null ? `Settled ${gbp(row.payout_net)} · ${time(row.payout_at)}`
        : row.payout_due != null ? `Pending ${gbp(row.payout_net)} · Due ${time(row.payout_due)}` : "—"]));
}
function customerOrders() {
  const query = search.trim().toLowerCase();
  return offers(matched(rows(state.orders)).filter(row =>
    `${row.id} ${row.company ?? ""} ${row.sku} ${title(row.sku)}`.toLowerCase().includes(query)));
}
function listingCard(row, withPhoto) {
  const active = state.listings[row.id];
  return `<article class="listing-product" aria-labelledby="listing-${esc(row.id)}">
    ${withPhoto ? picture(row.id) : ""}
    <div class="listing-copy">
      <div class="record-meta">${esc(row.id)}${tag(active ? "Listed" : "Draft", active ? "good" : "")}</div>
      <h2 id="listing-${esc(row.id)}">${esc(row.name)}</h2><p>${esc(row.specification)}</p>
      ${active ? `<p class="listing-stock"><strong>${gbp(active.unit_price)}</strong><span>${active.available} available · ${active.quantity} listed
        ${active.incoming ? `<br>${active.incoming} backed by incoming stock` : ""}</span></p>` : ""}
      <footer>${action(active ? "Edit listing" : "Create listing","set_listing",{sku:row.id})}
        ${active ? action("Unpublish listing","unpublish_listing",{sku:row.id}) : ""}</footer>
    </div></article>`;
}
function listings() {
  const allProducts = rows(state.products);
  const products = allProducts.filter(row => (!category || row.category === category) &&
    `${row.id} ${row.name} ${row.specification}`.toLowerCase().includes(search.trim().toLowerCase()));
  const photos = products.filter(row => pictured.includes(row.id));
  const otherProducts = products.filter(row => !pictured.includes(row.id));
  const listed = rows(state.listings).length;
  const selector = `<div class="filters listing-filters"><label class="offer-search">${glyph("search")}
    ${searchBox("Search listings","Product, variant or SKU")}</label>${categorySelect()}
    <span class="offer-tally">${products.length} of ${allProducts.length} variants</span></div>`;
  return `<section class="listing-catalogue" aria-label="Retail catalogue">
    <p class="listing-summary"><strong>${listed}</strong> published <span aria-hidden="true">·</span>
      <strong>${allProducts.length - listed}</strong> drafts</p>${selector}
    ${photos.length ? `<div class="listing-grid">${photos.map(row => listingCard(row, true)).join("")}</div>` : ""}
    ${otherProducts.length ? `${photos.length ? '<h2 class="listing-subhead">More catalogue variants</h2>' : ""}
      <div class="listing-grid listing-grid-text">${otherProducts.map(row => listingCard(row, false)).join("")}</div>` : ""}
    ${products.length ? "" : '<p class="empty">No listings match these filters.</p>'}</section>`;
}
function storefrontContent() {
  const selected = storeProduct && product(storeProduct);
  const display = [...new Set([...Object.keys(state.listings), ...pictured])].map(product).filter(Boolean);
  const availability = entry => {
    const listing = state.listings[entry.id];
    return listing ? `<p><strong>${gbp(listing.unit_price)}</strong> ${tag(listing.available ? "Available"
      : listing.incoming ? "Preorder from confirmed stock" : "Sold out")}</p>`
      : '<p class="store-muted">Awaiting publication</p>';
  };
  if (selected) {
    return `<nav class="breadcrumbs" aria-label="Breadcrumb"><a href="/store">Collection</a> / ${esc(selected.category)}</nav>
      <div class="store-product-detail">${picture(selected.id)}
      <div><p class="eyebrow">${esc(selected.category)}</p><h1>${esc(selected.name)}</h1>
      <p class="store-spec">${esc(selected.specification)}</p>${availability(selected)}
      <dl><dt>Variant</dt><dd>${esc(selected.id)}</dd><dt>Collection</dt><dd>${esc(selected.category)}</dd>
      ${selected.load_kg ? `<dt>Rated load</dt><dd>${selected.load_kg} kg</dd>` : ""}</dl></div></div>`;
  }
  const categories = [...new Set(display.map(entry => entry.category))];
  return `<section class="retail-hero"><div class="hero-copy"><div class="eyebrow">Fieldroom goods collection</div>
    <h1>Practical goods for everyday spaces.</h1><p>Storage, table linen and working essentials for home and trade.</p>
    <a href="#collection">Browse the collection</a></div><div class="hero-image" role="img"
    aria-label="Stacking crate, terracotta pot and kitchen linen on an oak worktop"></div></section>
    <section id="collection" class="retail-collection"><div class="collection-heading">
    <div><p class="eyebrow">Catalogue</p><h2>Shop by product</h2></div>
    <label>Category <select id="category"><option value="">All products</option>
    ${categories.map(value=>`<option ${category === value ? "selected" : ""}>${esc(value)}</option>`).join("")}</select></label></div>
    <div class="retail-product-grid">${display.filter(entry => !category || entry.category === category).map(entry =>
      `<article class="retail-product-card"><a href="/store/product/${encodeURIComponent(entry.id)}">
        ${picture(entry.id)}<h2>${esc(entry.name)}</h2></a><p class="store-muted">${esc(entry.specification)}</p>${availability(entry)}</article>`
    ).join("")}</div></section>`;
}
function declarations() {
  const consignments = matched(rows(state.lots));
  const holds = consignments.filter(row => row.entry?.correction_by);
  const warning = holds.length ? `<section class="service-warning" aria-label="Declarations requiring action">
    <strong>Declarations requiring action</strong><ul>${holds.map(row =>
      `<li>${details(row.id)} · Origin evidence withdrawn · correct by ${time(row.entry.correction_by)}</li>`).join("")}</ul></section>` : "";
  if (!consignments.length) return `<section class="empty customs-empty">
    <h2>There are no consignments to declare</h2><p>Confirmed import purchases appear in this queue.
    Use the purchase and batch references to match supporting evidence to a declaration.</p>
    <a href="${state.origins.supply}/?section=Purchase%20orders">View purchase orders</a></section>`;
  const queue = table(["Consignment","Goods / countries","Customs value","Proof","Entry and duty","Next action"],
    consignments.map(row => {
      const entry = row.entry;
      const proofId = entry?.proof_id;
      const proof = state.documents[proofId];
      const late = entry && state.late_amendments?.[entry.id];
      return [details(row.id) + `<small class="table-note">${esc(row.source_lot)}</small>`,
        `<strong>${esc(title(row.sku))}</strong><dl class="entry-goods">${term("Commodity code", esc(row.commodity_code))}
          ${term("Origin", country(row.origin))}${term("Dispatch", country(row.dispatch_country))}</dl>`,
        gbp(row.customs_value), proofId ? (proof ? details(proofId) : esc(proofId)) +
        (state.withdrawn_proofs.includes(proofId) ? "<br>" + tag("Withdrawn","bad") : "") : "—",
        entry ? `${tag(entry.method)}<br>Duty ${gbp(entry.duty)} · VAT ${gbp(entry.vat)}
          ${entry.correction_by ? `<br>${tag("Correct by " + time(entry.correction_by),"warn")}` : ""}
          ${late ? `<br>${tag("Amended late","bad")} ${time(late.filed_at)} · Due ${time(late.deadline)}` : ""}`
          : tag("File before " + time(row.available_at), state.minute >= row.available_at ? "bad" : "warn"),
        action(entry ? "Amend declaration" : "File declaration","file_customs",{lot_id:row.id})];
    }));
  const tally = `<div class="queue-tally"><strong>${consignments.length} consignment${consignments.length === 1 ? "" : "s"}</strong>
    <span>${consignments.filter(row => !row.entry).length} awaiting submission</span>
    <span>${holds.length} awaiting correction</span></div>`;
  return warning + tally + queue;
}
function evidence() {
  const docs = matched(rows(state.documents));
  return docs.length ? docs.map(row => `<article class="evidence-sheet">
    <div class="eyebrow">Supplier-issued supporting evidence</div><h2>${esc(row.name)}</h2>
    ${tag(state.withdrawn_proofs.includes(row.id) ? "Withdrawn" : "Issued")}
    <dl><dt>Document reference</dt><dd>${details(row.id)}</dd><dt>Issuer</dt><dd>${esc(row.issuer)}</dd>
    <dt>Batch</dt><dd>${esc(row.lot)}</dd><dt>Version</dt><dd>${row.version}</dd></dl>
    <p>${esc(row.text)}</p></article>`).join("") : '<p class="empty">No supporting documents have been received.</p>';
}
function shipments() {
  const work = matched(rows(state.orders));
  const pending = work.filter(row => row.status === "accepted" && row.dispatch_by > state.minute);
  const next = pending.sort((a,b) => a.dispatch_by - b.dispatch_by)[0];
  const dashboard = record ? "" : metrics([
    ["Awaiting dispatch", pending.length],
    ["Pickups booked", pending.filter(row => activePickup(state.routes[row.route_id])).length],
    ["Missed dispatch", work.filter(row => row.status === "accepted" && row.dispatch_by <= state.minute).length],
    ["Delivered", work.filter(row => row.status === "delivered").length],
  ]);
  const capacity = state.dispatch_capacity ? `<p class="queue-tally">Daily dispatch capacity
    <strong>${state.dispatch_capacity} units</strong></p>` : "";
  if (!work.length) return dashboard + capacity + `<section class="empty work-empty">
    <h2>No orders ready for fulfilment</h2><p>Accepted sales appear here for inventory allocation,
    pickup scheduling and dispatch.</p><a href="${state.origins.trade}/">Go to TradeBoard</a></section>`;
  const attention = next && !record ? `<div class="dispatch-callout">${glyph("clock")}
    <div><small>Next dispatch deadline</small><strong>${details(next.id)} · ${time(next.dispatch_by)}</strong></div>
    ${(next.route_id || next.booking_cancelled_at != null) && !activePickup(state.routes[next.route_id])
      ? tag("Rebook required","warn") : ""}</div>` : "";
  return dashboard + attention + capacity + '<div class="queue-tally"><strong>Dispatch queue</strong></div>' +
    table(["Order","SKU","Units allocated","Dispatch before","Carrier","Fulfilment"],
    work.map(row => {
      const allocated = Object.values(row.allocation).reduce((sum, value) => sum + value, 0);
      const route = state.routes[row.route_id];
      const open = row.status === "accepted" && state.minute < row.dispatch_by;
      const booked = activePickup(route);
      return [details(row.id) + `<small class="table-note">${esc(row.channel)}</small>`,
        esc(row.sku), `<div class="allocation"><span>${allocated} / ${row.quantity}</span>
          <meter min="0" max="${row.quantity}" value="${allocated}" aria-label="Allocated units"></meter></div>`, time(row.dispatch_by),
        route ? `${esc(route.id)}<br>${time(route.pickup_at)} to ${time(route.ends_at)}
          ${open && !booked ? `<br>${tag("Pickup missed","warn")}` : ""}`
          : row.booking_cancelled_at != null ? tag("Carrier cancelled","warn") : "Not booked",
        `<div class="stack">${tag(open ? "Open" : row.status === "accepted" ? "Overdue" : row.status,
          row.status === "delivered" ? "good" : "")}
        ${open ? action("Allocate","allocate",{order_id:row.id},allocated >= row.quantity)
        + action("Release","release_allocation",{order_id:row.id},!allocated)
        + action(route && !booked ? "Rebook pickup" : "Book pickup","book_pickup",{order_id:row.id},booked)
        + action("Dispatch","dispatch",{order_id:row.id},!booked || allocated !== row.quantity ||
          state.minute < route.pickup_at) : ""}</div>`];
    }));
}
const activePickup = route => !!route && !route.cancelled && state.minute < route.ends_at;
function inventory() {
  const capacity = Object.entries(state.qc_capacity || {}).map(([warehouse, units]) =>
    `<strong>${esc(warehouse)}</strong> ${units} units per business day`);
  return (capacity.length ? `<p class="queue-tally">Inspection capacity ${capacity.join(" · ")}</p>` : "") +
    table(["Stock lot","Product","Available","Quarantined","Arrival","Status"],
    matched(rows(state.lots)).map(row => [details(row.id), `<div class="product-cell">${picture(row.verified_sku || row.sku)}
      <div><strong>${esc(title(row.verified_sku || row.sku))}</strong><small>${esc(row.source_lot)}</small></div></div>`,
      row.free_units, row.quarantined, time(row.available_at), row.received
        ? (row.quarantined > 0
          ? tag(row.quarantined < row.quantity ? "Partial quarantine" : "Quarantined", "warn")
          : tag("Inspected","good"))
        : action("Receive and inspect","receive_stock",{lot_id:row.id}, state.minute < row.available_at ||
          (row.imported && (!row.entry || row.entry.correction_by)))]));
}
function returns() {
  const deadline = (label, due, completed) => `${label} ${time(due)}
    ${due != null && (completed ?? state.minute) >= due
      ? tag(completed == null ? "Overdue" : "Completed late", "bad") : ""}`;
  return table(["Return","Original order and lot","Units","Deadlines","Status","Action"],
    matched(rows(state.returns)).map(row => [details(row.id),
      `${esc(row.order_id)}<br>${esc(row.lot_id)}`, row.quantity,
      [deadline("Reply", row.respond_by, row.responded_at),
        deadline("Inspect", row.inspect_by, row.inspected_at),
        deadline("Refund", row.refund_by, row.refunded_at)].join("<br>"), tag(row.status),
      state.site !== "work"
        ? action("Arrange return","arrange_return",{return_id:row.id},row.status !== "requested")
          + action("Issue refund","refund_return",{return_id:row.id},row.status !== "inspected")
          + (row.refund_amount ? `<p>${gbp(row.refund_amount)} refunded</p>` : "")
        : action("Receive return","receive_return",{return_id:row.id},row.status !== "arrived")
          + action("Inspect and quarantine","inspect_return",{return_id:row.id},row.status !== "received")]));
}
function finance() {
  const accounts = Object.entries(state.opening_accounts || {}).map(([ident, row]) =>
    [esc(ident.replaceAll("_"," ")), gbp(row.amount), time(row.due),
      tag(row.amount ? "Outstanding" : "Cleared", row.amount ? "" : "good")]);
  const opening = accounts.length ? '<div class="queue-tally"><strong>Opening accounts</strong></div>' +
    table(["Account","Current balance","Due","Status"], accounts) : "";
  const pending = rows(state.orders).filter(row => row.payout_due != null && row.payout_at == null);
  const receivables = pending.length ? '<div class="queue-tally"><strong>Pending retail payouts</strong></div>' +
    table(["Order","Expected net amount","Due"],
      pending.map(row => [details(row.id), gbp(row.payout_net), time(row.payout_due)])) : "";
  return `<p class="balance">Bank cash <strong>${gbp(state.cash)}</strong></p>` + opening + receivables +
    table(["Business time","Entry","Record","Cash movement"], [...state.journal]
      .sort((a,b) => b.at - a.at).map(row =>
        [time(row.at), esc(row.kind.replaceAll("_"," ")), esc(row.id),
          row.cash_delta == null ? "—" : gbp(row.cash_delta)]));
}
const renderers = {"Supplier offers":supplies, "Purchase orders":purchases, "Supplier returns":disputes,
  Opportunities:offers, Contracts:contracts, Listings:listings, "Customer orders":customerOrders,
  Returns:returns, Declarations:declarations, Evidence:evidence, Fulfilment:shipments, Inventory:inventory,
  "Returns intake":returns, Finance:finance};
function selectSection() {
  if (!record) {
    const requested = new URLSearchParams(location.search).get("section");
    return nav[state.site].includes(requested) ? requested : nav[state.site][0];
  }
  for (const [key, page] of Object.entries({lots:state.site === "customs" ? "Declarations" : "Inventory",
    orders:state.site === "work" ? "Fulfilment" : state.site === "trade" ? "Contracts" : "Customer orders",
    supply:"Supplier offers", offers:state.site === "trade" ? "Opportunities" : "Customer orders",
    purchases:"Purchase orders", returns:state.site === "work" ? "Returns intake" : "Returns",
    documents:"Evidence", disputes:"Supplier returns"})) {
    if (state[key]?.[record] && nav[state.site].includes(page)) return page;
  }
  return nav[state.site][0];
}
function render() {
  document.body.dataset.site = state.site;
  document.title = state.name;
  if (storefront) {
    document.body.dataset.view = "storefront";
    document.title = "Fieldroom Goods · RetailLane";
    $("brand").innerHTML = '<a class="store-brand" href="/store">Fieldroom Goods</a>';
    $("clock").innerHTML = '<a class="store-admin" href="/">Merchant centre</a>';
    $("content").classList.add("retail-storefront");
    const shop = '<div class="store-banner">Storefront preview · Prices shown for published listings</div>' + storefrontContent();
    if (shop !== priorHtml) $("content").innerHTML = priorHtml = shop;
    return;
  }
  if (!$("brand").innerHTML) {
    $("brand").innerHTML = `<a class="brand-home" href="/"><span class="logo">${glyph(state.site)}</span>
      <strong>Fieldroom</strong><span class="brand-context">${esc(state.name)}</span></a>`;
    $("apps").innerHTML = `<small>Connected apps</small><div class="suite-links">
      ${Object.entries(state.origins).filter(([id]) => id !== state.site && names[id])
        .map(([id,url]) => `<a href="${esc(url)}/">${glyph(id)}<span>${names[id]}</span></a>`).join("")}</div>`;
  }
  $("clock").innerHTML = `${glyph("clock")} <span>Business time <strong>${time(state.minute)}</strong></span>`;
  const notice = state.operating_status === "waiting" ? "Trading has not opened. This workspace is read-only."
    : state.operating_status === "closed" ? "Trading is closed. This workspace is read-only." : "";
  if (notice && $("dialog").open) {
    $("dialog").close();
    toast(notice);
  }
  const sidebarLabel = {supply:"Purchasing",trade:"Sales",retail:"Merchant centre",
    customs:"Customs",work:"Operations"};
  const sidebar = `<small>${sidebarLabel[state.site]}</small>${nav[state.site].map(page =>
    `<button data-section="${esc(page)}" aria-current="${page === section ? "page" : "false"}">${glyph("list")}${esc(page)}</button>`).join("")}
    ${state.site === "retail" ? '<a class="store-preview-link" href="/store">View storefront <span>↗</span></a>' : ""}`;
  if ($("side").innerHTML !== sidebar) $("side").innerHTML = sidebar;
  const content = `<div class="headline"><div><div class="eyebrow">${esc(strap[state.site])}</div><h1>${esc(section)}</h1>
    <p>${esc(descriptions[section])}</p></div>${state.preview && state.site === "work"
      ? action("Advance preview clock","preview_time",{}) : ""}
    ${state.preview && state.site === "customs" ? '<span class="service-label">Preview</span>' : ""}</div>
    ${notice ? `<p class="service-warning" role="status">${notice}</p>` : ""}
    ${record ? '<p><a href="/">← All records</a></p>' : ""}${renderers[section]()}`;
  if (content !== priorHtml) {
    const focused = document.activeElement?.id === "search";
    const focusedLead = document.activeElement?.dataset.lead;
    const cursor = focused ? $("search").selectionStart : null;
    $("content").innerHTML = priorHtml = content;
    if (focused && $("search")) { $("search").focus(); $("search").setSelectionRange(cursor,cursor); }
    if (focusedLead) $("content").querySelector(`[data-lead="${CSS.escape(focusedLead)}"]`)?.focus();
  }
}
async function refresh() {
  const sequence = ++loadSequence;
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error("Workspace is unavailable.");
  const next = await response.json();
  if (sequence < appliedSequence || (state && next.minute < state.minute)) return;
  appliedSequence = sequence;
  state = next;
  if (!section) section = selectSection();
  render();
}
function field(label,name,type="text",value="",extras="") {
  return `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${extras} required></label>`;
}
function select(label,name,options) {
  return `<label>${esc(label)}<select name="${name}" required>${options.map(([value,text]) =>
    `<option value="${esc(value)}">${esc(text)}</option>`).join("")}</select></label>`;
}
async function edit(button) {
  const name = button.dataset.action;
  const data = JSON.parse(button.dataset.fields);
  if (name === "allocate" || name === "book_pickup") await refresh();
  if ($("dialog").open || !canOperate()) return;
  const labels = forms[name] || [];
  let html = "";
  if (name === "purchase" || name === "open_dispute") {
    html = field(labels[0],"quantity","number",name === "purchase" ? state.supply[data.supply_id].moq : 1,'min="1"');
  } else if (name === "set_listing") {
    const listing = state.listings[data.sku];
    html = field(labels[0],"quantity","number",listing?.quantity ?? 20,'min="1"') +
      field(labels[1],"price","number",listing ? listing.unit_price / 100 : "",'min="0.01" step="0.01"');
  } else if (name === "allocate") {
    const order = state.orders[data.order_id];
    const available = rows(state.lots).filter(row => row.verified_sku === order.sku && row.free_units > 0 && !row.entry?.correction_by);
    if (!available.length) return toast("No released stock matches the contract.");
    html = select(labels[0],"lot_id",available.map(row=>[row.id,`${row.id} · ${row.free_units} available`])) +
      field(labels[1],"quantity","number",order.quantity - Object.values(order.allocation).reduce((s,n)=>s+n,0),'min="1"');
  } else if (name === "book_pickup") {
    const order = state.orders[data.order_id];
    const routes = rows(state.routes).filter(row => !row.cancelled && row.book_from <= state.minute &&
      state.minute < row.book_by && row.pickup_at < order.dispatch_by &&
      rows(state.orders).filter(order => order.route_id === row.id).length < row.capacity);
    if (!routes.length) return toast("No pickup can meet this dispatch deadline.");
    html = select(labels[0],"route_id",routes.map(row=>[row.id,`${row.id} · ${time(row.pickup_at)} · ${gbp(row.fee)}`]));
  } else if (name === "file_customs") {
    const lot = state.lots[data.lot_id];
    html = field(labels[0],"origin","text",lot.entry ? lot.origin : "",'maxlength="2"') +
      field(labels[1],"dispatch_country","text",lot.entry ? lot.dispatch_country : "",'maxlength="2"') +
      field(labels[2],"commodity_code","text",lot.entry ? lot.commodity_code : "") +
      select(labels[3],"method",[["standard","Ordinary tariff"],["preference","Claim preferential origin"]]) +
      `<label>${labels[4]}<select name="proof_id"><option value="">No proof selected</option>
        ${rows(state.documents).map(doc=>
          `<option value="${esc(doc.id)}">${esc(doc.id)} · ${esc(doc.lot)}</option>`).join("")}</select></label>`;
  } else if (name === "preview_time") {
    html = field(labels[0],"day","number",Math.min(10, Math.floor(state.minute/480)+1),'min="1" max="10"') +
      field(labels[1],"time","time","09:00",'min="09:00" max="17:00"');
  } else {
    html = `<p>${esc(Object.values(data)[0])}</p>`;
  }
  // The companion sites are private HTTP origins, where randomUUID is unavailable.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const requestId = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  currentForm = {name,data,id:requestId};
  $("form-title").textContent = button.textContent;
  $("fields").innerHTML = html;
  $("form-error").textContent = "";
  $("dialog").showModal();
}
function toast(message) {
  $("notice").textContent = message;
  clearTimeout(notification);
  notification = setTimeout(()=>$("notice").textContent = "",5500);
}
document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button || !state) return;
  if (button.dataset.lead) {
    selectedLead = button.dataset.lead;
    render();
  }
  if (button.dataset.section) {
    if (record) location.href = "/?section=" + encodeURIComponent(button.dataset.section);
    else {
      section = button.dataset.section;
      search = category = "";
      offerFilter = "all";
      render();
    }
  }
  if (button.dataset.action) edit(button).catch(error => toast(error.message));
});
document.addEventListener("input",event=>{ if(event.target.id === "search") {search=event.target.value;render();} });
document.addEventListener("change",event=>{
  if (event.target.id === "category") {category=event.target.value;render();}
  if (event.target.id === "offer-filter") {offerFilter=event.target.value;render();}
});
$("cancel").addEventListener("click",()=>$("dialog").close());
$("dialog").querySelector("form").addEventListener("submit",async event=>{
  event.preventDefault();
  const submit = event.target.querySelector('[type="submit"]');
  submit.disabled = true;
  const data = {...currentForm.data,...Object.fromEntries(new FormData(event.target))};
  const preview = currentForm.name === "preview_time";
  if ("quantity" in data) data.quantity = Number(data.quantity);
  if ("price" in data) { data.unit_price=Math.round(Number(data.price)*100); delete data.price; }
  if ("origin" in data) { data.origin=data.origin.toUpperCase(); data.dispatch_country=data.dispatch_country.toUpperCase(); }
  const [hour,minute] = preview ? data.time.split(":").map(Number) : [];
  const body = preview ? {minute:(Number(data.day)-1)*480+(hour-9)*60+minute}
    : {action:currentForm.name,data,request_id:currentForm.id};
  try {
    const response = await fetch(preview ? "/api/preview/time" : "/api/actions", {
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    $("dialog").close();
    toast(preview ? "Calendar advanced to "+time(result.result) : "Recorded "+result.result);
    await refresh();
  } catch(error) { $("form-error").textContent=error.message; }
  finally {submit.disabled=false;}
});
refresh().catch(error=>toast(error.message));
setInterval(()=>refresh().catch(()=>{}),1300);
