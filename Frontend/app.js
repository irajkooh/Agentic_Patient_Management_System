const $ = (selector) => document.querySelector(selector);
const notice = $("#notice");
let currentUser = null;
let patients = [];
let appointments = [];
let clinicians = [];
let specialties = [];
let patientProfile = null;
let visitHistoryRequest = 0;
let clinicianVisitSaved = false;
let patientChatBusy = false;
const savedAgentReports = { receptionist_activity: [], triage: [], clinician_visit: [] };
const activeReportScopes = {};
let workflowDiagramLoaded = false;
const bookingDatePickerStates = new Map();
const bookingCalendarCache = new Map();
const patientFaqQuestions = [
  "How do I book an appointment?",
  "Which specialties can I book?",
  "How do I choose a doctor?",
  "Why can’t I see an available appointment time?",
  "How do I reschedule my appointment?",
  "Can I cancel an appointment in the portal?",
  "How do I create a patient portal account?",
  "What if I cannot create my patient portal account?",
  "Where can I see my appointment and follow-up instructions?",
  "Can this chat answer a medical question or an emergency?",
];

function appendPatientChatMessage(role, text, className = "") {
  const message = document.createElement("p");
  message.className = "patient-chat-message patient-chat-" + role + (className ? " " + className : "");
  message.textContent = text;
  $("#patient-chat-log").append(message);
  message.scrollIntoView({ block: "nearest" });
  return message;
}
async function askPatientChat(question) {
  const cleanQuestion = question.trim();
  if (!cleanQuestion || patientChatBusy) return;
  patientChatBusy = true;
  const faqButtons = [...document.querySelectorAll(".patient-faq-button")];
  faqButtons.forEach((item) => { item.disabled = true; });
  appendPatientChatMessage("user", cleanQuestion);
  const pending = appendPatientChatMessage("assistant", "Waiting for Ollama to answer…", "is-pending");
  const button = $("#patient-chat-form button[type=submit]");
  button.disabled = true;
  try {
    const result = await api("/api/patient/ai/chat", {
      method: "POST", body: JSON.stringify({ question: cleanQuestion }),
    });
    pending.textContent = result.answer;
  } catch (error) {
    pending.textContent = error.message;
  } finally {
    pending.classList.remove("is-pending");
    button.disabled = false;
    patientChatBusy = false;
    faqButtons.forEach((item) => { item.disabled = false; });
  }
}
function refreshPatientChatStatus() {
  const status = $("#patient-chat-status");
  api("/api/patient/ai/status").then((result) => {
    status.textContent = !result.available ? "Ollama unavailable · answers paused" : !result.model_ready
      ? "Model not downloaded: " + result.model : "Ready · " + result.model;
  }).catch((error) => { status.textContent = error.message; });
}
for (const question of patientFaqQuestions) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button-quiet patient-faq-button";
  button.textContent = question;
  button.addEventListener("click", () => askPatientChat(question));
  $("#patient-chat-faqs").append(button);
}
$("#patient-chat-status").addEventListener("click", refreshPatientChatStatus);
$("#patient-chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("#patient-chat-question");
  const question = input.value;
  input.value = "";
  askPatientChat(question);
});

function updateLocalClock() {
  const now = new Date();
  $("#local-clock-time").textContent = new Intl.DateTimeFormat(undefined, {
    hour: "numeric", minute: "2-digit", second: "2-digit", timeZoneName: "short",
  }).format(now);
  $("#local-clock-date").textContent = new Intl.DateTimeFormat(undefined, {
    weekday: "short", month: "short", day: "numeric",
  }).format(now);
}
updateLocalClock();
setInterval(updateLocalClock, 1000);

