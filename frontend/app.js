const rawApiBase = (window.FAXX_CONFIG?.API_BASE_URL || "").trim().replace(/\/+$/, "");
const API_BASE_URL =
  rawApiBase && !/^https?:\/\//i.test(rawApiBase) ? `https://${rawApiBase}` : rawApiBase;
const apiUrl = (path) => `${API_BASE_URL}${path}`;

const state = {
  activeView: "verify",
  inputMode: "url",
  category: "All",
  verdict: "All",
  search: "",
  currentReport: null,
  selectedFile: null,
  token: localStorage.getItem("faxx_token") || "",
  user: null,
  adminPasscode: sessionStorage.getItem("faxx_admin_passcode") || "",
  activeAdminTab: "checks",
  adminProtected: false,
  authMode: "login",
};

const els = {
  authBtn: document.getElementById("authBtn"),
  verifyView: document.getElementById("verifyView"),
  historyView: document.getElementById("historyView"),
  adminView: document.getElementById("adminView"),
  checkForm: document.getElementById("checkForm"),
  uploadForm: document.getElementById("uploadForm"),
  videoUrlInput: document.getElementById("videoUrlInput"),
  manualTranscriptInput: document.getElementById("manualTranscriptInput"),
  toggleFallbackBtn: document.getElementById("toggleFallbackBtn"),
  fallbackBox: document.getElementById("fallbackBox"),
  submitBtn: document.getElementById("submitBtn"),
  videoFileInput: document.getElementById("videoFileInput"),
  uploadFileLabel: document.getElementById("uploadFileLabel"),
  uploadTitleInput: document.getElementById("uploadTitleInput"),
  uploadTranscriptInput: document.getElementById("uploadTranscriptInput"),
  uploadSubmitBtn: document.getElementById("uploadSubmitBtn"),
  progressBox: document.getElementById("progressBox"),
  progressTitle: document.getElementById("progressTitle"),
  errorBox: document.getElementById("errorBox"),
  reportSection: document.getElementById("reportSection"),
  reportPlatform: document.getElementById("reportPlatform"),
  reportCategory: document.getElementById("reportCategory"),
  reportInputMethod: document.getElementById("reportInputMethod"),
  reportCached: document.getElementById("reportCached"),
  reportLastChecked: document.getElementById("reportLastChecked"),
  reportThumb: document.getElementById("reportThumb"),
  reportTitle: document.getElementById("reportTitle"),
  reportCreator: document.getElementById("reportCreator"),
  reportOrigLink: document.getElementById("reportOrigLink"),
  reportEntities: document.getElementById("reportEntities"),
  reportExcerpt: document.getElementById("reportExcerpt"),
  verdictBadge: document.getElementById("verdictBadge"),
  confidenceScore: document.getElementById("confidenceScore"),
  evidenceStrengthPill: document.getElementById("evidenceStrengthPill"),
  confirmedByList: document.getElementById("confirmedByList"),
  tierSummaryPill: document.getElementById("tierSummaryPill"),
  tierHelpBtn: document.getElementById("tierHelpBtn"),
  tierHelpTooltip: document.getElementById("tierHelpTooltip"),
  reportSummary: document.getElementById("reportSummary"),
  conflictNoteBox: document.getElementById("conflictNoteBox"),
  conflictNoteText: document.getElementById("conflictNoteText"),
  correctInfoBox: document.getElementById("correctInfoBox"),
  correctInfoList: document.getElementById("correctInfoList"),
  insightsHeading: document.getElementById("insightsHeading"),
  insightsList: document.getElementById("insightsList"),
  correlationsList: document.getElementById("correlationsList"),
  claimTimelineBar: document.getElementById("claimTimelineBar"),
  claimsList: document.getElementById("claimsList"),
  sourcesList: document.getElementById("sourcesList"),
  reportDisclaimer: document.getElementById("reportDisclaimer"),
  reportStats: document.getElementById("reportStats"),
  openFactCardBtn: document.getElementById("openFactCardBtn"),
  copyShareBtn: document.getElementById("copyShareBtn"),
  closeReportBtn: document.getElementById("closeReportBtn"),
  openDisputeBtn: document.getElementById("openDisputeBtn"),
  disputeForm: document.getElementById("disputeForm"),
  disputeReasonInput: document.getElementById("disputeReasonInput"),
  hotTopicsBar: document.getElementById("hotTopicsBar"),
  trendingGrid: document.getElementById("trendingGrid"),
  trendingSearch: document.getElementById("trendingSearch"),
  historyGrid: document.getElementById("historyGrid"),
  historySubtitle: document.getElementById("historySubtitle"),
  refreshHistoryBtn: document.getElementById("refreshHistoryBtn"),
  lockAdminBtn: document.getElementById("lockAdminBtn"),
  reloadAdminBtn: document.getElementById("reloadAdminBtn"),
  adminAuthModal: document.getElementById("adminAuthModal"),
  closeAdminAuthModal: document.getElementById("closeAdminAuthModal"),
  cancelAdminAuthBtn: document.getElementById("cancelAdminAuthBtn"),
  adminAuthForm: document.getElementById("adminAuthForm"),
  adminPasscodeModalInput: document.getElementById("adminPasscodeModalInput"),
  toggleAdminPasscodePeek: document.getElementById("toggleAdminPasscodePeek"),
  adminPeekIconShow: document.getElementById("adminPeekIconShow"),
  adminPeekIconHide: document.getElementById("adminPeekIconHide"),
  adminModalErrorBox: document.getElementById("adminModalErrorBox"),
  adminErrorBox: document.getElementById("adminErrorBox"),
  adminStatsGrid: document.getElementById("adminStatsGrid"),
  adminTabChecks: document.getElementById("adminTabChecks"),
  adminTabDisputes: document.getElementById("adminTabDisputes"),
  adminTabSources: document.getElementById("adminTabSources"),
  adminTabTopics: document.getElementById("adminTabTopics"),
  adminTabApi: document.getElementById("adminTabApi"),
  adminTabRoles: document.getElementById("adminTabRoles"),
  factCardModal: document.getElementById("factCardModal"),
  closeFactCardModal: document.getElementById("closeFactCardModal"),
  factCardPreview: document.getElementById("factCardPreview"),
  factCardCanvas: document.getElementById("factCardCanvas"),
  downloadCardBtn: document.getElementById("downloadCardBtn"),
  copyCardSummaryBtn: document.getElementById("copyCardSummaryBtn"),
  authModal: document.getElementById("authModal"),
  closeAuthModal: document.getElementById("closeAuthModal"),
  authModalTitle: document.getElementById("authModalTitle"),
  authForm: document.getElementById("authForm"),
  authNameInput: document.getElementById("authNameInput"),
  authEmailInput: document.getElementById("authEmailInput"),
  authPasswordInput: document.getElementById("authPasswordInput"),
  toggleAuthPasswordPeek: document.getElementById("toggleAuthPasswordPeek"),
  authPeekIconShow: document.getElementById("authPeekIconShow"),
  authPeekIconHide: document.getElementById("authPeekIconHide"),
  authErrorBox: document.getElementById("authErrorBox"),
  authSubmitBtn: document.getElementById("authSubmitBtn"),
  authSignedInBox: document.getElementById("authSignedInBox"),
  authUserSummary: document.getElementById("authUserSummary"),
  logoutBtn: document.getElementById("logoutBtn"),
};

function verdictBadgeClass(verdict) {
  if (verdict === "Correct") return "badge-correct";
  if (verdict === "Partially Correct") return "badge-partial";
  if (verdict === "Unverified") return "badge-unverified";
  return "badge-incorrect";
}

