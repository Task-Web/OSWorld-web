import {
  associatedEvidence,
  commitAttempt,
  conversationUrl,
  fileChecklist,
  newAttempt,
  receiptMatches,
  actionErrorMessage,
  reviewProgress,
} from "./model.mjs";

const views = {
  review: "Reviews",
  evidence: "Evidence",
  requests: "Colleague requests",
  history: "Version history",
};
const statusLabels = {
  open: ["Open for submission", "open"],
  waiting: ["Waiting for handoff", "wait"],
  sealed: ["Sealed", "good"],
  closed: ["Closed without submission", "error"],
  upcoming: ["Upcoming", ""],
};
const requestLabels = {
  pending: ["Awaiting reply", "wait"],
  replied: ["Replied", "good"],
  environment_error: ["Service error", "error"],
};
const mount = document.getElementById("view");
const notice = document.getElementById("notice");
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (char) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[char],
  );
const currentView = () =>
  Object.hasOwn(views, location.hash.slice(1))
    ? location.hash.slice(1)
    : "review";
const fileUrl = (id) => "/api/files/" + encodeURIComponent(id);
const evidenceUrl = (id) => "/desk/api/evidence/" + encodeURIComponent(id);
const dates = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

let workspace = null;
let loading = null;
let loadError = null;
let message = null;
let selected = new Map();
let attempt = null;
let busy = false;
let query = "";
let owner = "";
let selectedEvidence = null;
let lastView = currentView();
const expanded = new Set();

function badge([label, tone]) {
  return `<span class="badge ${tone}">${esc(label)}</span>`;
}

function title(text) {
  return String(text ?? "")
    .replace(/[_-]+/g, " ")
    .replace(/^./, (char) => char.toUpperCase());
}

function timestamp(value) {
  if (!value || Number.isNaN(Date.parse(value))) return "—";
  return dates.format(new Date(value)) + " UTC";
}

function bytes(size) {
  if (!Number.isFinite(size)) return "";
  return size < 1024 ? size + " B" : Math.round(size / 1024) + " KB";
}

function fileIcon(name) {
  const ext = name.includes(".") ? name.split(".").at(-1).toUpperCase() : "DOC";
  return `<span aria-hidden="true" class="file-icon">${esc(ext.slice(0, 5))}</span>`;
}

function pageHead(heading, description, action = "") {
  return `<div class="page-head"><div><h1>${esc(heading)}</h1><p>${esc(description)}</p></div>${action}</div>`;
}

function renderNotice() {
  const update =
    message ?? (loadError ? { text: loadError, error: true } : null);
  notice.innerHTML = update
    ? `<div class="${update.error ? "error" : ""}">${esc(update.text)}</div>`
    : "";
}

function stageRail(progress) {
  return `<aside class="panel panel-pad" aria-label="Review timeline">
    <div class="panel-head"><h2>Review timeline</h2></div>
    <ol class="stages">${progress.stages
      .map(
        (stage, index) => `<li>
      <span class="stage-step ${stage === progress.current ? "is-active" : ""}" aria-hidden="true">${index + 1}</span>
      <div>${
        stage.receipt
          ? `<button class="link-button" data-show-receipt="${esc(stage.key)}">${esc(stage.title)}</button>`
          : `<strong>${esc(stage.title)}</strong>`
      }
        ${badge(statusLabels[stage.status])}
      </div>
    </li>`,
      )
      .join("")}</ol>
  </aside>`;
}