function showNotice(message, error = false) {
  notice.textContent = message;
  notice.classList.toggle("notice-error", error);
  notice.hidden = !message;
}
async function runAi(path, values, output, button) {
  if (button) button.disabled = true;
  output.textContent = "Working with the local Ollama model…";
  try {
    const result = await api(path, { method: "POST", body: JSON.stringify(values || {}) });
    output.textContent = result.draft || result.answer || "No draft was returned.";
    return result;
  } catch (error) {
    output.textContent = error.message;
    return null;
  } finally {
    if (button) button.disabled = false;
  }
}
async function refreshAiStatus() {
  const status = $("#ai-status");
  try {
    const result = await api("/api/ai/status");
    status.textContent = !result.available ? "Ollama is offline" : !result.model_ready
      ? "Model not downloaded: " + result.model : "Ready · " + result.model;
  } catch (error) { status.textContent = error.message; }
}
$("#ai-status").addEventListener("click", refreshAiStatus);
function refreshAiAppointmentOptions() {
  for (const select of [$("#ai-message-appointment"), $("#ai-clinician-appointment")]) {
    if (!select) continue;
    const current = select.value;
    select.replaceChildren(new Option("Choose an appointment", ""));
    const rows = appointments.filter((a) => a.status !== "cancelled");
    for (const a of rows) {
      select.append(new Option(a.first_name + " " + a.last_name + " · " + dateLabel(a.starts_at), String(a.id)));
    }
    if (rows.some((a) => String(a.id) === current)) select.value = current;
  }
}
async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}
function toRow(cells, actionNodes = []) {
  const row = document.createElement("tr");
  for (const value of cells) {
    const cell = document.createElement("td");
    if (value instanceof Node) cell.append(value);
    else cell.textContent = value ?? "—";
    row.append(cell);
  }
  if (actionNodes.length) {
    const cell = document.createElement("td");
    for (const node of actionNodes) cell.append(node);
    row.append(cell);
  }
  return row;
}
function dateLabel(value) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}
function statusBadge(status) {
  const span = document.createElement("span");
  span.className = "status status-" + status;
  span.textContent = status.replaceAll("_", " ");
  return span;
}
function actionButton(label, className, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", callback);
  return button;
}
const filterableTableState = new WeakMap();
function enableTableFiltersAndSorting(tbody, rows, countElement = null, countUnit = "records") {
  let state = filterableTableState.get(tbody);
  if (!state) {
    const table = tbody.closest("table");
    const headerRow = table.tHead.rows[0];
    const headers = [...headerRow.cells];
    const filterRow = document.createElement("tr");
    filterRow.className = "table-filter-row";
    state = { rows: [], filters: [], sortColumn: -1, sortDirection: 1, countElement, countUnit };
    headers.forEach((header, column) => {
      const label = header.textContent.trim();
      if (!label || label.toLowerCase() === "actions") {
        filterRow.append(document.createElement("th"));
        return;
      }
      const sortButton = document.createElement("button");
      sortButton.type = "button";
      sortButton.className = "table-sort-button";
      sortButton.setAttribute("aria-label", "Sort by " + label);
      const sortText = document.createElement("span");
      sortText.textContent = label;
      const indicator = document.createElement("span");
      indicator.className = "table-sort-indicator";
      indicator.setAttribute("aria-hidden", "true");
      indicator.textContent = "↕";
      sortButton.append(sortText, indicator);
      header.replaceChildren(sortButton);
      header.setAttribute("aria-sort", "none");
      sortButton.addEventListener("click", () => {
        if (state.sortColumn === column) state.sortDirection *= -1;
        else { state.sortColumn = column; state.sortDirection = 1; }
        apply();
      });

      const filterCell = document.createElement("th");
      const input = document.createElement("input");
      input.type = "search";
      input.className = "table-column-filter";
      input.placeholder = "Filter";
      input.setAttribute("aria-label", "Filter by " + label);
      input.addEventListener("input", apply);
      filterCell.append(input);
      filterRow.append(filterCell);
      state.filters[column] = input;
    });
    table.tHead.append(filterRow);
    state.apply = apply;
    filterableTableState.set(tbody, state);

    function apply() {
      const visible = state.rows.filter((row) => state.filters.every((input, column) => {
        if (!input?.value) return true;
        const cell = row.cells[column];
        const value = [cell?.textContent ?? "", cell?.dataset.sortValue ?? ""].join(" ");
        return String(value).toLocaleLowerCase().includes(input.value.trim().toLocaleLowerCase());
      }));
      if (state.sortColumn >= 0) {
        visible.sort((left, right) => {
          const column = state.sortColumn;
          const a = String(left.cells[column]?.dataset.sortValue ?? left.cells[column]?.textContent ?? "");
          const b = String(right.cells[column]?.dataset.sortValue ?? right.cells[column]?.textContent ?? "");
          return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }) * state.sortDirection;
        });
      }
      tbody.replaceChildren(...visible);
      if (state.countElement) {
        const singular = {
          records: "record", visits: "visit", patients: "patient",
          "staff accounts": "staff account", events: "event",
        }[state.countUnit] || state.countUnit;
        state.countElement.textContent = visible.length === state.rows.length
          ? state.rows.length + " " + (state.rows.length === 1 ? singular : state.countUnit)
          : visible.length + " of " + state.rows.length + " " + state.countUnit;
      }
      [...headerRow.cells].forEach((header, column) => {
        if (column === state.sortColumn) {
          header.setAttribute("aria-sort", state.sortDirection === 1 ? "ascending" : "descending");
          const indicator = header.querySelector(".table-sort-indicator");
          if (indicator) indicator.textContent = state.sortDirection === 1 ? "↑" : "↓";
        } else if (header.hasAttribute("aria-sort")) {
          header.setAttribute("aria-sort", "none");
          const indicator = header.querySelector(".table-sort-indicator");
          if (indicator) indicator.textContent = "↕";
        }
      });
      return visible.length;
    }
  }
  state.rows = rows;
  state.countElement = countElement;
  state.countUnit = countUnit;
  return state.apply();
}
function fillPatientSelect() {
  const select = $("#appointment-patient");
  const selected = select.selectedOptions[0];
  const selectedPatientId = selected?.value || "";
  const selectedSpecialty = selected?.dataset.specialty || "";
  const query = $("#appointment-patient-search").value.trim().toLocaleLowerCase();
  select.replaceChildren(new Option("Choose a patient", ""));
  for (const patient of patients) {
    const areas = patient.care_specialties?.length ? patient.care_specialties : [patient.care_specialty || "Primary Care"];
    const searchable = [patient.first_name, patient.last_name, patient.phone, patient.email, ...areas]
      .join(" ").toLocaleLowerCase();
    if (query && !searchable.includes(query)) continue;
    for (const specialty of areas) {
      const option = document.createElement("option");
      option.value = patient.id;
      option.textContent = patient.first_name + " " + patient.last_name + " · " + specialty;
      option.dataset.specialty = specialty;
      select.append(option);
    }
  }
  const previousChoice = [...select.options].find((option) =>
    option.value === selectedPatientId && option.dataset.specialty === selectedSpecialty);
  if (previousChoice) previousChoice.selected = true;
  if (select.options.length === 1) select.append(new Option(query ? "No matching patients" : "No patients registered", ""));
}
function patientOptionKey() {
  const option = $("#appointment-patient").selectedOptions[0];
  return option?.value ? option.value + "\u0000" + (option.dataset.specialty || "") : "";
}
function fillClinicianSelect() {
  const select = $("#clinician");
  select.replaceChildren();
  if (!clinicians.length) {
    select.append(new Option("No active doctor in this area of care", ""));
    select.disabled = true;
    $("#appointment-form button[type=submit]").disabled = true;
    return;
  }
  select.disabled = false;
  $("#appointment-form button[type=submit]").disabled = false;
  for (const clinician of clinicians) {
    const option = document.createElement("option");
    option.value = clinician.username;
    option.textContent = clinician.display_name + " · " + clinician.specialty;
    select.append(option);
  }
}
function fillSpecialtySelect(select, placeholder = "Choose an area of care", value = "") {
  select.replaceChildren(new Option(placeholder, ""), ...specialties.map((specialty) => new Option(specialty, specialty)));
  if (value && specialties.includes(value)) select.value = value;
}
async function loadSpecialties() {
  specialties = await api("/api/specialties");
  fillSpecialtySelect($("#portal-specialty"));
  fillSpecialtySelect($("#patient-care-specialty"));
  fillSpecialtySelect($("#appointment-care-specialty"));
  fillSpecialtySelect($("#patient-booking-specialty"));
}
function localDateString(date) {
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
}
async function getBookingCalendar(year) {
  if (!bookingCalendarCache.has(year)) {
    bookingCalendarCache.set(year, api("/api/closed-dates?year=" + year));
  }
  return bookingCalendarCache.get(year);
}
function closeBookingDatePicker(state) {
  state.panel.hidden = true;
  state.trigger.setAttribute("aria-expanded", "false");
}
async function renderBookingCalendar(state) {
  const year = state.month.getFullYear();
  const month = state.month.getMonth();
  state.monthLabel.textContent = state.month.toLocaleDateString(undefined, { month: "long", year: "numeric" });
  state.grid.replaceChildren();
  try {
    const calendar = await getBookingCalendar(year);
    const blocked = new Set(calendar.closed_dates || []);
    const holidays = calendar.holidays || {};
    const firstWeekday = (new Date(year, month, 1).getDay() + 6) % 7;
    for (let index = 0; index < firstWeekday; index += 1) {
      const empty = document.createElement("span");
      empty.className = "date-picker-empty";
      empty.setAttribute("aria-hidden", "true");
      state.grid.append(empty);
    }
    const today = localDateString(new Date());
    const numberOfDays = new Date(year, month + 1, 0).getDate();
    for (let dayNumber = 1; dayNumber <= numberOfDays; dayNumber += 1) {
      const day = new Date(year, month, dayNumber, 12);
      const value = localDateString(day);
      const weekend = day.getDay() === 0 || day.getDay() === 6;
      const holidayName = holidays[value] || "";
      const unavailable = blocked.has(value) || weekend;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "date-picker-day";
      button.textContent = String(dayNumber);
      button.dataset.date = value;
      button.setAttribute("role", "gridcell");
      button.disabled = unavailable || value < today;
      if (unavailable || value < today) {
        button.classList.add("is-unavailable");
        button.title = holidayName || (weekend ? "Weekend — unavailable" : "Past date — unavailable");
      }
      if (value === state.input.value) {
        button.classList.add("is-selected");
        button.setAttribute("aria-pressed", "true");
      }
      state.grid.append(button);
    }
    const currentMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
    state.previous.disabled = state.month <= currentMonth;
  } catch (error) {
    state.grid.textContent = "Calendar dates could not be loaded.";
    showNotice(error.message, true);
  }
}
function updateBookingDateLabel(state) {
  const value = state.input.value;
  if (!value) {
    state.label.textContent = "Choose an open date";
    return;
  }
  const [year, month, day] = value.split("-").map(Number);
  state.label.textContent = new Date(year, month - 1, day, 12).toLocaleDateString(undefined, {
    weekday: "long", month: "long", day: "numeric", year: "numeric",
  });
}
function initializeBookingDatePickers() {
  for (const picker of document.querySelectorAll("[data-date-picker]")) {
    const state = {
      picker,
      input: picker.querySelector('input[type="hidden"]'),
      trigger: picker.querySelector(".date-picker-trigger"),
      label: picker.querySelector("[data-date-label]"),
      panel: picker.querySelector(".date-picker-panel"),
      monthLabel: picker.querySelector("[data-date-month]"),
      grid: picker.querySelector(".date-picker-grid"),
      previous: picker.querySelector("[data-date-prev]"),
      next: picker.querySelector("[data-date-next]"),
      month: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
    };
    bookingDatePickerStates.set(state.input.id, state);
    state.trigger.addEventListener("click", async () => {
      state.panel.hidden = !state.panel.hidden;
      state.trigger.setAttribute("aria-expanded", String(!state.panel.hidden));
      if (!state.panel.hidden) await renderBookingCalendar(state);
    });
    state.previous.addEventListener("click", async () => {
      state.month = new Date(state.month.getFullYear(), state.month.getMonth() - 1, 1);
      await renderBookingCalendar(state);
    });
    state.next.addEventListener("click", async () => {
      state.month = new Date(state.month.getFullYear(), state.month.getMonth() + 1, 1);
      await renderBookingCalendar(state);
    });
    state.grid.addEventListener("click", (event) => {
      const day = event.target.closest("button[data-date]");
      if (!day || day.disabled) return;
      state.input.value = day.dataset.date;
      updateBookingDateLabel(state);
      closeBookingDatePicker(state);
      state.input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }
  document.addEventListener("click", (event) => {
    for (const state of bookingDatePickerStates.values()) {
      if (!state.picker.contains(event.target)) closeBookingDatePicker(state);
    }
  });
}
async function setInitialAppointmentDate(dateInput = $("#appointment-date"), preferredDate = "", dispatchChange = true) {
  const state = bookingDatePickerStates.get(dateInput.id);
  if (!state) return;
  const today = localDateString(new Date());
  let selected = "";
  const start = preferredDate >= today ? new Date(preferredDate + "T12:00:00") : new Date(today + "T12:00:00");
  for (let offset = 0; offset <= 730; offset += 1) {
    const candidate = new Date(start);
    candidate.setDate(candidate.getDate() + offset);
    const value = localDateString(candidate);
    if (candidate.getDay() === 0 || candidate.getDay() === 6) continue;
    const calendar = await getBookingCalendar(candidate.getFullYear());
    if (!(calendar.closed_dates || []).includes(value)) {
      selected = value;
      break;
    }
  }
  dateInput.value = selected;
  const date = selected ? new Date(selected + "T12:00:00") : new Date();
  state.month = new Date(date.getFullYear(), date.getMonth(), 1);
  updateBookingDateLabel(state);
  if (!state.panel.hidden) await renderBookingCalendar(state);
  if (dispatchChange && selected) dateInput.dispatchEvent(new Event("change", { bubbles: true }));
}
async function refreshAvailability() {
  return updateSlots($("#clinician").value, $("#appointment-date").value,
    $("#available-slots"), $("#availability-note"), "/api/availability");
}
async function refreshStaffClinicians(resetToPatient = false) {
  const patientSelect = $("#appointment-patient");
  const patientSpecialty = patientSelect.selectedOptions[0]?.dataset.specialty;
  const specialtySelect = $("#appointment-care-specialty");
  if (resetToPatient) fillSpecialtySelect(specialtySelect, "Choose an area of care", patientSpecialty || "");
  specialtySelect.disabled = !patientSpecialty;
  const specialty = patientSpecialty ? (specialtySelect.value || patientSpecialty) : "";
  const clinicianSelect = $("#clinician");
  const note = $("#availability-note");
  if (!patientSpecialty) {
    clinicians = [];
    clinicianSelect.replaceChildren(new Option("Select a patient first", ""));
    clinicianSelect.disabled = true;
    $("#appointment-form button[type=submit]").disabled = true;
    note.textContent = "Search for and select a patient to see their areas of care and matching doctors.";
    await refreshAvailability();
    note.textContent = "Search for and select a patient to see their areas of care and matching doctors.";
    return;
  }
  if (!specialty) {
    clinicians = [];
    fillClinicianSelect();
    note.textContent = "Choose the patient's area of care to see matching doctors.";
    await refreshAvailability();
    return;
  }
  try {
    clinicians = await api("/api/clinicians?specialty=" + encodeURIComponent(specialty));
    fillClinicianSelect();
    if (!clinicians.length) {
      note.textContent = "No active doctor is listed for " + specialty + ". Choose another area of care or add a clinician in Admin.";
      $("#available-slots").replaceChildren(new Option("No matching doctors", ""));
      $("#available-slots").disabled = true;
      $("#appointment-form button[type=submit]").disabled = true;
      return;
    }
    $("#appointment-form button[type=submit]").disabled = false;
    await refreshAvailability();
  } catch (error) { showNotice(error.message, true); }
}
async function updateSlots(clinician, date, select, note, endpoint, buildUrl = null) {
  select.replaceChildren();
  select.disabled = true;
  note.classList.remove("notice-error");
  if (!date || (!clinician && !buildUrl)) {
    select.append(new Option(buildUrl ? "Choose a date first" : "Choose a doctor and date first", ""));
    note.textContent = buildUrl
      ? "Available times update when you choose a new date."
      : "Available spots update when you choose a doctor and date.";
    return;
  }
  select.append(new Option("Checking availability…", ""));
  note.textContent = buildUrl
    ? "Checking this appointment's clinician schedule…"
    : "Checking the selected doctor's schedule…";
  try {
    const calendar = await getBookingCalendar(Number(date.slice(0, 4)));
    if ((calendar.closed_dates || []).includes(date)) {
      const holiday = (calendar.holidays || {})[date];
      select.replaceChildren(new Option(holiday ? "Closed — " + holiday : "Clinic closed", ""));
      note.textContent = holiday
        ? holiday + " · the clinic is closed and no appointment times are available."
        : "The clinic is closed on this date. Choose an open date to see appointment times.";
      return;
    }
    const url = buildUrl
      ? buildUrl(date)
      : endpoint + "?clinician_username=" + encodeURIComponent(clinician) +
        "&date=" + encodeURIComponent(date);
    const slots = await api(url);
    select.replaceChildren();
    if (!slots.length) {
      select.append(new Option("No available times on this date", ""));
      note.textContent = "Choose another weekday to see available appointment times.";
      return;
    }
    select.append(new Option("Select an available time", ""));
    for (const slot of slots) select.append(new Option(slot.label, slot.starts_at));
    select.disabled = false;
    note.textContent = slots.length + " available " + (slots.length === 1 ? "time" : "times") +
      " · 30-minute appointments";
  } catch (error) {
    select.replaceChildren(new Option("Availability could not be loaded", ""));
    note.textContent = error.message;
  }
}
function refreshPatientAvailability() {
  return updateSlots($("#patient-clinician").value, $("#patient-appointment-date").value,
    $("#patient-available-slots"), $("#patient-availability-note"), "/api/patient/availability");
}
async function showPatientHistory(patient) {
  $("#history-title").textContent = patient.first_name + " " + patient.last_name;
  $("#clinical-notes").replaceChildren();
  try {
    const notes = await api("/api/patients/" + patient.id + "/notes");
    if (!notes.length) {
      enableTableFiltersAndSorting($("#clinical-notes"), [toRow(["No visit notes yet.", "", ""])]);
      return;
    }
    const noteRows = notes.map((note) => {
      const row = toRow([dateLabel(note.created_at), note.author, note.text]);
      row.cells[0].dataset.sortValue = note.created_at;
      return row;
    });
    enableTableFiltersAndSorting($("#clinical-notes"), noteRows);
  } catch (error) { showNotice(error.message, true); }
}
function renderPatients() {
  const patientRows = patients.map((p) => {
    const actions = [actionButton("Edit", "button button-small button-quiet", () => openPatientEditor(p))];
    const row = toRow([
      p.first_name + " " + p.last_name, p.date_of_birth,
      (p.care_specialties || [p.care_specialty]).join(", "), p.phone, p.email,
    ], actions);
    row.cells[1].dataset.sortValue = p.date_of_birth;
    return row;
  });
  enableTableFiltersAndSorting($("#patient-rows"), patientRows, $("#patient-count"), "records");
  const assignedPatientRows = patients.map((p) => {
    const row = toRow(
      [p.first_name + " " + p.last_name, p.date_of_birth, p.phone],
      [actionButton("View history", "button button-small button-quiet", () => showPatientHistory(p))]
    );
    row.cells[1].dataset.sortValue = p.date_of_birth;
    return row;
  });
  enableTableFiltersAndSorting($("#clinician-patients"), assignedPatientRows,
    $("#clinician-patient-count"), "patients");
  fillPatientSelect();
}
function selectedPatientEditAreas() {
  return [...$("#patient-edit-specialties").querySelectorAll("input[type=checkbox]:checked")].map((input) => input.value);
}
function syncPatientEditDefaultArea(preferred = $("#patient-edit-default-specialty").value) {
  const select = $("#patient-edit-default-specialty");
  const areas = selectedPatientEditAreas();
  fillSpecialtySelect(select, "Choose default area", areas.includes(preferred) ? preferred : (areas[0] || ""));
  for (const option of select.options) if (option.value) option.disabled = !areas.includes(option.value);
}
function openPatientEditor(patient) {
  const form = $("#patient-edit-form");
  for (const [field, value] of Object.entries({
    patient_id: patient.id, first_name: patient.first_name, last_name: patient.last_name,
    date_of_birth: patient.date_of_birth, phone: patient.phone || "", email: patient.email || "",
  })) form.elements.namedItem(field).value = value;
  const areas = patient.care_specialties?.length ? patient.care_specialties : [patient.care_specialty || "Primary Care"];
  const container = $("#patient-edit-specialties");
  container.replaceChildren(...specialties.map((specialty) => {
    const label = document.createElement("label");
    label.className = "specialty-check";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = specialty;
    input.checked = areas.includes(specialty);
    input.addEventListener("change", () => syncPatientEditDefaultArea());
    label.append(input, document.createTextNode(specialty));
    return label;
  }));
  syncPatientEditDefaultArea(patient.care_specialty);
  $("#patient-edit-dialog").showModal();
}
function renderHistoryList(selector, rows, format, emptyText) {
  const list = $(selector);
  list.replaceChildren();
  if (!rows.length) {
    const item = document.createElement("li");
    item.textContent = emptyText;
    list.append(item);
    return;
  }
  for (const row of rows) {
    const item = document.createElement("li");
    item.textContent = format(row);
    list.append(item);
  }
}
function formatVitals(rooming) {
  const weight = rooming.weight_kg == null ? "" :
    "Weight " + rooming.weight_kg + " kg (" + (rooming.weight_kg * 2.20462262185).toFixed(1) + " lb)";
  let height = "";
  if (rooming.height_cm != null) {
    const totalInches = rooming.height_cm / 2.54;
    let feet = Math.floor(totalInches / 12);
    let inches = Math.round((totalInches - feet * 12) * 10) / 10;
    if (inches >= 12) { feet += 1; inches = 0; }
    height = "Height " + rooming.height_cm + " cm (" + feet + " ft " + inches + " in)";
  }
  return [
    rooming.systolic_bp != null || rooming.diastolic_bp != null
      ? "BP " + (rooming.systolic_bp ?? "—") + "/" + (rooming.diastolic_bp ?? "—") : "",
    rooming.pulse != null ? "Pulse " + rooming.pulse : "",
    rooming.temperature_c != null ? "Temp " + rooming.temperature_c + " °C" : "",
    rooming.respiratory_rate != null ? "Respiratory rate " + rooming.respiratory_rate : "",
    rooming.oxygen_saturation != null ? "O₂ " + rooming.oxygen_saturation + "%" : "",
    weight, height,
  ].filter(Boolean).join(" · ") || "No vitals recorded";
}
function showLinkedValue(input, value, places = 1) {
  input.value = value === "" ? "" : String(Number(Number(value).toFixed(places)));
}
function syncWeightFromKg() {
  const kg = $("#triage-weight-kg").value;
  showLinkedValue($("#triage-weight-lb"), kg === "" ? "" : Number(kg) * 2.20462262185, 1);
}
function syncWeightFromLb() {
  const lb = $("#triage-weight-lb").value;
  showLinkedValue($("#triage-weight-kg"), lb === "" ? "" : Number(lb) / 2.20462262185, 2);
}
function syncHeightFromCm() {
  const cm = $("#triage-height-cm").value;
  if (cm === "") {
    $("#triage-height-ft").value = "";
    $("#triage-height-in").value = "";
    return;
  }
  const totalInches = Number(cm) / 2.54;
  let feet = Math.floor(totalInches / 12);
  let inches = Math.round((totalInches - feet * 12) * 10) / 10;
  if (inches >= 12) { feet += 1; inches = 0; }
  $("#triage-height-ft").value = String(feet);
  showLinkedValue($("#triage-height-in"), inches, 1);
}
function syncHeightFromFeetInches() {
  const feet = $("#triage-height-ft").value;
  const inches = $("#triage-height-in").value;
  if (feet === "" && inches === "") {
    $("#triage-height-cm").value = "";
    return;
  }
  showLinkedValue($("#triage-height-cm"),
    ((Number(feet) || 0) * 12 + (Number(inches) || 0)) * 2.54, 1);
}
$("#triage-weight-kg").addEventListener("input", syncWeightFromKg);
$("#triage-weight-lb").addEventListener("input", syncWeightFromLb);
$("#triage-height-cm").addEventListener("input", syncHeightFromCm);
$("#triage-height-ft").addEventListener("input", syncHeightFromFeetInches);
$("#triage-height-in").addEventListener("input", syncHeightFromFeetInches);
function openTriageDialog(appointment) {
  const form = $("#rooming-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  form.elements.patient_id.value = appointment.patient_id;
  $("#rooming-appointment-label").textContent =
    appointment.first_name + " " + appointment.last_name + " · " +
    dateLabel(appointment.starts_at) + " · " + appointment.clinician_name;
  $("#rooming-visit-reason").value = appointment.reason || "";
  $("#rooming-dialog").showModal();
}
const diagnosisFieldIds = { name: "#visit-diagnosis-name", icd10_code: "#visit-diagnosis-code", notes: "#visit-diagnosis-notes" };
const medicationFieldNames = ["name", "strength", "dose", "route", "frequency", "duration", "quantity", "refills", "instructions"];
const medicationRequiredFieldNames = medicationFieldNames.filter((field) => field !== "instructions");
function readMedicationEntry(row) {
  return Object.fromEntries(medicationFieldNames.map((field) => {
    const value = row.querySelector(`[data-field="${field}"]`).value.trim();
    return [field, value || null];
  }));
}
function medicationEntryComplete(entry) {
  return medicationRequiredFieldNames.every((field) => Boolean(entry[field]));
}
function medicationOrderSummary(entry) {
  const summary = entry.name || "Medication details";
  const metadata = [];
  if (entry.strength) metadata.push(entry.strength);
  if (entry.dose) metadata.push("Dose " + entry.dose);
  if (entry.route) metadata.push(entry.route);
  if (entry.frequency) metadata.push(entry.frequency);
  if (entry.duration) metadata.push("for " + entry.duration);
  if (entry.quantity) metadata.push("Qty " + entry.quantity);
  if (entry.refills) metadata.push("Refills " + entry.refills);
  if (entry.instructions) metadata.push(entry.instructions);
  return summary + (metadata.length ? " · " + metadata.join(" · ") : "");
}
function addMedicationEntry(values = {}) {
  $("#medication-entries").querySelector(".medication-empty")?.remove();
  const row = $("#medication-entry-template").content.firstElementChild.cloneNode(true);
  for (const field of medicationFieldNames) row.querySelector(`[data-field="${field}"]`).value = values[field] ?? "";
  $("#medication-entries").append(row);
  refreshMedicationOrderButtons();
  return row;
}
function setMedicationEntries(values) {
  const container = $("#medication-entries");
  container.replaceChildren();
  if (Array.isArray(values) && values.length) values.forEach((entry) => addMedicationEntry(entry));
  else addMedicationEntry();
}
function readTestResultEntry(row) {
  return Object.fromEntries(["test_name", "result", "result_date"].map((field) => {
    const value = row.querySelector(`[data-field="${field}"]`).value.trim();
    return [field, value || null];
  }));
}
function addTestResultEntry(values = {}) {
  const row = $("#test-result-entry-template").content.firstElementChild.cloneNode(true);
  for (const field of ["test_name", "result", "result_date"]) {
    row.querySelector(`[data-field="${field}"]`).value = values[field] ?? "";
  }
  $("#test-result-entries").append(row);
  refreshMedicationOrderButtons();
  return row;
}
function setTestResultEntries(values) {
  const container = $("#test-result-entries");
  container.replaceChildren();
  if (Array.isArray(values) && values.length) values.forEach((entry) => addTestResultEntry(entry));
  else addTestResultEntry();
}
function parseStoredJson(value, fallback) {
  if (!value) return fallback;
  try { return JSON.parse(value); } catch { return fallback; }
}
function diagnosisTemplateValue() {
  return Object.fromEntries(Object.entries(diagnosisFieldIds).map(([field, selector]) => {
    const value = $(selector).value.trim();
    return [field, value || null];
  }));
}
async function openVisitDialog(appointment) {
  const form = $("#visit-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  const requestId = ++visitHistoryRequest;
  clinicianVisitSaved = false;
  $("#visit-save-status").textContent = "Complete the diagnosis and any medication details, then save the visit before entering pharmacy information.";
  setMedicationEntries([]);
  setTestResultEntries([]);
  Object.values(diagnosisFieldIds).forEach((selector) => { $(selector).value = ""; });
  const visitInputs = [$("#visit-history-reviewed"), ...Object.values(diagnosisFieldIds),
    ...$("#medication-entries").querySelectorAll("input"), $("#add-medication-entry"),
    ...$("#test-result-entries").querySelectorAll("input, textarea"), $("#add-test-result"),
    $("#pharmacy-name"), $("#pharmacy-address1"), $("#pharmacy-address2"), $("#pharmacy-city"),
    $("#pharmacy-state"), $("#pharmacy-zip"), $("#send-medication-order"), $("#close-clinician-visit"),
    form.querySelector('[type="submit"]')];
  visitInputs.forEach((input) => { input.disabled = true; });
  $("#visit-history-patient").textContent = "Loading patient history…";
  renderHistoryList("#visit-history-notes", [], () => "", "Loading…");
  renderHistoryList("#visit-history-appointments", [], () => "", "Loading…");
  renderHistoryList("#visit-history-rooming", [], () => "", "Loading…");
  $("#visit-current-rooming").textContent = "Loading current Triage…";
  $("#visit-dialog").showModal();
  showNotice("Loading patient history…");
  try {
    const history = await api("/api/appointments/" + appointment.id + "/history");
    if (requestId !== visitHistoryRequest || !$("#visit-dialog").open) return;
    visitInputs.forEach((input) => { input.disabled = false; });
    $("#visit-history-patient").textContent = history.patient.first_name + " " +
      history.patient.last_name + " · DOB " + history.patient.date_of_birth;
    renderHistoryList("#visit-history-notes", history.prior_notes,
      (row) => dateLabel(row.created_at) + " · " + row.author + " · " + row.text,
      "No prior notes or encounters.");
    renderHistoryList("#visit-history-appointments", history.prior_appointments,
      (row) => dateLabel(row.starts_at) + " · " + row.clinician_name + " · " +
        row.reason + (row.completed ? " · completed" : " · " + row.status.replaceAll("_", " ")),
      "No prior appointments.");
    renderHistoryList("#visit-history-rooming", history.prior_rooming,
      (row) => dateLabel(row.starts_at) + " · " + row.visit_reason + " · " + formatVitals(row),
      "No prior Triage records.");
    const currentRooming = history.current_rooming;
    $("#visit-current-rooming").textContent = currentRooming
      ? currentRooming.visit_reason + " · " + formatVitals(currentRooming)
      : "Triage has not been recorded for this visit.";
    $("#visit-legacy-note").hidden = true;
    $("#visit-legacy-note").textContent = "";
    if (history.clinician_visit) {
      $("#visit-history-reviewed").checked = Boolean(history.clinician_visit.history_reviewed);
      clinicianVisitSaved = true;
      const storedDiagnosis = parseStoredJson(history.clinician_visit.diagnosis_form, null);
      if (storedDiagnosis) {
        for (const [field, selector] of Object.entries(diagnosisFieldIds)) $(selector).value = storedDiagnosis[field] || "";
      } else {
        $("#visit-diagnosis-name").value = history.clinician_visit.diagnosis || history.clinician_visit.assessment || "";
      }
      const storedMedications = parseStoredJson(history.clinician_visit.medications_form, null);
      setMedicationEntries(storedMedications || (history.clinician_visit.medication
        ? [{ name: history.clinician_visit.medication }] : []));
      if (!storedMedications && history.clinician_visit.medication) clinicianVisitSaved = false;
      const oldNote = !history.clinician_visit.diagnosis && !history.clinician_visit.medication
        ? history.clinician_visit.note_text : "";
      $("#visit-legacy-note").hidden = !oldNote;
      $("#visit-legacy-note").textContent = oldNote
        ? "Previously saved encounter note (kept for history): " + oldNote : "";
    }
    const existingMedicationOrders = history.medication_orders || [];
    renderHistoryList("#visit-medication-orders", existingMedicationOrders,
      (order) => dateLabel(order.created_at) + " · " + order.medication + " · " +
        order.pharmacy_name + ", " + order.city + ", " + order.state + " " + order.postal_code,
      "No medication orders saved for this visit.");
    if (existingMedicationOrders.length) {
      const pharmacy = existingMedicationOrders[0];
      $("#pharmacy-name").value = pharmacy.pharmacy_name || "";
      $("#pharmacy-address1").value = pharmacy.address_line1 || "";
      $("#pharmacy-address2").value = pharmacy.address_line2 || "";
      $("#pharmacy-city").value = pharmacy.city || "";
      $("#pharmacy-state").value = pharmacy.state || "";
      $("#pharmacy-zip").value = pharmacy.postal_code || "";
      const unmatchedOrders = existingMedicationOrders.map((order) => order.medication);
      for (const row of $("#medication-entries").querySelectorAll(".medication-entry")) {
        const matchIndex = unmatchedOrders.indexOf(medicationOrderSummary(readMedicationEntry(row)));
        if (matchIndex !== -1) {
          row.dataset.orderSaved = "true";
          unmatchedOrders.splice(matchIndex, 1);
        }
      }
    }
    setTestResultEntries(history.test_results || []);
    $("#visit-save-status").textContent = clinicianVisitSaved
      ? "This clinician visit is saved. Save any edits before sending medication orders."
      : "Save the clinician visit before sending medication orders.";
    refreshMedicationOrderButtons();
    showNotice("");
  } catch (error) {
    if (requestId === visitHistoryRequest) {
      clinicianVisitSaved = false;
      $("#visit-save-status").textContent = "History did not load. Try again before saving the clinician visit.";
      visitInputs.forEach((input) => { input.disabled = false; });
      refreshMedicationOrderButtons();
      showNotice(error.message, true);
    }
  }
}
function renderPlanItems(selector, items) {
  const list = $(selector);
  list.replaceChildren();
  if (!items.length) {
    const item = document.createElement("li");
    item.textContent = "No follow-up items recorded.";
    list.append(item);
    return;
  }
  for (const plan of items) {
    const item = document.createElement("li");
    item.textContent = (plan.kind === "referral" ? "Referral" : "Follow-up") + ": " +
      plan.summary + (plan.due_date ? " · Target " + plan.due_date : "");
    list.append(item);
  }
}
async function loadPlanItems(appointmentId, selector = "#plan-items") {
  const plans = await api("/api/appointments/" + appointmentId + "/plan");
  renderPlanItems(selector, plans);
}
async function openPlanDialog(appointment) {
  $("#plan-appointment-id").value = appointment.id;
  $("#plan-form").reset();
  try { await loadPlanItems(appointment.id); $("#plan-dialog").showModal(); }
  catch (error) { showNotice(error.message, true); }
}
async function openCheckoutDialog(appointment) {
  const form = $("#checkout-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  $("#checkout-patient-label").textContent =
    appointment.first_name + " " + appointment.last_name + " · " + dateLabel(appointment.starts_at);
  try {
    await loadPlanItems(appointment.id, "#checkout-plan-items");
    $("#checkout-dialog").showModal();
  } catch (error) { showNotice(error.message, true); }
}
async function refreshRescheduleAvailability() {
  const appointmentId = $("#reschedule-appointment-id").value;
  const date = $("#reschedule-date").value;
  const select = $("#reschedule-slots");
  const submit = $("#reschedule-form button[type=submit]");
  submit.disabled = true;
  await updateSlots("", date, select, $("#reschedule-availability-note"), "", (slotDate) =>
    "/api/appointments/" + encodeURIComponent(appointmentId) + "/availability?date=" +
    encodeURIComponent(slotDate));
  submit.disabled = select.disabled || select.options.length <= 1;
}
async function openRescheduleDialog(appointment) {
  const form = $("#reschedule-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  const dateInput = $("#reschedule-date");
  const today = localDateString(new Date());
  const currentDate = appointment.starts_at.slice(0, 10);
  await setInitialAppointmentDate(dateInput, currentDate < today ? "" : currentDate, false);
  $("#reschedule-appointment-label").textContent =
    appointment.first_name + " " + appointment.last_name + " · " + appointment.clinician_name +
    " · currently " + dateLabel(appointment.starts_at);
  $("#reschedule-dialog").showModal();
  refreshRescheduleAvailability();
}
function activityActionLabel(action) {
  const labels = {
    "appointment.created": "Booked appointment",
    "appointment.rescheduled": "Rescheduled appointment",
    "appointment.cancelled": "Cancelled appointment",
    "appointment.confirmation_email.sent": "Sent confirmation email",
    "appointment.confirmation_email.failed": "Confirmation email failed",
    "appointment.confirmation_email.not_configured": "Confirmation email not configured",
    "triage.saved": "Completed Triage",
    "clinician_visit.saved": "Saved clinician visit",
    "visit_plan.follow_up.created": "Added follow-up",
    "visit_plan.referral.created": "Added referral",
    "visit.checkout_completed": "Completed checkout",
  };
  return labels[action] || action.replaceAll(".", " ").replaceAll("_", " ");
}
async function openAppointmentActivity(appointment) {
  const dialog = $("#appointment-activity-dialog");
  const list = $("#appointment-activity-items");
  $("#appointment-activity-label").textContent =
    appointment.first_name + " " + appointment.last_name + " · " + dateLabel(appointment.starts_at);
  list.replaceChildren();
  const loading = document.createElement("li");
  loading.textContent = "Loading activity…";
  list.append(loading);
  dialog.showModal();
  try {
    const items = await api("/api/appointments/" + appointment.id + "/activity");
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("li");
      empty.textContent = "No staff actions have been recorded for this appointment.";
      list.append(empty);
      return;
    }
    for (const item of items) {
      const row = document.createElement("li");
      const action = document.createElement("strong");
      action.textContent = activityActionLabel(item.action);
      const detail = document.createElement("p");
      detail.textContent = item.actor + " · " + dateLabel(item.created_at);
      row.append(action, detail);
      list.append(row);
    }
  } catch (error) {
    list.replaceChildren();
    const failure = document.createElement("li");
    failure.textContent = error.message;
    list.append(failure);
  }
}
function renderAppointments() {
  const receptionRows = appointments.map((a) => {
    const actions = [actionButton("Activity", "button button-small button-quiet", () => openAppointmentActivity(a))];
    if (currentUser.role === "receptionist" && a.status === "scheduled") {
      actions.push(actionButton("Reschedule", "button button-small button-quiet", () =>
        openRescheduleDialog(a).catch((error) => showNotice(error.message, true))));
      actions.push(actionButton("Cancel", "button button-small button-danger", async () => {
        if (!window.confirm("Cancel this appointment?")) return;
        try { await api("/api/appointments/" + a.id + "/cancel", { method: "POST", body: "{}" }); await refresh(); showNotice("Appointment cancelled."); }
        catch (error) { showNotice(error.message, true); }
      }));
    }
    if (currentUser.role === "receptionist" && a.status === "checked_in" &&
        a.has_clinician_visit && !a.has_checkout) {
      actions.push(actionButton("Checkout", "button button-small button-primary", () => openCheckoutDialog(a)));
    }
    const row = toRow([
      a.first_name + " " + a.last_name, dateLabel(a.starts_at), a.reason, a.clinician_name, statusBadge(a.status),
    ], actions);
    row.cells[1].dataset.sortValue = a.starts_at;
    row.cells[4].dataset.sortValue = a.status;
    return row;
  });
  enableTableFiltersAndSorting($("#reception-appointments"), receptionRows,
    $("#appointment-count"), "visits");
  const clinicianRows = appointments.map((a) => {
    const actions = [];
    if (a.status === "checked_in" && a.has_rooming) {
      actions.push(actionButton(a.has_clinician_visit ? "Edit visit" : "Document visit",
        "button button-small button-primary", () => openVisitDialog(a)));
      if (a.has_clinician_visit) {
        actions.push(actionButton("Plan & follow-up", "button button-small button-quiet", () => openPlanDialog(a)));
      }
    }
    const row = toRow([
      a.first_name + " " + a.last_name, dateLabel(a.starts_at), a.reason, statusBadge(a.status),
    ], actions);
    row.cells[1].dataset.sortValue = a.starts_at;
    row.cells[3].dataset.sortValue = a.status;
    return row;
  });
  enableTableFiltersAndSorting($("#clinician-appointments"), clinicianRows,
    $("#clinician-appointment-count"), "visits");
}
function renderTriageAppointments() {
  const rows = appointments.map((a) => {
    const actions = a.has_rooming
      ? []
      : [actionButton("Triage", "button button-small button-primary", () => openTriageDialog(a))];
    const status = a.has_rooming ? "Triage complete" : statusBadge(a.status);
    const row = toRow([
      a.first_name + " " + a.last_name, dateLabel(a.starts_at), a.reason,
      a.clinician_name, status,
    ], actions);
    row.cells[1].dataset.sortValue = a.starts_at;
    row.cells[4].dataset.sortValue = a.has_rooming ? "Triage complete" : a.status;
    return row;
  });
  enableTableFiltersAndSorting($("#triage-appointments"), rows,
    $("#triage-appointment-count"), "appointments");
}
async function refreshPatientWorkspace() {
  patientProfile = await api("/api/patient/me");
  $("#patient-booking-specialty").value = patientProfile.care_specialty;
  $("#patient-specialty-note").textContent = "Your requested area of care: " + patientProfile.care_specialty;
  clinicians = await api("/api/patient/clinicians");
  const select = $("#patient-clinician");
  select.replaceChildren();
  if (!clinicians.length) {
    select.append(new Option("No active doctors in " + patientProfile.care_specialty, ""));
    select.disabled = true;
    $("#patient-availability-note").textContent = "Contact clinic staff to ask about doctors in this area of care.";
  } else {
    select.disabled = false;
    for (const clinician of clinicians) {
      select.append(new Option(clinician.display_name + " · " + clinician.specialty, clinician.username));
    }
  }
  await setInitialAppointmentDate($("#patient-appointment-date"));
  await refreshPatientAvailability();
  const rows = await api("/api/patient/appointments");
  const patientRows = rows.map((appointment) => {
    const row = toRow([
      dateLabel(appointment.starts_at), appointment.clinician_name, appointment.specialty,
      statusBadge(appointment.status), appointment.follow_up_instructions || "—",
    ]);
    row.cells[0].dataset.sortValue = appointment.starts_at;
    row.cells[3].dataset.sortValue = appointment.status;
    row.cells[4].dataset.sortValue = appointment.follow_up_instructions || "";
    return row;
  });
  enableTableFiltersAndSorting($("#patient-appointments"), patientRows,
    $("#patient-appointment-count"), "visits");
  renderPatientVisitSummaries(await api("/api/patient/visits"));
}
function appendPatientSummarySection(card, title, lines, emptyText = "") {
  const section = document.createElement("section");
  section.className = "patient-visit-section";
  const heading = document.createElement("h4");
  heading.textContent = title;
  section.append(heading);
  if (!lines.length && emptyText) {
    const empty = document.createElement("p");
    empty.className = "helper";
    empty.textContent = emptyText;
    section.append(empty);
  } else {
    const list = document.createElement("ul");
    for (const line of lines) {
      const item = document.createElement("li");
      item.textContent = line;
      list.append(item);
    }
    section.append(list);
  }
  card.append(section);
}
function dateOnlyLabel(value) {
  if (!value) return "";
  const parts = value.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return value;
  return new Date(parts[0], parts[1] - 1, parts[2], 12).toLocaleDateString([], { dateStyle: "medium" });
}
function renderPatientVisitSummaries(visits) {
  const container = $("#patient-visit-summaries");
  container.replaceChildren();
  $("#patient-visit-count").textContent = visits.length ? String(visits.length) : "";
  if (!visits.length) {
    const empty = document.createElement("p");
    empty.className = "helper";
    empty.textContent = "No clinician visit records are available yet.";
    container.append(empty);
    return;
  }
  for (const visit of visits) {
    const card = document.createElement("article");
    card.className = "patient-visit-card";
    const heading = document.createElement("h3");
    heading.textContent = dateLabel(visit.starts_at) + " · " + (visit.clinician_name || "Clinician") + " · " + (visit.specialty || "");
    card.append(heading);
    const diagnosis = visit.diagnosis && typeof visit.diagnosis === "object" ? visit.diagnosis : {};
    const diagnosisLines = [];
    if (diagnosis.name) diagnosisLines.push(String(diagnosis.name));
    if (diagnosis.icd10_code) diagnosisLines.push("ICD-10: " + diagnosis.icd10_code);
    appendPatientSummarySection(card, "Diagnosis", diagnosisLines, "No diagnosis recorded.");
    const medicationLines = (Array.isArray(visit.medications) ? visit.medications : [])
      .filter((entry) => entry && typeof entry === "object" && entry.name)
      .map((entry) => {
        const details = ["strength", "dose", "route", "frequency", "duration", "quantity", "refills", "instructions"]
          .filter((key) => entry[key]).map((key) => key.replaceAll("_", " ") + ": " + entry[key]);
        return String(entry.name) + (details.length ? " — " + details.join(" · ") : "");
      });
    appendPatientSummarySection(card, "Medications", medicationLines, "No medications recorded.");
    const pharmacyLines = (Array.isArray(visit.pharmacy_orders) ? visit.pharmacy_orders : []).map((order) =>
      [order.pharmacy_name, order.address_line1, order.address_line2, order.city,
        [order.state, order.postal_code].filter(Boolean).join(" ")].filter(Boolean).join(", "));
    appendPatientSummarySection(card, "Pharmacy", pharmacyLines, "No pharmacy details recorded.");
    const testLines = (Array.isArray(visit.test_results) ? visit.test_results : []).map((test) =>
      String(test.test_name || "Test") + (test.result_date ? " · " + dateOnlyLabel(test.result_date) : "") + " — " + String(test.result || ""));
    appendPatientSummarySection(card, "Test results", testLines, "No test results recorded for this visit.");
    container.append(card);
  }
}
function roleLabel(role) {
  return ({
    admin: "Administrator", receptionist: "Receptionist",
    medical_assistant: "Medical Assistant", clinician: "Clinician",
  })[role] || role;
}
function openStaffPasswordReset(staff) {
  const form = $("#staff-password-reset-form");
  form.reset();
  form.elements.staff_id.value = staff.id;
  $("#staff-password-reset-name").textContent = "Set a temporary password for " + staff.display_name + ". Share it privately; the staff member can change it after signing in.";
  $("#staff-password-reset-dialog").showModal();
}
async function renderAdmin() {
  const [staff, events, specialties] = await Promise.all([api("/api/staff"), api("/api/audit"), api("/api/specialties")]);
  const specialtySelect = $("#staff-specialty");
  specialtySelect.replaceChildren(new Option("Choose a specialty", ""), ...specialties.map((specialty) => new Option(specialty, specialty)));
  const staffRows = staff.map((s) => {
    const actions = s.active && s.id !== currentUser.id
      ? [actionButton("Reset password", "button button-small button-quiet", () => openStaffPasswordReset(s))]
      : [];
    return toRow([
      s.display_name, s.username, roleLabel(s.role), s.specialty || "—", s.active ? "Active" : "Inactive",
    ], actions);
  });
  enableTableFiltersAndSorting($("#staff-rows"), staffRows, $("#staff-count"), "staff accounts");
  const auditRows = events.map((event) => {
    const row = toRow([
      dateLabel(event.created_at), event.actor, event.action,
      event.entity_type + (event.entity_id ? " #" + event.entity_id : ""),
    ]);
    row.cells[0].dataset.sortValue = event.created_at;
    return row;
  });
  enableTableFiltersAndSorting($("#audit-rows"), auditRows, $("#audit-count"), "events");
}
function updateStaffSpecialtyField() {
  const needsSpecialty = $("#staff-role").value === "clinician";
  $("#staff-specialty-field").hidden = !needsSpecialty;
  $("#staff-specialty").required = needsSpecialty;
}
$("#staff-role").addEventListener("change", updateStaffSpecialtyField);

const reportUi = {
  receptionist_activity: { select: "#activity-saved-reports", editor: "#activity-report-json", preview: "#activity-report-preview", status: "#activity-report-status", save: "#save-activity-report", load: "#load-activity-report", delete: "#delete-activity-report" },
  triage: { select: "#triage-saved-reports", editor: "#triage-report-json", preview: "#triage-report-preview", status: "#triage-report-status", save: "#save-triage-report", load: "#load-triage-report", delete: "#delete-triage-report" },
  clinician_visit: { select: "#clinician-saved-reports", editor: "#clinician-report-json", preview: "#clinician-report-preview", status: "#clinician-report-status", save: "#save-clinician-report", load: "#load-clinician-report", delete: "#delete-clinician-report" },
};
const agentReportDrafts = {};
const reportMetadata = {};
const loadedSavedReportIds = {};
function reportEscape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}
function reportLabel(value) {
  const knownActions = {
    "appointment.created": "Appointment booked",
    "appointment.rescheduled": "Appointment rescheduled",
    "appointment.cancelled": "Appointment cancelled",
    "appointment.checked_in": "Patient checked in",
    "visit.checkout_completed": "Visit checkout completed",
    "patient.created": "Patient record created",
    "patient.updated": "Patient record updated",
    "patient.specialty_added": "Care area added",
    "visit_note.created": "Visit note created",
  };
  if (knownActions[value]) return knownActions[value];
  return String(value).replaceAll("_", " ").replaceAll(".", " · ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}
function reportDateTime(value) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
function reportEditField(path, label, value) {
  const key = String(path[path.length - 1] ?? "");
  const pathData = reportEscape(JSON.stringify(path));
  const valueText = value === null || value === undefined ? "" : String(value);
  if (key === "occurred_at") {
    const parsed = valueText ? new Date(valueText) : null;
    const local = parsed && !Number.isNaN(parsed.getTime())
      ? new Date(parsed.getTime() - parsed.getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
    return `<label class="report-edit-field"><span>${reportEscape(label)}</span><input data-report-path="${pathData}" data-report-kind="datetime" type="datetime-local" value="${reportEscape(local)}"></label>`;
  }
  if (key === "due_date") return `<label class="report-edit-field"><span>${reportEscape(label)}</span><input data-report-path="${pathData}" data-report-kind="date" type="date" value="${reportEscape(valueText.slice(0, 10))}"></label>`;
  if (typeof value === "boolean" || ["patient_confirmed", "appointment_confirmed"].includes(key)) {
    return `<label class="report-edit-field"><span>${reportEscape(label)}</span><select data-report-path="${pathData}" data-report-kind="boolean"><option value="" ${value === null ? "selected" : ""}>Not recorded</option><option value="true" ${value === true ? "selected" : ""}>Yes</option><option value="false" ${value === false ? "selected" : ""}>No</option></select></label>`;
  }
  const numeric = typeof value === "number" || ["bookings", "reschedules", "cancellations", "checkouts", "other", "systolic_bp", "diastolic_bp", "pulse", "temperature_c", "respiratory_rate", "oxygen_saturation", "weight_kg", "height_cm"].includes(key);
  const inputType = numeric ? "number" : "text";
  const displayValue = key === "action" && valueText.includes(".") ? reportLabel(valueText) : valueText;
  const control = !numeric && (valueText.length > 90 || ["period_summary", "visit_summary", "notes", "instructions", "description"].includes(key))
    ? `<textarea data-report-path="${pathData}" data-report-kind="text" rows="3">${reportEscape(displayValue)}</textarea>`
    : `<input data-report-path="${pathData}" data-report-kind="${numeric ? "number" : "text"}" type="${inputType}" ${numeric ? 'step="any"' : ""} value="${reportEscape(displayValue)}">`;
  return `<label class="report-edit-field"><span>${reportEscape(label)}</span>${control}</label>`;
}
function reportSection(title, content) {
  return `<section class="report-section"><h4>${reportEscape(title)}</h4>${content}</section>`;
}
function reportFields(object, path = []) {
  if (!object || typeof object !== "object" || Array.isArray(object)) return '<p class="report-empty">No fields recorded</p>';
  const fields = Object.entries(object);
  if (!fields.length) return '<p class="report-empty">No fields recorded</p>';
  return `<div class="report-field-grid">${fields.map(([key, value]) => {
    const label = path[0] === "diagnosis" && key === "name" ? "Diagnosis" : reportLabel(key);
    return reportEditField([...path, key], label, value);
  }).join("")}</div>`;
}
function reportList(title, items, path, addItem) {
  if (!Array.isArray(items)) items = [];
  const addButton = addItem === undefined ? "" : `<button class="button button-quiet report-add" type="button" data-report-add="${reportEscape(JSON.stringify(path))}" data-report-add-item="${reportEscape(JSON.stringify(addItem))}">Add item</button>`;
  if (!items.length) return reportSection(title, `<p class="report-empty">None recorded</p>${addButton}`);
  const cards = items.map((item, index) => {
    const itemPath = [...path, index];
    const remove = `<button class="report-remove" type="button" data-report-remove="${reportEscape(JSON.stringify(itemPath))}" aria-label="Remove ${reportEscape(title)} entry">Remove</button>`;
    if (item && typeof item === "object" && !Array.isArray(item)) {
      return `<article class="report-record"><div class="report-record-heading"><h5>${reportEscape(reportLabel(item.action || `${title} entry ${index + 1}`))}</h5>${remove}</div>${reportFields(item, itemPath)}</article>`;
    }
    return `<article class="report-record"><div class="report-record-heading"><h5>${reportEscape(`${title} ${index + 1}`)}</h5>${remove}</div>${reportEditField(itemPath, "Details", item)}</article>`;
  }).join("");
  return reportSection(title, `<div class="report-record-grid">${cards}</div>${addButton}`);
}
function renderAgentReport(type, report, metadata = {}) {
  const target = $(reportUi[type].preview);
  if (!target) return;
  if (!report || typeof report !== "object" || Array.isArray(report)) {
    target.innerHTML = '<p class="report-placeholder">Generate a report to begin.</p>';
    agentReportDrafts[type] = null;
    $(reportUi[type].editor).value = "";
    return;
  }
  agentReportDrafts[type] = JSON.parse(JSON.stringify(report));
  $(reportUi[type].editor).value = JSON.stringify(agentReportDrafts[type]);
  const title = type === "receptionist_activity" ? "Activity report" : type === "triage" ? "Triage report" : "Diagnosis and medication report";
  const eyebrow = type === "receptionist_activity" ? "RECEPTIONIST ACTIVITY" : type === "triage" ? "MEDICAL ASSISTANT TRIAGE" : "CLINICIAN VISIT";
  const metaTime = metadata.generated_at || metadata.created_at;
  const meta = [metadata.created_by && `Prepared by ${metadata.created_by}`, metaTime && reportDateTime(metaTime),
    metadata.updated_at && metadata.updated_at !== metaTime && `Updated ${reportDateTime(metadata.updated_at)}`].filter(Boolean).join(" · ");
  let body = "";
  if (type === "receptionist_activity") {
    const totals = report.activity_totals || {};
    const labels = { bookings: "Bookings", reschedules: "Reschedules", cancellations: "Cancellations", checkouts: "Checkouts", other: "Other actions" };
    const stats = Object.entries(labels).map(([key, label]) => reportEditField(["activity_totals", key], label, totals[key] ?? 0)).join("");
    body = reportSection("Summary", reportEditField(["period_summary"], "Overview", report.period_summary)) + reportSection("Activity at a glance", `<div class="report-stat-grid">${stats}</div>`) + reportList("Notable events", report.notable_events, ["notable_events"], { occurred_at: "", action: "", description: "" }) + reportList("Follow-up actions", report.follow_up_actions, ["follow_up_actions"], "") + reportList("Data gaps", report.data_gaps, ["data_gaps"], "");
  } else if (type === "triage") {
    const vitals = report.vitals || {};
    const confirmations = report.confirmation || {};
    const visitDetails = `<div class="report-field-grid">${reportEditField(["visit_reason"], "Visit reason", report.visit_reason)}${reportEditField(["confirmation", "patient_confirmed"], "Patient confirmed", confirmations.patient_confirmed)}${reportEditField(["confirmation", "appointment_confirmed"], "Appointment confirmed", confirmations.appointment_confirmed)}</div>`;
    body = reportSection("Visit summary", reportEditField(["visit_summary"], "Summary", report.visit_summary)) + reportSection("Visit details", visitDetails) + reportSection("Recorded measurements", reportFields(vitals, ["vitals"])) + reportList("Handoff notes", report.handoff_notes, ["handoff_notes"], "") + reportList("Data gaps", report.data_gaps, ["data_gaps"], "");
  } else {
    const medicationCards = Array.isArray(report.medications) && report.medications.length
      ? `<div class="report-record-grid">${report.medications.map((medication, index) => `<article class="report-record"><div class="report-record-heading"><h5>Medication ${index + 1}</h5>${`<button class="report-remove" type="button" data-report-remove="${reportEscape(JSON.stringify(["medications", index]))}" aria-label="Remove medication entry">Remove</button>`}</div>${reportFields(medication, ["medications", index])}</article>`).join("")}</div>`
      : '<p class="report-empty">No medication entries recorded.</p>';
    body = reportSection("Visit summary", reportEditField(["visit_summary"], "Summary", report.visit_summary)) + reportSection("Diagnosis", reportFields(report.diagnosis, ["diagnosis"])) + reportSection("Medications", medicationCards) + reportList("Pharmacy orders", report.pharmacy_orders, ["pharmacy_orders"], {}) + reportList("Follow-up plan", report.follow_up_items, ["follow_up_items"], { kind: "", summary: "", due_date: null }) + reportList("Data gaps", report.data_gaps, ["data_gaps"], "");
  }
  target.innerHTML = `<article class="report-paper"><header class="report-header"><p class="report-kicker">${eyebrow}</p><h3>${title}</h3>${meta ? `<p class="report-metadata">${reportEscape(meta)}</p>` : ""}</header>${body}</article>`;
  const grid = target.querySelector(".report-stat-grid");
  if (grid) grid.classList.add("report-metric-grid");
}
function setReportPath(target, path, value) {
  let parent = target;
  for (const key of path.slice(0, -1)) parent = parent[key];
  parent[path[path.length - 1]] = value;
}
function reportFieldChanged(type, field) {
  const draft = agentReportDrafts[type];
  if (!draft) return;
  const path = JSON.parse(field.dataset.reportPath);
  const previous = path.reduce((value, key) => value?.[key], draft);
  const kind = field.dataset.reportKind;
  let value = field.value;
  if (kind === "boolean") value = value === "" ? null : value === "true";
  else if (kind === "number") value = value === "" ? null : Number(value);
  else if (kind === "datetime") value = value ? new Date(value).toISOString() : null;
  else if (kind === "date") value = value || null;
  else if (value === "" && (previous === null || ["notes", "icd10_code"].includes(path[path.length - 1]))) value = null;
  setReportPath(draft, path, value);
  $(reportUi[type].editor).value = JSON.stringify(draft);
  updateAgentReportSaveButton(type);
}
function removeReportEntry(type, path) {
  const draft = agentReportDrafts[type];
  if (!draft) return;
  const parentPath = path.slice(0, -1);
  const list = parentPath.reduce((value, key) => value[key], draft);
  list.splice(path[path.length - 1], 1);
  renderAgentReport(type, draft, reportMetadata[type]);
  updateAgentReportSaveButton(type);
}
function addReportEntry(type, path, value) {
  const draft = agentReportDrafts[type];
  if (!draft) return;
  const list = path.reduce((current, key) => current[key], draft);
  list.push(value);
  renderAgentReport(type, draft, reportMetadata[type]);
  updateAgentReportSaveButton(type);
}
async function deleteSavedAgentReport(type) {
  const config = reportUi[type];
  const id = Number($(config.select).value);
  if (!Number.isInteger(id) || id < 1) return;
  const dialog = $("#delete-report-dialog");
  if (!dialog) return;
  const confirmed = await new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "delete"), { once: true });
    dialog.showModal();
  });
  if (!confirmed) return;
  try {
    await api(`/api/reports/${id}`, { method: "DELETE" });
    await refreshSavedAgentReports(type);
    $(config.select).value = "";
    updateReportSelectionButtons(type);
    if (loadedSavedReportIds[type] === id) {
      delete loadedSavedReportIds[type];
      delete activeReportScopes[type];
      delete reportMetadata[type];
      agentReportDrafts[type] = null;
      $(config.editor).value = "";
      $(config.preview).innerHTML = '<p class="report-placeholder">Generate a report to begin.</p>';
      $(config.save).disabled = true;
      $(config.status).textContent = "Saved report deleted, and its loaded contents were cleared.";
    } else {
      $(config.status).textContent = "Saved report deleted.";
    }
  } catch (error) {
    $(config.status).textContent = error.message;
  }
}
function clearAgentReportsForSession() {
  for (const [type, config] of Object.entries(reportUi)) {
    delete activeReportScopes[type];
    delete reportMetadata[type];
    delete loadedSavedReportIds[type];
    agentReportDrafts[type] = null;
    savedAgentReports[type] = [];
    $(config.editor).value = "";
    $(config.preview).innerHTML = '<p class="report-placeholder">Generate a report to begin.</p>';
    $(config.select).replaceChildren(new Option("No saved reports", ""));
    updateReportSelectionButtons(type);
    $(config.save).disabled = true;
    $(config.status).textContent = "";
  }
}
function reportScopeFromForm(type) {
  if (type === "receptionist_activity") return {
    period_start: $("#activity-period-start").value,
    period_end: $("#activity-period-end").value,
  };
  return { appointment_id: Number($(type === "triage" ? "#triage-report-appointment" : "#clinician-report-appointment").value) };
}
function canSaveAgentReport(type) {
  const config = reportUi[type];
  const source = $(config.editor).value.trim();
  if (!source) return false;
  let report;
  try { report = JSON.parse(source); }
  catch { return false; }
  if (!report || typeof report !== "object" || Array.isArray(report)) return false;

  const scope = activeReportScopes[type] || reportScopeFromForm(type);
  if (type === "receptionist_activity") {
    return Boolean(scope.period_start && scope.period_end && scope.period_start <= scope.period_end);
  }
  return Number.isInteger(scope.appointment_id) && scope.appointment_id > 0;
}
function updateAgentReportSaveButton(type) {
  $(reportUi[type].save).disabled = !canSaveAgentReport(type);
}
function reportScopeText(report) {
  return report.report_type === "receptionist_activity"
    ? `${report.period_start} – ${report.period_end}`
    : `Appointment ${report.appointment_id}`;
}
function updateReportSelectionButtons(type) {
  const config = reportUi[type];
  const hasSelection = Boolean($(config.select).value);
  $(config.load).disabled = !hasSelection;
  $(config.delete).disabled = !hasSelection;
}
async function refreshSavedAgentReports(type) {
  const config = reportUi[type];
  const select = $(config.select);
  const previous = select.value;
  const rows = await api("/api/reports?report_type=" + encodeURIComponent(type));
  savedAgentReports[type] = rows;
  select.replaceChildren(new Option(rows.length ? "Choose a saved report" : "No saved reports", ""));
  for (const report of rows) {
    select.append(new Option(`Report #${report.id} · ${reportScopeText(report)} · ${report.created_by || "Unknown creator"} · ${reportDateTime(report.updated_at)}`, String(report.id)));
  }
  if (rows.some((row) => String(row.id) === previous)) select.value = previous;
  updateReportSelectionButtons(type);
}
function refreshReportAppointmentOptions(type, reportAppointments = appointments) {
  const selector = type === "triage" ? "#triage-report-appointment" : "#clinician-report-appointment";
  const select = $(selector);
  const previous = select.value;
  const rows = reportAppointments.filter((item) => type === "triage" ? item.has_rooming : item.has_clinician_visit);
  select.replaceChildren(new Option(type === "triage" ? "Choose a triaged visit" : "Choose a documented visit", ""));
  for (const item of rows) {
    select.append(new Option(`${item.first_name} ${item.last_name} · ${dateLabel(item.starts_at)}`, String(item.id)));
  }
  if (rows.some((row) => String(row.id) === previous)) select.value = previous;
}
async function generateAgentReport(type) {
  const config = reportUi[type];
  const button = $(type === "receptionist_activity" ? "#generate-activity-report" : type === "triage" ? "#generate-triage-report" : "#generate-clinician-report");
  const status = $(config.status);
  button.disabled = true;
  status.textContent = "Generating an editable draft with the local Ollama model…";
  try {
    const scope = reportScopeFromForm(type);
    if (type !== "receptionist_activity" && !scope.appointment_id) throw new Error("Choose a visit first.");
    const result = await api("/api/reports/generate", {
      method: "POST", body: JSON.stringify({ report_type: type, ...scope }),
    });
    activeReportScopes[type] = scope;
    delete loadedSavedReportIds[type];
    $(config.editor).value = JSON.stringify(result.report, null, 2);
    reportMetadata[type] = result.metadata || { created_by: currentUser?.display_name, generated_at: new Date().toISOString() };
    renderAgentReport(type, result.report, reportMetadata[type]);
    updateAgentReportSaveButton(type);
    status.textContent = "Draft ready. Review and edit it, then save when ready.";
  } catch (error) {
    status.textContent = error.message;
    delete activeReportScopes[type];
    updateAgentReportSaveButton(type);
  } finally { button.disabled = false; }
}
async function saveAgentReport(type) {
  const config = reportUi[type];
  const status = $(config.status);
  const report = agentReportDrafts[type];
  if (!report || typeof report !== "object") { status.textContent = "Generate or load a report before saving."; return; }
  if (!activeReportScopes[type]) activeReportScopes[type] = reportScopeFromForm(type);
  const scope = activeReportScopes[type];
  try {
    const saved = await api("/api/reports/save", {
      method: "POST", body: JSON.stringify({
        report_type: type,
        ...scope,
        ...(loadedSavedReportIds[type] ? { report_id: loadedSavedReportIds[type] } : {}),
        report,
      }),
    });
    reportMetadata[type] = { created_by: saved.created_by, created_at: saved.created_at, updated_at: saved.updated_at };
    renderAgentReport(type, report, reportMetadata[type]);
    activeReportScopes[type] = type === "receptionist_activity"
      ? { period_start: saved.period_start, period_end: saved.period_end }
      : { appointment_id: saved.appointment_id };
    status.textContent = `Report #${saved.id} saved. Save again updates this report; generate a new draft to create another report.`;
    await refreshSavedAgentReports(type);
    $(config.select).value = String(saved.id);
    loadedSavedReportIds[type] = saved.id;
    updateReportSelectionButtons(type);
    updateAgentReportSaveButton(type);
  } catch (error) { status.textContent = error.message; }
}
function loadSavedAgentReport(type) {
  const config = reportUi[type];
  const selected = savedAgentReports[type].find((row) => String(row.id) === $(config.select).value);
  if (!selected) {
    $(config.status).textContent = savedAgentReports[type].length
      ? "Choose a saved report to load."
      : "No saved reports yet. Generate a report and save it before loading.";
    return;
  }
  updateReportSelectionButtons(type);
  loadedSavedReportIds[type] = selected.id;
  $(config.editor).value = JSON.stringify(selected.report, null, 2);
  reportMetadata[type] = { created_by: selected.created_by, created_at: selected.created_at, updated_at: selected.updated_at };
  renderAgentReport(type, selected.report, reportMetadata[type]);
  activeReportScopes[type] = type === "receptionist_activity"
    ? { period_start: selected.period_start, period_end: selected.period_end }
    : { appointment_id: selected.appointment_id };
  if (type === "receptionist_activity") {
    $("#activity-period-start").value = selected.period_start;
    $("#activity-period-end").value = selected.period_end;
  } else {
    $(type === "triage" ? "#triage-report-appointment" : "#clinician-report-appointment").value = String(selected.appointment_id);
  }
  updateAgentReportSaveButton(type);
  $(config.status).textContent = "Saved report loaded. Edit it and save to update the same report.";
}
function setDefaultActivityRange() {
  if ($("#activity-period-start").value && $("#activity-period-end").value) return;
  const end = new Date();
  const start = new Date(end);
  start.setDate(start.getDate() - 6);
  $("#activity-period-start").value = localDateString(start);
  $("#activity-period-end").value = localDateString(end);
}
$("#generate-activity-report").addEventListener("click", () => generateAgentReport("receptionist_activity"));
$("#generate-triage-report").addEventListener("click", () => generateAgentReport("triage"));
$("#generate-clinician-report").addEventListener("click", () => generateAgentReport("clinician_visit"));
$("#save-activity-report").addEventListener("click", () => saveAgentReport("receptionist_activity"));
$("#save-triage-report").addEventListener("click", () => saveAgentReport("triage"));
$("#save-clinician-report").addEventListener("click", () => saveAgentReport("clinician_visit"));
$("#load-activity-report").addEventListener("click", () => loadSavedAgentReport("receptionist_activity"));
$("#load-triage-report").addEventListener("click", () => loadSavedAgentReport("triage"));
$("#load-clinician-report").addEventListener("click", () => loadSavedAgentReport("clinician_visit"));
for (const selector of ["#activity-period-start", "#activity-period-end"]) {
  $(selector).addEventListener("change", () => {
    delete activeReportScopes.receptionist_activity;
    delete loadedSavedReportIds.receptionist_activity;
    updateAgentReportSaveButton("receptionist_activity");
  });
}
$("#triage-report-appointment").addEventListener("change", () => {
  delete activeReportScopes.triage;
  delete loadedSavedReportIds.triage;
  updateAgentReportSaveButton("triage");
});
$("#clinician-report-appointment").addEventListener("change", () => {
  delete activeReportScopes.clinician_visit;
  delete loadedSavedReportIds.clinician_visit;
  updateAgentReportSaveButton("clinician_visit");
});
for (const [type, config] of Object.entries(reportUi)) {
  $(config.select).addEventListener("change", () => updateReportSelectionButtons(type));
  $(config.preview).addEventListener("input", (event) => {
    const field = event.target.closest("[data-report-path]");
    if (field) reportFieldChanged(type, field);
  });
  $(config.preview).addEventListener("change", (event) => {
    const field = event.target.closest("[data-report-path]");
    if (field) reportFieldChanged(type, field);
  });
  $(config.preview).addEventListener("click", (event) => {
    const remove = event.target.closest("[data-report-remove]");
    if (remove) removeReportEntry(type, JSON.parse(remove.dataset.reportRemove));
    const add = event.target.closest("[data-report-add]");
    if (add) addReportEntry(type, JSON.parse(add.dataset.reportAdd), JSON.parse(add.dataset.reportAddItem));
  });
  $(config.delete).addEventListener("click", () => deleteSavedAgentReport(type));
}

async function showWorkflowDiagram() {
  const button = $("#workflow-toggle");
  const panel = $("#workflow-panel");
  const opening = panel.hidden;
  panel.hidden = !opening;
  button.setAttribute("aria-expanded", String(opening));
  button.textContent = opening ? "Hide workflow" : "Show workflow";
  if (!opening || workflowDiagramLoaded) return;
  const status = $("#workflow-status");
  status.textContent = "Loading workflow…";
  try {
    const response = await fetch("/workflow.mmd", { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load the workflow diagram (HTTP " + response.status + ").");
    if (!window.mermaid) throw new Error("The Mermaid renderer did not load.");
    window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral" });
    const diagram = await response.text();
    const { svg } = await window.mermaid.render("clinic-workflow-" + Date.now(), diagram);
    const parsedSvg = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
    const diagramSvg = document.importNode(parsedSvg, true);
    diagramSvg.classList.add("clinic-workflow-svg");
    $("#workflow-mermaid").replaceChildren(diagramSvg);
    workflowDiagramLoaded = true;
    status.textContent = "Workflow generated from the LangGraph process graph.";
  } catch (error) { status.textContent = error.message; }
}
$("#workflow-toggle").addEventListener("click", showWorkflowDiagram);

async function refresh() {
  if (currentUser.role === "medical_assistant") {
    const [queue, reportAppointments] = await Promise.all([
      api("/api/triage/appointments"),
      api("/api/reports/appointments?report_type=triage"),
    ]);
    appointments = queue;
    renderTriageAppointments();
    refreshReportAppointmentOptions("triage", reportAppointments);
    await refreshSavedAgentReports("triage");
  } else if (currentUser.role === "receptionist" || currentUser.role === "clinician") {
    [patients, appointments] = await Promise.all([api("/api/patients"), api("/api/appointments")]);
    renderPatients();
    if (currentUser.role === "receptionist") {
      await refreshStaffClinicians(true);
    }
    renderAppointments();
    refreshAiAppointmentOptions();
    if (currentUser.role === "receptionist") {
      setDefaultActivityRange();
      await refreshSavedAgentReports("receptionist_activity");
    } else {
      refreshReportAppointmentOptions("clinician_visit");
      await refreshSavedAgentReports("clinician_visit");
    }
  } else if (currentUser.role === "admin") {
    await renderAdmin();
  } else if (currentUser.role === "patient") {
    await refreshPatientWorkspace();
  }
}
function enterWorkspace(user) {
  currentUser = user;
  $("#login-panel").hidden = true;
  $("#workspace").hidden = false;
  $("#signed-in").hidden = false;
  $("#user-label").textContent = user.display_name;
  $("#welcome-title").textContent = "Hello, " + user.display_name.split(" ")[0];
  $("#role-chip").textContent = roleLabel(user.role);
  $("#role-chip").className = "role-chip role-" + user.role;
  for (const view of document.querySelectorAll(".role-view")) view.hidden = true;
  const view = user.role === "admin" ? "#admin-view" : user.role === "clinician" ? "#clinician-view" :
    user.role === "medical_assistant" ? "#triage-view" :
      user.role === "patient" ? "#patient-view" : "#receptionist-view";
  $(view).hidden = false;
  $("#ai-assistant").hidden = user.role === "patient" || user.role === "medical_assistant";
  for (const block of document.querySelectorAll("[data-ai-role]")) {
    block.hidden = !block.dataset.aiRole.split(",").includes(user.role);
  }
  if (user.role === "patient") refreshPatientChatStatus();
  else if (user.role !== "medical_assistant") refreshAiStatus();
  if (user.role === "receptionist") setInitialAppointmentDate().catch((error) => showNotice(error.message, true));
  refresh().catch((error) => showNotice(error.message, true));
}
$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showNotice("");
  if (!$("#username").value) { showNotice("Choose an account for your role.", true); return; }
  try {
    const user = await api("/api/login", { method: "POST", body: JSON.stringify({
      username: $("#username").value, password: $("#password").value,
    }) });
    enterWorkspace(user.user);
  } catch (error) { showNotice(error.message, true); }
});
$("#ai-message-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  await runAi("/api/ai/message", values, $("#ai-message-output"), event.currentTarget.querySelector("button[type=submit]"));
});
$("#ai-operations-button").addEventListener("click", async (event) => {
  const result = await runAi("/api/ai/operations", {}, $("#ai-operations-output"), event.currentTarget);
});
$("#ai-summary-button").addEventListener("click", async (event) => {
  await runAi("/api/ai/visit-summary", { appointment_id: $("#ai-clinician-appointment").value }, $("#ai-clinician-output"), event.currentTarget);
});
$("#ai-referral-button").addEventListener("click", async (event) => {
  await runAi("/api/ai/referral", { appointment_id: $("#ai-clinician-appointment").value }, $("#ai-clinician-output"), event.currentTarget);
});
$("#ai-structure-note-button").addEventListener("click", async (event) => {
  const diagnosis = diagnosisTemplateValue();
  const medications = [...$("#medication-entries").querySelectorAll(".medication-entry")].map(readMedicationEntry);
  if (!Object.values(diagnosis).some(Boolean) && !medications.some((entry) => Object.values(entry).some(Boolean))) {
    $("#ai-structure-note-output").textContent = "Enter clinician-provided diagnosis or medication details first."; return;
  }
  const result = await runAi("/api/ai/structure-note", {
    appointment_id: $("#visit-form").elements.appointment_id.value,
    text: JSON.stringify({ diagnosis, medications }),
  }, $("#ai-structure-note-output"), event.currentTarget);
  if (result) {
    if (typeof result.diagnosis === "string") {
      if (result.diagnosis.trim()) $("#visit-diagnosis-name").value = result.diagnosis;
    } else if (result.diagnosis && typeof result.diagnosis === "object") {
      for (const [field, selector] of Object.entries(diagnosisFieldIds)) {
        const suggestion = result.diagnosis[field];
        if (suggestion != null && String(suggestion).trim()) $(selector).value = String(suggestion);
      }
    }
    if (Array.isArray(result.medications)) {
      const suggestions = result.medications.filter((entry) =>
        entry && Object.values(entry).some((value) => value != null && String(value).trim()));
      if (suggestions.length) setMedicationEntries(suggestions);
    }
    clinicianVisitSaved = false;
    $("#visit-save-status").textContent = "Ollama filled the form. Save the clinician visit before sending medication orders.";
    refreshMedicationOrderButtons();
    const organizedDiagnosis = diagnosisTemplateValue();
    const organizedMedications = [...$("#medication-entries").querySelectorAll(".medication-entry")].map(readMedicationEntry);
    const lines = ["Ollama organized the entered details. Review these fields before saving.", "", "Diagnosis"];
    const diagnosisLabels = { name: "Diagnosis", icd10_code: "ICD-10 code", notes: "Notes" };
    const diagnosisLines = Object.entries(diagnosisLabels)
      .filter(([field]) => organizedDiagnosis[field])
      .map(([field, label]) => `${label}: ${organizedDiagnosis[field]}`);
    lines.push(...(diagnosisLines.length ? diagnosisLines : ["No diagnosis details entered."]));
    lines.push("", "Medications");
    const medicationLabels = {
      name: "Name", strength: "Strength", dose: "Dose", route: "Route", frequency: "Frequency",
      duration: "Duration", quantity: "Quantity", refills: "Refills", instructions: "Instructions",
    };
    const filledMedications = organizedMedications.filter((entry) => Object.values(entry).some(Boolean));
    if (!filledMedications.length) lines.push("No medication details entered.");
    filledMedications.forEach((entry, index) => {
      lines.push("", `Medication ${index + 1}`);
      for (const [field, label] of Object.entries(medicationLabels)) {
        if (entry[field]) lines.push(`${label}: ${entry[field]}`);
      }
    });
    $("#ai-structure-note-output").textContent = lines.join("\n");
  }
});
$("#ai-search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  await runAi("/api/ai/workflow-search", values, $("#ai-search-output"), event.currentTarget.querySelector("button[type=submit]"));
});
$("#patient-login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  try {
    const result = await api("/api/patient/login", { method: "POST", body: JSON.stringify(values) });
    enterWorkspace(result.user);
  } catch (error) { showNotice(error.message, true); }
});
$("#show-patient-reset").addEventListener("click", () => {
  $("#patient-login-form").hidden = true;
  $("#patient-signup-form").hidden = true;
  $("#patient-reset-request-form").hidden = false;
  $("#patient-reset-complete-form").hidden = true;
  $("#patient-reset-request-email").value = $("#patient-login-email").value;
});
$("#show-patient-login-from-reset-request").addEventListener("click", () => {
  $("#patient-reset-request-form").hidden = true;
  $("#patient-login-form").hidden = false;
});
$("#show-patient-login-from-reset-complete").addEventListener("click", () => {
  $("#patient-reset-complete-form").hidden = true;
  $("#patient-login-form").hidden = false;
});
$("#patient-reset-request-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const email = $("#patient-reset-request-email").value;
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api("/api/patient/password/reset/request", {
      method: "POST", body: JSON.stringify({ email }),
    });
    $("#patient-reset-complete-email").value = email;
    $("#patient-reset-help").textContent = result.message;
    form.hidden = true;
    $("#patient-reset-complete-form").hidden = false;
  } catch (error) { showNotice(error.message, true); }
  finally { submit.disabled = false; }
});
$("#patient-reset-complete-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api("/api/patient/password/reset/complete", {
      method: "POST", body: JSON.stringify(values),
    });
    form.reset();
    form.hidden = true;
    $("#patient-login-form").hidden = false;
    $("#patient-login-email").value = values.email;
    $("#patient-login-password").value = "";
    showNotice(result.message);
  } catch (error) { showNotice(error.message, true); }
  finally { submit.disabled = false; }
});
$("#show-patient-signup").addEventListener("click", () => {
  $("#patient-login-form").hidden = true;
  $("#patient-signup-form").hidden = false;
  $("#patient-signup-help").hidden = true;
});
$("#show-patient-login-from-signup").addEventListener("click", () => {
  $("#patient-login-form").hidden = false;
  $("#patient-signup-form").hidden = true;
});
$("#patient-signup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  const submitButton = form.querySelector("button[type=submit]");
  const help = $("#patient-signup-help");
  submitButton.disabled = true;
  submitButton.textContent = "Submitting…";
  help.textContent = "Submitting account request…";
  help.hidden = false;
  showNotice("");
  try {
    const result = await api("/api/patient/signup", { method: "POST", body: JSON.stringify(values) });
    $("#patient-login-email").value = values.email;
    $("#patient-login-password").value = values.password;
    $("#patient-signup-form").hidden = true;
    try {
      const login = await api("/api/patient/login", {
        method: "POST", body: JSON.stringify({ email: values.email, password: values.password }),
      });
      help.textContent = "Your patient portal account is ready.";
      enterWorkspace(login.user);
    } catch {
      help.textContent = result.message + " If you already have a portal account, use Forgot my password if needed.";
      $("#patient-login-form").hidden = false;
    }
  } catch (error) {
    help.textContent = error.message;
    showNotice(error.message, true);
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Register patient account";
  }
});
async function loadLoginOptions() {
  const status = $("#login-options-status");
  const selectors = {
    receptionist: $("#login-receptionist"),
    medical_assistant: $("#login-medical-assistant"),
    clinician: $("#login-clinician"),
    admin: $("#login-admin"),
  };
  let accounts = [];
  for (const select of Object.values(selectors)) {
    select.addEventListener("change", () => {
      for (const other of Object.values(selectors)) if (other !== select) other.value = "";
      $("#username").value = select.value;
      const account = accounts.find((item) => item.username === select.value);
      $("#password").value = account?.uses_sample_password ? "demo-only-change-me" : "";
    });
  }
  try {
    accounts = await api("/api/login-options");
    const labels = {
      receptionist: "Select a receptionist",
      medical_assistant: "Select a medical assistant",
      clinician: "Select a clinician",
      admin: "Select an administrator",
    };
    for (const [role, select] of Object.entries(selectors)) {
      select.replaceChildren(new Option(labels[role], ""));
      const matches = accounts.filter((account) => account.role === role);
      for (const account of matches) {
        const suffix = role === "clinician" && account.specialty ? " · " + account.specialty : "";
        select.append(new Option(account.display_name + suffix, account.username));
      }
      select.disabled = matches.length === 0;
    }
    status.textContent = "Select your account. If the password field is empty, enter the password you were given.";
  } catch {
    status.textContent = "Staff accounts could not load. Refresh the page and try again.";
  }
}
loadLoginOptions();
$("#change-password-open").addEventListener("click", () => {
  $("#change-password-form").reset();
  $("#change-password-dialog").showModal();
});
$("#change-password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  const endpoint = currentUser?.role === "patient"
    ? "/api/patient/password/change" : "/api/password/change";
  const submit = event.currentTarget.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api(endpoint, { method: "POST", body: JSON.stringify(values) });
    $("#change-password-dialog").close();
    event.currentTarget.reset();
    showNotice(result.message || "Password updated.");
  } catch (error) { showNotice(error.message, true); }
  finally { submit.disabled = false; }
});
$("#logout").addEventListener("click", async () => {
  const endpoint = currentUser?.role === "patient" ? "/api/patient/logout" : "/api/logout";
  try { await api(endpoint, { method: "POST", body: "{}" }); } catch {}
  clearAgentReportsForSession();
  currentUser = null;
  $("#workspace").hidden = true;
  $("#signed-in").hidden = true;
  $("#login-panel").hidden = false;
  $("#login-form").reset();
  $("#patient-login-form").reset();
  $("#patient-login-form").hidden = false;
  $("#patient-signup-form").hidden = true;
  $("#patient-signup-help").hidden = true;
  showNotice("You have signed out.");
});
$("#patient-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  const submitButton = form.querySelector("button[type=submit]");
  submitButton.disabled = true;
  try {
    const result = await api("/api/patients", { method: "POST", body: JSON.stringify(values) });
    form.reset();
    await refresh();
    if (result.created) showNotice("Patient registered.");
    else if (result.specialty_added) showNotice("This patient already exists. Added " + values.care_specialty + " to their Book a visit choices.");
    else showNotice("This patient already exists with that area of care. No duplicate was created.");
  } catch (error) { showNotice(error.message, true); }
  finally { submitButton.disabled = false; }
});
$("#patient-edit-cancel").addEventListener("click", () => $("#patient-edit-dialog").close());
$("#patient-edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  values.care_specialties = selectedPatientEditAreas();
  try {
    await api("/api/patients/" + encodeURIComponent(values.patient_id) + "/update", {
      method: "POST", body: JSON.stringify(values),
    });
    $("#patient-edit-dialog").close();
    await refresh();
    showNotice("Patient details and care areas updated.");
  } catch (error) { showNotice(error.message, true); }
});
$("#clinician").addEventListener("change", refreshAvailability);
$("#appointment-date").addEventListener("change", refreshAvailability);
$("#appointment-patient-search").addEventListener("input", () => {
  const previousChoice = patientOptionKey();
  fillPatientSelect();
  if (patientOptionKey() !== previousChoice) refreshStaffClinicians(true).catch((error) => showNotice(error.message, true));
});
$("#appointment-patient").addEventListener("change", () => refreshStaffClinicians(true));
$("#appointment-care-specialty").addEventListener("change", () => refreshStaffClinicians());
$("#appointment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  try {
    const result = await api("/api/appointments", { method: "POST", body: JSON.stringify(values) });
    form.reset();
    $("#appointment-reason").value = "";
    await setInitialAppointmentDate();
    await refresh();
    if (result.confirmation_status === "sent") showNotice("Appointment booked. Confirmation email sent.");
    else if (result.confirmation_status === "failed") showNotice("Appointment booked, but the confirmation email failed. Check SMTP settings.", true);
    else showNotice("Appointment booked. No confirmation email was sent because SMTP is not configured.");
  } catch (error) { showNotice(error.message, true); }
});
$("#reschedule-date").addEventListener("change", refreshRescheduleAvailability);
$("#reschedule-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const appointmentId = form.elements.appointment_id.value;
  const startsAt = $("#reschedule-slots").value;
  const submit = form.querySelector("button[type=submit]");
  submit.disabled = true;
  try {
    const result = await api("/api/appointments/" + encodeURIComponent(appointmentId) + "/reschedule", {
      method: "POST", body: JSON.stringify({ starts_at: startsAt }),
    });
    $("#reschedule-dialog").close();
    await refresh();
    if (result.confirmation_status === "sent") {
      showNotice("Appointment rescheduled. The previous time is available again, and confirmation email was sent.");
    } else if (result.confirmation_status === "failed") {
      showNotice("Appointment rescheduled and the previous time is available again, but confirmation email failed.", true);
    } else {
      showNotice("Appointment rescheduled. The previous time is available again; no confirmation email was sent.");
    }
  } catch (error) {
    await refreshRescheduleAvailability();
    const note = $("#reschedule-availability-note");
    note.textContent = error.message;
    note.classList.add("notice-error");
  } finally {
    if ($("#reschedule-dialog").open) {
      submit.disabled = $("#reschedule-slots").disabled || $("#reschedule-slots").options.length <= 1;
    }
  }
});
$("#rooming-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  values.patient_confirmed = $("#rooming-patient-confirmed").checked;
  values.appointment_confirmed = $("#rooming-appointment-confirmed").checked;
  try {
    await api("/api/appointments/" + values.appointment_id + "/triage", { method: "POST", body: JSON.stringify(values) });
    $("#rooming-dialog").close();
    await refresh();
    showNotice("Triage saved and patient checked in.");
  } catch (error) { showNotice(error.message, true); }
});
$("#visit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = { appointment_id: form.elements.appointment_id.value };
  values.history_reviewed = $("#visit-history-reviewed").checked;
  values.diagnosis = diagnosisTemplateValue();
  values.medications = [...$("#medication-entries").querySelectorAll(".medication-entry")]
    .map(readMedicationEntry)
    .filter((entry) => Object.values(entry).some((value) => value !== null && value !== ""));
  values.test_results = [...$("#test-result-entries").querySelectorAll(".test-result-entry")]
    .map(readTestResultEntry)
    .filter((entry) => Object.values(entry).some((value) => value !== null && value !== ""));
  const saveButton = $("#save-clinician-visit");
  saveButton.disabled = true;
  $("#visit-save-status").textContent = "Saving clinician visit…";
  try {
    await api("/api/appointments/" + values.appointment_id + "/visit", { method: "POST", body: JSON.stringify(values) });
    clinicianVisitSaved = true;
    let reportOptionsRefreshed = true;
    try {
      const reportAppointments = await api("/api/reports/appointments?report_type=clinician_visit");
      refreshReportAppointmentOptions("clinician_visit", reportAppointments);
      const reportSelect = $("#clinician-report-appointment");
      if (reportAppointments.some((item) => String(item.id) === String(values.appointment_id))) {
        reportSelect.value = String(values.appointment_id);
        reportSelect.dispatchEvent(new Event("change"));
      }
    } catch {
      reportOptionsRefreshed = false;
    }
    $("#visit-save-status").textContent = reportOptionsRefreshed
      ? "Clinician visit saved. It is selected in the report list; generate a report when ready."
      : "Clinician visit saved, but the report list could not refresh. Reload the workspace to update it.";
    showNotice("Clinician visit saved. Pharmacy orders are available below the save button.");
  } catch (error) {
    $("#visit-save-status").textContent = error.message;
    showNotice(error.message, true);
  } finally {
    refreshMedicationOrderButtons();
  }
});
const pharmacyRequiredFields = ["#pharmacy-name", "#pharmacy-address1", "#pharmacy-city", "#pharmacy-state", "#pharmacy-zip"];
function refreshMedicationOrderButtons() {
  const loadingHistory = $("#visit-history-reviewed").disabled;
  const pharmacyComplete = pharmacyRequiredFields.every((selector) => $(selector).value.trim());
  const rows = [...$("#medication-entries").querySelectorAll(".medication-entry")];
  const entries = rows.map(readMedicationEntry);
  const hasDiagnosis = Boolean(diagnosisTemplateValue().name);
  const medicationsComplete = entries.every((entry) =>
    !Object.values(entry).some(Boolean) || medicationEntryComplete(entry));
  const testRows = [...$("#test-result-entries").querySelectorAll(".test-result-entry")];
  const testEntries = testRows.map(readTestResultEntry);
  const testResultsComplete = testEntries.every((entry) =>
    !Object.values(entry).some(Boolean) || Boolean(entry.test_name && entry.result));
  const saveButton = $("#save-clinician-visit");
  saveButton.disabled = Boolean(loadingHistory || !$("#visit-history-reviewed").checked || !hasDiagnosis || !medicationsComplete || !testResultsComplete);
  const unsentMedications = rows.filter((row) => readMedicationEntry(row).name && row.dataset.orderSaved !== "true");
  $("#send-medication-order").disabled = Boolean(loadingHistory || !clinicianVisitSaved || saveButton.disabled || !pharmacyComplete || !unsentMedications.length);
  $("#close-clinician-visit").disabled = Boolean(loadingHistory || !clinicianVisitSaved || saveButton.disabled || !pharmacyComplete);
  const allEntriesComplete = rows.length > 0 && rows.every((row) =>
    medicationEntryComplete(readMedicationEntry(row)));
  $("#add-medication-entry").disabled = Boolean(loadingHistory || rows.length >= 20 || !allEntriesComplete);
  $("#add-test-result").disabled = Boolean(loadingHistory || testRows.length >= 20 ||
    testEntries.some((entry) => Object.values(entry).some(Boolean) && !(entry.test_name && entry.result)));
}
$("#add-medication-entry").addEventListener("click", () => {
  const rows = [...$("#medication-entries").querySelectorAll(".medication-entry")];
  if (rows.length >= 20) {
    showNotice("A visit can include up to 20 medication entries.", true);
    return;
  }
  if (!rows.length || !rows.every((row) => medicationEntryComplete(readMedicationEntry(row)))) return;
  addMedicationEntry();
});
$("#add-test-result").addEventListener("click", () => {
  const rows = [...$("#test-result-entries").querySelectorAll(".test-result-entry")];
  if (rows.length >= 20 || rows.some((row) => {
    const entry = readTestResultEntry(row);
    return Object.values(entry).some(Boolean) && !(entry.test_name && entry.result);
  })) return;
  addTestResultEntry();
});
function markClinicianVisitChanged(row = null) {
  if (row) delete row.dataset.orderSaved;
  clinicianVisitSaved = false;
  $("#visit-save-status").textContent = "Save the clinician visit before sending medication orders.";
  refreshMedicationOrderButtons();
}
$("#visit-history-reviewed").addEventListener("change", refreshMedicationOrderButtons);
for (const selector of Object.values(diagnosisFieldIds)) {
  $(selector).addEventListener("input", () => markClinicianVisitChanged());
}
$("#medication-entries").addEventListener("input", (event) =>
  markClinicianVisitChanged(event.target.closest(".medication-entry")));
