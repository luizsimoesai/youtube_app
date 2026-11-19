const form = document.getElementById("extract-form");
const presetsContainer = document.getElementById("presets");
const customDatesContainer = document.getElementById("custom-dates");
const startDateInput = document.getElementById("start-date");
const endDateInput = document.getElementById("end-date");
const submitButton = document.getElementById("submit-button");
const errorBanner = document.getElementById("error-banner");
const progressSection = document.getElementById("progress-section");
const progressText = document.getElementById("progress-text");
const progressBar = document.getElementById("progress-bar");
const resultsSection = document.getElementById("results-section");
const resultsBody = document.getElementById("results-body");
const emptyMessage = document.getElementById("empty-message");
const exportJsonLink = document.getElementById("export-json");
const exportCsvLink = document.getElementById("export-csv");
const periodFieldset = document.getElementById("period-fieldset");
const videoNote = document.getElementById("video-note");
const includeTranscriptInput = document.getElementById("include-transcript");
const outputDirEl = document.getElementById("output-dir");
const transcriptHeader = document.getElementById("transcript-header");

let selectedPreset = "all";
let pollTimer = null;
let jobIncludesTranscript = false;
let jobWarning = "";

function applySourceKind(kind) {
    const isVideo = kind === "video";
    videoNote.hidden = !isVideo;
    periodFieldset.hidden = isVideo;
}

document.getElementById("channel").addEventListener("input", () => applySourceKind(null));

function formatDate(date) {
    return date.toISOString().slice(0, 10);
}

function computePresetRange(preset) {
    const today = new Date();
    if (preset === "all") {
        return { start: null, end: null };
    }
    if (preset === "year") {
        return { start: `${today.getFullYear()}-01-01`, end: formatDate(today) };
    }
    const days = parseInt(preset, 10);
    const start = new Date(today);
    start.setDate(start.getDate() - days);
    return { start: formatDate(start), end: formatDate(today) };
}

presetsContainer.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-preset]");
    if (!button) return;

    presetsContainer.querySelectorAll("button").forEach((b) => b.classList.remove("active"));
    button.classList.add("active");
    selectedPreset = button.dataset.preset;
    customDatesContainer.hidden = selectedPreset !== "custom";
});

function hideError() {
    errorBanner.hidden = true;
    errorBanner.textContent = "";
}

function showError(message) {
    errorBanner.hidden = false;
    errorBanner.textContent = message;
}

function truncate(text, maxLength) {
    if (!text || text.length <= maxLength) {
        return { short: text || "", isTruncated: false };
    }
    return { short: text.slice(0, maxLength) + "...", isTruncated: true };
}

function formatUploadDate(uploadDate) {
    if (!uploadDate || uploadDate.length !== 8) return uploadDate || "";
    return `${uploadDate.slice(0, 4)}-${uploadDate.slice(4, 6)}-${uploadDate.slice(6, 8)}`;
}

function buildExpandableCell(text, maxLength) {
    const cell = document.createElement("td");
    const { short, isTruncated } = truncate(text, maxLength);

    const textSpan = document.createElement("span");
    textSpan.textContent = short;
    cell.appendChild(textSpan);

    if (isTruncated) {
        let expanded = false;
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "toggle-description";
        toggle.textContent = "ver mais";
        toggle.addEventListener("click", () => {
            expanded = !expanded;
            textSpan.textContent = expanded ? text : short;
            toggle.textContent = expanded ? "ver menos" : "ver mais";
        });
        cell.appendChild(document.createTextNode(" "));
        cell.appendChild(toggle);
    }

    return cell;
}

function buildDescriptionCell(description) {
    return buildExpandableCell(description, 150);
}

function buildTranscriptCell(video) {
    if (video.transcript_status === "ok" && video.transcript) {
        const cell = buildExpandableCell(video.transcript, 200);
        const badge = document.createElement("span");
        badge.className = "transcript-status transcript-ok";
        badge.textContent = "Disponível";
        if (video.transcript_language) {
            badge.textContent += ` (${video.transcript_language})`;
        }
        cell.insertBefore(badge, cell.firstChild);
        cell.insertBefore(document.createElement("br"), badge.nextSibling);
        return cell;
    }
    const cell = document.createElement("td");
    if (video.transcript_status === "unavailable") {
        const badge = document.createElement("span");
        badge.className = "transcript-status transcript-unavailable";
        badge.textContent = "Sem transcrição";
        cell.appendChild(badge);
    }
    return cell;
}