function severityClass(severity) {
  if (severity === "Critical" || severity === "High") return "severity-high";
  if (severity === "Medium") return "severity-medium";
  return "severity-low";
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text || "";
  return div.innerHTML;
}

function authHeaders() {
  const h = {};
  if (state.token) h.Authorization = `Bearer ${state.token}`;
  return h;
}

function adminHeaders() {
  const h = {};
  if (state.adminPasscode) h["X-Admin-Passcode"] = state.adminPasscode;
  return h;
}

function saveLocalHistory(report) {
  try {
    const existing = JSON.parse(localStorage.getItem("faxx_history") || "[]");
    const filtered = existing.filter((item) => item.id !== report.id);
    filtered.unshift({
      id: report.id,
      title: report.title,
      platform: report.platform,
      category: report.category,
      overall_verdict: report.overall_verdict,
      summary: report.summary,
      sources: report.sources || [],
      check_count: report.check_count || 1,
    });
    localStorage.setItem("faxx_history", JSON.stringify(filtered.slice(0, 20)));
  } catch {
    // ignore storage errors
  }
}

function switchView(viewName, updateUrl = true) {
  state.activeView = viewName;
  document.querySelectorAll(".nav-tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.view === viewName || (viewName === "trending" && t.dataset.view === "trending"));
  });

  const showVerify = viewName === "verify" || viewName === "trending";
  els.verifyView.classList.toggle("hidden", !showVerify);
  els.historyView.classList.toggle("hidden", viewName !== "history");
  els.adminView.classList.toggle("hidden", viewName !== "admin");

  if (viewName === "trending") {
    document.getElementById("trendingSection").scrollIntoView({ behavior: "smooth" });
    if (updateUrl) window.history.replaceState({}, "", "/");
  } else if (viewName === "history") {
    loadHistory();
    if (updateUrl) window.history.replaceState({}, "", "/history");
  } else if (viewName === "admin") {
    loadAdminDashboard();
    if (updateUrl) window.history.replaceState({}, "", "/admin");
  } else if (updateUrl && !window.location.pathname.startsWith("/check/")) {
    window.history.replaceState({}, "", "/");
  }
}

function setLoading(isLoading) {
  els.submitBtn.disabled = isLoading;
  els.uploadSubmitBtn.disabled = isLoading;
  els.submitBtn.textContent = isLoading ? "VERIFYING..." : "CHECK IT";
  els.uploadSubmitBtn.textContent = isLoading ? "VERIFYING..." : "Upload & Verify";
  els.progressBox.classList.toggle("hidden", !isLoading);

  if (isLoading) {
    els.errorBox.classList.add("hidden");
    const steps = [
      "Extracting metadata & speech/text transcript...",
      "Sending full transcript to AI fact-checker...",
      "Running critic audit to prevent hallucinations...",
      "Validating cited URLs & calibrating confidence...",
    ];
    let idx = 0;
    els.progressTitle.textContent = steps[0];
    clearInterval(state._stepTimer);
    state._stepTimer = setInterval(() => {
      idx = (idx + 1) % steps.length;
      els.progressTitle.textContent = steps[idx];
    }, 2200);
  } else if (state._stepTimer) {
    clearInterval(state._stepTimer);
  }
}

function showError(msg) {
  els.errorBox.textContent = msg;
  els.errorBox.classList.remove("hidden");
}

function renderTranscriptParagraphs(rawText) {
  const cleaned = (rawText || "")
    .replace(/\[\d{1,3}:\d{2}\]\s*/g, "")
    .replace(/[ \t]+/g, " ")
    .trim();
  if (!cleaned) {
    return '<p class="transcript-para">No speech-to-text transcript available.</p>';
  }
  const paragraphs = cleaned
    .split(/\n{2,}|\n+/)
    .map((p) => p.trim())
    .filter(Boolean);

  return `<p class="transcript-para">${paragraphs.map((p) => escapeHtml(p)).join(" ")}</p>`;
}

function renderTimestampedCorrections(report) {
  const corrections = Array.isArray(report.corrections) && report.corrections.length
    ? report.corrections
    : (report.claims || [])
        .filter((c) => c.verdict === "Incorrect" || c.verdict === "Partially Correct" || c.correct_info)
        .map((c) => ({
          timestamp_label: c.timestamp_label || "0:00",
          verdict: c.verdict || "Partially Correct",
          claim_text: c.claim_text || "",
          correction: c.correct_info || c.explanation || "",
        }))
        .filter((c) => c.correction);

  if (!corrections.length) {
    const fallback = (report.correct_information || "").trim();
    if (!fallback) return "";
    const paras = fallback.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean);
    return paras
      .map((para) => {
        const m = para.match(/^\[(\d{1,3}:\d{2})\]\s*(?:\(([^)]+)\)\s*)?(.*)$/);
        const ts = m ? m[1] : "";
        const v = m && m[2] ? m[2] : report.overall_verdict || "Partially Correct";
        const body = m ? m[3] : para;
        return `
          <div class="correction-item">
            <div class="correction-head">
              ${ts ? `<span class="correction-ts">@ ${escapeHtml(ts)}</span>` : ""}
              <span class="verdict-badge ${verdictBadgeClass(v)}">${escapeHtml(v)}</span>
            </div>
            <p class="correction-body">${escapeHtml(body)}</p>
          </div>`;
      })
      .join("");
  }

  return corrections
    .map(
      (item) => `
      <div class="correction-item">
        <div class="correction-head">
          ${item.timestamp_label && item.timestamp_label !== "0:00" ? `<span class="correction-ts">@ ${escapeHtml(item.timestamp_label)}</span>` : ""}
          <span class="verdict-badge ${verdictBadgeClass(item.verdict)}">${escapeHtml(item.verdict)}</span>
        </div>
        ${
          item.claim_text
            ? `<div class="correction-claim"><strong>Claim:</strong> "${escapeHtml(item.claim_text)}"</div>`
            : ""
        }
        <p class="correction-body">${escapeHtml(item.correction)}</p>
      </div>`
    )
    .join("");
}

function deriveConfirmedBy(report) {
  const providers = [];
  const add = (name) => {
    if (name && !providers.includes(name)) providers.push(name);
  };
  const mode = (report.ai_mode || "").toLowerCase();
  if (mode.includes("gemini")) {
    add("Gemini (2-Pass Verified)");
    if ((report.sources || []).length > 0) add("Live URL Check");
  }
  if (mode.includes("groq")) add("Groq");
  if (mode.includes("openai")) add("ChatGPT");

  if (providers.length > 0) {
    return providers;
  }

  add("Offline Fallback (Low Evidence)");
  return providers;
}

function deriveTierSummary(report) {
  const tiers = Array.from(
    new Set(
      (report.sources || [])
        .map((s) => Number(s.tier))
        .filter((t) => t === 1 || t === 2 || t === 3)
    )
  ).sort((a, b) => a - b);

  if (!tiers.length) return "Tier 3";
  if (tiers.length === 1) return `Tier ${tiers[0]}`;
  return `Tier ${tiers[0]}-${tiers[tiers.length - 1]}`;
}