$("#medication-entries").addEventListener("change", (event) =>
  markClinicianVisitChanged(event.target.closest(".medication-entry")));
$("#test-result-entries").addEventListener("input", () => markClinicianVisitChanged());
$("#test-result-entries").addEventListener("change", () => markClinicianVisitChanged());
$("#test-result-entries").addEventListener("click", (event) => {
  const removeButton = event.target.closest("[data-remove-test-result]");
  if (!removeButton) return;
  removeButton.closest(".test-result-entry").remove();
  if (!$("#test-result-entries").querySelector(".test-result-entry")) setTestResultEntries([]);
  markClinicianVisitChanged();
});
$("#medication-entries").addEventListener("click", (event) => {
  const removeButton = event.target.closest("[data-remove-medication]");
  if (removeButton) {
    removeButton.closest(".medication-entry").remove();
    if (!$("#medication-entries").querySelector(".medication-entry")) setMedicationEntries([]);
    markClinicianVisitChanged();
  }
});
$("#send-medication-order").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  if (button.disabled) return;
  const form = $("#visit-form");
  const values = Object.fromEntries(new FormData(form));
  values.appointment_id = form.elements.appointment_id.value;
  values.diagnosis = diagnosisTemplateValue().name || "";
  const rows = [...$("#medication-entries").querySelectorAll(".medication-entry")]
    .filter((row) => readMedicationEntry(row).name && row.dataset.orderSaved !== "true");
  button.disabled = true;
  let saved = 0;
  try {
    for (const row of rows) {
      values.medication = readMedicationEntry(row);
      const order = await api("/api/appointments/" + values.appointment_id + "/medication-orders", {
        method: "POST", body: JSON.stringify(values),
      });
      const item = document.createElement("li");
      item.textContent = dateLabel(order.created_at) + " · " + order.medication + " · " +
        order.pharmacy_name + ", " + order.city + ", " + order.state + " " + order.postal_code;
      $("#visit-medication-orders").prepend(item);
      row.dataset.orderSaved = "true";
      saved += 1;
    }
    showNotice(`${saved} medication order${saved === 1 ? "" : "s"} saved in the app; none were transmitted to the pharmacy.`);
  } catch (error) {
    showNotice(saved ? `${saved} medication order${saved === 1 ? "" : "s"} saved. ${error.message}` : error.message, true);
  } finally {
    refreshMedicationOrderButtons();
  }
});
for (const selector of pharmacyRequiredFields) {
  $(selector).addEventListener(selector === "#pharmacy-state" ? "change" : "input", refreshMedicationOrderButtons);
}
$("#close-clinician-visit").addEventListener("click", () => {
  if ($("#close-clinician-visit").disabled) return;
  const unsent = [...$("#medication-entries").querySelectorAll(".medication-entry")]
    .some((row) => readMedicationEntry(row).name && row.dataset.orderSaved !== "true");
  if (unsent) {
    showNotice("Click Send to save the medication orders before closing this visit.", true);
    $("#send-medication-order").focus();
    return;
  }
  $("#visit-dialog").close();
  showNotice("Clinician visit work saved.");
});
$("#plan-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  const appointmentId = $("#plan-appointment-id").value;
  try {
    await api("/api/appointments/" + appointmentId + "/plan", { method: "POST", body: JSON.stringify(values) });
    form.reset();
    await loadPlanItems(appointmentId);
    showNotice("Follow-up item added.");
  } catch (error) { showNotice(error.message, true); }
});
$("#checkout-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  try {
    await api("/api/appointments/" + values.appointment_id + "/checkout", { method: "POST", body: JSON.stringify(values) });
    $("#checkout-dialog").close();
    await refresh();
    showNotice("Visit completed and checkout instructions saved.");
  } catch (error) { showNotice(error.message, true); }
});
for (const button of document.querySelectorAll("[data-close-dialog]")) {
  button.addEventListener("click", () => $("#" + button.dataset.closeDialog).close());
}
$("#patient-clinician").addEventListener("change", refreshPatientAvailability);
$("#patient-appointment-date").addEventListener("change", refreshPatientAvailability);
$("#patient-booking-specialty").addEventListener("change", async () => {
  try {
    await api("/api/patient/care-specialty", { method: "POST", body: JSON.stringify({
      care_specialty: $("#patient-booking-specialty").value,
    }) });
    await refreshPatientWorkspace();
  } catch (error) { showNotice(error.message, true); }
});
$("#patient-appointment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  try {
    const result = await api("/api/patient/appointments", { method: "POST", body: JSON.stringify(values) });
    await refreshPatientWorkspace();
    $("#patient-appointment-reason").value = "";
    if (result.confirmation_status === "sent") showNotice("Appointment booked. Confirmation email sent.");
    else if (result.confirmation_status === "failed") showNotice("Appointment booked, but the confirmation email failed. Contact the clinic.", true);
    else showNotice("Appointment booked. Email delivery is not configured.");
  } catch (error) { showNotice(error.message, true); }
});
$("#staff-password-reset-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  const staffId = values.staff_id;
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api("/api/staff/" + staffId + "/password/reset", {
      method: "POST", body: JSON.stringify(values),
    });
    $("#staff-password-reset-dialog").close();
    form.reset();
    await renderAdmin();
    showNotice(result.message);
  } catch (error) { showNotice(error.message, true); }
  finally { submit.disabled = false; }
});
$("#staff-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  try {
    await api("/api/staff", { method: "POST", body: JSON.stringify(values) });
    form.reset();
    updateStaffSpecialtyField();
    await renderAdmin();
    showNotice("Staff account created.");
  } catch (error) { showNotice(error.message, true); }
});
initializeBookingDatePickers();
(async () => {
  try { await loadSpecialties(); } catch (error) { showNotice(error.message, true); }
  try {
    const result = await api("/api/me");
    if (result.user) return enterWorkspace(result.user);
  } catch {}
  try {
    const profile = await api("/api/patient/me");
    enterWorkspace({ ...profile, role: "patient", display_name: profile.first_name + " " + profile.last_name });
  } catch {}
})();
