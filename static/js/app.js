// Behaviour shared by every page: repeatable schedule rows (reads the data-* attributes in
// templates/partials/schedule-rows.html), time pickers, the confirmation modal and dismissible alerts.
// Flatpickr options: https://flatpickr.js.org/options/
// Flowbite modal and alerts: https://flowbite.com/docs/components/modal/ and https://flowbite.com/docs/components/alerts/
const APP_ALERT_TIMEOUT = 5000;
let appAlertSequence = 0;

function startAlertTimeout(alert, initializeDismiss = false) {
  if (alert.dataset.timeoutStarted === "true") return;
  alert.dataset.timeoutStarted = "true";

  const closeButton = alert.querySelector("[data-dismiss-target]");
  if (!closeButton) return;

  let timeoutId = null;
  const pause = () => {
    window.clearTimeout(timeoutId);
    timeoutId = null;
  };
  const schedule = () => {
    if (timeoutId === null && alert.isConnected) {
      timeoutId = window.setTimeout(
        () => closeButton.click(),
        APP_ALERT_TIMEOUT,
      );
    }
  };

  alert.addEventListener("pointerenter", pause);
  alert.addEventListener("pointerleave", schedule);
  alert.addEventListener("focusin", pause);
  alert.addEventListener("focusout", (event) => {
    if (!alert.contains(event.relatedTarget)) schedule();
  });
  closeButton.addEventListener("click", pause);

  if (initializeDismiss && typeof window.initDismisses === "function") {
    window.initDismisses();
  } else if (typeof window.initDismisses !== "function") {
    closeButton.addEventListener("click", () => alert.remove(), { once: true });
  }
  schedule();
}