function renderReport(report) {
  state.currentReport = report;
  saveLocalHistory(report);
  switchView("verify", false);

  els.reportSection.classList.remove("hidden");
  els.disputeForm.classList.add("hidden");

  els.reportPlatform.textContent = report.platform;
  els.reportCategory.textContent = report.category;
  els.reportInputMethod.textContent = report.input_method === "upload" ? "Uploaded Media" : "Video URL";
  els.reportCached.classList.toggle("hidden", !report.cached);
  const checkedDate = (report.last_checked_at || report.created_at || "").slice(0, 10);
  els.reportLastChecked.textContent = checkedDate ? `Last checked: ${checkedDate}` : "Checked now";

  if (report.thumbnail_url) {
    els.reportThumb.src = report.thumbnail_url;
    els.reportThumb.classList.remove("hidden");
  } else {
    els.reportThumb.classList.add("hidden");
  }

  els.reportTitle.textContent = report.title;
  els.reportCreator.textContent = `Creator: ${report.creator}`;
  if (report.original_url && report.original_url.startsWith("http")) {
    els.reportOrigLink.href = report.original_url;
    els.reportOrigLink.classList.remove("hidden");
  } else {
    els.reportOrigLink.classList.add("hidden");
  }

  const ents = report.entities || [];
  els.reportEntities.innerHTML = ents.length
    ? ents.map((e) => `<span class="entity-chip">${escapeHtml(e)}</span>`).join("")
    : '<span class="entity-chip">General Claim</span>';

  els.reportExcerpt.innerHTML = renderTranscriptParagraphs(report.transcript_excerpt);

  els.verdictBadge.textContent = report.verdict_badge;
  els.verdictBadge.className = `verdict-badge verdict-badge-lg ${verdictBadgeClass(report.overall_verdict)}`;
  els.confidenceScore.textContent = `${report.confidence_score}% Confidence`;
  els.evidenceStrengthPill.textContent = `${report.evidence_strength || "Medium-High"} Evidence`;

  const confirmedProviders = deriveConfirmedBy(report);
  els.confirmedByList.innerHTML = confirmedProviders
    .map((p) => `<span class="confirmed-chip">${escapeHtml(p)}</span>`)
    .join("");
  els.tierSummaryPill.textContent = deriveTierSummary(report);
  els.tierHelpTooltip.classList.add("hidden");

  els.reportSummary.textContent = report.summary;

  if (report.conflicting_sources_note) {
    els.conflictNoteBox.classList.remove("hidden");
    els.conflictNoteText.textContent = report.conflicting_sources_note;
  } else {
    els.conflictNoteBox.classList.add("hidden");
  }

  const correctionsHtml = renderTimestampedCorrections(report);
  if (correctionsHtml && (report.overall_verdict === "Incorrect" || report.overall_verdict === "Partially Correct" || (report.corrections && report.corrections.length))) {
    els.correctInfoBox.classList.remove("hidden");
    els.correctInfoList.innerHTML = correctionsHtml;
    els.insightsHeading.textContent = "Correlated Insights & Context";
  } else {
    els.correctInfoBox.classList.add("hidden");
    els.correctInfoList.innerHTML = "";
    els.insightsHeading.textContent = "Related Insights & Deeper Context";
  }

  els.insightsList.innerHTML = (report.useful_insights || [])
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join("");

  els.correlationsList.innerHTML = (report.trending_correlations || [])
    .map(
      (corr) => `
      <div class="corr-item">
        <div class="corr-title"># ${escapeHtml(corr.topic)} (${corr.trend_score}/100)</div>
        <div class="corr-desc">${escapeHtml(corr.why_connected)}</div>
      </div>`
    )
    .join("");

  // Claim-Level Timeline (SRS 7.13)
  const claims = report.claims || [];
  els.claimTimelineBar.innerHTML = claims.length
    ? claims
        .map(
          (claim, idx) => `
      <button type="button" class="timeline-node" data-claim-idx="${idx}">
        <strong>${escapeHtml(claim.timestamp_label)}</strong>
        <span class="verdict-badge ${verdictBadgeClass(claim.verdict)}">${escapeHtml(claim.verdict)}</span>
        <span>${escapeHtml((claim.claim_text || "").slice(0, 42))}${claim.claim_text.length > 42 ? "..." : ""}</span>
      </button>`
        )
        .join("")
    : '<span class="stats-text">No timestamped factual claims detected in this clip.</span>';

  els.claimsList.innerHTML = claims.length
    ? claims
        .map(
          (claim, idx) => `
      <div class="claim-card" id="claimCard_${idx}">
        <div class="claim-top">
          <div class="pill-cluster">
            <span class="verdict-badge ${verdictBadgeClass(claim.verdict)}">${escapeHtml(claim.verdict)}</span>
            <span class="statement-pill">${escapeHtml(claim.statement_type || "FACTUAL CLAIM")}</span>
          </div>
          <span class="claim-time">@ ${escapeHtml(claim.timestamp_label)}</span>
        </div>
        <div class="claim-text">"${escapeHtml(claim.claim_text)}"</div>
        <div class="claim-exp">${escapeHtml(claim.explanation).replace(/\n/g, "<br/>")}</div>
        <div class="claim-meta-line">
          Severity: <span class="${severityClass(claim.severity)}">${escapeHtml(claim.severity || "Low")}</span>
          ${claim.context_gap ? `<br/><em>Context gap: ${escapeHtml(claim.context_gap)}</em>` : ""}
        </div>
        ${
          claim.correct_info
            ? `<div class="claim-fix"><strong>Verified Fact:</strong> ${escapeHtml(claim.correct_info)}</div>`
            : ""
        }
      </div>`
        )
        .join("")
    : '<div class="claim-card">No verifiable factual claims were asserted (e.g., pure question, CTA, or teaser clip).</div>';

  if (report.sources && report.sources.length > 0) {
    els.sourcesList.innerHTML = report.sources
      .map(
        (src) => `
        <a class="source-card" href="${escapeHtml(src.url)}" target="_blank" rel="noopener noreferrer">
          <div>
            <div class="source-head-row">
              <span class="source-tag">${escapeHtml(src.credibility_tag)}</span>
              <span class="tier-pill">Tier ${src.tier || 3}</span>
            </div>
            <div class="source-title">${escapeHtml(src.title)}</div>
            <div class="source-snippet">${escapeHtml(src.snippet || "Open source reference to verify.")}</div>
          </div>
          <div class="source-domain">
            ${escapeHtml(src.domain)}${src.published_date ? ` &bull; ${escapeHtml(src.published_date)}` : ""} &nearr;
          </div>
        </a>`
      )
      .join("");
  } else {
    els.sourcesList.innerHTML =
      '<div class="claim-card">No live verified external URLs returned for this check — confidence has been lowered accordingly.</div>';
  }

  els.reportDisclaimer.textContent =
    report.disclaimer ||
    "Faxx provides AI-assisted information verification based on available evidence. Results should not be considered an absolute determination of truth.";
  els.reportStats.textContent = `Checked ${report.check_count} time(s) • ${report.dispute_count} dispute(s)`;
  els.reportSection.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function submitVideoUrl(url, manualText = "", forceRefresh = false) {
  setLoading(true);
  try {
    const resp = await fetch(apiUrl("/api/check"), {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        url,
        manual_transcript: manualText || null,
        force_refresh: forceRefresh,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      showError(data.detail || "Unable to verify this link.");
      if (resp.status === 422) {
        els.fallbackBox.classList.remove("hidden");
      }
      return;
    }
    window.history.replaceState({}, "", `/check/${data.id}`);
    renderReport(data);
    loadTrending();
  } catch {
    showError("Network error while contacting FAXX backend.");
  } finally {
    setLoading(false);
  }
}

async function submitUploadedFile() {
  const file = state.selectedFile || (els.videoFileInput.files && els.videoFileInput.files[0]);
  if (!file) {
    showError("Please choose a video, audio, or caption file to upload.");
    return;
  }

  setLoading(true);
  try {
    const headers = {
      ...authHeaders(),
      "Content-Type": file.type || "application/octet-stream",
      "X-Filename": encodeURIComponent(file.name),
    };
    const titleHint = els.uploadTitleInput.value.trim();
    const manualText = els.uploadTranscriptInput.value.trim();
    if (titleHint) headers["X-Title"] = encodeURIComponent(titleHint);
    if (manualText) headers["X-Manual-Transcript"] = encodeURIComponent(manualText);

    const resp = await fetch(apiUrl("/api/upload-video"), {
      method: "POST",
      headers,
      body: file,
    });
    const data = await resp.json();
    if (!resp.ok) {
      showError(data.detail || "Unable to process uploaded media.");
      return;
    }
    window.history.replaceState({}, "", `/check/${data.id}`);
    renderReport(data);
    loadTrending();
  } catch {
    showError("Network error while uploading media to FAXX.");
  } finally {
    setLoading(false);
  }
}

function renderTrendCard(item) {
  return `
    <article class="trend-card" data-check-id="${escapeHtml(item.id)}">
      <div>
        <div class="trend-card-top">
          <span class="platform-pill">${escapeHtml(item.platform)}</span>
          <span class="verdict-badge ${verdictBadgeClass(item.overall_verdict)}">${escapeHtml(item.overall_verdict)}</span>
        </div>
        <h3>${escapeHtml(item.title)}</h3>
        <p class="trend-card-summary">${escapeHtml(item.summary)}</p>
      </div>
      <div class="trend-card-foot">
        <span>${escapeHtml(item.category)} • ${(item.sources || []).length} source(s)</span>
        <span>${item.check_count || 1} checks &rarr;</span>
      </div>
    </article>`;
}

async function loadTrending() {
  const params = new URLSearchParams();
  if (state.category !== "All") params.set("category", state.category);
  if (state.verdict !== "All") params.set("verdict", state.verdict);
  if (state.search) params.set("search", state.search);

  const resp = await fetch(apiUrl(`/api/trending?${params.toString()}`));
  if (!resp.ok) {
    els.trendingGrid.innerHTML = `<div class="claim-card">Could not load trending fact-checks right now.</div>`;
    return;
  }
  const data = await resp.json();

  els.hotTopicsBar.innerHTML = (data.topics || [])
    .slice(0, 8)
    .map(
      (t) => `
      <button type="button" class="topic-card" data-topic-id="${escapeHtml(t.sample_check_id || "")}">
        <div class="topic-card-top">
          <span>${t.pinned ? "📌 " : "🔥 "}${escapeHtml(t.topic)}</span>
          <span class="topic-score">${t.trend_score} pts • ${t.checks_count} checks</span>
        </div>
        <div class="topic-why">${escapeHtml(t.why_trending || "Trending verification activity")}</div>
      </button>`
    )
    .join("");

  if (!data.checks || data.checks.length === 0) {
    els.trendingGrid.innerHTML = `<div class="claim-card">No fact-checks match those filters yet. Paste a link above!</div>`;
    return;
  }

  els.trendingGrid.innerHTML = data.checks.map(renderTrendCard).join("");
}

async function loadHistory() {
  const resp = await fetch(apiUrl("/api/history"), { headers: authHeaders() });
  let serverChecks = [];
  let scoped = false;
  if (resp.ok) {
    const data = await resp.json();
    serverChecks = data.checks || [];
    scoped = data.scoped_to_user;
  }

  let localChecks = [];
  try {
    localChecks = JSON.parse(localStorage.getItem("faxx_history") || "[]");
  } catch {
    localChecks = [];
  }

  const seen = new Set();
  const merged = [];
  for (const item of [...localChecks, ...serverChecks]) {
    if (item && item.id && !seen.has(item.id)) {
      seen.add(item.id);
      merged.push(item);
    }
  }

  els.historySubtitle.textContent = scoped
    ? `Showing verification history saved to ${state.user?.name || "your account"}.`
    : "Showing recent checks from this browser and community checks (Sign In to sync across devices).";

  if (!merged.length) {
    els.historyGrid.innerHTML = '<div class="claim-card">No checks in your history yet. Verify a video to see it here!</div>';
    return;
  }
  els.historyGrid.innerHTML = merged.map(renderTrendCard).join("");
}

async function openCheckById(checkId) {
  if (!checkId) return;
  const resp = await fetch(apiUrl(`/api/checks/${checkId}`));
  if (!resp.ok) return;
  const data = await resp.json();
  window.history.replaceState({}, "", `/check/${data.id}`);
  renderReport(data);
}

// --- Shareable Fact Card (SRS 7.29) ---

function openFactCardModal() {
  const r = state.currentReport;
  if (!r) return;
  els.factCardPreview.innerHTML = `
    <div class="fact-card-brand">
      <span>FAXX &bull; FACTS. NOT HYPE.</span>
      <span>${escapeHtml(r.platform)} &bull; ${escapeHtml(r.category)}</span>
    </div>
    <span class="verdict-badge ${verdictBadgeClass(r.overall_verdict)}">${escapeHtml(r.verdict_badge)}</span>
    <h4>${escapeHtml(r.title)}</h4>
    <p class="trend-card-summary">${escapeHtml(r.summary)}</p>
    <div class="fact-card-meta">
      <span>Confidence: ${r.confidence_score}% (${escapeHtml(r.evidence_strength)})</span>
      <span>Severity: ${escapeHtml(r.claim_severity || "Low")}</span>
      <span>Sources: ${(r.sources || []).length}</span>
    </div>
  `;
  els.factCardModal.classList.remove("hidden");
}

function downloadFactCardPng() {
  const r = state.currentReport;
  if (!r) return;
  const canvas = els.factCardCanvas;
  const ctx = canvas.getContext("2d");

  ctx.fillStyle = "#0b0e17";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const grad = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
  grad.addColorStop(0, "rgba(124, 92, 255, 0.28)");
  grad.addColorStop(1, "rgba(0, 229, 255, 0.14)");
  ctx.fillStyle = grad;
  ctx.fillRect(24, 24, canvas.width - 48, canvas.height - 48);

  ctx.strokeStyle = "rgba(0, 229, 255, 0.45)";
  ctx.lineWidth = 2;
  ctx.strokeRect(24, 24, canvas.width - 48, canvas.height - 48);

  ctx.fillStyle = "#00e5ff";
  ctx.font = "bold 24px Segoe UI, sans-serif";
  ctx.fillText("FAXX  •  DON'T JUST WATCH. VERIFY.", 56, 74);

  const colorMap = {
    Correct: "#4ade80",
    "Partially Correct": "#fbbf24",
    Incorrect: "#f87171",
    Unverified: "#cbd5e1",
  };
  ctx.fillStyle = colorMap[r.overall_verdict] || "#ffffff";
  ctx.font = "bold 28px Segoe UI, sans-serif";
  ctx.fillText(r.verdict_badge, 56, 128);

  ctx.fillStyle = "#f3f5fa";
  ctx.font = "bold 26px Segoe UI, sans-serif";
  wrapCanvasText(ctx, r.title, 56, 182, 788, 34, 2);

  ctx.fillStyle = "#b8c1d4";
  ctx.font = "19px Segoe UI, sans-serif";
  wrapCanvasText(ctx, r.summary, 56, 268, 788, 28, 4);

  ctx.fillStyle = "#00e5ff";
  ctx.font = "bold 18px Segoe UI, sans-serif";
  ctx.fillText(
    `Confidence: ${r.confidence_score}% (${r.evidence_strength})   •   Severity: ${r.claim_severity || "Low"}   •   Sources: ${(r.sources || []).length}`,
    56,
    420
  );

  ctx.fillStyle = "#9aa3b8";
  ctx.font = "15px Segoe UI, sans-serif";
  ctx.fillText(`${window.location.origin}/check/${r.id}`, 56, 462);

  const link = document.createElement("a");
  link.download = `faxx-card-${r.id}.png`;
  link.href = canvas.toDataURL("image/png");
  link.click();
}

function wrapCanvasText(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
  const words = (text || "").split(" ");
  let line = "";
  let lineCount = 0;
  for (let i = 0; i < words.length; i++) {
    const test = line + words[i] + " ";
    if (ctx.measureText(test).width > maxWidth && i > 0) {
      ctx.fillText(line.trim(), x, y);
      line = words[i] + " ";
      y += lineHeight;
      lineCount++;
      if (lineCount >= maxLines - 1) break;
    } else {
      line = test;
    }
  }
  if (line.trim()) ctx.fillText(line.trim(), x, y);
}

// --- Admin Dashboard (SRS 7.21) ---

function setAdminPeekState(visible) {
  els.adminPasscodeModalInput.type = visible ? "text" : "password";
  els.adminPeekIconShow.classList.toggle("hidden", visible);
  els.adminPeekIconHide.classList.toggle("hidden", !visible);
  els.toggleAdminPasscodePeek.setAttribute("aria-label", visible ? "Hide passcode" : "Show passcode");
  els.toggleAdminPasscodePeek.setAttribute("title", visible ? "Hide passcode" : "Show passcode");
}

function openAdminAuthModal(errorMessage = "") {
  setAdminPeekState(false);
  if (errorMessage) {
    els.adminModalErrorBox.textContent = errorMessage;
    els.adminModalErrorBox.classList.remove("hidden");
  } else {
    els.adminModalErrorBox.classList.add("hidden");
  }
  els.adminAuthModal.classList.remove("hidden");
  setTimeout(() => els.adminPasscodeModalInput.focus(), 30);
}

function closeAdminAuthModal(returnToVerify = false) {
  els.adminAuthModal.classList.add("hidden");
  els.adminModalErrorBox.classList.add("hidden");
  els.adminPasscodeModalInput.value = "";
  setAdminPeekState(false);
  if (returnToVerify) switchView("verify");
}

function clearAdminDashboardContent() {
  els.adminStatsGrid.innerHTML = "";
  els.adminTabChecks.innerHTML = "";
  els.adminTabDisputes.innerHTML = "";
  els.adminTabSources.innerHTML = "";
  els.adminTabTopics.innerHTML = "";
  els.adminTabApi.innerHTML = "";
  els.adminTabRoles.innerHTML = "";
}

async function loadAdminDashboard(fromModal = false) {
  els.adminErrorBox.classList.add("hidden");
  let resp;
  try {
    resp = await fetch(apiUrl("/api/admin/dashboard"), { headers: adminHeaders() });
  } catch (err) {
    els.adminErrorBox.textContent = "Unable to reach FAXX backend server.";
    els.adminErrorBox.classList.remove("hidden");
    return;
  }
  if (resp.status === 403) {
    state.adminPasscode = "";
    sessionStorage.removeItem("faxx_admin_passcode");
    els.lockAdminBtn.classList.add("hidden");
    clearAdminDashboardContent();
    openAdminAuthModal(fromModal ? "Invalid Admin Passcode. Please try again." : "");
    return;
  }
  if (!resp.ok) {
    els.adminErrorBox.textContent = "Unable to load admin dashboard.";
    els.adminErrorBox.classList.remove("hidden");
    return;
  }

  if (state.adminPasscode) {
    sessionStorage.setItem("faxx_admin_passcode", state.adminPasscode);
  }
  closeAdminAuthModal(false);

  const data = await resp.json();
  els.lockAdminBtn.classList.toggle("hidden", !data.admin_protected);

  const s = data.stats;
  els.adminStatsGrid.innerHTML = `
    <div class="stat-tile"><span class="mini-label">Analysed Videos</span><strong>${s.total_videos}</strong></div>
    <div class="stat-tile"><span class="mini-label">Extracted Claims</span><strong>${s.total_claims}</strong></div>
    <div class="stat-tile"><span class="mini-label">Open Disputes</span><strong>${s.open_disputes}</strong></div>
    <div class="stat-tile"><span class="mini-label">Flagged Checks</span><strong>${s.flagged_videos}</strong></div>
    <div class="stat-tile"><span class="mini-label">Users</span><strong>${s.total_users}</strong></div>
    <div class="stat-tile"><span class="mini-label">API Calls Logged</span><strong>${s.total_api_calls}</strong></div>
  `;

  renderAdminChecks(data.checks || []);
  renderAdminDisputes(data.disputes || []);
  renderAdminSources(data.trusted_sources || []);
  renderAdminTopics(data.trending_topics || []);
  renderAdminApi(data.api_usage || [], data.ai_mode, data.api_keys_status || [], data.api_summary || null);
  renderAdminRoles(data.api_role_mapping || [], data.api_keys_status || []);
}

function renderAdminChecks(checks) {
  els.adminTabChecks.innerHTML = `
    <table class="admin-table">
      <thead><tr><th>Video</th><th>Verdict</th><th>Stats</th><th>Actions</th></tr></thead>
      <tbody>
        ${checks
          .map(
            (c) => `
          <tr>
            <td>
              <strong>${escapeHtml(c.title)}</strong><br/>
              <span class="stats-text">${escapeHtml(c.platform)} &bull; ${escapeHtml(c.category)} ${c.flagged_for_review ? " &bull; 🚩 Flagged" : ""}</span>
            </td>
            <td>
              <select class="admin-verdict-select" data-check-id="${escapeHtml(c.id)}">
                ${["Correct", "Partially Correct", "Incorrect", "Unverified"]
                  .map((v) => `<option value="${v}" ${v === c.overall_verdict ? "selected" : ""}>${v}</option>`)
                  .join("")}
              </select>
            </td>
            <td>${c.check_count} checks &bull; ${c.dispute_count} disputes</td>
            <td class="admin-actions-cell">
              <button type="button" class="btn-secondary admin-open-check" data-id="${escapeHtml(c.id)}">View</button>
              <button type="button" class="btn-danger admin-delete-check" data-id="${escapeHtml(c.id)}">Delete</button>
            </td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function renderAdminDisputes(disputes) {
  if (!disputes.length) {
    els.adminTabDisputes.innerHTML = '<p class="stats-text">No user disputes or flagged reports logged yet.</p>';
    return;
  }
  els.adminTabDisputes.innerHTML = `
    <table class="admin-table">
      <thead><tr><th>Video</th><th>Reason</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>
        ${disputes
          .map(
            (d) => `
          <tr>
            <td><strong>${escapeHtml(d.video_title || d.check_id)}</strong></td>
            <td>${escapeHtml(d.reason)}</td>
            <td><span class="cached-pill">${escapeHtml(d.status)}</span></td>
            <td class="admin-actions-cell">
              <button type="button" class="btn-secondary admin-resolve-dispute" data-id="${d.id}" data-status="resolved">Resolve</button>
              <button type="button" class="btn-ghost admin-resolve-dispute" data-id="${d.id}" data-status="dismissed">Dismiss</button>
            </td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function renderAdminSources(sources) {
  els.adminTabSources.innerHTML = `
    <form id="adminAddSourceForm" class="admin-form">
      <input type="text" id="srcDomain" placeholder="Domain (e.g. icmr.gov.in)" required />
      <input type="text" id="srcName" placeholder="Source Name (e.g. ICMR)" required />
      <select id="srcTier">
        <option value="1">Tier 1 — Official / Research</option>
        <option value="2" selected>Tier 2 — Fact-Check / Reputable News</option>
        <option value="3">Tier 3 — General Web</option>
      </select>
      <select id="srcStatus">
        <option value="trusted">Trusted</option>
        <option value="blocked">Blocked</option>
      </select>
      <button type="submit" class="btn-primary">Save Source Rule</button>
    </form>
    <table class="admin-table">
      <thead><tr><th>Domain</th><th>Name</th><th>Tier</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>
        ${sources
          .map(
            (s) => `
          <tr>
            <td><strong>${escapeHtml(s.domain)}</strong></td>
            <td>${escapeHtml(s.name)}</td>
            <td>Tier ${s.tier} (${escapeHtml(s.source_type)})</td>
            <td><span class="cached-pill">${escapeHtml(s.status)}</span></td>
            <td><button type="button" class="btn-danger admin-delete-source" data-id="${s.id}">Remove</button></td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function renderAdminTopics(topics) {
  els.adminTabTopics.innerHTML = `
    <table class="admin-table">
      <thead><tr><th>Topic</th><th>Category</th><th>Score / Checks</th><th>Visibility</th><th>Actions</th></tr></thead>
      <tbody>
        ${topics
          .map(
            (t) => `
          <tr>
            <td><strong>${escapeHtml(t.topic)}</strong><br/><span class="stats-text">${escapeHtml(t.why_trending || "")}</span></td>
            <td>${escapeHtml(t.category)}</td>
            <td>${t.trend_score} pts &bull; ${t.checks_count} checks</td>
            <td>${t.pinned ? "📌 Pinned" : "Standard"} ${t.hidden ? " (Hidden)" : ""}</td>
            <td class="admin-actions-cell">
              <button type="button" class="btn-secondary admin-topic-toggle" data-id="${t.id}" data-field="pinned" data-val="${!t.pinned}">
                ${t.pinned ? "Unpin" : "Pin"}
              </button>
              <button type="button" class="btn-ghost admin-topic-toggle" data-id="${t.id}" data-field="hidden" data-val="${!t.hidden}">
                ${t.hidden ? "Unhide" : "Hide"}
              </button>
            </td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
}

function apiKeyStatusClass(status) {
  if (status === "Working") return "badge-correct";
  if (status === "Not Working") return "badge-incorrect";
  return "badge-unverified";
}

function renderAdminApi(logs, aiMode, apiKeysStatus = [], apiSummary = null) {
  const rowSumCalls = logs.reduce((acc, l) => acc + Number(l.calls || 0), 0);
  const rowSumErrors = logs.reduce((acc, l) => acc + Number(l.errors || 0), 0);
  const totalCalls = apiSummary ? Number(apiSummary.total_calls ?? rowSumCalls) : rowSumCalls;
  const aiCalls = apiSummary ? Number(apiSummary.ai_model_calls ?? 0) : logs.filter((l) => String(l.endpoint || "").startsWith("llm:")).reduce((a, l) => a + Number(l.calls || 0), 0);
  const cacheHits = apiSummary ? Number(apiSummary.cache_hits ?? 0) : logs.filter((l) => l.provider === "cache").reduce((a, l) => a + Number(l.calls || 0), 0);
  const totalErrors = apiSummary ? Number(apiSummary.total_errors ?? rowSumErrors) : rowSumErrors;

  els.adminTabApi.innerHTML = `
    <p class="stats-text" style="margin-bottom:12px;">Active AI Provider: <strong>${escapeHtml(aiMode)}</strong></p>
    <h4 style="margin-bottom:8px;font-size:0.92rem;">API Key Health Status</h4>
    <table class="admin-table" style="margin-bottom:18px;">
      <thead><tr><th>Service</th><th>Env Variable</th><th>Working For</th><th>Key</th><th>Status</th><th>Details</th></tr></thead>
      <tbody>
        ${
          apiKeysStatus.length
            ? apiKeysStatus
                .map(
                  (k) => `
              <tr>
                <td><strong>${escapeHtml(k.label)}</strong></td>
                <td><code>${escapeHtml(k.env_name)}</code></td>
                <td class="stats-text">${escapeHtml(k.purpose || "")}</td>
                <td><code>${escapeHtml(k.masked || "—")}</code></td>
                <td><span class="verdict-badge ${apiKeyStatusClass(k.status)}">${escapeHtml(k.status)}</span></td>
                <td class="stats-text">${escapeHtml(k.detail || "")}</td>
              </tr>`
                )
                .join("")
            : '<tr><td colspan="6">API key status unavailable.</td></tr>'
        }
      </tbody>
    </table>
    <h4 style="margin-bottom:8px;font-size:0.92rem;">Endpoint Usage</h4>
    <table class="admin-table">
      <thead><tr><th>Endpoint</th><th>Provider / Mode</th><th>Calls</th><th>Avg Latency</th><th>Errors</th></tr></thead>
      <tbody>
        ${
          logs.length
            ? logs
                .map(
                  (l) => `
              <tr>
                <td><code>${escapeHtml(l.endpoint)}</code></td>
                <td>${escapeHtml(l.provider)}</td>
                <td>${l.calls}</td>
                <td>${l.avg_latency_ms || 0} ms</td>
                <td>${l.errors || 0}</td>
              </tr>`
                )
                .join("")
            : '<tr><td colspan="5">No API usage logged yet during this database session.</td></tr>'
        }
      </tbody>
      <tfoot>
        <tr class="api-total-row">
          <td colspan="2"><strong>Total API Calls</strong></td>
          <td><strong>${totalCalls}</strong></td>
          <td>—</td>
          <td><strong>${totalErrors}</strong></td>
        </tr>
      </tfoot>
    </table>
    <div class="api-calls-summary">
      <div class="api-calls-tile"><span class="mini-label">Total API Calls</span><strong>${totalCalls}</strong></div>
      <div class="api-calls-tile"><span class="mini-label">AI Model Calls</span><strong>${aiCalls}</strong></div>
      <div class="api-calls-tile"><span class="mini-label">Cache Hits</span><strong>${cacheHits}</strong></div>
      <div class="api-calls-tile"><span class="mini-label">Total Errors</span><strong>${totalErrors}</strong></div>
    </div>`;
}

function renderAdminRoles(roleMapping = [], apiKeysStatus = []) {
  els.adminTabRoles.innerHTML = `
    <h4 style="margin-bottom:8px;font-size:0.92rem;">Which API Is Working For What</h4>
    <table class="admin-table" style="margin-bottom:18px;">
      <thead><tr><th>System Feature</th><th>Currently Active API</th><th>Fallback Chain</th><th>State</th></tr></thead>
      <tbody>
        ${
          roleMapping.length
            ? roleMapping
                .map(
                  (r) => `
              <tr>
                <td><strong>${escapeHtml(r.feature)}</strong></td>
                <td>${escapeHtml(r.active_api)}</td>
                <td class="stats-text">${escapeHtml(r.fallback_chain)}</td>
                <td><span class="verdict-badge ${r.status === "Working" ? "badge-correct" : "badge-partial"}">${escapeHtml(r.status)}</span></td>
              </tr>`
                )
                .join("")
            : '<tr><td colspan="4">Role mapping unavailable.</td></tr>'
        }
      </tbody>
    </table>
    <h4 style="margin-bottom:8px;font-size:0.92rem;">API Keys &amp; Responsibilities</h4>
    <table class="admin-table">
      <thead><tr><th>API / Service</th><th>Working For</th><th>Status</th></tr></thead>
      <tbody>
        ${
          apiKeysStatus.length
            ? apiKeysStatus
                .map(
                  (k) => `
              <tr>
                <td><strong>${escapeHtml(k.label)}</strong><br/><code class="stats-text">${escapeHtml(k.env_name)}</code></td>
                <td>${escapeHtml(k.purpose || "")}</td>
                <td><span class="verdict-badge ${apiKeyStatusClass(k.status)}">${escapeHtml(k.status)}</span></td>
              </tr>`
                )
                .join("")
            : '<tr><td colspan="3">API key status unavailable.</td></tr>'
        }
      </tbody>
    </table>`;
}

// --- Auth ---

async function refreshAuthStatus() {
  if (!state.token) {
    state.user = null;
    els.authBtn.textContent = "Sign In";
    return;
  }
  const resp = await fetch(apiUrl("/api/auth/me"), { headers: authHeaders() });
  if (resp.ok) {
    const data = await resp.json();
    if (data.authenticated && data.user) {
      state.user = data.user;
      els.authBtn.textContent = data.user.name.split(" ")[0];
      return;
    }
  }
  localStorage.removeItem("faxx_token");
  state.token = "";
  state.user = null;
  els.authBtn.textContent = "Sign In";
}

function setAuthPeekState(visible) {
  els.authPasswordInput.type = visible ? "text" : "password";
  els.authPeekIconShow.classList.toggle("hidden", visible);
  els.authPeekIconHide.classList.toggle("hidden", !visible);
  els.toggleAuthPasswordPeek.setAttribute("aria-label", visible ? "Hide password" : "Show password");
  els.toggleAuthPasswordPeek.setAttribute("title", visible ? "Hide password" : "Show password");
}

function openAuthModal() {
  els.authErrorBox.classList.add("hidden");
  setAuthPeekState(false);
  if (state.user) {
    els.authForm.classList.add("hidden");
    els.authSignedInBox.classList.remove("hidden");
    els.authModalTitle.textContent = "FAXX Account";
    els.authUserSummary.textContent = `Signed in as ${state.user.name} (${state.user.email})`;
  } else {
    els.authForm.classList.remove("hidden");
    els.authSignedInBox.classList.add("hidden");
    els.authModalTitle.textContent = state.authMode === "register" ? "Create FAXX Account" : "Sign In to FAXX";
  }
  els.authModal.classList.remove("hidden");
}

// --- Event Listeners ---

document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

document.querySelectorAll(".mode-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.inputMode = btn.dataset.inputMode;
    document.querySelectorAll(".mode-tab").forEach((b) => b.classList.toggle("active", b === btn));
    els.checkForm.classList.toggle("hidden", state.inputMode !== "url");
    els.uploadForm.classList.toggle("hidden", state.inputMode !== "upload");
    els.errorBox.classList.add("hidden");
  });
});

els.toggleFallbackBtn.addEventListener("click", () => {
  if (state.inputMode !== "url") {
    document.querySelector('.mode-tab[data-input-mode="url"]').click();
    els.fallbackBox.classList.remove("hidden");
  } else {
    els.fallbackBox.classList.toggle("hidden");
  }
});

els.checkForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const url = els.videoUrlInput.value.trim();
  if (!url) return;
  submitVideoUrl(url, els.manualTranscriptInput.value.trim(), false);
});

