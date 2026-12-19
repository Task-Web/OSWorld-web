import { test } from "node:test";
import assert from "node:assert/strict";
import {
  actionErrorMessage,
  associatedEvidence,
  commitAttempt,
  conversationUrl,
  fileChecklist,
  newAttempt,
  receiptMatches,
  reviewProgress,
} from "../public/model.mjs";

const contract = {
  "C0-I": ["plan.md"],
  "C1-I": ["model.xlsx", "memo.pdf"],
  "C2-I": ["answer.md"],
  "C3-I": ["model.xlsx"],
};
const current = (fields) => ({
  next_checkpoint: "C2-I",
  required_files: contract,
  review_state: {},
  checkpoints: {},
  ...fields,
});
const asFiles = (...names) =>
  new Map(names.map((name) => [name, { name, size: 160 }]));

test("uses the released stage and preserves missed history on both lanes", () => {
  for (const suffix of ["", "-I"]) {
    const keys = ["C0", "C1", "C2", "C3"].map((key) => key + suffix);
    const [plan, initial, response] = keys;
    const fields = {
      required_files: Object.fromEntries(
        keys.map((key) => [key, ["record.md"]]),
      ),
      next_checkpoint: response,
      review_state: { closed_without_submission: [initial, plan] },
    };
    const progress = reviewProgress(current(fields));
    assert.deepEqual(
      progress.stages.map((stage) => stage.status),
      ["closed", "closed", "open", "upcoming"],
    );
    assert.equal(progress.current.key, response);
  }
});

test("distinguishes the two management waits and final receipt", () => {
  const first = reviewProgress(
    current({
      review_state: { awaiting_management_review: true },
      checkpoints: {
        "C1-I": { artifacts: [], sealed_at: "2026-12-11T00:00:00Z" },
      },
    }),
  );
  assert.equal(first.pending, "questions");
  assert.equal(first.current.status, "waiting");
  assert.equal(first.stages[1].status, "sealed");

  const may = reviewProgress(
    current({
      next_checkpoint: "C3-I",
      review_state: { awaiting_may_pack: true },
    }),
  );
  assert.equal(may.pending, "update");
  assert.equal(may.current.status, "waiting");

  assert.equal(
    reviewProgress(current({ next_checkpoint: null, sealed: true })).complete,
    false,
  );
  assert.equal(
    reviewProgress(
      current({
        next_checkpoint: null,
        checkpoints: { "C3-I": { artifacts: [] } },
      }),
    ).complete,
    true,
  );
});

test("checks required filenames from the server without dropping optional files", () => {
  const mismatch = fileChecklist(
    ["new-forecast.xlsx", "new-brief.pdf"],
    asFiles("other.xlsx", "new-brief.pdf"),
  );
  assert.deepEqual(mismatch.missing, ["new-forecast.xlsx"]);
  assert.equal(mismatch.ready, false);
  assert.equal(mismatch.extra.length, 1);
  assert.equal(
    fileChecklist(["new-brief.pdf"], asFiles("new-brief.pdf", "appendix.txt"))
      .ready,
    true,
  );
  assert.deepEqual(
    fileChecklist(
      ["large.pdf"],
      new Map([["large.pdf", { name: "large.pdf", size: 51 * 1024 ** 2 }]]),
    ).oversized.map((file) => file.name),
    ["large.pdf"],
  );
});

test("retries interrupted upload and sealing with the original request identity", async () => {
  const attempt = newAttempt(
    "C2",
    asFiles("response.md", "analysis.csv"),
    "original-request",
  );
  const uploadCalls = [];
  const sealCalls = [];
  async function upload(file) {
    uploadCalls.push(file.name);
    if (uploadCalls.length === 2) throw Error("Upload disconnected");
    return { id: "saved-" + file.name };
  }
  async function seal(payload) {
    sealCalls.push(payload);
    if (sealCalls.length === 1) throw Error("Seal response disconnected");
    return {
      checkpoint_id: "C2",
      artifacts: payload.artifact_ids.map((id) => ({ id })),
    };
  }
  await assert.rejects(
    commitAttempt(attempt, upload, seal),
    /Upload disconnected/,
  );
  await assert.rejects(
    commitAttempt(attempt, upload, seal),
    /Seal response disconnected/,
  );
  const receipt = await commitAttempt(attempt, upload, seal);
  assert.deepEqual(uploadCalls, [
    "response.md",
    "analysis.csv",
    "analysis.csv",
  ]);
  assert.deepEqual(sealCalls[0], sealCalls[1]);
  assert.equal(sealCalls[1].request_id, "original-request");
  assert.equal(receiptMatches(receipt, attempt), true);
  assert.equal(
    receiptMatches({ ...receipt, artifacts: [{ id: "other" }] }, attempt),
    false,
  );
});

test("shows only attachments present in the published evidence index", () => {
  const docs = [
    { id: "q2-update", name: "Updated figures.csv" },
    { id: "unrelated", name: "Contract.pdf" },
  ];
  const job = { selected_evidence: ["q2-update", "future-doc"] };
  assert.deepEqual(associatedEvidence(job, docs), [docs[0]]);
  assert.equal(conversationUrl("dm-custom"), "/dm/dm-custom");
  assert.equal(conversationUrl("finance"), "/channel/finance");
  assert.equal(conversationUrl("../../outside"), "/channel/..%2F..%2Foutside");
});

test("represents known validation failures without echoing raw responses", () => {
  assert.match(
    actionErrorMessage({ detail: "Required files missing", status: 409 }),
    /required files are missing/i,
  );
  assert.doesNotMatch(
    actionErrorMessage({ detail: "raw transport error", status: 500 }),
    /raw transport/,
  );
});
