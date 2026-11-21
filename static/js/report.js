// Report page: sizes the stacked bars from the data-* counts rendered by report.html, using plain DOM
// APIs and the CSS in app.css (no chart library). The Print button opens the browser's print dialog.
document
  .querySelector("[data-print-report]")
  ?.addEventListener("click", () => window.print());

document.querySelectorAll("[data-daily-stack]").forEach((track) => {
  const total = Number(track.dataset.total);
  ["taken", "skipped", "unlogged"].forEach((status) => {
    const segment = track.querySelector(`[data-stack-segment="${status}"]`);
    const count = Number(track.dataset[status]);
    segment.style.flexBasis = total > 0 ? `${(count / total) * 100}%` : "0%";
  });
});
