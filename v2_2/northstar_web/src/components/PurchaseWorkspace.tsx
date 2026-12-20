"use client";

import { ReactNode, useState } from "react";

export type RecordData = Record<string, unknown>;
export type Purchase = { key: string; record: RecordData };
export type Source = RecordData & {
  source_id: string;
  version: string | number;
  kind: string;
  family?: string;
  payload?: unknown;
};

const receiptKinds = new Set([
  "acceptance",
  "receipt",
  "purchase_receipt",
  "goods_receipt",
  "service_acceptance",
]);
const receivingEvidenceKinds = new Set([
  ...receiptKinds,
  "delivery",
  "carrier_receipt",
]);
const inboundKinds = new Set([
  ...receivingEvidenceKinds,
  "packing",
  "packing_draft",
  "air_waybill",
  "clearance",
  "certificate",
  "customs_assessment",
  "quality",
  "dispatch",
  "tracking",
]);

export function label(value: string) {
  const words = value.replace(/([a-z])([A-Z])/g, "$1 $2").replaceAll("_", " ");
  return words ? words[0].toUpperCase() + words.slice(1) : "";
}

function text(value: unknown) {
  return typeof value === "string" || typeof value === "number"
    ? String(value)
    : "";
}

function isRecord(value: unknown): value is RecordData {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

export function date(value: unknown) {
  const input = text(value);
  if (!input) return "—";
  if (!/^\d{4}-\d{2}-\d{2}/.test(input)) return input;
  const parsed = new Date(input.slice(0, 10) + "T00:00:00Z");
  if (Number.isNaN(parsed.valueOf())) return input;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

export function amount(value: unknown, currency?: unknown) {
  const input = text(value);
  if (!input || !Number.isFinite(Number(input))) return input || "—";
  return [
    text(currency),
    Number(input).toLocaleString("en-GB", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }),
  ]
    .filter(Boolean)
    .join(" ");
}

export function Status({ value }: { value: unknown }) {
  const status = text(value);
  const tone = /cancel|terminat|reject|expir|void/i.test(status)
    ? "muted"
    : /receiv|complete|accept|approv|signed|issued/i.test(status)
      ? "positive"
      : /hold|pending|partial|draft|await/i.test(status)
        ? "attention"
        : "neutral";
  return (
    <span className={"record-status " + tone}>
      {label(status) || "Unspecified"}
    </span>
  );
}

export function reference({ key, record }: Purchase) {
  return (
    text(record.purchase_ref) || text(record.order_id) || text(record.id) || key
  );
}

export function relationship(source: Source, { key, record }: Purchase) {
  const payload = isRecord(source.payload) ? source.payload : {};
  const ids = [
    key,
    text(record.id),
    text(record.purchase_ref),
    text(record.order_id),
  ].filter(Boolean);
  if (
    ids.some((id) =>
      [
        source.family,
        payload.family,
        payload.purchase_id,
        payload.purchase_ref,
        payload.order_id,
      ].includes(id),
    )
  )
    return "linked";

  // Workspace-wide letters and reports can cite the exact order reference in prose.
  // A citation is navigable evidence, not a backend association or a receipt posting.
  if (source.family && source.family !== "ALL") return null;
  if (payload.entity && record.entity && payload.entity !== record.entity)
    return null;
  const ref = text(record.purchase_ref) || text(record.order_id);
  if (!ref) return null;
  const escaped = ref.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?:^|[^\\w-])${escaped}(?=$|[^\\w-])`, "i");
  return [payload.subject, payload.text, source.payload].some((value) =>
    match.test(text(value)),
  )
    ? "cited"
    : null;
}

function receiptLabel(source: Source) {
  return receiptKinds.has(source.kind)
    ? "Receiving record"
    : label(source.kind);
}

function sourceTitle(source: Source) {
  const payload = isRecord(source.payload) ? source.payload : {};
  return (
    text(payload.subject) ||
    text(source.title) ||
    text(payload.title) ||
    text(source.filename) ||
    text(payload.filename) ||
    receiptLabel(source)
  );
}

export function sourceKey(source: Source) {
  return JSON.stringify([source.source_id, source.version]);
}

function vendor(purchase: Purchase) {
  return (
    text(purchase.record.vendor) ||
    text(purchase.record.supplier) ||
    "Unassigned"
  );
}

function purchaseAmount({ record }: Purchase) {
  const contract = text(record.contract_amount);
  // Historical orders may carry a zero placeholder and publish their value in amount.
  const historicPlaceholder =
    Number(contract) === 0 &&
    record.net_eur == null &&
    !record.ordered_at &&
    record.fulfillment !== "internal_loan";
  const total =
    contract && !historicPlaceholder ? contract : (record.amount ?? contract);
  return amount(total, record.currency);
}

export function RecordValue({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === "")
    return <span className="record-muted">—</span>;
  if (typeof value === "boolean") return <>{value ? "Yes" : "No"}</>;
  if (Array.isArray(value)) {
    return value.length ? (
      <ul className="record-values">
        {value.map((item, i) => (
          <li key={i}>
            <RecordValue value={item} />
          </li>
        ))}
      </ul>
    ) : (
      <span className="record-muted">—</span>
    );
  }
  if (isRecord(value)) {
    return (
      <dl className="record-fields">
        {Object.entries(value)
          .filter(([key]) => !key.startsWith("_"))
          .map(([key, item]) => (
            <div key={key}>
              <dt>{label(key)}</dt>
              <dd>
                <RecordValue value={item} />
              </dd>
            </div>
          ))}
      </dl>
    );
  }
  return <span className="record-value">{text(value)}</span>;
}

export function PurchaseList({
  purchases,
  onOpen,
}: {
  purchases: Purchase[];
  onOpen: (key: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [supplier, setSupplier] = useState("");
  const [status, setStatus] = useState("");
  const suppliers = [...new Set(purchases.map(vendor))].sort();
  const statuses = [
    ...new Set(
      purchases.map(({ record }) => text(record.status)).filter(Boolean),
    ),
  ].sort();
  const needle = query.trim().toLowerCase();
  const visible = purchases.filter((purchase) => {
    const { record, key } = purchase;
    return (
      (!supplier || vendor(purchase) === supplier) &&
      (!status || text(record.status) === status) &&
      [
        reference(purchase),
        key,
        record.id,
        record.order_id,
        vendor(purchase),
        record.material,
        record.entity,
      ].some((value) => text(value).toLowerCase().includes(needle))
    );
  });
  return (
    <div className="record-panel">
      <div className="record-toolbar">
        <input
          aria-label="Search purchases"
          placeholder="Search reference, supplier, or item"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <select
          aria-label="Filter by supplier"
          value={supplier}
          onChange={(event) => setSupplier(event.target.value)}
        >
          <option value="">All suppliers</option>
          {suppliers.map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        <select
          aria-label="Filter by purchase status"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="">All statuses</option>
          {statuses.map((item) => (
            <option key={item} value={item}>
              {label(item)}
            </option>
          ))}
        </select>
      </div>
      <div className="table-scroll">
        <table className="record-table">
          <thead>
            <tr>
              <th>Reference / item</th>
              <th>Supplier</th>
              <th>Company</th>
              <th>Expected receipt</th>
              <th className="record-number">Order value</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((purchase) => {
              const { key, record } = purchase;
              return (
                <tr key={key}>
                  <td>
                    <button className="record-link" onClick={() => onOpen(key)}>
                      {reference(purchase)}
                    </button>
                    {text(record.material) && (
                      <span className="record-secondary">
                        {text(record.material)}
                      </span>
                    )}
                  </td>
                  <td>{vendor(purchase)}</td>
                  <td>{text(record.entity) || "—"}</td>
                  <td>{date(record.receipt_due || record.required_by)}</td>
                  <td className="record-number">{purchaseAmount(purchase)}</td>
                  <td>
                    <Status value={record.status} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {visible.length === 0 ? (
        <p className="record-empty">No purchases match these filters.</p>
      ) : (
        <div className="record-count">
          {visible.length} of {purchases.length} purchases
        </div>
      )}
    </div>
  );
}

function LinkedSources({
  sources,
  onOpen,
}: {
  sources: Source[];
  onOpen: (source: Source) => void;
}) {
  return (
    <div className="table-scroll">
      <table className="record-table">
        <thead>
          <tr>
            <th>Document / reference</th>
            <th>Type</th>
            <th>Issued by</th>
            <th>Published</th>
            <th>Signature</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((source) => (
            <tr key={sourceKey(source)}>
              <td>
                <button className="record-link" onClick={() => onOpen(source)}>
                  {sourceTitle(source)}
                </button>
                <span className="record-secondary">
                  {source.source_id} · v{source.version}
                </span>
              </td>
              <td>{receiptLabel(source)}</td>
              <td>
                {label(text(source.issuer_authority || source.actor_id)) || "—"}
              </td>
              <td>{date(source.published_at || source.visible_from)}</td>
              <td>
                <Status value={source.signature_status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ReceivingList({
  sources,
  initialCategory = "all",
  onOpen,
}: {
  sources: Source[];
  initialCategory?: string;
  onOpen: (source: Source) => void;
}) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState(initialCategory);
  const needle = query.trim().toLowerCase();
  const visible = sources.filter((source) => {
    const content = isRecord(source.payload) ? source.payload : {};
    const matchesCategory =
      category === "all" ||
      (category === "records" && receiptKinds.has(source.kind)) ||
      (category === "shipping" &&
        !receiptKinds.has(source.kind) &&
        inboundKinds.has(source.kind));
    return (
      matchesCategory &&
      [
        sourceTitle(source),
        source.source_id,
        source.kind,
        source.family,
        content.purchase_ref,
        content.order_id,
        content.filename,
        content.text,
        source.issuer_authority,
        source.actor_id,
      ].some((value) => text(value).toLowerCase().includes(needle))
    );
  });
  const [limit, setLimit] = useState(30);
  return (
    <div className="record-panel">
      <div className="record-toolbar">
        <input
          aria-label="Search documents"
          placeholder="Search title, reference, issuer, or document text"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setLimit(30);
          }}
        />
        <select
          aria-label="Filter by document type"
          value={category}
          onChange={(event) => {
            setCategory(event.target.value);
            setLimit(30);
          }}
        >
          <option value="all">All issued documents</option>
          <option value="records">Receiving records</option>
          <option value="shipping">Shipping and inspection</option>
        </select>
      </div>
      {visible.length ? (
        <LinkedSources sources={visible.slice(0, limit)} onOpen={onOpen} />
      ) : (
        <p className="record-empty">
          {sources.length
            ? "No documents match these filters."
            : "No documents have been issued for this workspace."}
        </p>
      )}
      {visible.length > 0 && (
        <div className="record-count">
          {Math.min(limit, visible.length)} of {visible.length} documents
          {limit < visible.length && (
            <button onClick={() => setLimit((current) => current + 30)}>
              Show more
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function PurchaseDetail({
  purchase,
  sources,
  actions,
  onOpenDocument,
}: {
  purchase: Purchase;
  sources: Source[];
  actions: ReactNode;
  onOpenDocument: (source: Source) => void;
}) {
  const { record, key } = purchase;
  const documents = sources.filter(
    (source) => relationship(source, purchase) === "linked",
  );
  const cited = sources.filter(
    (source) => relationship(source, purchase) === "cited",
  );
  const receipts = documents.filter((source) => receiptKinds.has(source.kind));
  const other = documents.filter((source) => !receiptKinds.has(source.kind));
  const receivingEvidence = cited.filter((source) =>
    receivingEvidenceKinds.has(source.kind),
  );
  const otherCitations = cited.filter(
    (source) => !receivingEvidenceKinds.has(source.kind),
  );
  return (
    <>
      <div className="detail-intro">
        <div>
          <h1>{reference(purchase)}</h1>
          <p>{text(record.material) || "Purchase record"}</p>
        </div>
        <div className="detail-controls">
          <Status value={record.status} />
          {actions && (
            <a href="#purchase-actions" className="action-link">
              Purchase actions
            </a>
          )}
        </div>
      </div>
      <div className="detail-top">
        <section className="record-panel detail-section">
          <h2>Order details</h2>
          <dl className="detail-fields">
            <div>
              <dt>Supplier</dt>
              <dd>{vendor(purchase)}</dd>
            </div>
            <div>
              <dt>Company</dt>
              <dd>{text(record.entity) || "—"}</dd>
            </div>
            <div>
              <dt>Purchase ID</dt>
              <dd>{key}</dd>
            </div>
            {text(record.order_id) && (
              <div>
                <dt>Order number</dt>
                <dd>{text(record.order_id)}</dd>
              </div>
            )}
            <div>
              <dt>Ordered on</dt>
              <dd>{date(record.ordered_at)}</dd>
            </div>
            <div>
              <dt>Expected receipt</dt>
              <dd>{date(record.receipt_due || record.required_by)}</dd>
            </div>
            <div>
              <dt>Quantity ordered</dt>
              <dd>{text(record.quantity) || "—"}</dd>
            </div>
            <div>
              <dt>Order value</dt>
              <dd>{purchaseAmount(purchase)}</dd>
            </div>
          </dl>
        </section>
        <section className="record-panel detail-section">
          <h2>Receiving</h2>
          <dl className="detail-fields">
            <div>
              <dt>Posting status</dt>
              <dd>
                {record.received === true
                  ? "Receipt posted"
                  : record.delivered === true
                    ? "Delivered · receipt pending"
                    : "No receipt posted"}
              </dd>
            </div>
            <div>
              <dt>Posted on</dt>
              <dd>{date(record.received_at)}</dd>
            </div>
            {text(record.accepted_scope) && (
              <div>
                <dt>Accepted scope</dt>
                <dd>{text(record.accepted_scope)}</dd>
              </div>
            )}
            {text(record.remaining_scope) && (
              <div>
                <dt>Remaining scope</dt>
                <dd>{text(record.remaining_scope)}</dd>
              </div>
            )}
          </dl>
          {receipts.length > 0 && (
            <a href="#purchase-receipts">View linked receiving records ↓</a>
          )}
          {receivingEvidence.length > 0 && (
            <a href="#purchase-receiving-evidence">
              View receiving evidence ({receivingEvidence.length}) ↓
            </a>
          )}
        </section>
      </div>
      {text(record.material) && (
        <section className="record-panel detail-section">
          <h2>Items</h2>
          <div className="table-scroll">
            <table className="record-table">
              <thead>
                <tr>
                  <th>Item</th>
                  <th className="record-number">Ordered quantity</th>
                  <th className="record-number">Order value</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{text(record.material)}</td>
                  <td className="record-number">
                    {text(record.quantity) || "—"}
                  </td>
                  <td className="record-number">{purchaseAmount(purchase)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
      <section className="record-panel detail-section" id="purchase-receipts">
        <h2>
          Linked receiving records{" "}
          <span className="record-tally">{receipts.length}</span>
        </h2>
        {receipts.length > 0 ? (
          <LinkedSources sources={receipts} onOpen={onOpenDocument} />
        ) : (
          <p className="record-muted">
            There are no directly linked receiving records for this order.
          </p>
        )}
      </section>
      {receivingEvidence.length > 0 && (
        <section
          className="record-panel detail-section"
          id="purchase-receiving-evidence"
        >
          <h2>
            Receiving evidence{" "}
            <span className="record-tally">{receivingEvidence.length}</span>
          </h2>
          <p className="record-muted">
            These documents cite this order by reference. Posting status is
            shown in the Receiving summary above.
          </p>
          <LinkedSources sources={receivingEvidence} onOpen={onOpenDocument} />
        </section>
      )}
      <section className="record-panel detail-section">
        <h2>
          Related documents <span className="record-tally">{other.length}</span>
        </h2>
        {other.length > 0 ? (
          <LinkedSources sources={other} onOpen={onOpenDocument} />
        ) : (
          <p className="record-muted">
            No other documents are linked to this purchase.
          </p>
        )}
      </section>
      {otherCitations.length > 0 && (
        <section className="record-panel detail-section">
          <h2>
            Documents citing this reference{" "}
            <span className="record-tally">{otherCitations.length}</span>
          </h2>
          <LinkedSources sources={otherCitations} onOpen={onOpenDocument} />
        </section>
      )}
      {actions}
    </>
  );
}

function documentFiles(source: Source) {
  const content = isRecord(source.payload) ? source.payload : {};
  const files = [
    source,
    content,
    ...[source.attachments, content.attachments].flatMap((group) =>
      Array.isArray(group) ? group : [],
    ),
  ].filter(isRecord);
  return files
    .flatMap((file) => {
      const url = text(file.url);
      if (!/^\/api\/files\/[^/?#]+$/.test(url)) return [];
      return [
        {
          url,
          name: text(file.filename || file.name) || "Download attachment",
        },
      ];
    })
    .filter(
      (file, index, all) =>
        all.findIndex((other) => other.url === file.url) === index,
    );
}

export function DocumentDetail({
  source,
  purchases,
  onOpenPurchase,
}: {
  source: Source;
  purchases: Purchase[];
  onOpenPurchase: (key: string) => void;
}) {
  const files = documentFiles(source);
  const content = isRecord(source.payload) ? source.payload : null;
  const body = content ? text(content.text) : text(source.payload);
  const [singlePurchase] = purchases.length === 1 ? purchases : [];
  const quantityFields = [
    { title: "Received", values: ["received_quantity", "received"] },
    { title: "Accepted", values: ["accepted_quantity", "accepted"] },
    { title: "Rejected", values: ["rejected_quantity", "rejected"] },
    { title: "Remaining", values: ["remaining_quantity", "remaining"] },
  ];
  const quantities =
    !content || !inboundKinds.has(source.kind)
      ? []
      : quantityFields.flatMap(({ title, values }) => {
          const key = values.find((field) => {
            const value = text(content[field]);
            return value && Number.isFinite(Number(value));
          });
          return key ? [{ title, key, value: text(content[key]) }] : [];
        });
  const fields = content
    ? Object.fromEntries(
        Object.entries(content).filter(
          ([key]) =>
            !["text", "subject", "attachments", "url"].includes(key) &&
            !quantities.some((quantity) => quantity.key === key),
        ),
      )
    : null;
  return (
    <>
      <div className="detail-intro">
        <div>
          <div className="record-secondary">
            {receiptLabel(source)} · {source.source_id} · v{source.version}
          </div>
          <h1>{sourceTitle(source)}</h1>
        </div>
        <Status value={source.signature_status} />
      </div>
      <div className="detail-top">
        <section className="record-panel detail-section">
          <h2>Document details</h2>
          <dl className="detail-fields">
            {singlePurchase && (
              <div>
                <dt>Supplier</dt>
                <dd>{vendor(singlePurchase)}</dd>
              </div>
            )}
            {text(content?.entity || singlePurchase?.record.entity) && (
              <div>
                <dt>Company</dt>
                <dd>
                  {text(content?.entity || singlePurchase?.record.entity)}
                </dd>
              </div>
            )}
            <div>
              <dt>Issued by</dt>
              <dd>
                {label(text(source.issuer_authority || source.actor_id)) || "—"}
              </dd>
            </div>
            <div>
              <dt>Published</dt>
              <dd>{date(source.published_at || source.visible_from)}</dd>
            </div>
            <div>
              <dt>Effective date</dt>
              <dd>{date(source.effective_at)}</dd>
            </div>
            <div>
              <dt>Received on</dt>
              <dd>{date(source.received_at)}</dd>
            </div>
            <div>
              <dt>Version</dt>
              <dd>{source.version}</dd>
            </div>
          </dl>
        </section>
        <section className="record-panel detail-section">
          <h2>Linked purchases</h2>
          {purchases.length ? (
            <ul className="record-values">
              {purchases.map((purchase) => (
                <li key={purchase.key}>
                  <button
                    className="record-link"
                    onClick={() => onOpenPurchase(purchase.key)}
                  >
                    {reference(purchase)}
                  </button>
                  <span className="record-secondary">
                    {vendor(purchase)}
                    {relationship(source, purchase) === "cited"
                      ? " · Reference cited in document"
                      : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="record-muted">Workspace document</p>
          )}
        </section>
      </div>
      {quantities.length > 0 && (
        <section className="record-panel detail-section">
          <h2>Documented quantities</h2>
          <div className="table-scroll">
            <table className="record-table">
              <thead>
                <tr>
                  <th>Item</th>
                  {quantities.map(({ key, title }) => (
                    <th key={key} className="record-number">
                      {title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    {text(
                      content?.material || singlePurchase?.record.material,
                    ) || "—"}
                  </td>
                  {quantities.map(({ key, value }) => (
                    <td key={key} className="record-number">
                      {value}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}
      {files.length > 0 && (
        <section className="record-panel detail-section">
          <h2>Attachments</h2>
          <ul className="record-values">
            {files.map((file) => (
              <li key={file.url}>
                <a download href={file.url}>
                  {file.name} ↓
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
      {(body ||
        (fields && Object.keys(fields).length > 0) ||
        (!fields && source.payload != null)) && (
        <section className="record-panel detail-section">
          <h2>Document contents</h2>
          {body && (
            <div
              className="record-document-body"
              role="region"
              aria-label="Document text"
              tabIndex={0}
            >
              {body}
            </div>
          )}
          {fields && Object.keys(fields).length > 0 && (
            <RecordValue value={fields} />
          )}
          {!body && !fields && <RecordValue value={source.payload} />}
        </section>
      )}
    </>
  );
}