window.DoselyNotifications = {
  show(message, category = "success") {
    const container = document.querySelector("#app-notifications");
    const isError = ["danger", "error"].includes(category);
    const template = document.querySelector(
      isError
        ? "#flowbite-error-alert-template"
        : "#flowbite-success-alert-template",
    );
    if (!container || !template) return;

    const alert = template.content.firstElementChild.cloneNode(true);
    alert.id = `dosely-alert-${Date.now()}-${++appAlertSequence}`;
    alert.querySelector("[data-alert-message]").textContent = String(message);
    alert.querySelector("[data-dismiss-target]").dataset.dismissTarget =
      `#${alert.id}`;
    container.appendChild(alert);
    startAlertTimeout(alert, true);
  },
};

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-app-alert]").forEach(startAlertTimeout);

  const focusableSelector =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  // Shared confirmation-dialog behaviour for the deactivate-medication and
  // delete-account modals. Flowbite owns opening and closing:
  // https://flowbite.com/docs/components/modal/.
  const setupConfirmModal = (
    modalElement,
    triggerSelector,
    onTrigger,
    fallbackFocusSelector,
  ) => {
    if (!modalElement) return;

    // Keep the dialog outside <main> so background content can become inert.
    document.body.appendChild(modalElement);

    const confirmButton = modalElement.querySelector("[data-modal-confirm]");
    const modal = window.FlowbiteInstances?.getInstance(
      "Modal",
      modalElement.id,
    );
    let pendingForm = null;
    let lastTrigger = null;
    let modalIsOpen = false;
    let inertedElements = [];

    const pageRegions = () =>
      [
        document.querySelector("main"),
        document.querySelector("body > header"),
        document.querySelector("body > footer"),
        document.getElementById("app-notifications"),
        document.querySelector("body > a"),
      ].filter(Boolean);

    const setPageInert = (inert) => {
      if (inert) {
        inertedElements = pageRegions();
        inertedElements.forEach((element) => {
          element.inert = true;
          element.setAttribute("aria-hidden", "true");
        });
        return;
      }

      inertedElements.forEach((element) => {
        element.inert = false;
        element.removeAttribute("aria-hidden");
      });
      inertedElements = [];
    };

    const syncModalState = () => {
      const isVisible = !modalElement.classList.contains("hidden");
      if (isVisible === modalIsOpen) return;
      modalIsOpen = isVisible;

      if (isVisible) {
        modalElement.setAttribute("aria-hidden", "false");
        modalElement.focus();
        setPageInert(true);
        return;
      }

      setPageInert(false);
      modalElement.setAttribute("aria-hidden", "true");
      const trigger = lastTrigger;
      lastTrigger = null;
      // A trigger inside a closed dropdown is no longer visible; fall back to
      // the control that opens it so keyboard focus stays in the page.
      const focusTarget =
        trigger && trigger.getClientRects().length
          ? trigger
          : fallbackFocusSelector
            ? document.querySelector(fallbackFocusSelector)
            : null;
      focusTarget?.focus();
    };

    new MutationObserver(syncModalState).observe(modalElement, {
      attributes: true,
      attributeFilter: ["class"],
    });

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Tab" || !modalIsOpen) return;

      const focusable = Array.from(
        modalElement.querySelectorAll(focusableSelector),
      ).filter((element) => !element.disabled && element.offsetParent !== null);
      if (!focusable.length) {
        event.preventDefault();
        modalElement.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (
        event.shiftKey &&
        (active === first ||
          active === modalElement ||
          !modalElement.contains(active))
      ) {
        event.preventDefault();
        last.focus();
      } else if (
        !event.shiftKey &&
        (active === last ||
          active === modalElement ||
          !modalElement.contains(active))
      ) {
        event.preventDefault();
        first.focus();
      }
    });

    document.querySelectorAll(triggerSelector).forEach((trigger) => {
      trigger.addEventListener("click", () => {
        pendingForm = trigger.closest("form[data-confirm-form]");
        lastTrigger = trigger;
        onTrigger?.(trigger);
        window.setTimeout(syncModalState, 0);
      });
    });

    modalElement.querySelectorAll("[data-modal-hide]").forEach((button) => {
      button.addEventListener("click", () => {
        pendingForm = null;
      });
    });

    confirmButton?.addEventListener("click", () => {
      if (!pendingForm) return;

      const form = pendingForm;
      pendingForm = null;
      modal?.hide();
      form.requestSubmit();
    });
  };

  setupConfirmModal(
    document.querySelector("#deactivate-modal"),
    "[data-deactivate-trigger]",
    (trigger) => {
      const medicationName = document.querySelector(
        "#deactivate-modal [data-dialog-medication-name]",
      );
      if (medicationName)
        medicationName.textContent =
          trigger.dataset.medicationName || "this medication";
    },
  );

  setupConfirmModal(
    document.querySelector("#delete-account-modal"),
    "[data-delete-account-trigger]",
    () => {
      window.FlowbiteInstances?.getInstance("Dropdown", "account-menu")?.hide();
    },
    "#account-menu-button",
  );

  // Flowbite toggles the account menu with the `hidden` class; mirror that state
  // on the trigger so assistive technology announces the dropdown correctly.
  const accountMenuButton = document.querySelector("#account-menu-button");
  const accountMenu = document.querySelector("#account-menu");
  if (accountMenuButton && accountMenu) {
    const syncAccountMenuState = () => {
      accountMenuButton.setAttribute(
        "aria-expanded",
        String(!accountMenu.classList.contains("hidden")),
      );
    };
    new MutationObserver(syncAccountMenuState).observe(accountMenu, {
      attributes: true,
      attributeFilter: ["class"],
    });
    accountMenuButton.addEventListener("click", () =>
      window.setTimeout(syncAccountMenuState, 0),
    );
    syncAccountMenuState();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form[data-dose-schedule-form]");
  const rowsContainer = document.querySelector("[data-schedule-rows]");
  const template = document.querySelector("[data-schedule-template]");
  const addButton = document.querySelector("[data-add-schedule]");
  const status = document.querySelector("[data-schedule-status]");

  if (!form || !rowsContainer || !template || !addButton) return;

  const rows = () =>
    Array.from(rowsContainer.querySelectorAll("[data-schedule-row]"));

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
      const timeLabel =
        row.querySelector("[data-time-label]") ||
        row.querySelector(`label[for^="dose-time-"]`);
      const quantity = row.querySelector('[name="schedule_quantity[]"]');
      const quantityLabel =
        row.querySelector("[data-quantity-label]") ||
        row.querySelector(`label[for^="dose-quantity-"]`);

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
      removeButton.classList.toggle(
        "cursor-not-allowed",
        removeButton.disabled,
      );
    });

    addButton.disabled = currentRows.length >= 12;
    addButton.classList.toggle("opacity-50", addButton.disabled);
    addButton.classList.toggle("cursor-not-allowed", addButton.disabled);
    if (status)
      status.textContent =
        currentRows.length >= 12 ? "You can add up to 12 dose times." : "";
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
    const selectedDays =
      preset === "all"
        ? [0, 1, 2, 3, 4, 5, 6]
        : preset === "weekdays"
          ? [0, 1, 2, 3, 4]
          : [5, 6];
    const row = presetButton.closest("[data-schedule-row]");
    row.querySelectorAll('input[type="checkbox"]').forEach((checkbox) => {
      checkbox.checked = selectedDays.includes(
        Number(checkbox.dataset.day || checkbox.value),
      );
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
