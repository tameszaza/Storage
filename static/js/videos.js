(() => {
    "use strict";

    const page = document.querySelector(".video-page");
    if (!page) return;
    const list = document.querySelector("#video-list");
    const feedback = document.querySelector("#video-feedback");
    const search = document.querySelector("#video-search");
    const filter = document.querySelector("#video-filter");
    const pager = document.querySelector("#video-pagination");
    const previous = document.querySelector("#video-previous");
    const next = document.querySelector("#video-next");
    const pageRange = document.querySelector("#video-page-range");
    const pageSize = 12;
    let items = [];
    let signature = "";
    let pageIndex = 0;
    let deleteId = null;

    const bytes = (value) => value >= 1073741824
        ? `${(value / 1073741824).toFixed(1)} GB`
        : `${(value / 1048576).toFixed(1)} MB`;

    function say(message) {
        feedback.textContent = message;
        feedback.hidden = false;
    }

    async function action(data) {
        const response = await fetch("/videos/action", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": page.dataset.token },
            body: JSON.stringify(data),
        });
        if (!response.ok || response.redirected) {
            const result = await response.json().catch(() => ({}));
            throw new Error(result.error || "Could not complete the action. Refresh and try again.");
        }
        await refresh();
    }

    function button(label, icon, onClick, className = "btn btn-outline-secondary") {
        const element = document.createElement("button");
        element.type = "button";
        element.className = className;
        element.title = label;
        element.setAttribute("aria-label", label);
        const glyph = document.createElement("i");
        glyph.className = `fa-solid ${icon}`;
        glyph.setAttribute("aria-hidden", "true");
        element.append(glyph);
        element.addEventListener("click", onClick);
        return element;
    }

    function statusCopy(item) {
        const message = String(item.message || "");
        if (item.status === "queued") return { summary: "Waiting in queue" };
        if (item.status === "downloading") {
            return { summary: `${message || "Downloading"} · ${bytes(item.received)}${item.total ? ` of ${bytes(item.total)}` : ""}` };
        }
        if (item.status === "ready") {
            const detail = message.length > 100 ? message : "";
            const summary = detail
                ? (message.toLowerCase().includes("original kept") ? "Ready to watch · original kept" : "Ready to watch")
                : (message || "Ready to watch");
            return { summary: `${summary} · ${bytes(item.received)}`, detail };
        }
        if (item.status === "failed") return { summary: "Download failed", detail: message };
        return { summary: message || item.status };
    }

    function videoCard(item) {
        const card = document.createElement("article");
        card.className = "library-row";
        card.dataset.id = item.id;
        card.dataset.state = item.status;
        const icon = document.createElement("span");
        icon.className = "watch-icon";
        const glyph = document.createElement("i");
        glyph.className = `fa-solid ${item.status === "ready" ? "fa-play" : item.status === "failed" ? "fa-exclamation" : "fa-arrow-down"}`;
        glyph.setAttribute("aria-hidden", "true");
        icon.append(glyph);

        const copy = document.createElement("div");
        const title = document.createElement("h3");
        title.textContent = item.title;
        const meta = document.createElement("p");
        const status = statusCopy(item);
        meta.textContent = status.summary;
        copy.append(title, meta);
        const saved = item.status === "ready" && position(item);
        if (saved) {
            const progress = document.createElement("progress");
            progress.max = saved.duration;
            progress.value = saved.time;
            progress.setAttribute("aria-label", "Watched");
            meta.textContent += " · " + clock(saved.time) + " watched";
            copy.append(progress);
        }
        if (status.detail) {
            const detail = document.createElement("details");
            detail.className = "video-status-detail";
            const toggle = document.createElement("summary");
            toggle.textContent = "Details";
            const explanation = document.createElement("p");
            explanation.textContent = status.detail;
            detail.append(toggle, explanation);
            copy.append(detail);
        }
        const path = document.createElement("a");
        path.className = "video-path";
        path.href = item.folder_url;
        path.title = "Open this folder in My Files";
        const folderIcon = document.createElement("i");
        folderIcon.className = "fa-regular fa-folder-open";
        folderIcon.setAttribute("aria-hidden", "true");
        path.append(folderIcon, document.createTextNode(` ${item.folder_label || "Admin / Movies"}`));
        copy.append(path);
        if (item.status === "downloading") {
            const progress = document.createElement("progress");
            progress.setAttribute("aria-label", "Download progress");
            if (item.total) {
                progress.max = item.total;
                progress.value = item.received;
            }
            copy.append(progress);
        }

        const actions = document.createElement("div");
        actions.className = "video-actions";
        if (item.status === "ready") {
            icon.replaceChildren(button((saved ? "Resume " : "Play ") + item.title, "fa-play", () => play(item), "btn"));
            const save = document.createElement("a");
            save.href = `/videos/${item.id}/file?download=1`;
            save.className = "btn btn-outline-secondary";
            save.innerHTML = '<i class="fa-solid fa-download" aria-hidden="true"></i>';
            save.title = "Save video";
            save.setAttribute("aria-label", `Save ${item.title}`);
            actions.append(save);
        }
        if (item.status === "failed") {
            actions.append(button("Retry download", "fa-rotate-right", () => {
                action({ action: "retry", id: item.id }).catch((error) => say(error.message));
            }));
        }
        if (item.status !== "deleting") {
            actions.append(button("Delete permanently", "fa-trash-can", () => {
                deleteId = item.id;
                document.querySelector("#video-delete-title").textContent = item.title;
                document.querySelector("#video-delete").showModal();
            }, "btn video-delete-btn"));
        }
        card.append(icon, copy, actions);
        return card;
    }

    function matchesFilter(item) {
        const query = search.value.trim().toLocaleLowerCase();
        const matchesText = !query || `${item.title} ${item.folder_label || ""}`.toLocaleLowerCase().includes(query);
        const selected = filter.value;
        const matchesStatus = selected === "all"
            || (selected === "watching" && item.status === "ready" && !!position(item))
            || (selected === "active" && !["ready", "failed", "deleting"].includes(item.status))
            || item.status === selected;
        return matchesText && matchesStatus;
    }

    function render() {
        const matching = items.filter(matchesFilter);
        get(".library-bar").hidden = !items.length;
        spotlight(items.filter(item => item.status === "ready"));
        pageIndex = Math.min(pageIndex, Math.max(0, Math.ceil(matching.length / pageSize) - 1));
        const start = pageIndex * pageSize;
        list.replaceChildren(...matching.slice(start, start + pageSize).map(videoCard));
        document.querySelector("#video-count").textContent = matching.length;
        document.querySelector("#video-empty").hidden = items.length > 0;
        document.querySelector("#video-no-results").hidden = items.length === 0 || matching.length > 0;
        pager.hidden = matching.length <= pageSize;
        previous.disabled = pageIndex === 0;
        next.disabled = start + pageSize >= matching.length;
        pageRange.textContent = `${start + 1}–${Math.min(start + pageSize, matching.length)} of ${matching.length}`;
    }

    async function refresh() {
        try {
            const response = await fetch("/videos/status");
            if (!response.ok || response.redirected) throw new Error("Session expired. Refresh the page to sign in.");
            const data = await response.json();
            const nextSignature = JSON.stringify(data);
            if (signature === nextSignature) return;
            signature = nextSignature;
            items = data.items || [];
            render();
        } catch (error) {
            say(error.message);
        } finally {
            checkQueue();
        }
    }

    search.addEventListener("input", () => { pageIndex = 0; render(); });
    filter.addEventListener("change", () => { pageIndex = 0; render(); });
    previous.addEventListener("click", () => { pageIndex -= 1; render(); pager.scrollIntoView({ block: "nearest" }); });
    next.addEventListener("click", () => { pageIndex += 1; render(); pager.scrollIntoView({ block: "nearest" }); });

    document.querySelector("#video-add").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const submit = form.querySelector("button[type=submit]");
        const alert = form.querySelector("[role=alert]");
        alert.hidden = true;
        submit.disabled = true;
        try {
            await action({
                action: "add",
                title: form.elements.namedItem("title").value,
                url: form.elements.namedItem("url").value,
            });
            form.reset();
            addDialog.close();
            search.value = "";
            filter.value = "all";
            pageIndex = 0;
            render();
            say("Added to your download queue.");
        } catch (error) {
            alert.textContent = error.message;
            alert.hidden = false;
            if (!addDialog.open) say(error.message);
        } finally {
            submit.disabled = false;
        }
    });
    document.querySelector("#video-delete").addEventListener("close", (event) => {
        if (event.target.returnValue === "delete") {
            action({ action: "delete", id: deleteId }).catch((error) => say(error.message));
        }
        event.target.returnValue = "";
    });
    const get = selector => page.querySelector(selector);
    const player = get("#video-player");
    const video = get("video");
    const rate = get("#rate");
    const addDialog = get("#add-dialog");
    const nextButton = get("#up-next");
    const feature = get("#feature");
    const positions = new Map();
    let current, upcoming, featured, lastSave = 0;

    function position(item) {
        if (!positions.has(item.id)) {
            let saved;
            try { saved = JSON.parse(localStorage.getItem("video:" + item.id)); } catch {}
            positions.set(item.id, saved?.time > 0 && saved.time < saved.duration ? saved : null);
        }
        return positions.get(item.id);
    }

    function remember() {
        if (!current || !Number.isFinite(video.duration) || !video.duration) return;
        const time = video.currentTime;
        const saved = !video.ended && time >= 3 && video.duration - time > 2
            ? { time, duration: video.duration, updated: Date.now() } : null;
        positions.set(current.id, saved);
        try {
            const key = "video:" + current.id;
            if (saved) localStorage.setItem(key, JSON.stringify(saved));
            else localStorage.removeItem(key);
        } catch {}
    }

    function clock(seconds) {
        const whole = Math.floor(seconds);
        const minutes = Math.floor(whole / 60);
        const pad = n => String(n).padStart(2, "0");
        return (minutes >= 60 ? Math.floor(minutes / 60) + ":" + pad(minutes % 60) : minutes) + ":" + pad(whole % 60);
    }

    function spotlight(ready) {
        featured = ready.reduce((best, item) => (position(item)?.updated || 0) > (position(best)?.updated || 0) ? item : best, ready[0]);
        feature.hidden = !featured;
        if (!featured) return;
        const saved = position(featured);
        const still = get("#still");
        const src = "/videos/" + featured.id + "/still?v=" + featured.received;
        if (still.getAttribute("src") !== src) {
            still.hidden = true;
            still.onload = () => { still.hidden = false; };
            still.src = src;
        }
        get("#feature-label").textContent = saved ? "Continue watching" : "Recently added";
        get("#feature-title").textContent = featured.title;
        get("#feature-meta").textContent = [featured.filename.split(".").pop().toUpperCase(), bytes(featured.received),
            saved ? clock(saved.duration - saved.time) + " left" : new Date(featured.created * 1000).toLocaleDateString(undefined, {month:"short",day:"numeric",year:"numeric"})].join("  ·  ");
        get("#feature-play span").textContent = saved ? "Resume at " + clock(saved.time) : "Play";
        get("#feature-reset").hidden = !saved;
    }

    function play(item, restart = false) {
        remember();
        current = item;
        lastSave = Date.now();
        const queue = items.filter(entry => entry.status === "ready" && matchesFilter(entry));
        const index = queue.indexOf(item);
        upcoming = index >= 0 ? queue[index + 1] : null;
        nextButton.hidden = !upcoming;
        nextButton.title = upcoming?.title || "";
        get("#playing-title").textContent = item.title;
        get("#video-player p").hidden = true;
        if (!player.open) player.showModal();
        const src = "/videos/" + item.id + "/file";
        get("#player-save").href = src + "?download=1";
        const resume = restart ? 0 : position(item)?.time || 0;
        video.onloadedmetadata = () => {
            if (resume && resume < video.duration) video.currentTime = resume;
        };
        video.defaultPlaybackRate = Number(rate.value);
        video.src = src;
        video.play().catch(() => {}); // Native controls remain available when autoplay is blocked.
    }
    get("#feature-play").onclick = () => play(featured);
    get("#feature-reset").onclick = () => play(featured, true);
    nextButton.onclick = () => play(upcoming);
    rate.onchange = () => { video.playbackRate = Number(rate.value); };
    video.onratechange = () => { rate.value = String(video.playbackRate); };
    video.onerror = () => {
        if (!current) return;
        const error = get("#video-player p");
        error.textContent = "Playback unavailable. Check your connection or save the file to play in another app.";
        error.hidden = false;
    };
    video.ontimeupdate = () => {
        if (Date.now() - lastSave > 5000) { remember(); lastSave = Date.now(); }
    };
    video.onpause = video.onended = remember;
    window.addEventListener("pagehide", remember);
    function skip(seconds) {
        if (Number.isFinite(video.duration)) video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + seconds));
    }
    player.querySelectorAll("[data-skip]").forEach(btn => { btn.onclick = () => skip(Number(btn.dataset.skip)); });
    player.onkeydown = event => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.target === rate) return;
        switch (event.key.toLowerCase()) {
        case "j": skip(-10); break;
        case "l": skip(10); break;
        case "k": video.paused ? video.play().catch(() => {}) : video.pause(); break;
        default: return;
        }
        event.preventDefault();
    };
    get("#video-player-close").onclick = () => player.close();
    player.onclose = () => {
        remember();
        current = null;
        video.pause();
        video.onloadedmetadata = null;
        video.removeAttribute("src");
        video.load();
        const focused = document.activeElement?.closest("article")?.dataset.id;
        render();
        if (focused) get('article[data-id="' + focused + '"] button')?.focus({preventScroll:true});
    };
    get("#video-open").onclick = () => addDialog.showModal();
    get("#add-cancel").onclick = () => addDialog.close();

    refresh();
    let refreshTimer;
    function checkQueue() {
        clearTimeout(refreshTimer);
        if (!document.hidden && items.some(item => ['queued','downloading','deleting'].includes(item.status))) {
            refreshTimer = setTimeout(refresh, 3000);
        }
    }
    document.addEventListener('visibilitychange', () => document.hidden ? (remember(), clearTimeout(refreshTimer)) : refresh());
})();