els.videoFileInput.addEventListener("change", () => {
  const file = els.videoFileInput.files && els.videoFileInput.files[0];
  state.selectedFile = file || null;
  els.uploadFileLabel.textContent = file
    ? `Selected: ${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`
    : "Choose or drop video, audio, or caption file";
});

els.uploadForm.addEventListener("submit", (e) => {
  e.preventDefault();
  submitUploadedFile();
});

els.tierHelpBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  els.tierHelpTooltip.classList.toggle("hidden");
});

document.addEventListener("click", (e) => {
  if (!els.tierHelpTooltip.classList.contains("hidden") && !e.target.closest(".tier-summary-wrap")) {
    els.tierHelpTooltip.classList.add("hidden");
  }
});

document.querySelectorAll(".chip-sample").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelector('.mode-tab[data-input-mode="url"]').click();
    const url = btn.dataset.url;
    els.videoUrlInput.value = url;
    submitVideoUrl(url);
  });
});

els.claimTimelineBar.addEventListener("click", (e) => {
  const node = e.target.closest(".timeline-node");
  if (!node) return;
  const card = document.getElementById(`claimCard_${node.dataset.claimIdx}`);
  if (!card) return;
  document.querySelectorAll(".claim-card").forEach((c) => c.classList.remove("highlight-pulse"));
  card.classList.add("highlight-pulse");
  card.scrollIntoView({ behavior: "smooth", block: "center" });
});