function submissionReview(progress) {
  const next = progress.current;
  if (progress.pending) {
    const heading =
      progress.pending === "questions"
        ? "Waiting for management questions"
        : "Waiting for the May review pack";
    const text =
      progress.pending === "questions"
        ? "The initial package is sealed. The next submission will open when the questions arrive."
        : "The response is sealed. The final submission will open when the May review pack arrives.";
    return `<section class="status-panel"><h2>${heading}</h2><p>${text}</p></section>`;
  }
  if (progress.complete || workspace.sealed || !next) {
    const heading = progress.complete
      ? "Final package sealed"
      : "Review closed";
    const text = progress.complete
      ? "All submitted versions are available in version history."
      : "Open version history to see which stages have a recorded submission.";
    return `<section class="status-panel ${progress.complete ? "done" : ""}"><h2>${heading}</h2>
      <p>${text}</p><div class="actions"><a href="#history" class="button">Open version history</a></div></section>`;
  }
  if (next.status === "sealed") {
    return `<section class="status-panel done"><h2>${esc(next.title)} sealed</h2><p>Checking the next review stage…</p></section>`;
  }
  const checklist = fileChecklist(next.required, selected);
  const picked = next.required.length - checklist.missing.length;
  const renderRows = (names, extra = false) =>
    names
      .map((name) => {
        const file = selected.get(name);
        const oversized = checklist.oversized.some(
          (item) => item.name === name,
        );
        const uploaded = attempt?.uploaded.has(name);
        const status = oversized
          ? ["File too large", "error"]
          : uploaded
            ? ["Uploaded", "good"]
            : file
              ? ["Ready", "open"]
              : ["Missing", "wait"];
        return `<tr><td><span class="file-name">${fileIcon(name)}<span>${esc(name)}${extra ? '<small class="small">Additional file</small>' : ""}</span></span></td>
      <td>${file ? esc(bytes(file.size)) : "—"}</td><td>${badge(status)}</td>
      <td>${file ? `<button class="link-button" aria-label="Remove ${esc(name)}" data-remove="${esc(name)}" ${busy ? "disabled" : ""}>Remove</button>` : ""}</td></tr>`;
      })
      .join("");
  return `<section class="panel panel-pad" aria-labelledby="submit-heading">
    <div class="panel-head"><div><h2 id="submit-heading">${esc(next.title)}</h2>
      <p>Select the required files, then seal the package for review.</p></div>${badge(statusLabels.open)}</div>
    <div class="table-wrap"><table>
      <caption class="sr-only">Files for this submission</caption>
      <thead><tr><th scope="col">File</th><th scope="col">Size</th><th scope="col">Status</th><th scope="col">Action</th></tr></thead>
      <tbody>${renderRows(next.required)}${renderRows(
        checklist.extra.map((file) => file.name),
        true,
      )}</tbody>
    </table></div>
    <div class="actions">
      <div>
        <label class="button" for="submission-files">Choose files</label>
        <input class="sr-only" id="submission-files" type="file" multiple ${busy ? "disabled" : ""}>
        <span class="small" id="file-summary">${picked} of ${next.required.length} required files selected</span>
        ${checklist.missing.length && checklist.extra.length ? '<span class="small">Additional files do not fill a required slot. Check the names above.</span>' : ""}
      </div>
      <button class="primary" data-seal type="button" ${checklist.ready && !busy ? "" : "disabled"} aria-describedby="file-summary">${busy ? "Sealing…" : "Seal submission"}</button>
    </div>
  </section>`;
}

function renderReview() {
  const progress = reviewProgress(workspace);
  const managementMessages =
    workspace.review_state?.public_review_messages ?? [];
  const lastRelease = managementMessages.at(-1);
  const receiptCount = progress.stages.filter((stage) => stage.receipt).length;
  return (
    pageHead(
      "Management review",
      "Submit a review package and follow its handoff.",
      receiptCount
        ? `<a class="button" href="#history">Version history</a>`
        : "",
    ) +
    `<div class="review-grid"><div class="stack">
      ${submissionReview(progress)}
      ${
        lastRelease
          ? `<section class="panel panel-pad"><div class="panel-head"><h2>Latest management update</h2>
      <a href="/channel/general">Open discussion ↗</a></div><p class="text">${esc(lastRelease)}</p></section>`
          : ""
      }
      </div>${stageRail(progress)}</div>`
  );
}

