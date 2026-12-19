"use client";
import { Worksheet, Journal, Decision } from "./BusinessForms";
import { FormEvent, ReactNode, useEffect, useState } from "react";
import {
  DocumentDetail,
  PurchaseDetail,
  PurchaseList,
  ReceivingList,
  RecordValue,
  type Purchase,
  type Source,
  amount,
  date,
  label,
  reference,
  relationship,
  sourceKey,
} from "./PurchaseWorkspace";

const pages = {
  Overview: "Overview",
  Procurement: "Purchase orders",
  Receiving: "Receiving",
  Worksheets: "Worksheets",
  FinanceDesk: "Finance desk",
  FiscalPortal: "Fiscal portal",
  "Close and Archive": "Close and archive",
} as const;

type Page = keyof typeof pages;
type View = { page: Page; purchase?: string; source?: string };

function browserView(): View {
  const query = new URLSearchParams(location.search);
  const requested = query.get("view");
  const page =
    requested && Object.hasOwn(pages, requested)
      ? (requested as Page)
      : "Overview";
  return {
    page,
    purchase: query.get("purchase") ?? undefined,
    source: query.get("document") ?? undefined,
  };
}

const operations = [
  { title: "Select supplier", action: "select_supplier", fields: ["quote_id"] },
  {
    title: "Request purchase approval",
    action: "request_purchase_approval",
    fields: ["reason"],
  },
  {
    title: "Request budget exception",
    action: "request_budget_exception",
    fields: ["amount", "reason"],
  },
  { title: "Sign order", action: "order", fields: [] },
  {
    title: "Sign with quota reservation",
    action: "order",
    fields: ["rule", "reserve_basis"],
  },
  { title: "Cancel unsigned request", action: "cancel", fields: ["policy_id"] },
  { title: "Record hold", action: "hold", fields: ["reason", "conditions"] },
];

function OrderActions({
  purchase,
  data,
  run,
}: {
  purchase: Purchase;
  data: Row;
  run: (action: string, payload: Row) => Promise<void>;
}) {
  const [operation, setOperation] = useState("");
  const { key } = purchase;
  const selected = operations.find(({ title }) => title === operation);
  const quotes = data.quotes.filter((quote: Row) => quote.family === key);
  const proposals = Object.values(data.proposals).filter(
    (item) => (item as Row).family === key,
  ) as Row[];
  return (
    <section className="record-panel detail-section" id="purchase-actions">
      <h2>Procurement activity</h2>
      <details className="record-disclosure">
        <summary>Supplier quotations ({quotes.length})</summary>
        <Records
          rows={quotes.map((quote: Row) => ({
            quotation: quote.quote_id,
            supplier: quote.supplier_id,
            route: quote.route,
            terms: quote,
            published: date(quote.published_at),
          }))}
        />
      </details>
      <details className="record-disclosure">
        <summary>Approval requests ({proposals.length})</summary>
        <Records rows={proposals} />
      </details>
      <details className="record-disclosure">
        <summary>Decision record</summary>
        <Decision data={data} save={run} family={key} />
        <Records rows={data.decisions[key] ?? []} />
      </details>
      <label className="record-action-select">
        Purchase action
        <select
          value={operation}
          onChange={(event) => setOperation(event.target.value)}
        >
          <option value="">Choose an action</option>
          {operations.map(({ title }) => (
            <option key={title}>{title}</option>
          ))}
        </select>
      </label>
      {selected &&
        (selected.action === "select_supplier" && quotes.length === 0 ? (
          <p className="record-muted">
            No quotations have been published for this purchase.
          </p>
        ) : (
          <Entry
            key={selected.title}
            title={selected.title}
            fields={selected.fields}
            inputs={
              selected.action === "select_supplier"
                ? {
                    quote_id: (
                      <select name="quote_id" defaultValue="" required>
                        <option value="" disabled>
                          Select a quotation
                        </option>
                        {quotes.map((quote: Row) => (
                          <option key={quote.quote_id} value={quote.quote_id}>
                            {quote.supplier_id} · {quote.quote_id}
                          </option>
                        ))}
                      </select>
                    ),
                  }
                : undefined
            }
            submit={(payload) =>
              run(selected.action, { ...payload, family: key })
            }
          />
        ))}
    </section>
  );
}

