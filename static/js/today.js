// Dosely interaction, adapted to the dashboard's intake-card partial.
// Uses the browser Fetch API documented at https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API.
document.addEventListener("submit", async (event) => {
  const form = event.target.closest("form[data-intake-form]");
  if (!form) return;

  event.preventDefault();
  const card = form.closest("[data-intake-card]");
  const cardId = card.id;
  const previousStatus = card.dataset.status;
  const previousOverdue = card.dataset.isOverdue === "true";
  const quantity = Number(card.dataset.quantity);
  const body = new FormData(form);
  if (event.submitter?.name) body.append(event.submitter.name, event.submitter.value);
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
      const isHtmlError = response.headers.get("Content-Type")?.includes("text/html");
      throw new Error(isHtmlError ? "Could not save this dose. Please refresh the page and try again." : html || `HTTP ${response.status}`);
    }

    const replacement = document.createElement("template");
    replacement.innerHTML = html.trim();
    const returnedCard = replacement.content.querySelector("[data-intake-card]");
    if (!returnedCard) throw new Error("Could not update this dose. Please refresh the page and try again.");
    card.replaceWith(returnedCard);

    const newCard = document.getElementById(cardId);
    (newCard.querySelector('[aria-pressed="true"]') ?? newCard.querySelector("button")).focus();
    updateProgress(previousStatus, newCard.dataset.status, quantity);
    updateOverdueCount(previousOverdue, newCard.dataset.isOverdue === "true");
    showFeedback(newCard);
  } catch (error) {
    buttons.forEach((button) => (button.disabled = false));
    alert(error.message || "Could not save. Please try again.");
  }
});

function updateProgress(previousStatus, nextStatus, quantity) {
  const summary = document.querySelector("[data-progress-summary]");
  if (!summary || !Number.isFinite(quantity)) return;

  const taken = Number(summary.dataset.taken) + (nextStatus === "taken" ? quantity : 0) - (previousStatus === "taken" ? quantity : 0);
  const skipped = Number(summary.dataset.skipped) + (nextStatus === "skipped" ? quantity : 0) - (previousStatus === "skipped" ? quantity : 0);
  const total = Number(summary.dataset.total);
  const remaining = Math.max(0, total - taken - skipped);
  const completed = taken + skipped;
  const percent = total > 0 ? Math.round((completed / total) * 100) : 0;

  summary.dataset.taken = String(taken);
  summary.dataset.skipped = String(skipped);
  summary.dataset.remaining = String(remaining);
  summary.querySelector("[data-progress-taken]").textContent = formatAmount(taken);
  summary.querySelector("[data-progress-skipped]").textContent = formatAmount(skipped);
  summary.querySelector("[data-progress-remaining]").textContent = formatAmount(remaining);
  summary.querySelector("[data-progress-percent]").textContent = `${percent}%`;

  const progress = summary.querySelector("progress");
  progress.value = percent;
  progress.setAttribute("aria-valuetext", `${percent} percent of scheduled doses completed`);
  summary.querySelector("[data-progress-description]").textContent = `${formatAmount(completed)} of ${formatAmount(total)} scheduled units logged`;
}

function formatAmount(amount) {
  return Number.isInteger(amount) ? String(amount) : String(Number(amount.toFixed(2)));
}

function showFeedback(card) {
  const feedback = document.getElementById("intake-feedback");
  if (!feedback) return;

  const statusText = {
    taken: "marked as taken",
    skipped: "marked as skipped",
    pending: "undo applied to",
  }[card.dataset.status];
  feedback.textContent = `${card.dataset.medicationName}, ${card.dataset.timeLabel}: ${statusText}.`;
  feedback.hidden = false;
}

function updateOverdueCount(previousOverdue, nextOverdue) {
  const summary = document.getElementById("overdue-summary");
  if (!summary || previousOverdue === nextOverdue) return;

  const count = Math.max(0, Number(summary.dataset.overdueCount) + Number(nextOverdue) - Number(previousOverdue));
  summary.dataset.overdueCount = String(count);
  summary.querySelector("[data-overdue-number]").textContent = String(count);
  summary.hidden = count === 0;
}