function evidenceResults(files) {
  if (!files.length)
    return '<p class="empty">No files have been shared yet. Files shared by colleagues in TeamChat will appear here.</p>';
  const filter = query.trim().toLowerCase();
  const results = files.filter(
    (file) =>
      (!owner || file.role === owner) &&
      [file.name, file.id, file.description, file.role, title(file.role)].some(
        (item) =>
          String(item ?? "")
            .toLowerCase()
            .includes(filter),
      ),
  );
  if (!results.length) {
    return '<p class="empty">No documents match your search. Try a different term or clear the role filter.</p>';
  }
  return `<div class="table-wrap"><table><caption class="sr-only">Shared evidence</caption>
    <thead><tr><th scope="col">Document</th><th scope="col">Source role</th><th scope="col">Reference</th><th scope="col">File</th></tr></thead>
    <tbody>${results
      .map(
        (file) => `<tr><td><div class="file-main">${fileIcon(file.name)}<div>
      <button class="link-button" data-evidence="${esc(file.id)}">${esc(file.name)}</button>
      ${file.description ? `<span class="small">${esc(file.description)}</span>` : ""}</div></div></td>
      <td>${esc(title(file.role) || "—")}</td><td><code>${esc(file.id)}</code></td>
      <td><a href="${evidenceUrl(file.id)}" download aria-label="Download ${esc(file.name)}">Download</a></td></tr>`,
      )
      .join("")}
    </tbody></table></div>`;
}

function renderEvidence() {
  const files = workspace.files ?? [];
  const roles = [
    ...new Set(files.map((file) => file.role).filter(Boolean)),
  ].sort();
  const detail = files.find((file) => file.id === selectedEvidence);
  return (
    pageHead(
      "Shared evidence",
      "Find documents colleagues have shared with this workspace.",
      files.length
        ? '<a class="button" href="/desk/api/shared-evidence.zip" download>Download all (.zip)</a>'
        : "",
    ) +
    `<div class="stack"><section class="panel">
      <div class="toolbar">
        <label class="field search">Search<br class="sr-only"><input type="search" id="file-search" value="${esc(query)}" placeholder="Document, reference or role"></label>
        <label class="field">Source role<select id="source-role"><option value="">All roles</option>
          ${roles.map((role) => `<option value="${esc(role)}" ${owner === role ? "selected" : ""}>${esc(title(role))}</option>`).join("")}</select></label>
      </div>
      <div id="evidence-results" aria-live="polite">${evidenceResults(files)}</div>
      </section>${
        detail
          ? `<section class="panel panel-pad">
        <div class="panel-head"><div><h2>${esc(detail.name)}</h2><p>${esc(title(detail.role))} · ${esc(detail.id)}</p></div>
          <a class="button" href="${evidenceUrl(detail.id)}" download>Download</a></div>
        ${detail.description ? `<p class="text">${esc(detail.description)}</p>` : ""}</section>`
          : ""
      }</div>`
  );
}

function renderRequests() {
  const files = workspace.files ?? [];
  const jobs = [...(workspace.jobs ?? [])].sort((a, b) =>
    (b.created_at ?? "").localeCompare(a.created_at ?? ""),
  );
  return (
    pageHead(
      "Colleague requests",
      "Review request status and files shared in each reply.",
      '<a class="button" href="/">Open TeamChat ↗</a>',
    ) +
    `<section class="panel panel-pad">${
      jobs.length
        ? jobs
            .map((job) => {
              const linked = associatedEvidence(job, files);
              const label = requestLabels[job.status] ?? [
                "Status unavailable",
                "",
              ];
              const key = "job:" + job.id;
              const docs = linked.length
                ? `<ul class="doc-links">${linked
                    .map(
                      (file) => `<li>
        <a href="${evidenceUrl(file.id)}" download>${esc(file.name)}</a><code>${esc(file.id)}</code></li>`,
                    )
                    .join("")}</ul>`
                : "";
              return `<details class="request" data-keep-open="${esc(key)}" ${expanded.has(key) ? "open" : ""}>
        <summary><strong>${esc(title(job.role) || "Colleague")}</strong>${badge(label)}
          ${job.status === "replied" ? `<span class="small">${linked.length ? linked.length + (linked.length === 1 ? " shared file" : " shared files") : "No files shared"}</span>` : ""}
          <span class="small">${esc(timestamp(job.created_at))}</span></summary>
        <div class="request-body"><p class="text">${esc(job.text ?? "")}</p>
          ${job.status === "environment_error" ? '<p class="small">The service could not complete the request. You can follow up in TeamChat.</p>' : ""}
          ${docs}<div class="actions"><a href="${conversationUrl(job.conversation)}">Open conversation ↗</a></div>
        </div></details>`;
            })
            .join("")
        : '<p class="empty">No colleague requests yet. Requests made in TeamChat will appear here.</p>'
    }</section>`
  );
}

