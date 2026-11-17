// Original Dosely code for managing repeatable medication schedule rows; adapted to
// the data attributes in templates/partials/schedule-rows.html.
// The time-picker setup uses Flatpickr's documented options: https://flatpickr.js.org/options/.
// Native dialog interaction follows the browser HTMLDialogElement pattern: https://developer.mozilla.org/en-US/docs/Web/API/HTMLDialogElement.
document.addEventListener("DOMContentLoaded", () => {
  const dialog = document.querySelector("#deactivate-dialog");
  if (!dialog || typeof dialog.showModal !== "function") return;

  const medicationName = dialog.querySelector("[data-dialog-medication-name]");
  const cancelButton = dialog.querySelector("[data-dialog-cancel]");
  const confirmButton = dialog.querySelector("[data-dialog-confirm]");
  let pendingForm = null;
  let originalSubmitter = null;

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches("form[data-confirm-dialog]")) return;

    if (form.dataset.deactivationConfirmed === "true") {
      delete form.dataset.deactivationConfirmed;
      return;
    }

    event.preventDefault();
    pendingForm = form;
    originalSubmitter = event.submitter instanceof HTMLElement
      ? event.submitter
      : form.querySelector('button[type="submit"]');
    medicationName.textContent = form.dataset.medicationName || "This medication";
    dialog.showModal();
    cancelButton.focus();
  });

  cancelButton.addEventListener("click", () => dialog.close());

  confirmButton.addEventListener("click", () => {
    if (!pendingForm) return;

    const form = pendingForm;
    const submitter = originalSubmitter;
    pendingForm = null;
    form.dataset.deactivationConfirmed = "true";
    dialog.close();

    if (submitter instanceof HTMLElement && submitter.form === form) {
      form.requestSubmit(submitter);
    } else {
      form.requestSubmit();
    }
  });

  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  dialog.addEventListener("close", () => {
    pendingForm = null;
    if (originalSubmitter?.isConnected) originalSubmitter.focus();
    originalSubmitter = null;
  });
});

document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form[data-dose-schedule-form]");
  const rowsContainer = document.querySelector("[data-schedule-rows]");
  const template = document.querySelector("[data-schedule-template]");
  const addButton = document.querySelector("[data-add-schedule]");
  const status = document.querySelector("[data-schedule-status]");

  if (!form || !rowsContainer || !template || !addButton) return;

  const rows = () => Array.from(rowsContainer.querySelectorAll("[data-schedule-row]"));

  const initializePickers = (root) => {
    if (!window.flatpickr) return;
    root.querySelectorAll("[data-time-picker]").forEach((input) => {
      if (input._flatpickr) return;
      window.flatpickr(input, {
        enableTime: true,
        noCalendar: true,
        dateFormat: "h:i K",
        time_24hr: false,
        minuteIncrement: 5,
        allowInput: true,
        defaultHour: 8,
        defaultMinute: 0,
        disableMobile: true,
      });
    });
  };

  const renumberRows = () => {
    const currentRows = rows();
    currentRows.forEach((row, index) => {
      const time = row.querySelector('[name="schedule_time[]"]');
      const timeLabel = row.querySelector("[data-time-label]") || row.querySelector(`label[for^="dose-time-"]`);
      const quantity = row.querySelector('[name="schedule_quantity[]"]');
      const quantityLabel = row.querySelector("[data-quantity-label]") || row.querySelector(`label[for^="dose-quantity-"]`);

      time.id = `dose-time-${index}`;
      if (timeLabel) timeLabel.htmlFor = time.id;
      quantity.id = `dose-quantity-${index}`;
      if (quantityLabel) quantityLabel.htmlFor = quantity.id;

      row.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
        const day = checkbox.dataset.day || checkbox.value;
        checkbox.dataset.day = day;
        checkbox.name = `schedule_days_${index}`;
        checkbox.id = `dose-day-${index}-${day}`;
        const label = checkbox.closest("label");
        if (label) label.htmlFor = checkbox.id;
      });

      const removeButton = row.querySelector("[data-remove-schedule]");
      removeButton.disabled = currentRows.length === 1;
      removeButton.classList.toggle("opacity-50", removeButton.disabled);
      removeButton.classList.toggle("cursor-not-allowed", removeButton.disabled);
    });

    addButton.disabled = currentRows.length >= 12;
    addButton.classList.toggle("opacity-50", addButton.disabled);
    addButton.classList.toggle("cursor-not-allowed", addButton.disabled);
    if (status) status.textContent = currentRows.length >= 12 ? "You can add up to 12 dose times." : "";
  };

  rowsContainer.addEventListener("click", (event) => {
    const removeButton = event.target.closest("[data-remove-schedule]");
    if (removeButton && rows().length > 1) {
      removeButton.closest("[data-schedule-row]").remove();
      renumberRows();
      return;
    }

    const presetButton = event.target.closest("[data-days-preset]");
    if (!presetButton) return;

    const preset = presetButton.dataset.daysPreset;
    const selectedDays = preset === "all" ? [0, 1, 2, 3, 4, 5, 6] : preset === "weekdays" ? [0, 1, 2, 3, 4] : [5, 6];
    const row = presetButton.closest("[data-schedule-row]");
    row.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
      checkbox.checked = selectedDays.includes(Number(checkbox.dataset.day || checkbox.value));
    });
  });

  addButton.addEventListener("click", () => {
    if (rows().length >= 12) return;
    const rowFragment = template.content.cloneNode(true);
    const row = rowFragment.querySelector("[data-schedule-row]");
    rowsContainer.appendChild(rowFragment);
    renumberRows();
    initializePickers(row);
    row.querySelector('[name="schedule_time[]"]').focus();
  });

  form.addEventListener("submit", renumberRows);
  renumberRows();
  initializePickers(form);
});
