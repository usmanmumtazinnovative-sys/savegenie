(() => {
  const PLATFORMS = [
    "YouTube",
    "TikTok",
    "Instagram",
    "Facebook",
    "Reddit",
    "X / Twitter",
    "Vimeo",
    "SoundCloud",
  ];

  const ICONS = {
    paste: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/></svg>`,
    download: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  };

  // DOM Elements
  const rotatingEl = document.getElementById("rotating-platform");
  const heroForm = document.getElementById("hero-form");
  const urlInput = document.getElementById("url-input");
  const clearBtn = document.getElementById("clear-input-btn");
  const heroActionBtn = document.getElementById("hero-action-btn");
  const heroBtnIcon = document.getElementById("hero-btn-icon");
  const heroBtnLabel = document.getElementById("hero-btn-label");
  const cookiesBrowserEl = document.getElementById("cookies-browser");
  const cookiesFileInput = document.getElementById("cookies-file-input");
  const cookiesUploadBtn = document.getElementById("cookies-upload-btn");
  const cookiesAttached = document.getElementById("cookies-attached");
  const cookiesFilename = document.getElementById("cookies-filename");
  const cookiesClearBtn = document.getElementById("cookies-clear-btn");
  const heroAlert = document.getElementById("hero-alert");

  const resultPanel = document.getElementById("result-panel");
  const inspectLoading = document.getElementById("inspect-loading");
  const mediaCard = document.getElementById("media-card");
  const mediaThumb = document.getElementById("media-thumb");
  const mediaPlatform = document.getElementById("media-platform");
  const mediaDuration = document.getElementById("media-duration");
  const mediaTitle = document.getElementById("media-title");
  const mediaMeta = document.getElementById("media-meta");
  const optionsList = document.getElementById("options-list");
  const formatTabs = document.querySelectorAll(".format-tab");

  const progressBox = document.getElementById("download-progress-box");
  const progressStatus = document.getElementById("progress-status");
  const progressStats = document.getElementById("progress-stats");
  const progressFill = document.getElementById("progress-fill");
  const progressActions = document.getElementById("progress-actions");
  const saveFileLink = document.getElementById("save-file-link");
  const savedFilenameLabel = document.getElementById("saved-filename-label");

  // History Drawer
  const historyBtn = document.getElementById("nav-history-btn");
  const historyBadge = document.getElementById("history-badge");
  const historyDrawer = document.getElementById("history-drawer");
  const historyBackdrop = document.getElementById("history-backdrop");
  const closeHistoryBtn = document.getElementById("close-history-btn");
  const historyList = document.getElementById("history-list");
  const clearHistoryBtn = document.getElementById("clear-history-btn");

  // Metadata Remover
  const metaDropzone = document.getElementById("meta-dropzone");
  const metaFileInput = document.getElementById("meta-file-input");
  const metaChooseBtn = document.getElementById("meta-choose-btn");
  const metaError = document.getElementById("meta-error");
  const metaPreviewBadge = document.getElementById("meta-preview-badge");
  const metaPreviewName = document.getElementById("meta-preview-name");
  const metaPreviewSizes = document.getElementById("meta-preview-sizes");
  const metaStatusPill = document.getElementById("meta-status-pill");
  const metaDiffTable = document.getElementById("meta-diff-table");
  const metaDownloadWrap = document.getElementById("meta-download-wrap");
  const metaDownloadLink = document.getElementById("meta-download-link");

  // State
  let currentMedia = null;
  let currentTab = "video";
  let activePollTimer = null;
  let isOnlineMode = false;
  let activeCookieToken = null;
  const WEB_HISTORY_KEY = "savegenie_web_history_v1";

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatNumber(n) {
    if (!n && n !== 0) return "";
    return new Intl.NumberFormat().format(n);
  }

  // 1. Rotating Hero Platform Name
  let platformIdx = 0;
  setInterval(() => {
    rotatingEl.classList.add("fading");
    setTimeout(() => {
      platformIdx = (platformIdx + 1) % PLATFORMS.length;
      rotatingEl.textContent = PLATFORMS[platformIdx];
      rotatingEl.classList.remove("fading");
    }, 230);
  }, 2600);

  // 2. Check Server Health & Adapt UI for Local vs Online Web Server
  async function loadHealth() {
    try {
      const res = await fetch("/api/health");
      const data = await res.json();
      isOnlineMode = Boolean(data.online_mode);
      const banner = document.getElementById("health-banner-text");
      const badge = document.getElementById("engine-badge");
      const brandTag = document.getElementById("brand-mode-tag");

      if (isOnlineMode) {
        if (brandTag) brandTag.textContent = "LIVE";
        document.getElementById("nav-open-folder")?.classList.add("hidden");
        document.getElementById("drawer-open-folder")?.classList.add("hidden");
        document.getElementById("result-open-folder")?.classList.add("hidden");
        if (cookiesBrowserEl) cookiesBrowserEl.classList.add("hidden");
        banner.textContent = data.ffmpeg
          ? `SAVEGENIE ONLINE · FREE HD & 4K DOWNLOADER · FFMPEG ACTIVE`
          : `SAVEGENIE ONLINE · FREE VIDEO DOWNLOADER`;
        badge.textContent = "FREE FOREVER · HD & 4K ENGINE";
      } else {
        if (data.ffmpeg) {
          banner.textContent = `SAVEGENIE LOCAL READY · YT-DLP ${data.yt_dlp_version} · FFMPEG HD/4K MERGING ACTIVE`;
          badge.textContent = "LOCALHOST · YT-DLP + FFMPEG READY";
        } else {
          banner.textContent = `SAVEGENIE LOCAL READY · YT-DLP ${data.yt_dlp_version} · BASIC MP4 MODE`;
          badge.textContent = "LOCALHOST · YT-DLP READY";
        }
      }
      loadHistory();
    } catch {
      // Ignore if offline
    }
  }

  // Optional cookies.txt Upload Handler
  if (cookiesUploadBtn && cookiesFileInput) {
    cookiesUploadBtn.addEventListener("click", () => cookiesFileInput.click());
    cookiesFileInput.addEventListener("change", async () => {
      const file = cookiesFileInput.files?.[0];
      cookiesFileInput.value = "";
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      try {
        const res = await fetch("/api/cookies/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Invalid cookies.txt file.");
        activeCookieToken = data.cookie_token;
        cookiesFilename.textContent = data.filename || "cookies.txt";
        cookiesAttached.classList.remove("hidden");
        cookiesUploadBtn.classList.add("hidden");
        showAlert("Session cookies attached for this session (auto-deleted after 30 min).", "info");
      } catch (err) {
        showAlert(err.message || "Could not upload cookies file.");
      }
    });
  }

  if (cookiesClearBtn) {
    cookiesClearBtn.addEventListener("click", async () => {
      if (activeCookieToken) {
        fetch(`/api/cookies/${activeCookieToken}`, { method: "DELETE" }).catch(() => {});
        activeCookieToken = null;
      }
      cookiesAttached.classList.add("hidden");
      cookiesUploadBtn.classList.remove("hidden");
      showAlert("");
    });
  }

  // 3. Dynamic Paste <-> Download Pill Button
  function syncInputButton() {
    const hasText = urlInput.value.trim().length > 0;
    clearBtn.classList.toggle("hidden", !hasText);
    if (hasText) {
      heroActionBtn.dataset.mode = "download";
      heroActionBtn.type = "submit";
      heroBtnIcon.innerHTML = ICONS.download;
      heroBtnLabel.textContent = "Download";
    } else {
      heroActionBtn.dataset.mode = "paste";
      heroActionBtn.type = "button";
      heroBtnIcon.innerHTML = ICONS.paste;
      heroBtnLabel.textContent = "Paste";
    }
  }

  function showAlert(msg, type = "error") {
    if (!msg) {
      heroAlert.classList.add("hidden");
      return;
    }
    heroAlert.textContent = msg;
    heroAlert.classList.toggle("info", type === "info");
    heroAlert.classList.remove("hidden");
  }

  urlInput.addEventListener("input", () => {
    showAlert("");
    syncInputButton();
  });

  clearBtn.addEventListener("click", () => {
    urlInput.value = "";
    showAlert("");
    syncInputButton();
    urlInput.focus();
  });

  heroActionBtn.addEventListener("click", async () => {
    if (heroActionBtn.dataset.mode !== "paste") return;
    try {
      const clip = await navigator.clipboard.readText();
      if (clip && clip.trim()) {
        urlInput.value = clip.trim();
        syncInputButton();
        inspectVideo(clip.trim());
      } else {
        showAlert("Your clipboard is empty — copy a video URL first, or paste it manually with Ctrl+V.", "info");
        urlInput.focus();
      }
    } catch {
      showAlert("Browser clipboard access requires manual paste — press Ctrl+V inside the box.", "info");
      urlInput.focus();
    }
  });

  heroForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = urlInput.value.trim();
    if (!val) {
      urlInput.focus();
      return;
    }
    inspectVideo(val);
  });

  // Final Stop CTA Form
  document.getElementById("final-cta-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const finalInput = document.getElementById("final-url-input");
    const val = finalInput.value.trim();
    if (val) {
      urlInput.value = val;
      syncInputButton();
      window.scrollTo({ top: 0, behavior: "smooth" });
      inspectVideo(val);
    } else {
      window.scrollTo({ top: 0, behavior: "smooth" });
      setTimeout(() => urlInput.focus(), 350);
    }
  });

  // 4. Inspect URL via Backend
  async function inspectVideo(url) {
    showAlert("");
    if (activePollTimer) {
      clearInterval(activePollTimer);
      activePollTimer = null;
    }
    resultPanel.classList.remove("hidden");
    inspectLoading.classList.remove("hidden");
    mediaCard.classList.add("hidden");
    progressBox.classList.add("hidden");
    heroActionBtn.disabled = true;

    try {
      const cookies_browser = !isOnlineMode && cookiesBrowserEl ? cookiesBrowserEl.value || null : null;
      const res = await fetch("/api/inspect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, cookies_browser, cookie_token: activeCookieToken }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Could not analyze that link.");
      }

      currentMedia = data;
      currentTab = "video";
      renderMediaCard(data);
      inspectLoading.classList.add("hidden");
      mediaCard.classList.remove("hidden");
      resultPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      inspectLoading.classList.add("hidden");
      resultPanel.classList.add("hidden");
      showAlert(err.message || "Could not inspect this URL.");
    } finally {
      heroActionBtn.disabled = false;
    }
  }

  function renderMediaCard(media) {
    mediaTitle.textContent = media.title || "Untitled Video";
    mediaPlatform.textContent = (media.platform || "WEB").toUpperCase();

    if (media.thumbnail) {
      mediaThumb.src = media.thumbnail;
      mediaThumb.style.display = "block";
    } else {
      mediaThumb.removeAttribute("src");
      mediaThumb.style.display = "none";
    }

    if (media.duration_string) {
      mediaDuration.textContent = media.duration_string;
      mediaDuration.classList.remove("hidden");
    } else {
      mediaDuration.classList.add("hidden");
    }

    const metaParts = [];
    if (media.uploader) metaParts.push(`<span>By <strong>${escapeHtml(media.uploader)}</strong></span>`);
    if (media.view_count) metaParts.push(`<span>${formatNumber(media.view_count)} views</span>`);
    mediaMeta.innerHTML = metaParts.join(`<span class="muted">·</span>`);

    const videoTab = document.querySelector('.format-tab[data-tab="video"]');
    const gifTab = document.querySelector('.format-tab[data-tab="extra"]');
    if (videoTab) {
      videoTab.classList.toggle("hidden", !(media.options.video && media.options.video.length));
    }
    if (gifTab) {
      gifTab.classList.toggle("hidden", !(media.options.extra && media.options.extra.length));
    }

    setActiveTab(media.default_tab || (media.options.video?.length ? "video" : "audio"));
  }

  function setActiveTab(tab) {
    currentTab = tab;
    formatTabs.forEach((btn) => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    renderOptions();
  }

  formatTabs.forEach((btn) => {
    btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
  });

  function renderOptions() {
    if (!currentMedia) return;
    const list = currentMedia.options[currentTab] || [];
    if (!list.length) {
      optionsList.innerHTML = `<div class="muted" style="padding:14px;">No formats available in this category.</div>`;
      return;
    }

    optionsList.innerHTML = list
      .map(
        (opt) => `
      <div class="option-row ${opt.recommended ? "recommended" : ""}">
        <div class="option-info">
          <span class="option-ext">${escapeHtml(opt.ext)}</span>
          <div>
            <div class="option-label">${escapeHtml(opt.label)}</div>
            <div class="option-sub">${escapeHtml(opt.badge)}${opt.fps && opt.fps >= 50 ? ` · ${opt.fps}fps` : ""}</div>
          </div>
          ${opt.recommended ? `<span class="rec-badge">BEST</span>` : ""}
        </div>
        <div class="option-right">
          <span class="option-size">${escapeHtml(opt.size || "Auto")}</span>
          <button
            type="button"
            class="btn-accent option-dl-btn"
            data-mode="${escapeHtml(opt.mode)}"
            data-quality="${escapeHtml(opt.quality)}"
            data-format-id="${escapeHtml(opt.format_id || "")}"
            data-needs-merge="${opt.needs_merge ? "1" : "0"}"
            data-label="${escapeHtml(opt.label)}"
            data-direct-url="${escapeHtml(opt.direct_url || "")}"
          >
            ${ICONS.download}
            <span>Download</span>
          </button>
        </div>
      </div>
    `
      )
      .join("");

    optionsList.querySelectorAll(".option-dl-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        startDownload({
          url: currentMedia.url,
          mode: btn.dataset.mode,
          quality: btn.dataset.quality,
          format_id: btn.dataset.formatId || "",
          needs_merge: btn.dataset.needsMerge === "1",
          label: btn.dataset.label,
          title: currentMedia.title,
          thumbnail: currentMedia.thumbnail,
          platform: currentMedia.platform,
          cookies_browser: !isOnlineMode && cookiesBrowserEl ? cookiesBrowserEl.value || null : null,
          cookie_token: activeCookieToken,
          direct_url: btn.dataset.directUrl || null,
        });
      });
    });
  }

  // 5. Start Real Download & Poll Progress
  async function startDownload(payload) {
    if (activePollTimer) {
      clearInterval(activePollTimer);
      activePollTimer = null;
    }

    progressBox.classList.remove("hidden", "error");
    progressActions.classList.add("hidden");
    progressStatus.textContent = `Starting ${payload.label}…`;
    progressStats.textContent = "0%";
    progressFill.style.width = "4%";

    try {
      const res = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to start download.");

      const jobId = data.job_id;
      activePollTimer = setInterval(() => pollJob(jobId), 550);
      pollJob(jobId);
    } catch (err) {
      progressBox.classList.add("error");
      progressStatus.textContent = err.message || "Download failed.";
      progressStats.textContent = "ERROR";
    }
  }

  async function pollJob(jobId) {
    try {
      const res = await fetch(`/api/jobs/${jobId}`);
      const job = await res.json();
      if (!res.ok) throw new Error(job.detail || "Job lost.");

      progressStatus.textContent = job.message || "Working…";
      const pct = Math.max(2, Math.min(100, Number(job.percent || 0)));
      progressFill.style.width = `${pct}%`;

      const statBits = [`${Math.round(pct)}%`];
      if (job.speed) statBits.push(job.speed);
      if (job.eta) statBits.push(`ETA ${job.eta}`);
      progressStats.textContent = statBits.join(" · ");

      if (job.status === "completed") {
        clearInterval(activePollTimer);
        activePollTimer = null;
        progressStatus.textContent = isOnlineMode
          ? `✓ Ready! (${job.filesize_label || "download starting…"})`
          : `✓ Saved to downloads folder (${job.filesize_label || "ready"})`;
        progressStats.textContent = "100% DONE";
        progressFill.style.width = "100%";
        saveFileLink.href = job.download_url;
        saveFileLink.setAttribute("download", job.filename || "video");
        savedFilenameLabel.textContent = job.filename || "";
        progressActions.classList.remove("hidden");
        if (isOnlineMode && job.history_item) {
          saveWebHistoryItem(job.history_item);
          // Auto-trigger browser download in web mode
          setTimeout(() => saveFileLink.click(), 250);
        }
        loadHistory();
      } else if (job.status === "error") {
        clearInterval(activePollTimer);
        activePollTimer = null;
        progressBox.classList.add("error");
        progressStatus.textContent = `Download error: ${job.error || "Unknown error"}`;
        progressStats.textContent = "FAILED";
      }
    } catch (err) {
      clearInterval(activePollTimer);
      activePollTimer = null;
      progressBox.classList.add("error");
      progressStatus.textContent = err.message;
    }
  }

  // 6. Open Downloads Folder
  async function openDownloadsFolder() {
    try {
      await fetch("/api/open-downloads", { method: "POST" });
    } catch {
      // Ignore
    }
  }

  document.getElementById("nav-open-folder").addEventListener("click", openDownloadsFolder);
  document.getElementById("drawer-open-folder").addEventListener("click", openDownloadsFolder);
  document.getElementById("result-open-folder").addEventListener("click", openDownloadsFolder);

  // 7. History Drawer
  function openHistoryDrawer() {
    historyDrawer.classList.add("open");
    historyDrawer.setAttribute("aria-hidden", "false");
    historyBackdrop.classList.remove("hidden");
    loadHistory();
  }

  function closeHistoryDrawer() {
    historyDrawer.classList.remove("open");
    historyDrawer.setAttribute("aria-hidden", "true");
    historyBackdrop.classList.add("hidden");
  }

  historyBtn.addEventListener("click", openHistoryDrawer);
  closeHistoryBtn.addEventListener("click", closeHistoryDrawer);
  historyBackdrop.addEventListener("click", closeHistoryDrawer);

  function getWebHistory() {
    try {
      const arr = JSON.parse(localStorage.getItem(WEB_HISTORY_KEY) || "[]");
      return Array.isArray(arr) ? arr : [];
    } catch {
      return [];
    }
  }

  function saveWebHistoryItem(item) {
    try {
      const arr = getWebHistory().filter((x) => x.id !== item.id);
      arr.unshift(item);
      localStorage.setItem(WEB_HISTORY_KEY, JSON.stringify(arr.slice(0, 30)));
    } catch {}
  }

  async function loadHistory() {
    try {
      let items = [];
      if (isOnlineMode) {
        items = getWebHistory();
      } else {
        const res = await fetch("/api/history");
        const data = await res.json();
        items = data.items || [];
      }
      if (items.length > 0) {
        historyBadge.textContent = String(items.length);
        historyBadge.classList.remove("hidden");
      } else {
        historyBadge.classList.add("hidden");
      }

      if (!items.length) {
        historyList.innerHTML = `<div class="history-empty">No downloads yet. Paste any video link above to get started!</div>`;
        return;
      }

      historyList.innerHTML = items
        .map(
          (item) => `
        <div class="history-item">
          <div class="history-item-top">
            ${item.thumbnail ? `<img class="history-thumb" src="${escapeHtml(item.thumbnail)}" alt="" />` : ""}
            <div style="min-width:0;flex:1;">
              <div class="history-title">${escapeHtml(item.title)}</div>
              <div class="history-meta">${escapeHtml(item.platform)} · ${escapeHtml(item.label)} ${item.filesize_label ? `· ${escapeHtml(item.filesize_label)}` : ""}</div>
            </div>
          </div>
          <div class="history-item-actions">
            ${
              item.file_exists !== false
                ? `<a class="btn-outline-accent" style="padding:6px 12px;font-size:12px;" href="${escapeHtml(item.download_url)}" download="${escapeHtml(item.filename)}">Save Copy</a>`
                : `<span class="mono-tiny muted">Moved / Deleted</span>`
            }
            <button type="button" class="btn-ghost-danger delete-hist-btn" style="padding:5px 10px;font-size:11.5px;" data-id="${escapeHtml(item.id)}">Remove</button>
          </div>
        </div>
      `
        )
        .join("");

      historyList.querySelectorAll(".delete-hist-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (isOnlineMode) {
            const next = getWebHistory().filter((x) => x.id !== btn.dataset.id);
            localStorage.setItem(WEB_HISTORY_KEY, JSON.stringify(next));
          } else {
            await fetch(`/api/history/${btn.dataset.id}`, { method: "DELETE" });
          }
          loadHistory();
        });
      });
    } catch {
      // Ignore
    }
  }

  clearHistoryBtn.addEventListener("click", async () => {
    if (isOnlineMode) {
      localStorage.removeItem(WEB_HISTORY_KEY);
    } else {
      await fetch("/api/history", { method: "DELETE" });
    }
    loadHistory();
  });

  // 8. Platform Chips Click -> Focus Hero Input
  document.querySelectorAll(".platform-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      urlInput.placeholder = chip.dataset.placeholder || "Paste your video link here…";
      window.scrollTo({ top: 0, behavior: "smooth" });
      setTimeout(() => urlInput.focus(), 320);
    });
  });

  document.getElementById("nav-focus-download").addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
    setTimeout(() => urlInput.focus(), 250);
  });

  // 9. Working Local Metadata Remover
  metaChooseBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    metaFileInput.click();
  });
  metaDropzone.addEventListener("click", () => metaFileInput.click());

  metaDropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    metaDropzone.classList.add("dragover");
  });
  metaDropzone.addEventListener("dragleave", () => {
    metaDropzone.classList.remove("dragover");
  });
  metaDropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    metaDropzone.classList.remove("dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) stripFileMetadata(file);
  });

  metaFileInput.addEventListener("change", () => {
    const file = metaFileInput.files?.[0];
    if (file) stripFileMetadata(file);
    metaFileInput.value = "";
  });

  async function stripFileMetadata(file) {
    metaError.classList.add("hidden");
    metaStatusPill.textContent = "CLEANING…";
    metaDownloadWrap.classList.add("hidden");

    const fd = new FormData();
    fd.append("file", file);

    try {
      const res = await fetch("/api/strip-metadata", {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not clean this file.");

      metaPreviewBadge.textContent = `LOCAL RESULT · ${data.removed_count} TAGS STRIPPED`;
      metaPreviewName.textContent = data.cleaned_name;
      metaPreviewSizes.textContent = `${data.original_size_label} → ${data.cleaned_size_label} (−${data.saved_label})`;
      metaStatusPill.textContent = "✓ CLEANED";

      if (data.before_tags && data.before_tags.length > 0) {
        metaDiffTable.innerHTML = data.before_tags
          .map(
            (tag) => `
          <div class="diff-row">
            <span class="diff-key">${escapeHtml(tag.key)}</span>
            <span class="diff-before" title="${escapeHtml(tag.value)}">${escapeHtml(tag.value)}</span>
            <span class="diff-after">Removed</span>
          </div>
        `
          )
          .join("");
      } else {
        metaDiffTable.innerHTML = `
          <div class="diff-row">
            <span class="diff-key">File Scan</span>
            <span class="muted" style="font-size:12px;">No hidden EXIF/PDF tags detected</span>
            <span class="diff-after">Re-saved Clean</span>
          </div>
        `;
      }

      metaDownloadLink.href = data.download_url;
      metaDownloadLink.setAttribute("download", data.cleaned_name);
      metaDownloadWrap.classList.remove("hidden");
    } catch (err) {
      metaStatusPill.textContent = "ERROR";
      metaError.textContent = err.message || "Failed to strip metadata.";
      metaError.classList.remove("hidden");
    }
  }

  // 10. FAQ Accordion
  document.querySelectorAll(".faq-item").forEach((item) => {
    const btn = item.querySelector(".faq-q");
    const icon = item.querySelector(".faq-icon");
    btn.addEventListener("click", () => {
      const isOpen = item.classList.toggle("open");
      btn.setAttribute("aria-expanded", isOpen ? "true" : "false");
      icon.textContent = isOpen ? "−" : "+";
    });
  });

  // 11. Floating Scroll to Top
  const scrollTopBtn = document.getElementById("scroll-top-btn");
  window.addEventListener("scroll", () => {
    scrollTopBtn.classList.toggle("hidden", window.scrollY < 420);
  });
  scrollTopBtn.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // Init
  syncInputButton();
  loadHealth();
  loadHistory();
})();