function renderHistory() {
  const progress = reviewProgress(workspace);
  const records = progress.stages.filter((stage) =>
    ["closed", "sealed"].includes(stage.status),
  );
  return (
    pageHead(
      "Version history",
      "Download the original files from each sealed review.",
    ) +
    `<section class="panel panel-pad">${
      records.length
        ? [...records]
            .reverse()
            .map((stage) => {
              if (!stage.receipt) {
                return `<div class="receipt"><div class="receipt-body"><strong>${esc(stage.title)}</strong> ${badge(statusLabels.closed)}</div></div>`;
              }
              const artifacts = stage.receipt.artifacts ?? [];
              const key = "receipt:" + stage.key;
              return `<details class="receipt" data-keep-open="${esc(key)}" ${expanded.has(key) ? "open" : ""}>
        <summary><strong>${esc(stage.title)}</strong>${badge(statusLabels.sealed)}<span class="small">${esc(timestamp(stage.receipt.sealed_at))}</span></summary>
        <div class="receipt-body"><ul class="doc-links">${artifacts
          .map(
            (item) => `<li>
          <span class="file-name">${fileIcon(item.name)}<a href="${fileUrl(item.id)}" download>${esc(item.name)}</a></span>
          <span class="small">${esc(bytes(item.bytes))}${item.sha256 ? ` · <code title="${esc(item.sha256)}">${esc(item.sha256.slice(0, 12))}</code>` : ""}</span>
        </li>`,
          )
          .join("")}</ul></div>
      </details>`;
            })
            .join("")
        : '<p class="empty">No versions have been sealed yet. Submitted packages will appear here.</p>'
    }</section>`
  );
}

