const $ = (selector) => document.querySelector(selector);
const notice = $("#notice");
let currentUser = null;
let patients = [];
let appointments = [];
let clinicians = [];
let specialties = [];
let patientProfile = null;
let visitHistoryRequest = 0;
let patientChatBusy = false;
const patientFaqQuestions = [
  "How do I book an appointment?",
  "Which specialties can I book?",
  "How do I choose a doctor?",
  "Why can’t I see an available appointment time?",
  "How do I reschedule my appointment?",
  "Can I cancel an appointment in the portal?",
  "How do I create a patient portal account?",
  "What if I did not receive my verification code?",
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
  const pending = appendPatientChatMessage("assistant", "Checking the portal FAQ with Ollama…", "is-pending");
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
    status.textContent = !result.available ? "Ollama is offline" : !result.model_ready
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
  fillSpecialtySelect($("#portal-link-specialty"));
  fillSpecialtySelect($("#patient-care-specialty"));
  fillSpecialtySelect($("#appointment-care-specialty"));
  fillSpecialtySelect($("#patient-booking-specialty"));
}
function localDateString(date) {
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
}
function setInitialAppointmentDate(dateInput = $("#appointment-date")) {
  const today = new Date();
  dateInput.min = localDateString(today);
  const next = new Date(today);
  next.setDate(next.getDate() + 1);
  while (next.getDay() === 0 || next.getDay() === 6) next.setDate(next.getDate() + 1);
  dateInput.value = localDateString(next);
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
    const row = toRow([
      p.first_name + " " + p.last_name, p.date_of_birth,
      (p.care_specialties || [p.care_specialty]).join(", "), p.phone, p.email,
    ], [actionButton("Edit", "button button-small button-quiet", () => openPatientEditor(p))]);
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
  return [
    rooming.systolic_bp != null || rooming.diastolic_bp != null
      ? "BP " + (rooming.systolic_bp ?? "—") + "/" + (rooming.diastolic_bp ?? "—") : "",
    rooming.pulse != null ? "Pulse " + rooming.pulse : "",
    rooming.temperature_c != null ? "Temp " + rooming.temperature_c + " °C" : "",
    rooming.respiratory_rate != null ? "Respiratory rate " + rooming.respiratory_rate : "",
    rooming.oxygen_saturation != null ? "O₂ " + rooming.oxygen_saturation + "%" : "",
    rooming.weight_kg != null ? "Weight " + rooming.weight_kg + " kg" : "",
  ].filter(Boolean).join(" · ") || "No vitals recorded";
}
function openRoomingDialog(appointment) {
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
async function openVisitDialog(appointment) {
  const form = $("#visit-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  const requestId = ++visitHistoryRequest;
  const visitInputs = [$("#visit-history-reviewed"), $("#visit-assessment"), $("#visit-note-text"),
    form.querySelector('[type="submit"]')];
  visitInputs.forEach((input) => { input.disabled = true; });
  $("#visit-history-patient").textContent = "Loading patient history…";
  renderHistoryList("#visit-history-notes", [], () => "", "Loading…");
  renderHistoryList("#visit-history-appointments", [], () => "", "Loading…");
  renderHistoryList("#visit-history-rooming", [], () => "", "Loading…");
  $("#visit-current-rooming").textContent = "Loading current rooming…";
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
      "No prior rooming records.");
    const currentRooming = history.current_rooming;
    $("#visit-current-rooming").textContent = currentRooming
      ? currentRooming.visit_reason + " · " + formatVitals(currentRooming)
      : "Rooming has not been recorded for this visit.";
    if (history.clinician_visit) {
      $("#visit-history-reviewed").checked = Boolean(history.clinician_visit.history_reviewed);
      $("#visit-assessment").value = history.clinician_visit.assessment;
      $("#visit-note-text").value = history.clinician_visit.note_text;
    }
    showNotice("");
  } catch (error) {
    if (requestId === visitHistoryRequest) showNotice(error.message, true);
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
function openRescheduleDialog(appointment) {
  const form = $("#reschedule-form");
  form.reset();
  form.elements.appointment_id.value = appointment.id;
  const dateInput = $("#reschedule-date");
  const today = localDateString(new Date());
  dateInput.min = today;
  const currentDate = appointment.starts_at.slice(0, 10);
  dateInput.value = currentDate < today ? today : currentDate;
  $("#reschedule-appointment-label").textContent =
    appointment.first_name + " " + appointment.last_name + " · " + appointment.clinician_name +
    " · currently " + dateLabel(appointment.starts_at);
  $("#reschedule-dialog").showModal();
  refreshRescheduleAvailability();
}
function roomingWindowStatus(startsAt) {
  const start = new Date(startsAt).getTime();
  if (!Number.isFinite(start)) {
    return { allowed: false, label: "Rooming unavailable", message: "The appointment time is invalid." };
  }
  const opensAt = start - 2 * 60 * 60 * 1000;
  const closesAt = start + 2 * 60 * 60 * 1000;
  const now = Date.now();
  if (now < opensAt) {
    return { allowed: false, label: "Rooming not open", message: "Rooming opens " + dateLabel(new Date(opensAt)) + "." };
  }
  if (now > closesAt) {
    return { allowed: false, label: "Rooming closed", message: "Rooming closed " + dateLabel(new Date(closesAt)) + "." };
  }
  return { allowed: true, label: "Room patient", message: "" };
}
function renderAppointments() {
  const receptionRows = appointments.map((a) => {
    const actions = [];
    const canStartRooming = currentUser.role === "receptionist" &&
      (a.status === "scheduled" || (a.status === "checked_in" && !a.has_rooming));
    if (canStartRooming) {
      const windowStatus = roomingWindowStatus(a.starts_at);
      const roomButton = actionButton(windowStatus.label, "button button-small button-primary", () => {
        const currentWindow = roomingWindowStatus(a.starts_at);
        if (!currentWindow.allowed) {
          showNotice(currentWindow.message, true);
          return;
        }
        openRoomingDialog(a);
      });
      roomButton.disabled = !windowStatus.allowed;
      if (!windowStatus.allowed) roomButton.title = windowStatus.message;
      actions.push(roomButton);
    }
    if (currentUser.role === "receptionist" && a.status === "scheduled") {
      actions.push(actionButton("Reschedule", "button button-small button-quiet", () => openRescheduleDialog(a)));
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
  setInitialAppointmentDate($("#patient-appointment-date"));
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
}
async function renderAdmin() {
  const [staff, events, specialties] = await Promise.all([api("/api/staff"), api("/api/audit"), api("/api/specialties")]);
  const specialtySelect = $("#staff-specialty");
  specialtySelect.replaceChildren(new Option("Choose a specialty", ""), ...specialties.map((specialty) => new Option(specialty, specialty)));
  const staffRows = staff.map((s) => toRow([
    s.display_name, s.username, s.role, s.specialty || "—", s.active ? "Active" : "Inactive",
  ]));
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
async function refresh() {
  if (currentUser.role === "receptionist" || currentUser.role === "clinician") {
    [patients, appointments] = await Promise.all([api("/api/patients"), api("/api/appointments")]);
    renderPatients();
    if (currentUser.role === "receptionist") {
      await refreshStaffClinicians(true);
    }
    renderAppointments();
    refreshAiAppointmentOptions();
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
  $("#role-chip").textContent = user.role;
  $("#role-chip").className = "role-chip role-" + user.role;
  for (const view of document.querySelectorAll(".role-view")) view.hidden = true;
  const view = user.role === "admin" ? "#admin-view" : user.role === "clinician" ? "#clinician-view" :
    user.role === "patient" ? "#patient-view" : "#receptionist-view";
  $(view).hidden = false;
  $("#ai-assistant").hidden = user.role === "patient";
  for (const block of document.querySelectorAll("[data-ai-role]")) {
    block.hidden = !block.dataset.aiRole.split(",").includes(user.role);
  }
  if (user.role !== "patient") refreshAiStatus();
  else refreshPatientChatStatus();
  if (user.role === "receptionist") setInitialAppointmentDate();
  refresh().catch((error) => showNotice(error.message, true));
}
$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showNotice("");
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
  if (result?.aggregate) $("#ai-operations-output").textContent += "\n\nAggregate counts:\n" + JSON.stringify(result.aggregate, null, 2);
});
$("#ai-summary-button").addEventListener("click", async (event) => {
  await runAi("/api/ai/visit-summary", { appointment_id: $("#ai-clinician-appointment").value }, $("#ai-clinician-output"), event.currentTarget);
});
$("#ai-referral-button").addEventListener("click", async (event) => {
  await runAi("/api/ai/referral", { appointment_id: $("#ai-clinician-appointment").value }, $("#ai-clinician-output"), event.currentTarget);
});
$("#ai-structure-note-button").addEventListener("click", async (event) => {
  const assessment = $("#visit-assessment").value.trim();
  const note = $("#visit-note-text").value.trim();
  if (!assessment && !note) { $("#ai-structure-note-output").textContent = "Enter clinician-authored text in the fields first."; return; }
  const result = await runAi("/api/ai/structure-note", {
    appointment_id: $("#visit-form").elements.appointment_id.value,
    text: "Assessment:\n" + assessment + "\n\nEncounter note:\n" + note,
  }, $("#ai-structure-note-output"), event.currentTarget);
  if (result) {
    $("#visit-assessment").value = result.assessment || "";
    $("#visit-note-text").value = result.note_text || "";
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
$("#show-patient-signup").addEventListener("click", () => {
  $("#patient-login-form").hidden = true;
  $("#patient-signup-form").hidden = false;
  $("#patient-verification-form").hidden = true;
  $("#patient-signup-help").hidden = true;
});
$("#show-patient-login-from-signup").addEventListener("click", () => {
  $("#patient-login-form").hidden = false;
  $("#patient-signup-form").hidden = true;
});
$("#show-patient-verification").addEventListener("click", () => {
  $("#patient-login-form").hidden = true;
  $("#patient-signup-form").hidden = true;
  $("#patient-verification-form").hidden = false;
});
$("#show-patient-login-from-verification").addEventListener("click", () => {
  $("#patient-login-form").hidden = false;
  $("#patient-signup-form").hidden = true;
  $("#patient-verification-form").hidden = true;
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
    help.textContent = result.message;
    $("#patient-login-email").value = values.email;
    $("#patient-login-password").value = "";
    $("#patient-login-form").hidden = false;
    $("#patient-signup-form").hidden = true;
    $("#patient-verification-form").hidden = false;
    $("#portal-link-email").value = values.email;
    $("#portal-link-specialty").value = values.care_specialty;
    $("#patient-verification-form").hidden = true;
  } catch (error) {
    help.textContent = error.message;
    showNotice(error.message, true);
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Register patient account";
  }
});
$("#patient-verification-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(event.currentTarget));
  try {
    const result = await api("/api/patient/signup/complete", { method: "POST", body: JSON.stringify(values) });
    enterWorkspace(result.user);
  } catch (error) { showNotice(error.message, true); }
});
function fillDemoLogin(username) {
  $("#username").value = username;
  $("#password").value = "demo-only-change-me";
  $("#password").focus();
}
for (const button of document.querySelectorAll("[data-user]")) {
  button.addEventListener("click", () => fillDemoLogin(button.dataset.user));
}
async function loadDemoClinicians() {
  const container = $("#demo-clinicians");
  const status = $("#demo-clinician-status");
  try {
    const options = await api("/api/demo-clinicians");
    container.replaceChildren();
    for (const clinician of options) {
      const button = document.createElement("button");
      button.type = "button";
      const avatar = document.createElement("span");
      avatar.className = "avatar avatar-green";
      avatar.textContent = clinician.display_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase();
      const label = document.createElement("span");
      const name = document.createElement("b");
      name.textContent = clinician.display_name;
      const specialty = document.createElement("small");
      specialty.textContent = "Clinician · " + (clinician.specialty || "General");
      label.append(name, specialty);
      const arrow = document.createElement("span");
      arrow.className = "arrow";
      arrow.textContent = "↗";
      button.append(avatar, label, arrow);
      button.addEventListener("click", () => fillDemoLogin(clinician.username));
      container.append(button);
    }
    if (options.length) {
      status.hidden = true;
      status.textContent = "";
    } else {
      status.hidden = false;
      status.textContent = "No active clinician accounts are available.";
    }
  } catch {
    status.hidden = false;
    status.textContent = "Clinician accounts could not load. You can still sign in by username.";
  }
}
loadDemoClinicians();
$("#logout").addEventListener("click", async () => {
  const endpoint = currentUser?.role === "patient" ? "/api/patient/logout" : "/api/logout";
  try { await api(endpoint, { method: "POST", body: "{}" }); } catch {}
  currentUser = null;
  $("#workspace").hidden = true;
  $("#signed-in").hidden = true;
  $("#login-panel").hidden = false;
  $("#login-form").reset();
  $("#patient-login-form").reset();
  $("#patient-login-form").hidden = false;
  $("#patient-signup-form").hidden = true;
  $("#patient-verification-form").hidden = true;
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
    setInitialAppointmentDate();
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
    await api("/api/appointments/" + values.appointment_id + "/rooming", { method: "POST", body: JSON.stringify(values) });
    $("#rooming-dialog").close();
    await refresh();
    showNotice("Rooming saved and patient checked in.");
  } catch (error) { showNotice(error.message, true); }
});
$("#visit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form));
  values.history_reviewed = $("#visit-history-reviewed").checked;
  try {
    await api("/api/appointments/" + values.appointment_id + "/visit", { method: "POST", body: JSON.stringify(values) });
    $("#visit-dialog").close();
    await refresh();
    showNotice("Clinician visit saved.");
  } catch (error) { showNotice(error.message, true); }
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