els.closeReportBtn.addEventListener("click", () => {
  els.reportSection.classList.add("hidden");
  window.history.replaceState({}, "", "/");
});

els.copyShareBtn.addEventListener("click", async () => {
  if (!state.currentReport) return;
  const shareUrl = `${window.location.origin}/check/${state.currentReport.id}`;
  try {
    await navigator.clipboard.writeText(shareUrl);
    els.copyShareBtn.textContent = "Copied!";
    setTimeout(() => {
      els.copyShareBtn.textContent = "Copy Link";
    }, 1800);
  } catch {
    window.prompt("Copy this FAXX report link:", shareUrl);
  }
});

els.openFactCardBtn.addEventListener("click", openFactCardModal);
els.closeFactCardModal.addEventListener("click", () => els.factCardModal.classList.add("hidden"));
els.downloadCardBtn.addEventListener("click", downloadFactCardPng);
els.copyCardSummaryBtn.addEventListener("click", async () => {
  const r = state.currentReport;
  if (!r) return;
  const txt = `FAXX Check: ${r.title}\nVerdict: ${r.verdict_badge} (${r.confidence_score}% confidence)\n${r.summary}\n${window.location.origin}/check/${r.id}`;
  try {
    await navigator.clipboard.writeText(txt);
    els.copyCardSummaryBtn.textContent = "Copied!";
    setTimeout(() => (els.copyCardSummaryBtn.textContent = "Copy Summary Text"), 1600);
  } catch {
    window.prompt("Copy card summary:", txt);
  }
});

