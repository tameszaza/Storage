(function () {
    function parseEvent(button) {
        try {
            return JSON.parse(button.dataset.event || "{}");
        } catch (_error) {
            return null;
        }
    }

    function formatDate(raw, includeWeekday = true) {
        const parsed = new Date(`${raw || ""}T00:00:00`);
        if (Number.isNaN(parsed.getTime())) return raw || "";
        const options = includeWeekday
            ? { weekday: "long", month: "long", day: "numeric", year: "numeric" }
            : { month: "long", day: "numeric", year: "numeric" };
        return new Intl.DateTimeFormat(undefined, options).format(parsed);
    }

    function readableDate(item) {
        const startDate = item.date || "";
        const endDate = item.end_date || startDate;
        const spansDays = Boolean(startDate && endDate && startDate !== endDate);
        const startText = formatDate(startDate, true);
        const endText = spansDays ? formatDate(endDate, false) : "";

        if (item.all_day) {
            return spansDays ? `${startText} – ${endText} · All day` : `${startText} · All day`;
        }
        if (spansDays) {
            const starts = item.start_time ? `${startText}, ${item.start_time}` : startText;
            const ends = item.end_time ? `${endText}, ${item.end_time}` : endText;
            return `${starts} – ${ends}`;
        }
        if (item.start_time && item.end_time) return `${startText} · ${item.start_time}–${item.end_time}`;
        if (item.start_time) return `${startText} · ${item.start_time}`;
        return startText;
    }

    document.addEventListener("DOMContentLoaded", () => {
        const eventModalElement = document.getElementById("eventCreateModal");
        const eventModal = eventModalElement && window.bootstrap ? bootstrap.Modal.getOrCreateInstance(eventModalElement) : null;
        const eventDate = document.getElementById("eventDate");
        const eventEndDate = document.getElementById("eventEndDate");
        const eventTitle = document.getElementById("eventTitle");
        const allDay = document.getElementById("eventAllDay");
        const timeFields = document.querySelector("[data-event-time-fields]");
        const startTime = document.getElementById("eventStart");
        const endTime = document.getElementById("eventEnd");

        function bindDateRange(start, end, onChange) {
            if (!start || !end) return () => {};
            let previousStart = start.value;
            const refresh = (preserveEnd = false) => {
                if (!preserveEnd && (!end.value || end.value === previousStart || end.value < start.value)) {
                    end.value = start.value;
                }
                end.min = start.value;
                previousStart = start.value;
                onChange();
            };
            start.addEventListener("change", () => refresh());
            end.addEventListener("change", onChange);
            refresh(true);
            return () => refresh(true);
        }
        const refreshCreateDates = bindDateRange(eventDate, eventEndDate, updateAllDay);

        document.querySelectorAll("[data-create-date]").forEach((button) => {
            button.addEventListener("click", () => {
                if (eventDate) eventDate.value = button.dataset.createDate || "";
                if (eventEndDate) eventEndDate.value = button.dataset.createDate || "";
                refreshCreateDates();
                eventModal?.show();
            });
        });
        eventModalElement?.addEventListener("shown.bs.modal", () => eventTitle?.focus());

        function updateAllDay() {
            const hidden = Boolean(allDay?.checked);
            if (timeFields) timeFields.hidden = hidden;
            if (startTime) startTime.required = !hidden;
            if (endTime) endTime.required = !hidden && eventEndDate?.value > eventDate?.value;
        }
        allDay?.addEventListener("change", updateAllDay);
        updateAllDay();

        const detailElement = document.getElementById("eventDetailModal");
        const detailModal = detailElement && window.bootstrap ? bootstrap.Modal.getOrCreateInstance(detailElement) : null;
        const titleTarget = detailElement?.querySelector("[data-event-title]");
        const dateTarget = detailElement?.querySelector("[data-event-date]");
        const locationRow = detailElement?.querySelector("[data-event-location-row]");
        const locationTarget = detailElement?.querySelector("[data-event-location]");
        const notesRow = detailElement?.querySelector("[data-event-notes-row]");
        const notesTarget = detailElement?.querySelector("[data-event-notes]");
        const sourceTarget = detailElement?.querySelector("[data-event-source]");
        const deleteForm = detailElement?.querySelector("[data-event-delete-form]");
        const sourceLink = detailElement?.querySelector("[data-event-open-source]");
        const editButton = detailElement?.querySelector("[data-event-edit-button]");
        const editElement = document.getElementById("eventEditModal");
        const editModal = editElement && window.bootstrap ? bootstrap.Modal.getOrCreateInstance(editElement) : null;
        const editForm = editElement?.querySelector("[data-event-edit-form]");
        const editTitle = document.getElementById("eventEditTitleInput");
        const editDate = document.getElementById("eventEditDate");
        const editEndDate = document.getElementById("eventEditEndDate");
        const editAllDay = document.getElementById("eventEditAllDay");
        const editTimeFields = editElement?.querySelector("[data-event-edit-time-fields]");
        const editStart = document.getElementById("eventEditStart");
        const editEnd = document.getElementById("eventEditEnd");
        const editLocation = document.getElementById("eventEditLocation");
        const editNotes = document.getElementById("eventEditNotes");
        const refreshEditDates = bindDateRange(editDate, editEndDate, updateEditAllDay);

        function updateEditAllDay() {
            const hidden = Boolean(editAllDay?.checked);
            if (editTimeFields) editTimeFields.hidden = hidden;
            if (editStart) editStart.required = !hidden;
            if (editEnd) editEnd.required = !hidden && editEndDate?.value > editDate?.value;
        }
        editAllDay?.addEventListener("change", updateEditAllDay);
        updateEditAllDay();
        editElement?.addEventListener("shown.bs.modal", () => editTitle?.focus());
        editButton?.addEventListener("click", () => {
            detailModal?.hide();
            editModal?.show();
        });

        document.querySelectorAll("[data-event]").forEach((button) => {
            button.addEventListener("click", () => {
                const item = parseEvent(button);
                if (!item) return;
                if (titleTarget) titleTarget.textContent = item.title || "Event";
                if (dateTarget) dateTarget.textContent = readableDate(item);
                if (locationTarget) locationTarget.textContent = item.location || "";
                if (locationRow) locationRow.hidden = !item.location;
                if (notesTarget) notesTarget.textContent = item.notes || "";
                if (notesRow) notesRow.hidden = !item.notes;

                const published = item.source === "ics";
                if (editButton) editButton.hidden = published || !item.id;
                if (editForm && !published && item.id) {
                    const template = editForm.dataset.editTemplate || "";
                    editForm.action = template.replace("__EVENT_ID__", encodeURIComponent(item.id));
                    if (editTitle) editTitle.value = item.title || "";
                    if (editDate) editDate.value = item.date || "";
                    if (editEndDate) editEndDate.value = item.end_date || item.date || "";
                    refreshEditDates();
                    if (editAllDay) editAllDay.checked = Boolean(item.all_day);
                    if (editStart) editStart.value = item.start_time || "";
                    if (editEnd) editEnd.value = item.end_time || "";
                    if (editLocation) editLocation.value = item.location || "";
                    if (editNotes) editNotes.value = item.notes || "";
                    updateEditAllDay();
                }
                if (sourceTarget) {
                    sourceTarget.textContent = published ? "Published calendar" : "";
                    sourceTarget.classList.toggle("is-visible", published);
                }
                if (deleteForm) {
                    deleteForm.hidden = published;
                    if (!published) {
                        const template = deleteForm.dataset.deleteTemplate || "";
                        deleteForm.action = template.replace("__EVENT_ID__", encodeURIComponent(item.id || ""));
                    }
                }
                if (sourceLink) {
                    sourceLink.hidden = !published || !item.web_link;
                    sourceLink.href = item.web_link || "#";
                }
                detailModal?.show();
            });
        });

        const filterButtons = Array.from(document.querySelectorAll("[data-todo-filter]"));
        const todoItems = Array.from(document.querySelectorAll("[data-todo-state]"));
        const filterEmpty = document.querySelector("[data-filter-empty]");
        function applyFilter(filter) {
            let visible = 0;
            todoItems.forEach((item) => {
                const show = filter === "all" || item.dataset.todoState === filter;
                item.hidden = !show;
                if (show) visible += 1;
            });
            if (filterEmpty) filterEmpty.hidden = visible !== 0 || todoItems.length === 0;
            filterButtons.forEach((button) => {
                const active = button.dataset.todoFilter === filter;
                button.classList.toggle("active", active);
                button.setAttribute("aria-pressed", String(active));
            });
        }
        filterButtons.forEach((button) => button.addEventListener("click", () => applyFilter(button.dataset.todoFilter || "open")));
        applyFilter("open");

        const calendarTaskButtons = Array.from(document.querySelectorAll("[data-calendar-task-id]"));
        const reduceMotion = () => document.documentElement.dataset.motion === "reduced" || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
        calendarTaskButtons.forEach((button) => {
            button.addEventListener("click", () => {
                const taskId = button.dataset.calendarTaskId || "";
                const taskItem = todoItems.find((item) => item.dataset.todoId === taskId);
                if (!taskItem) return;
                if (taskItem.hidden) applyFilter("all");
                taskItem.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "center" });
                taskItem.classList.remove("is-calendar-focus");
                window.requestAnimationFrame(() => taskItem.classList.add("is-calendar-focus"));
                window.setTimeout(() => taskItem.classList.remove("is-calendar-focus"), 1800);
                taskItem.querySelector(".planner-todo-check")?.focus({ preventScroll: true });
            });
        });

        const syncForm = document.getElementById("calendarSyncForm");
        const syncButton = document.getElementById("calendarSyncButton");
        async function syncPublishedCalendar(event) {
            event?.preventDefault();
            if (!syncForm || syncForm.dataset.configured !== "true" || syncButton?.classList.contains("is-syncing")) return;
            syncButton?.classList.add("is-syncing");
            syncButton?.classList.remove("is-synced");
            syncButton?.setAttribute("disabled", "disabled");
            try {
                const response = await fetch(syncForm.action, {
                    method: "POST",
                    body: new FormData(syncForm),
                    headers: { "Accept": "application/json", "X-Requested-With": "fetch" },
                });
                const payload = await response.json().catch(() => ({}));
                if (!response.ok || !payload.success) throw new Error(payload.error || "Calendar refresh failed.");
                syncButton?.classList.add("is-synced");
                window.location.reload();
            } catch (error) {
                if (syncButton) {
                    syncButton.title = error.message || "Calendar refresh failed.";
                    bootstrap.Tooltip.getInstance(syncButton)?.dispose();
                    bootstrap.Tooltip.getOrCreateInstance(syncButton, { container: "body", trigger: "hover focus" });
                }
            } finally {
                syncButton?.classList.remove("is-syncing");
                syncButton?.removeAttribute("disabled");
            }
        }
        syncForm?.addEventListener("submit", syncPublishedCalendar);
        if (syncForm?.dataset.autoSync === "true") window.setTimeout(() => syncPublishedCalendar(), 350);

        const calendarButtons = Array.from(document.querySelectorAll(".planner-day-number"));
        calendarButtons.forEach((button, index) => {
            button.addEventListener("keydown", (event) => {
                const offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
                if (!(event.key in offsets)) return;
                const target = calendarButtons[index + offsets[event.key]];
                if (!target) return;
                event.preventDefault();
                target.focus();
            });
        });
    });
})();
