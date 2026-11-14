// Dosely report chart code, adapted to the count attributes rendered by report.html.
// It uses standard DOM APIs and CSS from app.css; no external chart library code is copied.
document.querySelectorAll("[data-daily-stack]").forEach((track) => {
  const total = Number(track.dataset.total);
  ["taken", "skipped", "unlogged"].forEach((status) => {
    const segment = track.querySelector(`[data-stack-segment="${status}"]`);
    const count = Number(track.dataset[status]);
    segment.style.flexBasis = total > 0 ? `${(count / total) * 100}%` : "0%";
  });
});

const hourlyBars = Array.from(document.querySelectorAll("[data-hour-bar]"));
const maxHourlyCount = Math.max(0, ...hourlyBars.map((bar) => Number(bar.dataset.count)));
hourlyBars.forEach((bar) => {
  const count = Number(bar.dataset.count);
  bar.style.width = maxHourlyCount > 0 ? `${(count / maxHourlyCount) * 100}%` : "0%";
});
