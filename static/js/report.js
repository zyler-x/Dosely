// Dosely report chart code, adapted to the count attributes rendered by report.html.
// It uses standard DOM APIs and CSS from app.css; no external chart library code is copied.
// The print action uses the browser's native print dialog for the currently selected report.
document.querySelector("[data-print-report]")?.addEventListener("click", () => window.print());

document.querySelectorAll("[data-daily-stack]").forEach((track) => {
  const total = Number(track.dataset.total);
  ["taken", "skipped", "unlogged"].forEach((status) => {
    const segment = track.querySelector(`[data-stack-segment="${status}"]`);
    const count = Number(track.dataset[status]);
    segment.style.flexBasis = total > 0 ? `${(count / total) * 100}%` : "0%";
  });
});
