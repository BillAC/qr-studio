(() => {
  const state = {
    tags: [],
    staticQrs: [],
    selectedTagIds: new Set(),
    activeScansTagId: null,
    config: {},
  };

  const $ = (id) => document.getElementById(id);

  function esc(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  let toastTimer = null;
  function toast(msg, isError = false) {
    const el = $("toast");
    el.textContent = msg;
    el.style.borderColor = isError ? "#ef4444" : "#3b82f6";
    el.style.display = "block";
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.style.display = "none"), 4000);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }

  // ---------------- Tabs ----------------
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`panel-${btn.dataset.tab}`).classList.add("active");
    });
  });

  // ---------------- Cloudflare Status ----------------
  async function loadConfigAndCf() {
    state.config = await api("/api/config");
    const host = (state.config.public_tag_base_url || "https://tag.example.com").replace(/^https?:\/\//, "");
    $("edge-host").textContent = host;
    $("edge-url-display").textContent = state.config.public_tag_base_url;
    $("gg-dir-display").textContent = state.config.greengeeks_import_dir;

    const cf = await api("/api/cloudflare/status");
    const badge = $("cf-badge");
    const box = $("cf-detail-box");
    if (cf.configured && cf.reachable) {
      badge.className = "pill pill-green";
      badge.textContent = "☁️ Cloudflare KV Connected";
      box.innerHTML = `<strong>Status:</strong> Connected to Cloudflare Workers KV. 1-click Publish &amp; Scan Sync are live.`;
    } else if (!cf.configured) {
      badge.className = "pill pill-amber";
      badge.textContent = "⚠️ Cloudflare KV Not Configured";
      box.innerHTML = `<strong>Local Mode:</strong> Set <code>CLOUDFLARE_KV_NAMESPACE_ID</code> and <code>CLOUDFLARE_API_TOKEN</code> in <code>.env</code> and restart <code>qr-studio.service</code> to enable 1-click Edge publishing.`;
    } else {
      badge.className = "pill pill-red";
      badge.textContent = "⚠️ Cloudflare KV Unreachable";
      box.innerHTML = `<strong>Connection Issue:</strong> ${esc(cf.detail)}`;
    }
  }

  // ---------------- Lost-Item Tags ----------------
  function renderTags() {
    const query = ($("tag-search").value || "").trim().toLowerCase();
    const list = state.tags.filter((t) => {
      if (!query) return true;
      return `${t.label} ${t.owner_name} ${t.slug} ${t.email} ${t.legacy_filename || ""}`
        .toLowerCase()
        .includes(query);
    });

    $("tab-tags-count").textContent = String(state.tags.length);
    $("selected-count").textContent = String(state.selectedTagIds.size);
    $("btn-batch-pdf").disabled = state.selectedTagIds.size === 0;

    const grid = $("tags-grid");
    if (!list.length) {
      grid.innerHTML = `<div class="empty-state">No tags yet. Click <strong>+ New Lost-Item Tag</strong> or import your legacy GreenGeeks tags from the <strong>Cloudflare &amp; Import</strong> tab.</div>`;
      return;
    }

    grid.innerHTML = list
      .map((t) => {
        const statusPill =
          t.status === "lost"
            ? `<span class="pill pill-red">🚨 LOST MODE</span>`
            : t.status === "paused"
            ? `<span class="pill pill-muted">⏸️ Paused</span>`
            : `<span class="pill pill-green">🟢 Active</span>`;

        const pubPill = !t.is_published
          ? `<span class="pill pill-amber">Draft (Not Published)</span>`
          : t.has_unpublished_changes
          ? `<span class="pill pill-amber">Unpublished Edits</span>`
          : `<span class="pill pill-blue">☁️ Published</span>`;

        const privPill =
          t.privacy_mode === "relay_only"
            ? `<span class="pill pill-muted">🔒 Relay Only</span>`
            : `<span class="pill pill-muted">📞 Direct</span>`;

        const checked = state.selectedTagIds.has(t.id) ? "checked" : "";
        return `
        <div class="card">
          <div class="tag-card-top">
            <img class="qr-thumb" src="/api/tags/${t.id}/qr.png" alt="QR ${esc(t.slug)}" loading="lazy" />
            <div class="tag-meta">
              <div class="tag-title-row">
                <h3 class="tag-title" title="${esc(t.label)}">${esc(t.label)}</h3>
                <input type="checkbox" class="tag-select-cb" data-id="${t.id}" ${checked} title="Select for batch PDF print" />
              </div>
              <div class="tag-owner">${esc(t.owner_name)}${t.legacy_filename ? ` · <code>${esc(t.legacy_filename)}</code>` : ""}</div>
              <div class="badge-row">${statusPill}${pubPill}${privPill}</div>
              <a class="tag-url" href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.url)}</a>
            </div>
          </div>
          <div class="tag-actions">
            <button class="btn btn-sm btn-primary" data-act="publish" data-id="${t.id}">☁️ Publish</button>
            <button class="btn btn-sm btn-secondary" data-act="edit" data-id="${t.id}">✏️ Edit</button>
            <button class="btn btn-sm btn-secondary" data-act="scans" data-id="${t.id}">📊 Scans (${t.scan_count + t.message_count})</button>
            <a class="btn btn-sm btn-secondary" href="/api/tags/${t.id}/qr.png" download="tag-${esc(t.slug)}.png">PNG</a>
            <a class="btn btn-sm btn-secondary" href="/api/tags/${t.id}/qr.svg" download="tag-${esc(t.slug)}.svg">SVG</a>
            <a class="btn btn-sm btn-secondary" href="/api/tags/${t.id}/pdf?layout=luggage&copies=8">Luggage PDF</a>
            <a class="btn btn-sm btn-secondary" href="/api/tags/${t.id}/pdf?layout=keyfob&copies=15">Keyfob PDF</a>
            <button class="btn btn-sm btn-danger" data-act="delete" data-id="${t.id}">🗑️</button>
          </div>
        </div>`;
      })
      .join("");

    grid.querySelectorAll(".tag-select-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        const id = Number(cb.dataset.id);
        if (cb.checked) state.selectedTagIds.add(id);
        else state.selectedTagIds.delete(id);
        $("selected-count").textContent = String(state.selectedTagIds.size);
        $("btn-batch-pdf").disabled = state.selectedTagIds.size === 0;
      });
    });

    grid.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.addEventListener("click", () => handleTagAction(btn.dataset.act, Number(btn.dataset.id)));
    });
  }

  async function loadTags() {
    state.tags = await api("/api/tags");
    renderTags();
  }

  function openTagModal(tag = null) {
    $("tag-modal-title").textContent = tag ? `Edit Tag (${tag.slug})` : "New Lost-Item Tag";
    $("tf-id").value = tag ? String(tag.id) : "";
    $("tf-label").value = tag ? tag.label : "";
    $("tf-type").value = tag ? tag.tag_type : "bag";
    $("tf-status").value = tag ? tag.status : "active";
    $("tf-privacy").value = tag ? tag.privacy_mode : "direct";
    $("tf-owner").value = tag ? tag.owner_name : "";
    $("tf-display").value = tag ? tag.owner_display_name : "";
    $("tf-phone").value = tag ? tag.phone : "";
    $("tf-email").value = tag ? tag.email : "";
    $("tf-note").value = tag ? tag.note : "Thank you for your honesty and kindness!";
    $("tf-reward").value = tag ? tag.reward_text : "";
    $("tf-legacy").value = tag ? (tag.legacy_filename || "") : "";
    $("tf-notify").checked = tag ? Boolean(tag.notify_on_scan) : true;
    $("tag-modal").style.display = "flex";
  }

  function closeTagModal() {
    $("tag-modal").style.display = "none";
  }

  $("btn-new-tag").addEventListener("click", () => openTagModal(null));
  $("close-tag-modal").addEventListener("click", closeTagModal);
  $("cancel-tag-modal").addEventListener("click", closeTagModal);
  $("tag-search").addEventListener("input", renderTags);

  $("tag-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("tf-id").value;
    const payload = {
      label: $("tf-label").value.trim(),
      tag_type: $("tf-type").value,
      status: $("tf-status").value,
      privacy_mode: $("tf-privacy").value,
      owner_name: $("tf-owner").value.trim(),
      owner_display_name: $("tf-display").value.trim(),
      phone: $("tf-phone").value.trim(),
      email: $("tf-email").value.trim(),
      note: $("tf-note").value.trim(),
      reward_text: $("tf-reward").value.trim(),
      legacy_filename: $("tf-legacy").value.trim() || null,
      notify_on_scan: $("tf-notify").checked,
    };
    try {
      if (id) {
        await api(`/api/tags/${id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        toast("Tag updated locally (click Publish to push to Cloudflare)");
      } else {
        await api("/api/tags", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        toast("Tag created!");
      }
      closeTagModal();
      await loadTags();
    } catch (err) {
      toast(err.message, true);
    }
  });

  async function handleTagAction(act, id) {
    const tag = state.tags.find((t) => t.id === id);
    if (!tag) return;
    if (act === "edit") {
      openTagModal(tag);
    } else if (act === "publish") {
      try {
        await api(`/api/tags/${id}/publish`, { method: "POST" });
        toast(`Published ${tag.slug} to Cloudflare Edge!`);
        await loadTags();
      } catch (err) {
        toast(err.message, true);
      }
    } else if (act === "scans") {
      openScansModal(tag);
    } else if (act === "delete") {
      if (!confirm(`Delete "${tag.label}" (${tag.slug})? If published, it will also be removed from Cloudflare KV.`)) return;
      try {
        await api(`/api/tags/${id}?unpublish=true`, { method: "DELETE" });
        state.selectedTagIds.delete(id);
        toast("Tag deleted.");
        await loadTags();
      } catch (err) {
        toast(err.message, true);
      }
    }
  }

  async function openScansModal(tag) {
    state.activeScansTagId = tag.id;
    $("scans-modal-title").textContent = `Scan History — ${tag.label} (${tag.slug})`;
    $("scans-modal").style.display = "flex";
    await renderScansForTag(tag.id);
  }

  async function renderScansForTag(tagId) {
    const list = await api(`/api/tags/${tagId}/scans`);
    const box = $("scans-list");
    if (!list.length) {
      box.innerHTML = `<div class="empty-state">No scans or finder messages recorded yet.</div>`;
      return;
    }
    box.innerHTML = list
      .map((ev) => {
        const loc = [ev.city, ev.region, ev.country].filter(Boolean).join(", ") || "Unknown location";
        const isMsg = ev.type === "message";
        return `
        <div class="scan-entry ${isMsg ? "msg" : ""}">
          <div class="scan-head">
            <span>${isMsg ? "✉️ Finder Message" : "📱 Tag Scanned"} · ${esc(loc)} (${esc(ev.ua_summary || "Unknown")})</span>
            <span class="muted">${esc(ev.ts)}</span>
          </div>
          ${ev.finder_name || ev.finder_contact ? `<div><strong>From:</strong> ${esc(ev.finder_name || "Anonymous")} ${ev.finder_contact ? `(${esc(ev.finder_contact)})` : ""}</div>` : ""}
          ${ev.message ? `<div style="margin-top:6px;white-space:pre-wrap;">${esc(ev.message)}</div>` : ""}
          ${ev.map_url ? `<div style="margin-top:6px;"><a class="tag-url" href="${esc(ev.map_url)}" target="_blank" rel="noopener">📍 Open GPS Location (±${esc(ev.accuracy || "?")}m)</a></div>` : ""}
        </div>`;
      })
      .join("");
  }

  $("close-scans-modal").addEventListener("click", () => ($("scans-modal").style.display = "none"));
  $("btn-modal-sync-scans").addEventListener("click", async () => {
    if (!state.activeScansTagId) return;
    try {
      const res = await api(`/api/tags/${state.activeScansTagId}/sync-scans`, { method: "POST" });
      toast(`Synced ${res.new_events} new event(s) from Cloudflare KV.`);
      await renderScansForTag(state.activeScansTagId);
      await loadTags();
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Batch PDF download
  $("btn-batch-pdf").addEventListener("click", async () => {
    const ids = Array.from(state.selectedTagIds);
    const layout = $("batch-layout").value;
    try {
      const resp = await fetch("/api/tags/batch-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tag_ids: ids, layout, copies_each: 1 }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `tags-sheet-${layout}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast(err.message, true);
    }
  });

  // ---------------- Bulk Publish / Sync / Import ----------------
  async function publishAll() {
    try {
      const res = await api("/api/tags/publish-all", { method: "POST" });
      if (res.errors && res.errors.length) {
        toast(`Published ${res.published}/${res.total} (${res.errors[0].error})`, true);
      } else {
        toast(`Published all ${res.published} tag(s) to Cloudflare Edge!`);
      }
      await loadTags();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function syncAll() {
    try {
      const res = await api("/api/tags/sync-all-scans", { method: "POST" });
      toast(`Checked ${res.synced_tags} published tag(s): ${res.new_events} new event(s).`);
      await loadTags();
    } catch (err) {
      toast(err.message, true);
    }
  }

  $("btn-publish-all").addEventListener("click", publishAll);
  $("btn-edge-publish-all").addEventListener("click", publishAll);
  $("btn-sync-all").addEventListener("click", syncAll);
  $("btn-edge-sync-all").addEventListener("click", syncAll);
  $("btn-cf-recheck").addEventListener("click", loadConfigAndCf);

  $("btn-import-gg").addEventListener("click", async () => {
    try {
      const res = await api("/api/import/greengeeks", { method: "POST" });
      const box = $("import-result");
      box.style.display = "block";
      box.textContent = JSON.stringify(res, null, 2);
      toast(`Imported ${res.imported.length} tag(s), skipped ${res.skipped.length}.`);
      await loadTags();
    } catch (err) {
      toast(err.message, true);
    }
  });

  // ---------------- Static QR Studio ----------------
  document.querySelectorAll(".kind-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".kind-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const kind = btn.dataset.kind;
      $("sq-kind").value = kind;
      document.querySelectorAll(".kind-fields").forEach((f) => (f.style.display = "none"));
      $(`fields-${kind}`).style.display = "block";
    });
  });

  $("sq-security").addEventListener("change", () => {
    const sec = $("sq-security").value;
    $("wifi-user-wrap").style.display = sec === "enterprise" ? "block" : "none";
    $("wifi-pass-wrap").style.display = sec === "nopass" ? "none" : "block";
  });

  function collectStaticPayload() {
    return {
      kind: $("sq-kind").value,
      title: $("sq-title").value.trim() || "Preview",
      ssid: $("sq-ssid").value.trim(),
      security: $("sq-security").value,
      username: $("sq-username").value.trim(),
      password: $("sq-password").value,
      hidden: $("sq-hidden").checked,
      url: $("sq-url").value.trim(),
      first_name: $("sq-fname").value.trim(),
      last_name: $("sq-lname").value.trim(),
      phone: $("sq-vphone").value.trim(),
      email: $("sq-vemail").value.trim(),
      org: $("sq-org").value.trim(),
      text: $("sq-text").value.trim(),
      error_correction: $("sq-ec").value,
      notes: $("sq-notes").value.trim(),
    };
  }

  $("btn-sq-preview").addEventListener("click", async () => {
    try {
      const resp = await fetch("/api/preview/qr.png", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectStaticPayload()),
      });
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        throw new Error(d.detail || `HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      const img = $("sq-preview-img");
      img.src = URL.createObjectURL(blob);
      img.style.display = "block";
      $("sq-preview-placeholder").style.display = "none";
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("static-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/static-qrs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectStaticPayload()),
      });
      toast("Static QR saved to library!");
      await loadStaticQrs();
    } catch (err) {
      toast(err.message, true);
    }
  });

  function renderStaticQrs() {
    $("tab-static-count").textContent = String(state.staticQrs.length);
    const box = $("static-grid");
    if (!state.staticQrs.length) {
      box.innerHTML = `<div class="empty-state">No saved static QR codes yet. Create a Guest Wi-Fi or URL QR on the left!</div>`;
      return;
    }
    box.innerHTML = state.staticQrs
      .map(
        (item) => `
      <div class="card static-item">
        <img class="qr-thumb" src="/api/static-qrs/${item.id}/qr.png" alt="${esc(item.title)}" loading="lazy" />
        <div class="static-info">
          <h3>${esc(item.title)} <span class="pill pill-muted">${esc(item.kind.toUpperCase())}</span></h3>
          <p class="static-payload">${esc(item.payload)}</p>
          <div class="btn-row">
            <a class="btn btn-sm btn-secondary" href="/api/static-qrs/${item.id}/qr.png" download>PNG</a>
            <a class="btn btn-sm btn-secondary" href="/api/static-qrs/${item.id}/qr.svg" download>SVG</a>
            <a class="btn btn-sm btn-secondary" href="/api/static-qrs/${item.id}/pdf?show_password=false">4×6 Sign PDF</a>
            ${item.kind === "wifi" ? `<a class="btn btn-sm btn-secondary" href="/api/static-qrs/${item.id}/pdf?show_password=true">4×6 PDF (+Pass)</a>` : ""}
            <button class="btn btn-sm btn-danger" data-del-sq="${item.id}">🗑️</button>
          </div>
        </div>
      </div>`
      )
      .join("");

    box.querySelectorAll("button[data-del-sq]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm("Delete this saved static QR?")) return;
        await api(`/api/static-qrs/${btn.dataset.delSq}`, { method: "DELETE" });
        toast("Static QR deleted.");
        await loadStaticQrs();
      });
    });
  }

  async function loadStaticQrs() {
    state.staticQrs = await api("/api/static-qrs");
    renderStaticQrs();
  }

  // ---------------- Boot ----------------
  Promise.all([loadConfigAndCf(), loadTags(), loadStaticQrs()]).catch((err) => toast(err.message, true));
})();