function renderResults(videos) {
    resultsBody.innerHTML = "";
    emptyMessage.hidden = videos.length !== 0;
    transcriptHeader.hidden = !jobIncludesTranscript;

    videos.forEach((video) => {
        const row = document.createElement("tr");

        const titleCell = document.createElement("td");
        titleCell.textContent = video.title;

        const dateCell = document.createElement("td");
        dateCell.textContent = formatUploadDate(video.upload_date);

        const descCell = buildDescriptionCell(video.description);

        const linkCell = document.createElement("td");
        const link = document.createElement("a");
        link.href = video.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Assistir";
        linkCell.appendChild(link);

        const transcriptCell = buildTranscriptCell(video);
        transcriptCell.hidden = !jobIncludesTranscript;

        row.append(titleCell, dateCell, descCell, transcriptCell, linkCell);
        resultsBody.appendChild(row);
    });
}

async function pollStatus(jobId) {
    try {
        const response = await fetch(`/api/status/${jobId}`);
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao consultar status do job.");
        }
        const data = await response.json();

        progressText.textContent = `${data.processed} de ${data.total || "?"} vídeos processados`;
        progressBar.max = data.total || 1;
        progressBar.value = data.processed;

        applySourceKind(data.source_kind);

        if (data.status === "done") {
            clearInterval(pollTimer);
            if (data.output_dir) {
                outputDirEl.textContent = `Pasta salva em: ${data.output_dir}`;
                outputDirEl.hidden = false;
            }
            jobWarning = data.error_message || "";
            await loadResults(jobId);
        } else if (data.status === "error") {
            clearInterval(pollTimer);
            progressSection.hidden = true;
            showError(data.error_message || "Falha ao processar o canal.");
            submitButton.disabled = false;
        }
    } catch (err) {
        clearInterval(pollTimer);
        progressSection.hidden = true;
        showError(err.message);
        submitButton.disabled = false;
    }
}

async function loadResults(jobId) {
    try {
        const response = await fetch(`/api/results/${jobId}`);
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao carregar resultados.");
        }
        const videos = await response.json();

        progressSection.hidden = true;
        resultsSection.hidden = false;
        exportJsonLink.href = `/api/export/${jobId}?format=json`;
        exportCsvLink.href = `/api/export/${jobId}?format=csv`;
        renderResults(videos);
        if (jobWarning) {
            showError(jobWarning);
        }
    } catch (err) {
        showError(err.message);
    } finally {
        submitButton.disabled = false;
    }
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideError();
    resultsSection.hidden = true;
    outputDirEl.hidden = true;
    outputDirEl.textContent = "";
    applySourceKind(null);
    jobWarning = "";
    jobIncludesTranscript = includeTranscriptInput.checked;
    clearInterval(pollTimer);
    submitButton.disabled = true;

    const channel = document.getElementById("channel").value.trim();
    let startDate = null;
    let endDate = null;

    if (selectedPreset === "custom") {
        startDate = startDateInput.value || null;
        endDate = endDateInput.value || null;
    } else {
        const range = computePresetRange(selectedPreset);
        startDate = range.start;
        endDate = range.end;
    }

    try {
        const response = await fetch("/api/extract", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                channel,
                start_date: startDate,
                end_date: endDate,
                include_transcript: jobIncludesTranscript,
            }),
        });

        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || "Falha ao iniciar a extração.");
        }

        const { job_id: jobId } = await response.json();

        progressSection.hidden = false;
        progressText.textContent = "Iniciando...";
        progressBar.value = 0;

        pollTimer = setInterval(() => pollStatus(jobId), 1500);
    } catch (err) {
        showError(err.message);
        submitButton.disabled = false;
    }
});