function render() {
  renderNotice();
  const view = currentView();
  document.getElementById("workspace-name").textContent =
    workspace?.workspace_name ?? "Workspace";
  document.getElementById("location").textContent = views[view];
  if (!workspace) {
    mount.innerHTML = loadError
      ? '<p class="loading">Workspace unavailable.</p>'
      : '<p class="loading">Loading workspace…</p>';
    return;
  }
  const active = document.activeElement?.id;
  const caret =
    active === "file-search" ? document.activeElement.selectionStart : null;
  for (const link of document.querySelectorAll("[data-view]")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const renderView = {
    review: renderReview,
    evidence: renderEvidence,
    requests: renderRequests,
    history: renderHistory,
  };
  mount.innerHTML = renderView[view]();
  if (active && document.getElementById(active)) {
    const restored = document.getElementById(active);
    restored.focus({ preventScroll: true });
    if (caret !== null) restored.setSelectionRange(caret, caret);
  }
}

async function request(url, options) {
  const response = await fetch(url, {
    credentials: "same-origin",
    cache: "no-store",
    ...options,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw Object.assign(new Error("Workspace request failed"), {
      status: response.status,
      detail: payload.detail,
    });
  }
  return response.json();
}

function expireSession(error) {
  workspace = null;
  selected.clear();
  attempt = null;
  message = null;
  query = "";
  owner = "";
  selectedEvidence = null;
  expanded.clear();
  loadError = actionErrorMessage(error);
  render();
}

function load({ manual = false } = {}) {
  if (loading) return loading;
  loading = request("/desk/api/workspace")
    .then((fresh) => {
      const oldStage = workspace?.next_checkpoint;
      const nextStage = fresh.next_checkpoint;
      const changed = JSON.stringify(workspace) !== JSON.stringify(fresh);
      const recovered = Boolean(loadError);
      loadError = null;
      if (oldStage && oldStage !== nextStage) {
        if (selected.size && !fresh.checkpoints?.[oldStage]) {
          message = {
            text: "The review stage changed. Select files again for the new stage.",
          };
        }
        selected = new Map();
        attempt = null;
      }
      workspace = fresh;
      if (changed || recovered || manual) render();
      return fresh;
    })
    .catch((error) => {
      if (error.status === 401) {
        expireSession(error);
        return null;
      }
      loadError = workspace
        ? "The connection was interrupted. Showing the last loaded workspace."
        : "ResearchDesk could not load the workspace. Try Refresh.";
      renderNotice();
      if (!workspace) render();
      return null;
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}

async function seal() {
  if (loading) await loading;
  if (busy || !workspace) return;
  const current = reviewProgress(workspace).current;
  if (
    !current ||
    current.status !== "open" ||
    !fileChecklist(current.required, selected).ready
  )
    return;
  attempt ??= newAttempt(
    current.key,
    selected,
    crypto.randomUUID?.() ??
      Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) =>
        value.toString(16).padStart(2, "0"),
      ).join(""),
  );
  const transaction = attempt;
  busy = true;
  message = null;
  render();
  try {
    const receipt = await commitAttempt(
      transaction,
      (file) => {
        const body = new FormData();
        body.append("file", file);
        return request("/desk/api/uploads", { method: "POST", body });
      },
      (payload) =>
        request("/desk/api/checkpoints", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
    );
    workspace.checkpoints = {
      ...workspace.checkpoints,
      [current.key]: receipt,
    };
    selected = new Map();
    attempt = null;
    message = {
      text:
        current.title +
        " sealed. The original files are available in version history.",
    };
    await load();
  } catch (error) {
    if (error.status === 401) {
      expireSession(error);
      return;
    }
    const fresh = await load();
    const receipt = fresh?.checkpoints?.[current.key];
    if (receipt) {
      selected = new Map();
      attempt = null;
      message = {
        text: receiptMatches(receipt, transaction)
          ? current.title +
            " sealed. The server confirmed the original submission."
          : current.title +
            " is already sealed. Check the receipt in version history.",
      };
    } else if (workspace) {
      message = { text: actionErrorMessage(error), error: true };
    }
  } finally {
    busy = false;
    render();
  }
}

mount.addEventListener("change", (event) => {
  const control = event.target;
  if (control.id === "submission-files" && !busy) {
    for (const file of control.files) selected.set(file.name, file);
    attempt = null;
    message = null;
    render();
    document.getElementById("submission-files")?.focus();
  } else if (control.id === "source-role") {
    owner = control.value;
    document.getElementById("evidence-results").innerHTML = evidenceResults(
      workspace.files ?? [],
    );
  }
});
mount.addEventListener("input", (event) => {
  if (event.target.id === "file-search") {
    query = event.target.value;
    document.getElementById("evidence-results").innerHTML = evidenceResults(
      workspace.files ?? [],
    );
  }
});
mount.addEventListener("click", (event) => {
  const action = event.target.closest("button");
  if (!action) return;
  if (action.hasAttribute("data-seal")) void seal();
  else if (action.dataset.remove && !busy) {
    selected.delete(action.dataset.remove);
    attempt = null;
    message = null;
    render();
    document.getElementById("submission-files")?.focus();
  } else if (action.dataset.showReceipt) {
    expanded.add("receipt:" + action.dataset.showReceipt);
    location.hash = "history";
  } else if (action.dataset.evidence) {
    selectedEvidence = action.dataset.evidence;
    render();
    mount
      .querySelector("section:last-child")
      ?.scrollIntoView({ block: "nearest" });
  }
});
mount.addEventListener(
  "toggle",
  (event) => {
    if (!event.target.isConnected) return;
    const key = event.target.dataset.keepOpen;
    if (key && event.target.open) expanded.add(key);
    else if (key) expanded.delete(key);
  },
  true,
);
window.addEventListener("hashchange", () => {
  const next = currentView();
  render();
  if (next !== lastView) {
    document.querySelector("main").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  lastView = next;
});
document.getElementById("refresh").addEventListener("click", () => {
  if (busy) return;
  message = null;
  void load({ manual: true });
});

void load();
setInterval(() => {
  if (!busy && !document.hidden) void load();
}, 4000);
