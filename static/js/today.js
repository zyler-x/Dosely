// Today page: submits a dose's Taken / Skipped / Undo form with fetch(), swaps in the card the server
// returns (templates/_intake_card.html) and updates the progress counters and overdue banner.
// fetch(): https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API
const OVERDUE_REFRESH_MS = 30000;

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("form[data-intake-form]");
  if (!form) return;

  event.preventDefault();
  const card = form.closest("[data-intake-card]");
  const cardId = card.id;
  const previousStatus = card.dataset.status;
  const quantity = Number(card.dataset.quantity);
  const body = new FormData(form);
  if (event.submitter?.name)
    body.append(event.submitter.name, event.submitter.value);
  const buttons = form.querySelectorAll("button");
  buttons.forEach((button) => (button.disabled = true));

  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "X-Requested-With": "fetch" },
      body: body,
    });
    const html = await response.text();
    if (!response.ok) {
      const isHtmlError = response.headers
        .get("Content-Type")
        ?.includes("text/html");
      throw new Error(
        isHtmlError
          ? "Could not save this dose. Please refresh the page and try again."
          : html || `HTTP ${response.status}`,
      );
    }

    const replacement = document.createElement("template");
    replacement.innerHTML = html.trim();
    const returnedCard =
      replacement.content.querySelector("[data-intake-card]");
    if (!returnedCard)
      throw new Error(
        "Could not update this dose. Please refresh the page and try again.",
      );
    card.replaceWith(returnedCard);

    const newCard = document.getElementById(cardId);
    (
      newCard.querySelector('[aria-pressed="true"]') ??
      newCard.querySelector("button")
    ).focus();
    // Yesterday's doses (grace window) are not part of today's progress.
    if (newCard.dataset.late !== "true")
      updateProgress(previousStatus, newCard.dataset.status, quantity);
    refreshOverdueCards();
    showFeedback(newCard);
  } catch (error) {
    buttons.forEach((button) => (button.disabled = false));
    window.DoselyNotifications?.show(
      error.message || "Could not save. Please try again.",
      "danger",
    );
  }
});

function updateProgress(previousStatus, nextStatus, quantity) {
  const summary = document.querySelector("[data-progress-summary]");
  if (!summary || !Number.isFinite(quantity)) return;

  const takenDelta =
    (nextStatus === "taken" ? 1 : 0) - (previousStatus === "taken" ? 1 : 0);
  const skippedDelta =
    (nextStatus === "skipped" ? 1 : 0) - (previousStatus === "skipped" ? 1 : 0);
  const taken = Math.max(0, Number(summary.dataset.taken) + takenDelta);
  const skipped = Math.max(0, Number(summary.dataset.skipped) + skippedDelta);
  const total = Number(summary.dataset.total);
  const remaining = Math.max(0, total - taken - skipped);
  const completed = taken + skipped;
  const percent = total > 0 ? Math.round((completed / total) * 100) : 0;

  summary.dataset.taken = String(taken);
  summary.dataset.skipped = String(skipped);
  summary.dataset.remaining = String(remaining);
  summary.querySelector("[data-progress-taken]").textContent =
    formatAmount(taken);
  summary.querySelector("[data-progress-skipped]").textContent =
    formatAmount(skipped);
  summary.querySelector("[data-progress-remaining]").textContent =
    formatAmount(remaining);
  summary.querySelector("[data-progress-percent]").textContent = `${percent}%`;

  const progress = summary.querySelector("progress");
  progress.value = percent;
  progress.setAttribute(
    "aria-valuetext",
    `${percent} percent of scheduled doses logged`,
  );
  summary.querySelector("[data-progress-description]").textContent =
    `${formatAmount(completed)} of ${formatAmount(total)} scheduled doses logged`;

  const unitTakenDelta =
    (nextStatus === "taken" ? quantity : 0) -
    (previousStatus === "taken" ? quantity : 0);
  const unitSkippedDelta =
    (nextStatus === "skipped" ? quantity : 0) -
    (previousStatus === "skipped" ? quantity : 0);
  const unitTaken = Math.max(
    0,
    Number(summary.dataset.unitTaken) + unitTakenDelta,
  );
  const unitSkipped = Math.max(
    0,
    Number(summary.dataset.unitSkipped) + unitSkippedDelta,
  );
  const unitTotal = Number(summary.dataset.unitTotal);
  summary.dataset.unitTaken = String(unitTaken);
  summary.dataset.unitSkipped = String(unitSkipped);
  summary.dataset.unitRemaining = String(
    Math.max(0, unitTotal - unitTaken - unitSkipped),
  );
  const unitDescription = summary.querySelector(
    "[data-progress-unit-description]",
  );
  if (unitDescription) {
    unitDescription.textContent = `${formatAmount(unitTaken + unitSkipped)} of ${formatAmount(unitTotal)} scheduled units logged`;
  }
}

function formatAmount(amount) {
  return Number.isInteger(amount)
    ? String(amount)
    : String(Number(amount.toFixed(2)));
}

function showFeedback(card) {
  const statusText = {
    taken: "marked as taken",
    skipped: "marked as skipped",
    pending: "returned to pending",
  }[card.dataset.status];
  const when = card.dataset.late === "true" ? " yesterday" : "";
  window.DoselyNotifications?.show(
    `${card.dataset.medicationName} at ${card.dataset.timeLabel}${when} was ${statusText}.`,
  );
}

function updateStatusBadge(card, overdue) {
  if (card.dataset.status !== "pending") return;
  const badge = card.querySelector("[data-status-badge]");
  if (!badge) return;
  badge.textContent = overdue ? "Not logged" : "Due";
  badge.className = overdue
    ? "rounded-full bg-rose-100 px-3 py-1 text-sm font-bold text-rose-950"
    : "rounded-full bg-slate-100 px-3 py-1 text-sm font-bold text-slate-800";
}

function refreshOverdueCards() {
  let overdueCount = 0;
  // Today's doses only: yesterday's pending doses have their own section.
  document
    .querySelectorAll('[data-intake-card]:not([data-late="true"])')
    .forEach((card) => {
      const scheduledAt = new Date(card.dataset.scheduledAt || "");
      if (Number.isNaN(scheduledAt.getTime())) return;

      const isOverdue =
        card.dataset.status === "pending" && scheduledAt < new Date();
      if (isOverdue) overdueCount += 1;

      const wasOverdue = card.dataset.isOverdue === "true";
      if (isOverdue === wasOverdue) return;

      card.dataset.isOverdue = isOverdue ? "true" : "false";
      card.classList.toggle("border-rose-300", isOverdue);
      card.classList.toggle("border-slate-200", !isOverdue);
      updateStatusBadge(card, isOverdue);
    });

  const summary = document.getElementById("overdue-summary");
  if (!summary) return;
  summary.dataset.overdueCount = String(overdueCount);
  const number = summary.querySelector("[data-overdue-number]");
  if (number) number.textContent = String(overdueCount);
  summary.hidden = overdueCount === 0;
}

document.addEventListener("DOMContentLoaded", refreshOverdueCards);
window.setInterval(refreshOverdueCards, OVERDUE_REFRESH_MS);