els.openDisputeBtn.addEventListener("click", () => {
  els.disputeForm.classList.toggle("hidden");
});

els.disputeForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.currentReport) return;
  const reason = els.disputeReasonInput.value.trim();
  const resp = await fetch(apiUrl(`/api/checks/${state.currentReport.id}/dispute`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
  if (resp.ok) {
    const data = await resp.json();
    els.disputeReasonInput.value = "";
    els.disputeForm.classList.add("hidden");
    els.reportStats.textContent = `Dispute logged for admin review (${data.dispute_count} total)`;
  }
});

document.querySelectorAll("#categoryFilters .filter-chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#categoryFilters .filter-chip").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.category = btn.dataset.category;
    loadTrending();
  });
});

document.querySelectorAll("#verdictFilters .filter-chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#verdictFilters .filter-chip").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.verdict = btn.dataset.verdict;
    loadTrending();
  });
});

els.trendingSearch.addEventListener("input", (e) => {
  state.search = e.target.value;
  loadTrending();
});

els.trendingGrid.addEventListener("click", (e) => {
  const card = e.target.closest(".trend-card");
  if (card) openCheckById(card.dataset.checkId);
});

els.historyGrid.addEventListener("click", (e) => {
  const card = e.target.closest(".trend-card");
  if (card) openCheckById(card.dataset.checkId);
});