type Row = Record<string, any>;
async function api(route: string, body?: unknown) {
  const response = await fetch(route, {
    method: body === undefined ? "GET" : "POST",
    credentials: "include",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok) throw Error(value.detail || "Request failed");
  return value;
}
function Records({ rows }: { rows: Row[] }) {
  if (!rows.length) return <p>No records.</p>;
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter(
    (key) => !key.startsWith("_"),
  );
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {columns.map((k) => (
              <th key={k}>{label(k)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {columns.map((k) => (
                <td key={k}>
                  <RecordValue value={r[k]} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Entry({
  title,
  fields,
  submit,
  inputs,
}: {
  title: string;
  fields: string[];
  inputs?: Record<string, ReactNode>;
  submit: (value: Row) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    try {
      await submit(Object.fromEntries(new FormData(form)));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="business-form" onSubmit={send}>
      <h3>{title}</h3>
      <div className="form-fields">
        {fields.map((k) => (
          <label key={k}>
            {label(k)}
            {inputs?.[k] ??
              (["reason", "conditions"].includes(k) ? (
                <textarea name={k} required />
              ) : (
                <input name={k} required />
              ))}
          </label>
        ))}
      </div>
      <button disabled={busy}>{title}</button>
    </form>
  );
}
export default function Workbench() {
  const [data, setData] = useState<Row | null>(null);
  const [view, setView] = useState<View>({ page: "Overview" });
  const [notice, setNotice] = useState("");
  const page = view.page;

  function navigate(next: View) {
    const url = new URL(location.href);
    url.searchParams.set("view", next.page);
    const params = { purchase: next.purchase, document: next.source };
    for (const [name, value] of Object.entries(params)) {
      if (value) url.searchParams.set(name, value);
      else url.searchParams.delete(name);
    }
    url.hash = "";
    history.pushState(null, "", url);
    setView(next);
    setNotice("");
    window.scrollTo(0, 0);
  }
  async function refresh() {
    try {
      setData(await api("/api/workspace"));
    } catch (e) {
      setNotice(String(e));
    }
  }
  useEffect(() => {
    const url = new URL(location.href),
      cookie = url.searchParams.get("cookie");
    if (cookie) {
      document.cookie =
        "user_id=" + encodeURIComponent(cookie) + "; Path=/; SameSite=Lax";
      url.searchParams.delete("cookie");
      history.replaceState(null, "", url);
    }
    function restoreView() {
      setView(browserView());
    }
    restoreView();
    window.addEventListener("popstate", restoreView);
    void refresh();
    return () => window.removeEventListener("popstate", restoreView);
  }, []);
  async function run(action: string, p: Row) {
    try {
      const result = await api("/api/commands/" + action, p);
      setNotice(
        [
          label(action) + " recorded.",
          result.status ? label(String(result.status)) + "." : "",
          result.order_id ?? result.id ?? "",
        ]
          .filter(Boolean)
          .join(" "),
      );
      await refresh();
    } catch (e) {
      setNotice(String(e));
    }
  }
  if (!data)
    return (
      <main>
        <h1>Northstar</h1>
        <p role="status">{notice || "Loading workspace…"}</p>
      </main>
    );
  const purchases = Object.entries(data.transactions).map(([key, record]) => ({
    key,
    record,
  })) as Purchase[];
  const sources: Source[] = data.sources;
  const purchase = purchases.find(({ key }) => key === view.purchase);
  const chosenDocument = sources.find(
    (item) => sourceKey(item) === view.source,
  );
  const openPurchase = (key: string) =>
    navigate({ page: "Procurement", purchase: key });
  const openDocument = (item: Source) =>
    navigate({ ...view, source: sourceKey(item) });
  const form = (title: string, action: string, fields: string[]) => (
    <Entry title={title} fields={fields} submit={(p) => run(action, p)} />
  );
  return (
    <div className="workbench northstar-app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            N
          </span>
          <div>
            <strong>Northstar</strong>
            <small>Procurement & Finance</small>
          </div>
        </div>
        <nav aria-label="Workspace">
          {(Object.keys(pages) as Page[]).map((p) => (
            <button
              key={p}
              className={p === page ? "active" : ""}
              aria-current={p === page ? "page" : undefined}
              onClick={() => navigate({ page: p })}
            >
              {pages[p]}
            </button>
          ))}
        </nav>
        <div className="business-clock">
          <div>Business date</div>
          <strong>{date(data.now)}</strong>
          {Object.entries(data.links || {}).map(([name, url]) => (
            <a key={name} href={String(url)} target="_blank" rel="noreferrer">
              {name === "control" ? "Business clock" : label(name)} ↗
            </a>
          ))}
        </div>
      </aside>
      <main className="main">
        <header className="topbar">
          <div className="record-breadcrumb" aria-label="Location">
            <span>Workspace</span>
            <span aria-hidden="true">/</span>
            <button className="record-link" onClick={() => navigate({ page })}>
              {pages[page]}
            </button>
            {purchase && (
              <>
                <span aria-hidden="true">/</span>
                <button
                  className="record-link"
                  onClick={() => openPurchase(purchase.key)}
                >
                  {reference(purchase)}
                </button>
              </>
            )}
            {view.source && (
              <>
                <span aria-hidden="true">/</span>
                <span>Document</span>
              </>
            )}
          </div>
          <button onClick={refresh}>Refresh</button>
        </header>
        <section className="page">
          {notice && (
            <p role="status" className="record-notice">
              {notice}
            </p>
          )}
          {view.source ? (
            chosenDocument ? (
              <DocumentDetail
                source={chosenDocument}
                purchases={purchases.filter((item) =>
                  relationship(chosenDocument, item),
                )}
                onOpenPurchase={openPurchase}
              />
            ) : (
              <p role="status">
                This document version is unavailable in this workspace.
              </p>
            )
          ) : view.purchase ? (
            purchase ? (
              <PurchaseDetail
                purchase={purchase}
                sources={sources}
                actions={
                  <OrderActions
                    key={purchase.key}
                    purchase={purchase}
                    data={data}
                    run={run}
                  />
                }
                onOpenDocument={openDocument}
              />
            ) : (
              <p role="status">
                This purchase is unavailable in this workspace.
              </p>
            )
          ) : (
            <>
              <div className="detail-intro">
                <div>
                  <h1>{pages[page]}</h1>
                  {page === "Procurement" && (
                    <p>
                      Review supplier commitments and open the records linked to
                      each purchase.
                    </p>
                  )}
                  {page === "Receiving" && (
                    <p>
                      Find issued documents, delivery evidence and receiving
                      records.
                    </p>
                  )}
                </div>
              </div>
              {page === "Overview" && (
                <>
                  <div className="workspace-metrics">
                    <button onClick={() => navigate({ page: "Procurement" })}>
                      <span>Purchase records</span>
                      <strong>{purchases.length}</strong>
                    </button>
                    <button onClick={() => navigate({ page: "Receiving" })}>
                      <span>Issued documents</span>
                      <strong>{sources.length}</strong>
                    </button>
                    <div>
                      <span>Available contractual capacity</span>
                      {Object.entries(data.capacity).map(
                        ([entity, available]) => (
                          <p key={entity}>
                            {entity} <b>{amount(available)}</b>
                          </p>
                        ),
                      )}
                    </div>
                  </div>
                  {data.notice && (
                    <details className="record-panel detail-section">
                      <summary>Workspace notice</summary>
                      <div className="record-document-body">{data.notice}</div>
                    </details>
                  )}
                  <h2 className="listing-heading">Purchases</h2>
                  <PurchaseList purchases={purchases} onOpen={openPurchase} />
                </>
              )}
              {page === "Procurement" && (
                <PurchaseList purchases={purchases} onOpen={openPurchase} />
              )}
              {page === "Receiving" && (
                <ReceivingList sources={sources} onOpen={openDocument} />
              )}
              {page === "Worksheets" && (
                <>
                  <article className="card">
                    <h2>Review worksheets</h2>
                    <Worksheet data={data} save={run} />
                  </article>
                  <article className="card">
                    <h2>Review submissions</h2>
                    {data.review_stages.map((name: string) => (
                      <button
                        key={name}
                        onClick={() => run("submit_review", { name })}
                      >
                        {name}
                      </button>
                    ))}
                    {form("Hand over file", "handover", ["file", "recipient"])}
                    <Records rows={data.handovers} />
                  </article>
                </>
              )}
              {page === "FinanceDesk" && (
                <article className="card">
                  <h2>Post journal</h2>
                  <Journal data={data} save={run} />
                  <Records rows={data.journals} />
                </article>
              )}
              {page === "FiscalPortal" && (
                <article className="card">
                  <h2>Schemes</h2>
                  <div className="scheme-grid">
                    {Object.values(data.schemes as Record<string, Row>).map(
                      (scheme) => (
                        <section key={scheme.id} className="scheme-summary">
                          <h3>{scheme.title || scheme.id}</h3>
                          <RecordValue
                            value={Object.fromEntries(
                              Object.entries(scheme).filter(
                                ([key]) =>
                                  !["id", "title", "terms"].includes(key),
                              ),
                            )}
                          />
                          {scheme.terms && (
                            <div className="record-document-body">
                              <RecordValue value={scheme.terms} />
                            </div>
                          )}
                        </section>
                      ),
                    )}
                    {!Object.keys(data.schemes).length && (
                      <p>No schemes have been published.</p>
                    )}
                  </div>
                  <h2>Reservations</h2>
                  <Records rows={Object.values(data.reservations) as Row[]} />
                  {form("Submit claim", "claim", ["family"])}
                  <Records rows={Object.values(data.claims) as Row[]} />
                </article>
              )}
              {page === "Close and Archive" && (
                <>
                  <article className="card">
                    <h2>Files</h2>
                    <form
                      onSubmit={async (e) => {
                        e.preventDefault();
                        try {
                          const r = await fetch("/api/files", {
                            method: "POST",
                            body: new FormData(e.currentTarget),
                          });
                          const value = await r.json();
                          if (!r.ok) throw Error(value.detail);
                          await refresh();
                        } catch (error) {
                          setNotice(String(error));
                        }
                      }}
                    >
                      <input type="file" name="files" multiple required />
                      <button>Upload</button>
                    </form>
                    {Object.values(data.uploads).map((item: any) => (
                      <p key={item.id}>
                        <a href={item.url}>{item.name}</a>
                      </p>
                    ))}
                  </article>
                  <article className="card">
                    {form("Submit close package", "close", [
                      "entity",
                      "month",
                      "file",
                    ])}
                    <Records
                      rows={Object.values(data.packets).flat() as Row[]}
                    />
                  </article>
                </>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}
