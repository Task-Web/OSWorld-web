const MB = 1024 * 1024;
const stageNames = [
  "Research plan",
  "Initial review",
  "Management response",
  "May update",
];

export function stageTitle(key, index) {
  if (key === "C1-I") return "Initial funding review";
  if (key === "C1") return "Initial investment review";
  return stageNames[index] ?? "Review " + (index + 1);
}

export function reviewProgress(workspace) {
  const review = workspace.review_state ?? {};
  const receipts = workspace.checkpoints ?? {};
  const missing = new Set(review.closed_without_submission ?? []);
  const pending = review.awaiting_management_review
    ? "questions"
    : review.awaiting_may_pack
      ? "update"
      : null;
  const next = workspace.next_checkpoint;
  const stages = Object.entries(workspace.required_files ?? {}).map(
    ([key, required], index) => {
      const receipt = receipts[key];
      let status = "upcoming";
      if (receipt) status = "sealed";
      else if (missing.has(key) || workspace.sealed) status = "closed";
      else if (key === next) status = pending ? "waiting" : "open";
      return { key, title: stageTitle(key, index), required, receipt, status };
    },
  );
  const current = stages.find((stage) => stage.key === next) ?? null;
  const complete =
    stages.length > 0 && Boolean(stages.at(-1)?.receipt) && !next;
  return { stages, current, pending, complete };
}

export function fileChecklist(required, selected) {
  const files = [...selected.values()];
  const missing = required.filter((name) => !selected.has(name));
  const extra = files.filter((file) => !required.includes(file.name));
  const oversized = files.filter((file) => file.size > 50 * MB);
  return {
    missing,
    extra,
    oversized,
    ready: files.length > 0 && !missing.length && !oversized.length,
  };
}

export function actionErrorMessage(error) {
  if (error.status === 401)
    return "Your workspace session has expired. Open ResearchDesk again from your workspace.";
  if (error.status === 413)
    return "A file exceeds the upload limit. Remove it and try again.";
  if (error.detail === "Required files missing")
    return "Some required files are missing. Check the file list before sealing.";
  if (error.detail === "Checkpoint order conflict")
    return "The review stage has changed. Check the latest stage before submitting.";
  if (error.detail === "Management review is pending the current handoff")
    return "This stage is waiting for the management handoff.";
  if (error.detail === "Submission is sealed")
    return "This submission is closed. Open its receipt in version history.";
  return "The workspace could not complete this action. Check the latest state and try again.";
}

export function associatedEvidence(job, files) {
  const selected = new Set(job.selected_evidence ?? []);
  return files.filter((file) => selected.has(file.id));
}

export function conversationUrl(conversation) {
  if (!conversation) return "/";
  const path = conversation.startsWith("dm-") ? "dm" : "channel";
  return "/" + path + "/" + encodeURIComponent(conversation);
}

export function newAttempt(stage, files, requestId) {
  return { stage, files: [...files.values()], requestId, uploaded: new Map() };
}

export async function commitAttempt(attempt, upload, seal) {
  for (const file of attempt.files) {
    if (!attempt.uploaded.has(file.name)) {
      const artifact = await upload(file);
      attempt.uploaded.set(file.name, artifact.id);
    }
  }
  return seal({
    checkpoint_id: attempt.stage,
    request_id: attempt.requestId,
    artifact_ids: attempt.files.map((file) => attempt.uploaded.get(file.name)),
  });
}

export function receiptMatches(receipt, attempt) {
  if (!receipt || !attempt || receipt.checkpoint_id !== attempt.stage)
    return false;
  const ids = new Set(receipt.artifacts.map((artifact) => artifact.id));
  return (
    ids.size === attempt.files.length &&
    attempt.files.every((file) => ids.has(attempt.uploaded.get(file.name)))
  );
}