els.hotTopicsBar.addEventListener("click", (e) => {
  const card = e.target.closest(".topic-card");
  if (card && card.dataset.topicId) openCheckById(card.dataset.topicId);
});

els.refreshHistoryBtn.addEventListener("click", loadHistory);

// Admin Events
els.reloadAdminBtn.addEventListener("click", () => loadAdminDashboard(false));
document.querySelectorAll("[data-admin-tab]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const tab = btn.dataset.adminTab;
    state.activeAdminTab = tab;
    document.querySelectorAll("[data-admin-tab]").forEach((b) => b.classList.toggle("active", b === btn));
    els.adminTabChecks.classList.toggle("hidden", tab !== "checks");
    els.adminTabDisputes.classList.toggle("hidden", tab !== "disputes");
    els.adminTabSources.classList.toggle("hidden", tab !== "sources");
    els.adminTabTopics.classList.toggle("hidden", tab !== "topics");
    els.adminTabApi.classList.toggle("hidden", tab !== "api");
    els.adminTabRoles.classList.toggle("hidden", tab !== "roles");
  });
});

els.adminView.addEventListener("change", async (e) => {
  if (e.target.classList.contains("admin-verdict-select")) {
    const checkId = e.target.dataset.checkId;
    await fetch(apiUrl(`/api/admin/checks/${checkId}`), {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...adminHeaders() },
      body: JSON.stringify({ overall_verdict: e.target.value, flagged_for_review: false }),
    });
    loadAdminDashboard();
    loadTrending();
  }
});

els.adminView.addEventListener("click", async (e) => {
  if (e.target.classList.contains("admin-open-check")) {
    openCheckById(e.target.dataset.id);
  } else if (e.target.classList.contains("admin-delete-check")) {
    await fetch(apiUrl(`/api/admin/checks/${e.target.dataset.id}`), { method: "DELETE", headers: adminHeaders() });
    loadAdminDashboard();
    loadTrending();
  } else if (e.target.classList.contains("admin-resolve-dispute")) {
    await fetch(apiUrl(`/api/admin/disputes/${e.target.dataset.id}/resolve`), {
      method: "POST",
      headers: { "Content-Type": "application/json", ...adminHeaders() },
      body: JSON.stringify({ status: e.target.dataset.status, admin_note: "Reviewed via Admin Dashboard" }),
    });
    loadAdminDashboard();
  } else if (e.target.classList.contains("admin-delete-source")) {
    await fetch(apiUrl(`/api/admin/sources/${e.target.dataset.id}`), { method: "DELETE", headers: adminHeaders() });
    loadAdminDashboard();
  } else if (e.target.classList.contains("admin-topic-toggle")) {
    const field = e.target.dataset.field;
    const val = e.target.dataset.val === "true";
    await fetch(apiUrl(`/api/admin/topics/${e.target.dataset.id}`), {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...adminHeaders() },
      body: JSON.stringify({ [field]: val }),
    });
    loadAdminDashboard();
    loadTrending();
  }
});

els.adminView.addEventListener("submit", async (e) => {
  if (e.target.id === "adminAddSourceForm") {
    e.preventDefault();
    await fetch(apiUrl("/api/admin/sources"), {
      method: "POST",
      headers: { "Content-Type": "application/json", ...adminHeaders() },
      body: JSON.stringify({
        domain: document.getElementById("srcDomain").value.trim(),
        name: document.getElementById("srcName").value.trim(),
        tier: Number(document.getElementById("srcTier").value),
        source_type: document.getElementById("srcTier").value === "1" ? "Official / Research" : "Trusted News / Fact-Check",
        status: document.getElementById("srcStatus").value,
      }),
    });
    loadAdminDashboard();
  }
});

// Admin Passcode Modal Events
els.toggleAdminPasscodePeek.addEventListener("click", () => {
  const isHidden = els.adminPasscodeModalInput.type === "password";
  setAdminPeekState(isHidden);
  els.adminPasscodeModalInput.focus();
});

els.toggleAuthPasswordPeek.addEventListener("click", () => {
  const isHidden = els.authPasswordInput.type === "password";
  setAuthPeekState(isHidden);
  els.authPasswordInput.focus();
});

els.adminAuthForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = els.adminPasscodeModalInput.value.trim();
  if (!code) return;
  state.adminPasscode = code;
  await loadAdminDashboard(true);
});

els.closeAdminAuthModal.addEventListener("click", () => closeAdminAuthModal(true));
els.cancelAdminAuthBtn.addEventListener("click", () => closeAdminAuthModal(true));

els.lockAdminBtn.addEventListener("click", () => {
  state.adminPasscode = "";
  sessionStorage.removeItem("faxx_admin_passcode");
  els.lockAdminBtn.classList.add("hidden");
  clearAdminDashboardContent();
  openAdminAuthModal();
});

// Auth Modal Events
els.authBtn.addEventListener("click", openAuthModal);
els.closeAuthModal.addEventListener("click", () => els.authModal.classList.add("hidden"));

document.querySelectorAll("[data-auth-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.authMode = btn.dataset.authMode;
    document.querySelectorAll("[data-auth-mode]").forEach((b) => b.classList.toggle("active", b === btn));
    const isReg = state.authMode === "register";
    els.authNameInput.classList.toggle("hidden", !isReg);
    els.authNameInput.required = isReg;
    els.authModalTitle.textContent = isReg ? "Create FAXX Account" : "Sign In to FAXX";
    els.authSubmitBtn.textContent = isReg ? "Create Account" : "Sign In";
  });
});

els.authForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.authErrorBox.classList.add("hidden");
  const isReg = state.authMode === "register";
  const endpoint = isReg ? "/api/auth/register" : "/api/auth/login";
  const payload = isReg
    ? {
        name: els.authNameInput.value.trim(),
        email: els.authEmailInput.value.trim(),
        password: els.authPasswordInput.value,
      }
    : {
        email: els.authEmailInput.value.trim(),
        password: els.authPasswordInput.value,
      };
  const resp = await fetch(apiUrl(endpoint), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (!resp.ok) {
    els.authErrorBox.textContent = data.detail || "Authentication failed.";
    els.authErrorBox.classList.remove("hidden");
    return;
  }
  state.token = data.token;
  localStorage.setItem("faxx_token", data.token);
  await refreshAuthStatus();
  els.authModal.classList.add("hidden");
  if (state.activeView === "history") loadHistory();
});

els.logoutBtn.addEventListener("click", () => {
  localStorage.removeItem("faxx_token");
  state.token = "";
  state.user = null;
  els.authBtn.textContent = "Sign In";
  els.authModal.classList.add("hidden");
  if (state.activeView === "history") loadHistory();
});

// Boot
refreshAuthStatus();
loadTrending();
if (window.location.pathname.startsWith("/check/")) {
  const idFromPath = window.location.pathname.split("/check/")[1];
  if (idFromPath) openCheckById(idFromPath);
} else if (window.location.pathname === "/admin") {
  switchView("admin", false);
} else if (window.location.pathname === "/history") {
  switchView("history", false);
}
