(() => {
  const state = {
    catalog: null,
    campaigns: [],
    currentCampaign: null,
    editingShare: null, // { streamId, offerId, value }
    selectedAddOfferByStream: {}, // { [streamId]: offerObj }
    creatorSelectedOffer: null,
    creatorForm: {
      name: "",
      geo: "",
      offerQuery: "",
      domainId: "",
      groupId: "",
      trafficSourceId: "",
      campaignType: "position",
      costType: "CPC",
      costValue: "0",
      costCurrency: "USD",
      costAuto: true,
      matchGeoOffers: false,
    },
    busy: false,
  };

  const appEl = document.getElementById("app");
  const modalRoot = document.getElementById("modal-root");
  const modalTitle = document.getElementById("modal-title");
  const modalBody = document.getElementById("modal-body");
  const modalClose = document.getElementById("modal-close");
  const toastContainer = document.getElementById("toast-container");
  const healthPill = document.getElementById("health-pill");

  function closeAllDropdowns(exceptEl = null) {
    document.querySelectorAll(".autocomplete-list").forEach((el) => {
      if (el === exceptEl) return;
      el.classList.add("hidden");
      el.innerHTML = "";
    });
  }

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, kind = "info") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    toastContainer.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 4500);
  }

  async function api(path, options = {}) {
    const resp = await fetch(path, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
    if (resp.status === 204) return null;
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const detail = typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail || data || resp.statusText);
      throw new Error(detail || `HTTP ${resp.status}`);
    }
    return data;
  }

  function currentRoute() {
    const p = window.location.pathname.replace(/\/+$/, "") || "/";
    if (p === "/create") return { name: "create" };
    const m = p.match(/^\/campaigns\/(\d+)(?:\/keitaro-streams)?$/);
    if (m) return { name: "editor", campaignId: Number(m[1]) };
    return { name: "campaigns" };
  }

  function navigate(path) {
    window.history.pushState({}, "", path);
    routeAndRender();
  }

  function updateNavHighlight(routeName) {
    document.querySelectorAll("[data-nav]").forEach((el) => {
      const target = el.getAttribute("data-nav");
      const active =
        (target === "/" && (routeName === "campaigns" || routeName === "editor")) ||
        (target === "/create" && routeName === "create");
      if (el.classList.contains("nav-link")) {
        el.classList.toggle("active", active);
      }
    });
  }

  async function ensureCatalog(refresh = false) {
    if (!state.catalog || refresh) {
      state.catalog = await api(`/api/catalog/bootstrap${refresh ? "?refresh=true" : ""}`);
      if (!state.creatorForm.domainId && state.catalog.domains.length > 0) {
        state.creatorForm.domainId = String(state.catalog.domains[0].id);
      }
      if (!state.creatorForm.groupId && state.catalog.groups.length > 0) {
        state.creatorForm.groupId = String(state.catalog.groups[0].id);
      }
      if (!state.creatorForm.trafficSourceId && state.catalog.traffic_sources.length > 0) {
        state.creatorForm.trafficSourceId = String(state.catalog.traffic_sources[0].id);
      }
    }
    return state.catalog;
  }

  async function checkHealth() {
    try {
      const h = await api("/api/health");
      if (h.api_key_configured) {
        healthPill.textContent = `KT Connected (${h.keitaro_base_url.replace(/^https?:\/\//, "")})`;
        healthPill.className = "health-pill ok";
      } else {
        healthPill.textContent = "API Key Missing (.env)";
        healthPill.className = "health-pill err";
      }
    } catch {
      healthPill.textContent = "Backend Offline";
      healthPill.className = "health-pill err";
    }
  }

  function filterOffers(query, excludeOfferIds = new Set(), geoFilter = "") {
    const offers = (state.catalog && state.catalog.offers) || [];
    const q = (query || "").trim().toLowerCase();
    const gf = (geoFilter || "").trim().toUpperCase();
    const gfList = gf
      ? gf.split(/[,;\s]+/).map((s) => s.trim()).filter(Boolean)
      : [];

    return offers
      .filter((o) => !excludeOfferIds.has(o.id))
      .filter((o) => {
        if (gfList.length > 0 && state.creatorForm.matchGeoOffers) {
          const oCountries = (o.country || []).map((c) => c.toUpperCase());
          if (!gfList.some((c) => oCountries.includes(c))) return false;
        }
        if (!q) return true;
        return (
          String(o.id).includes(q) ||
          o.name.toLowerCase().includes(q) ||
          (o.country || []).some((c) => c.toLowerCase().includes(q))
        );
      })
      .slice(0, 40);
  }

  // ---------------- Campaigns List View ----------------

  async function loadCampaigns(sync = false) {
    appEl.innerHTML = `<div class="loading-box">Loading campaigns${sync ? " from Keitaro" : ""}...</div>`;
    try {
      state.campaigns = await api(`/api/campaigns${sync ? "?sync=true" : ""}`);
      renderCampaignsList();
    } catch (err) {
      appEl.innerHTML = `<div class="card"><div class="card-body"><strong>Error:</strong> ${escapeHtml(err.message)}</div></div>`;
      showToast(err.message, "error");
    }
  }

  function renderCampaignsList() {
    const rows = state.campaigns;
    const bodyHtml = rows.length
      ? `<div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Campaign</th>
                <th>Geo Filter</th>
                <th>Domain / Group / Source</th>
                <th>Streams &amp; Offers</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${rows
                .map(
                  (c) => `
                <tr>
                  <td class="mono">${c.keitaro_id}</td>
                  <td>
                    <div>
                      <a href="/campaigns/${c.keitaro_id}" data-nav="/campaigns/${c.keitaro_id}" style="font-weight:700;">
                        ${escapeHtml(c.name)}
                      </a>
                      ${c.has_unsynced_changes ? `<span class="badge badge-amber" style="margin-left:6px;">Unsynced</span>` : ""}
                    </div>
                    <div style="font-size:12px;color:var(--text-muted);" class="mono">
                      alias: ${escapeHtml(c.alias || "—")} · ${escapeHtml(c.state)}
                    </div>
                  </td>
                  <td>
                    ${
                      c.geo_targets.length
                        ? c.geo_targets.map((g) => `<span class="badge badge-blue">${escapeHtml(g)}</span>`).join(" ")
                        : `<span style="color:var(--text-muted);font-size:12px;">Not fetched</span>`
                    }
                  </td>
                  <td style="font-size:12.5px;">
                    <div><strong>Domain:</strong> ${escapeHtml(c.domain_name || c.domain_id || "—")}</div>
                    <div><strong>Group:</strong> ${escapeHtml(c.group_name || c.group_id || "—")} · <strong>Source:</strong> ${escapeHtml(c.traffic_source_name || c.traffic_source_id || "—")}</div>
                  </td>
                  <td style="font-size:12.5px;">
                    <div>Streams: <strong>${c.streams_count}</strong></div>
                    <div>Active offers: <strong>${c.active_offers_count}</strong></div>
                  </td>
                  <td>
                    <div class="toolbar-group">
                      <a href="/campaigns/${c.keitaro_id}" class="btn btn-primary btn-sm" data-nav="/campaigns/${c.keitaro_id}">
                        Edit Streams
                      </a>
                      <a href="${escapeHtml(c.view_in_kt_url)}" target="_blank" rel="noopener" class="btn btn-sm">
                        View in KT ↗
                      </a>
                      <button type="button" class="btn btn-danger-outline btn-sm" data-delete-campaign="${c.keitaro_id}" data-campaign-name="${escapeHtml(c.name)}">
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>`
      : `<div class="empty-state">
          <p style="font-size:16px;font-weight:600;color:var(--text);">No campaigns found yet</p>
          <p>Create your first campaign (2 streams: Country → Google + Selected Offer) or sync existing ones from Keitaro.</p>
          <div style="display:flex;gap:10px;justify-content:center;margin-top:16px;">
            <a href="/create" class="btn btn-primary" data-nav="/create">+ New Campaign</a>
            <button type="button" class="btn" id="btn-empty-sync">Sync from KT</button>
          </div>
        </div>`;

    appEl.innerHTML = `
      <div class="page-header">
        <h1 class="page-title">Campaigns</h1>
        <div class="toolbar-group">
          <button type="button" id="btn-sync-campaigns" class="btn btn-upper">Fetch Campaigns from KT</button>
          <a href="/create" class="btn btn-primary" data-nav="/create">+ New Campaign</a>
        </div>
      </div>
      <div class="card">
        ${bodyHtml}
      </div>
    `;

    const syncBtn = document.getElementById("btn-sync-campaigns") || document.getElementById("btn-empty-sync");
    if (syncBtn) {
      syncBtn.addEventListener("click", () => loadCampaigns(true));
    }
    const emptySync = document.getElementById("btn-empty-sync");
    if (emptySync && emptySync !== syncBtn) {
      emptySync.addEventListener("click", () => loadCampaigns(true));
    }

    appEl.querySelectorAll("[data-delete-campaign]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const cid = btn.getAttribute("data-delete-campaign");
        const cname = btn.getAttribute("data-campaign-name");
        if (!window.confirm(`Delete campaign "${cname}" (ID ${cid}) from Keitaro and local DB?`)) return;
        try {
          await api(`/api/campaigns/${cid}`, { method: "DELETE" });
          showToast(`Campaign ${cname} deleted`, "success");
          await loadCampaigns(false);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  // ---------------- Campaign Creator View ----------------

  async function loadCreatorView() {
    appEl.innerHTML = `<div class="loading-box">Loading Keitaro catalogs...</div>`;
    try {
      await ensureCatalog(false);
      renderCreatorView();
    } catch (err) {
      appEl.innerHTML = `<div class="card"><div class="card-body"><strong>Error loading catalog:</strong> ${escapeHtml(err.message)}</div></div>`;
      showToast(err.message, "error");
    }
  }

  function renderCreatorView() {
    const cat = state.catalog;
    const f = state.creatorForm;
    const prefix = cat.default_campaign_prefix || "test_chernoklinov_";
    const parsedGeoCodes = f.geo
      .split(/[,;\s]+/)
      .map((s) => s.trim().toUpperCase())
      .filter((s) => /^[A-Z]{2}$/.test(s));

    const selectedOfferText = state.creatorSelectedOffer
      ? `#${state.creatorSelectedOffer.id} — ${escapeHtml(state.creatorSelectedOffer.name)} (${escapeHtml((state.creatorSelectedOffer.country || []).join(", ") || "All")})`
      : f.offerQuery && /^\d+$/.test(f.offerQuery.trim())
        ? `Offer ID #${escapeHtml(f.offerQuery.trim())} (direct ID)`
        : "Not selected yet";

    appEl.innerHTML = `
      <div class="breadcrumbs">
        <a href="/" data-nav="/">Campaigns</a>
        <span class="sep">/</span>
        <span class="current">New Campaign</span>
      </div>

      <div class="page-header">
        <h1 class="page-title">New Campaign (Создаватор)</h1>
      </div>

      <div class="creator-grid">
        <div class="card">
          <div class="card-header">
            <strong>Campaign Parameters</strong>
            <button type="button" id="btn-refresh-catalog" class="btn btn-sm">Refresh KT Catalog</button>
          </div>
          <div class="card-body">
            <form id="creator-form" autocomplete="off">
              <div class="form-group">
                <div class="form-label-row">
                  <label class="form-label" for="input-name">Name *</label>
                  <button type="button" id="btn-insert-prefix" class="btn btn-sm">Use prefix: ${escapeHtml(prefix)}</button>
                </div>
                <input
                  id="input-name"
                  class="input"
                  type="text"
                  required
                  placeholder="${escapeHtml(prefix)}campaign1"
                  value="${escapeHtml(f.name)}"
                />
                <div class="form-hint">For test submissions, prefix campaign names with <code class="mono">${escapeHtml(prefix)}</code>.</div>
              </div>

              <div class="form-group">
                <div class="form-label-row">
                  <label class="form-label" for="input-geo">Geo (Country ISO-2 codes) *</label>
                </div>
                <div class="autocomplete" id="geo-autocomplete">
                  <input
                    id="input-geo"
                    class="input"
                    type="text"
                    required
                    placeholder="AU (or multiple: MX,AU,RO)"
                    value="${escapeHtml(f.geo)}"
                  />
                  <div id="geo-dropdown" class="autocomplete-list hidden"></div>
                </div>
                <div class="form-hint">Type ISO code(s) separated by commas or pick a country from autocomplete.</div>
              </div>

              <div class="form-group">
                <div class="form-label-row">
                  <label class="form-label" for="input-offer">Offer (ID or search by name/geo) *</label>
                  <label class="checkbox-inline">
                    <input type="checkbox" id="chk-match-geo" ${f.matchGeoOffers ? "checked" : ""} />
                    Filter by selected Geo
                  </label>
                </div>
                <div class="autocomplete" id="creator-offer-autocomplete">
                  <input
                    id="input-offer"
                    class="input"
                    type="text"
                    placeholder="Start typing offer ID, name or geo (e.g. 18001 or Detoxin)..."
                    value="${escapeHtml(f.offerQuery)}"
                  />
                  <div id="creator-offer-dropdown" class="autocomplete-list hidden"></div>
                </div>
                <div id="creator-selected-offer-badge">
                  ${
                    state.creatorSelectedOffer
                      ? `<div class="selected-chip">
                          <span>Selected: <strong>#${state.creatorSelectedOffer.id}</strong> ${escapeHtml(state.creatorSelectedOffer.name)}</span>
                          <button type="button" id="btn-clear-offer" class="btn btn-ghost btn-sm" style="padding:0 4px;">✕</button>
                        </div>`
                      : ""
                  }
                </div>
              </div>

              <div class="form-row-3">
                <div class="form-group">
                  <label class="form-label" for="select-domain">Domain</label>
                  <select id="select-domain" class="select">
                    ${cat.domains
                      .map(
                        (d) => `<option value="${d.id}" ${String(d.id) === String(f.domainId) ? "selected" : ""}>${escapeHtml(d.name)} (#${d.id})</option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div class="form-group">
                  <label class="form-label" for="select-group">Group</label>
                  <select id="select-group" class="select">
                    ${cat.groups
                      .map(
                        (g) => `<option value="${g.id}" ${String(g.id) === String(f.groupId) ? "selected" : ""}>${escapeHtml(g.name)} (#${g.id})</option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div class="form-group">
                  <label class="form-label" for="select-source">Traffic Source</label>
                  <select id="select-source" class="select">
                    ${cat.traffic_sources
                      .map(
                        (s) => `<option value="${s.id}" ${String(s.id) === String(f.trafficSourceId) ? "selected" : ""}>${escapeHtml(s.name)} (#${s.id})</option>`
                      )
                      .join("")}
                  </select>
                </div>
              </div>

              <details style="margin-bottom:16px;">
                <summary style="cursor:pointer;font-weight:600;color:var(--text-muted);font-size:12.5px;">
                  Advanced Keitaro campaign settings (rotation &amp; cost)
                </summary>
                <div class="form-row-3" style="margin-top:12px;">
                  <div class="form-group">
                    <label class="form-label" for="select-rotation">Stream Rotation</label>
                    <select id="select-rotation" class="select">
                      <option value="position" ${f.campaignType === "position" ? "selected" : ""}>By position</option>
                      <option value="weight" ${f.campaignType === "weight" ? "selected" : ""}>By weight</option>
                    </select>
                  </div>
                  <div class="form-group">
                    <label class="form-label" for="select-cost-type">Cost Model</label>
                    <select id="select-cost-type" class="select">
                      <option value="CPC" ${f.costType === "CPC" ? "selected" : ""}>CPC</option>
                      <option value="CPUC" ${f.costType === "CPUC" ? "selected" : ""}>CPUC</option>
                      <option value="CPM" ${f.costType === "CPM" ? "selected" : ""}>CPM</option>
                    </select>
                  </div>
                  <div class="form-group">
                    <label class="form-label" for="input-cost-value">Cost (${escapeHtml(f.costCurrency)})</label>
                    <input id="input-cost-value" class="input" type="number" min="0" step="0.01" value="${escapeHtml(f.costValue)}" />
                  </div>
                </div>
              </details>

              <button type="submit" id="btn-create-submit" class="btn btn-primary" style="width:100%;padding:10px 16px;font-size:14px;">
                Create Campaign in Keitaro
              </button>
            </form>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <strong>Streams Created Automatically</strong>
          </div>
          <div class="card-body">
            <div class="flow-preview">
              <div class="flow-preview-title">1. Flow 1 — Regular Redirect (Position #1)</div>
              <div class="flow-preview-detail">
                <div><strong>Filter:</strong> Country <code>accept</code> <span id="preview-geos" class="badge badge-blue">${parsedGeoCodes.length ? escapeHtml(parsedGeoCodes.join(", ")) : "—"}</span></div>
                <div><strong>Target URL:</strong> <span class="mono">https://google.com</span></div>
              </div>
            </div>
            <div class="flow-preview">
              <div class="flow-preview-title">2. Flow 2 — Default Offers (Position #2)</div>
              <div class="flow-preview-detail">
                <div><strong>Schema:</strong> <span class="mono">landings</span> (100% traffic split)</div>
                <div><strong>Selected Offer:</strong> <span id="preview-offer">${selectedOfferText}</span></div>
              </div>
            </div>
            <p style="font-size:12px;color:var(--text-muted);margin:10px 0 0;">
              If creating either stream fails, the wrapper automatically cleans up the partial campaign in Keitaro.
            </p>
          </div>
        </div>
      </div>
    `;

    const nameInput = document.getElementById("input-name");
    const geoInput = document.getElementById("input-geo");
    const geoDropdown = document.getElementById("geo-dropdown");
    const offerInput = document.getElementById("input-offer");
    const offerDropdown = document.getElementById("creator-offer-dropdown");
    const chkMatchGeo = document.getElementById("chk-match-geo");

    document.getElementById("btn-insert-prefix").addEventListener("click", () => {
      if (!nameInput.value.startsWith(prefix)) {
        nameInput.value = prefix + (nameInput.value || "campaign1");
      }
      f.name = nameInput.value;
      nameInput.focus();
    });

    document.getElementById("btn-refresh-catalog").addEventListener("click", async () => {
      try {
        await ensureCatalog(true);
        showToast("Keitaro catalog refreshed", "success");
        renderCreatorView();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    nameInput.addEventListener("input", () => {
      f.name = nameInput.value;
    });

    function updatePreview() {
      const codes = f.geo
        .split(/[,;\s]+/)
        .map((s) => s.trim().toUpperCase())
        .filter((s) => /^[A-Z]{2}$/.test(s));
      const pg = document.getElementById("preview-geos");
      if (pg) pg.textContent = codes.length ? codes.join(", ") : "—";
      const po = document.getElementById("preview-offer");
      if (po) {
        po.innerHTML = state.creatorSelectedOffer
          ? `#${state.creatorSelectedOffer.id} — ${escapeHtml(state.creatorSelectedOffer.name)}`
          : f.offerQuery && /^\d+$/.test(f.offerQuery.trim())
            ? `Offer ID #${escapeHtml(f.offerQuery.trim())}`
            : "Not selected yet";
      }
    }

    function renderGeoSuggestions() {
      closeAllDropdowns(geoDropdown);
      const val = geoInput.value;
      const tokens = val.split(",");
      const activeTerm = (tokens[tokens.length - 1] || "").trim().toLowerCase();
      const matches = cat.countries
        .filter(
          (c) =>
            !activeTerm ||
            c.code.toLowerCase().includes(activeTerm) ||
            c.name.toLowerCase().includes(activeTerm)
        )
        .slice(0, 20);

      if (!matches.length) {
        geoDropdown.innerHTML = `<div class="autocomplete-empty">No matching countries</div>`;
      } else {
        geoDropdown.innerHTML = matches
          .map(
            (c) => `
          <div class="autocomplete-item" data-geo-code="${escapeHtml(c.code)}">
            <span><strong>${escapeHtml(c.code)}</strong> — ${escapeHtml(c.name)}</span>
            ${c.offers_count ? `<span class="badge badge-blue">${c.offers_count} offers</span>` : `<span class="badge">ISO</span>`}
          </div>`
          )
          .join("");
      }
      geoDropdown.classList.remove("hidden");

      geoDropdown.querySelectorAll("[data-geo-code]").forEach((item) => {
        item.addEventListener("mousedown", (e) => {
          e.preventDefault();
          const code = item.getAttribute("data-geo-code");
          const parts = geoInput.value.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean);
          if (geoInput.value.trim().endsWith(",")) {
            if (!parts.includes(code)) parts.push(code);
            geoInput.value = parts.join(",");
          } else if (parts.length > 1) {
            parts[parts.length - 1] = code;
            geoInput.value = Array.from(new Set(parts)).join(",");
          } else {
            geoInput.value = code;
          }
          f.geo = geoInput.value;
          geoDropdown.classList.add("hidden");
          geoInput.blur();
          updatePreview();
        });
      });
    }

    geoInput.addEventListener("focus", renderGeoSuggestions);
    geoInput.addEventListener("input", () => {
      f.geo = geoInput.value;
      updatePreview();
      renderGeoSuggestions();
    });
    geoInput.addEventListener("keydown", (e) => {
      if (e.key === "Escape" || e.key === "Tab") {
        geoDropdown.classList.add("hidden");
      }
    });
    geoInput.addEventListener("blur", () => {
      setTimeout(() => geoDropdown.classList.add("hidden"), 150);
    });

    function renderOfferSuggestions() {
      closeAllDropdowns(offerDropdown);
      const list = filterOffers(offerInput.value, new Set(), f.geo);
      if (!list.length) {
        offerDropdown.innerHTML = `<div class="autocomplete-empty">No matching offers found</div>`;
      } else {
        offerDropdown.innerHTML = list
          .map(
            (o) => `
          <div class="autocomplete-item" data-offer-id="${o.id}">
            <span><strong>#${o.id}</strong> ${escapeHtml(o.name)}</span>
            <span class="badge badge-green">${escapeHtml((o.country || []).join(",") || "ALL")} · $${o.payout_value}</span>
          </div>`
          )
          .join("");
      }
      offerDropdown.classList.remove("hidden");

      offerDropdown.querySelectorAll("[data-offer-id]").forEach((item) => {
        item.addEventListener("mousedown", (e) => {
          e.preventDefault();
          const oid = Number(item.getAttribute("data-offer-id"));
          const found = cat.offers.find((x) => x.id === oid);
          state.creatorSelectedOffer = found || { id: oid, name: `Offer #${oid}`, country: [] };
          f.offerQuery = `${oid}`;
          offerInput.value = `${oid} — ${state.creatorSelectedOffer.name}`;
          offerDropdown.classList.add("hidden");
          renderCreatorView();
        });
      });
    }

    offerInput.addEventListener("focus", renderOfferSuggestions);
    offerInput.addEventListener("input", () => {
      f.offerQuery = offerInput.value;
      const numericMatch = f.offerQuery.trim().match(/^(\d+)$/);
      if (numericMatch) {
        const oid = Number(numericMatch[1]);
        state.creatorSelectedOffer = cat.offers.find((x) => x.id === oid) || null;
      } else {
        state.creatorSelectedOffer = null;
      }
      updatePreview();
      renderOfferSuggestions();
    });
    offerInput.addEventListener("keydown", (e) => {
      if (e.key === "Escape" || e.key === "Tab") {
        offerDropdown.classList.add("hidden");
      }
    });
    offerInput.addEventListener("blur", () => {
      setTimeout(() => offerDropdown.classList.add("hidden"), 150);
    });

    chkMatchGeo.addEventListener("change", () => {
      f.matchGeoOffers = chkMatchGeo.checked;
      renderOfferSuggestions();
      offerInput.focus();
    });

    const clearOfferBtn = document.getElementById("btn-clear-offer");
    if (clearOfferBtn) {
      clearOfferBtn.addEventListener("click", () => {
        state.creatorSelectedOffer = null;
        f.offerQuery = "";
        renderCreatorView();
      });
    }

    document.getElementById("select-domain").addEventListener("change", (e) => (f.domainId = e.target.value));
    document.getElementById("select-group").addEventListener("change", (e) => (f.groupId = e.target.value));
    document.getElementById("select-source").addEventListener("change", (e) => (f.trafficSourceId = e.target.value));
    document.getElementById("select-rotation").addEventListener("change", (e) => (f.campaignType = e.target.value));
    document.getElementById("select-cost-type").addEventListener("change", (e) => (f.costType = e.target.value));
    document.getElementById("input-cost-value").addEventListener("input", (e) => (f.costValue = e.target.value));

    document.getElementById("creator-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      let offerId = state.creatorSelectedOffer ? state.creatorSelectedOffer.id : null;
      if (!offerId) {
        const m = (offerInput.value || "").trim().match(/^(\d+)/);
        if (m) offerId = Number(m[1]);
      }
      if (!offerId) {
        showToast("Please select an offer or enter a valid numeric Keitaro Offer ID.", "error");
        offerInput.focus();
        return;
      }

      const submitBtn = document.getElementById("btn-create-submit");
      submitBtn.disabled = true;
      submitBtn.textContent = "Creating campaign & 2 streams in Keitaro...";

      try {
        const created = await api("/api/campaigns", {
          method: "POST",
          body: JSON.stringify({
            name: nameInput.value.trim(),
            geo: geoInput.value.trim(),
            offer_id: offerId,
            domain_id: f.domainId ? Number(f.domainId) : null,
            group_id: f.groupId ? Number(f.groupId) : null,
            traffic_source_id: f.trafficSourceId ? Number(f.trafficSourceId) : null,
            campaign_type: f.campaignType,
            cost_type: f.costType,
            cost_value: Number(f.costValue || 0),
            cost_currency: f.costCurrency,
            cost_auto: f.costAuto,
          }),
        });
        state.currentCampaign = created;
        state.creatorSelectedOffer = null;
        f.name = "";
        f.offerQuery = "";
        showToast(`Campaign "${created.name}" created with 2 streams!`, "success");
        navigate(`/campaigns/${created.keitaro_id}`);
      } catch (err) {
        showToast(err.message, "error");
        submitBtn.disabled = false;
        submitBtn.textContent = "Create Campaign in Keitaro";
      }
    });
  }

  // ---------------- Campaign Stream Editor View ----------------

  async function loadEditorView(campaignId, fetchFromKt = false) {
    appEl.innerHTML = `<div class="loading-box">${fetchFromKt ? "Fetching streams from Keitaro..." : "Loading campaign streams..."}</div>`;
    try {
      await ensureCatalog(false);
      if (fetchFromKt) {
        state.currentCampaign = await api(`/api/campaigns/${campaignId}/fetch-streams`, { method: "POST" });
        showToast("Streams synced from Keitaro", "success");
      } else {
        state.currentCampaign = await api(`/api/campaigns/${campaignId}`);
      }
      state.editingShare = null;
      renderEditorView();
    } catch (err) {
      appEl.innerHTML = `
        <div class="breadcrumbs"><a href="/" data-nav="/">Campaigns</a><span class="sep">/</span><span>Error</span></div>
        <div class="card"><div class="card-body"><strong>Error:</strong> ${escapeHtml(err.message)}</div></div>
      `;
      showToast(err.message, "error");
    }
  }

  function replaceStreamInState(updatedStream) {
    if (!state.currentCampaign) return;
    const idx = state.currentCampaign.streams.findIndex((s) => s.keitaro_id === updatedStream.keitaro_id);
    if (idx !== -1) {
      state.currentCampaign.streams[idx] = updatedStream;
    }
    state.editingShare = null;
    renderEditorView();
  }

  async function mutateStream(streamKtId, url, method = "POST", body = null, successMsg = null) {
    try {
      const updated = await api(url, {
        method,
        body: body ? JSON.stringify(body) : undefined,
      });
      if (successMsg) showToast(successMsg, "success");
      replaceStreamInState(updated);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function renderFilterSummary(stream) {
    if (!stream.filters || !stream.filters.length) return "filter by None";
    return stream.filters
      .map((fl) => {
        const p = Array.isArray(fl.payload) ? fl.payload.join(", ") : String(fl.payload || "");
        return `${fl.name} (${fl.mode}): ${p}`;
      })
      .join(" · ");
  }

  function renderOffersStreamCard(camp, stream) {
    const sumClass = stream.active_share_sum === 100 ? "badge-green" : "badge-amber";
    const activeIds = new Set(stream.offers.filter((o) => o.local_state === "active").map((o) => o.offer_id));
    const selectedAdd = state.selectedAddOfferByStream[stream.keitaro_id] || null;

    return `
      <div class="card stream-card ${stream.is_dirty ? "is-dirty" : ""}" data-stream-card="${stream.keitaro_id}">
        <div class="card-header">
          <div class="stream-header-meta">
            <div class="stream-title-row">
              <span class="stream-title">Stream: ${escapeHtml(stream.name)} (#${stream.position})</span>
              <span class="badge">${escapeHtml(stream.stream_type)}</span>
              <span class="badge badge-blue">active: ${stream.active_offers_count}</span>
              ${stream.removed_offers_count ? `<span class="badge">removed: ${stream.removed_offers_count}</span>` : ""}
              <span class="badge ${sumClass}">Share sum: ${stream.active_share_sum}%</span>
              ${
                stream.active_offers_count > 0 && stream.active_share_sum !== 100
                  ? `<button type="button" class="btn btn-sm" data-action="equalize" data-stream="${stream.keitaro_id}">Equalize 100%</button>`
                  : ""
              }
            </div>
            <div class="stream-subtitle">
              <span>${escapeHtml(renderFilterSummary(stream))}</span>
              <span class="mono">stream_id: ${stream.keitaro_id}</span>
              <a href="${escapeHtml(stream.kt_stream_url)}" target="_blank" rel="noopener">Open campaign in KT ↗</a>
            </div>
          </div>
        </div>

        ${
          stream.is_dirty
            ? `<div class="dirty-bar">
                <div class="dirty-bar-actions">
                  <button type="button" class="btn btn-primary btn-upper" data-action="push" data-stream="${stream.keitaro_id}">
                    ↑ Push to KT
                  </button>
                  <button type="button" class="btn btn-upper" data-action="cancel" data-stream="${stream.keitaro_id}">
                    ✕ Cancel
                  </button>
                </div>
                <span class="dirty-bar-note">Local draft differs from Keitaro — push changes or cancel to revert.</span>
              </div>`
            : ""
        }

        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Offer</th>
                <th style="width:150px;">Share</th>
                <th style="width:180px;">State</th>
                <th style="width:140px;">Actions</th>
              </tr>
            </thead>
            <tbody>
              ${
                stream.offers.length
                  ? stream.offers
                      .map((o) => {
                        const isRemoved = o.local_state === "removed";
                        const isEditing =
                          state.editingShare &&
                          state.editingShare.streamId === stream.keitaro_id &&
                          state.editingShare.offerId === o.offer_id;
                        const rowClasses = [
                          "offer-row",
                          stream.is_dirty ? "is-dirty-row" : "",
                          isRemoved ? "is-removed" : "",
                        ]
                          .filter(Boolean)
                          .join(" ");

                        const syncedHint =
                          o.synced_state === null
                            ? `<span class="badge badge-blue">New draft</span>`
                            : o.is_modified
                              ? `<span class="badge badge-amber">KT: ${o.synced_state === "active" ? `${o.synced_share}%` : "removed"}</span>`
                              : `<span style="color:var(--text-muted);font-size:12px;">Synced with KT</span>`;

                        return `
                        <tr class="${rowClasses}">
                          <td>
                            <div class="offer-title-block">
                              <div class="offer-name">
                                ${escapeHtml(o.offer_name || `Offer #${o.offer_id}`)}
                              </div>
                              <div class="offer-meta-row">
                                <span class="mono">ID: ${o.offer_id}</span>
                                ${
                                  o.offer_country && o.offer_country.length
                                    ? `<span class="badge">${escapeHtml(o.offer_country.join(", "))}</span>`
                                    : ""
                                }
                                ${
                                  o.offer_payout !== null && o.offer_payout !== undefined
                                    ? `<span>$${o.offer_payout} ${escapeHtml(o.offer_payout_currency || "USD")}</span>`
                                    : ""
                                }
                                ${isRemoved ? `<span class="badge badge-red">(removed)</span>` : ""}
                                <a href="#" data-preview-offer="${o.offer_id}">(preview)</a>
                              </div>
                            </div>
                          </td>
                          <td>
                            <div class="share-cell">
                              ${
                                isEditing
                                  ? `<form class="inline-share-form" data-inline-share-form data-stream="${stream.keitaro_id}" data-offer="${o.offer_id}">
                                      <input
                                        type="number"
                                        min="0"
                                        max="100"
                                        class="inline-share-input"
                                        value="${state.editingShare.value}"
                                        autofocus
                                      />
                                      <button type="submit" class="btn btn-primary btn-sm">OK</button>
                                      <button type="button" class="btn btn-sm" data-cancel-inline>✕</button>
                                    </form>`
                                  : `<button
                                      type="button"
                                      class="share-link ${isRemoved ? "muted" : ""}"
                                      ${isRemoved ? "disabled" : ""}
                                      data-edit-share="${o.offer_id}"
                                      data-stream="${stream.keitaro_id}"
                                      data-current-share="${o.local_share}"
                                      title="${isRemoved ? "Removed offer has 0% share" : "Click to set share manually"}"
                                    >${o.local_share}%</button>
                                    <button
                                      type="button"
                                      class="pin-btn ${o.is_pinned ? "pinned" : ""}"
                                      ${isRemoved ? "disabled" : ""}
                                      data-action="toggle-pin"
                                      data-stream="${stream.keitaro_id}"
                                      data-offer="${o.offer_id}"
                                      title="${o.is_pinned ? "Pinned: click to unpin share" : "Pin this share during auto-rebalance"}"
                                    >📌</button>`
                              }
                            </div>
                          </td>
                          <td>
                            <div style="display:flex;flex-direction:column;gap:4px;">
                              <span class="badge ${isRemoved ? "" : "badge-green"}" style="width:fit-content;">
                                ${escapeHtml(o.local_state)}
                              </span>
                              ${syncedHint}
                            </div>
                          </td>
                          <td>
                            ${
                              isRemoved
                                ? `<button type="button" class="btn btn-sm btn-upper" data-action="bring-back" data-stream="${stream.keitaro_id}" data-offer="${o.offer_id}">
                                    ↺ Bring Back
                                  </button>`
                                : `<button type="button" class="btn btn-sm btn-upper" data-action="remove" data-stream="${stream.keitaro_id}" data-offer="${o.offer_id}">
                                    🗑 Remove
                                  </button>`
                            }
                          </td>
                        </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="4" style="color:var(--text-muted);text-align:center;padding:24px;">No offers in this stream yet. Add one below.</td></tr>`
              }
            </tbody>
          </table>
        </div>

        <div class="add-offer-row">
          <div class="autocomplete" data-stream-autocomplete="${stream.keitaro_id}">
            <input
              type="text"
              class="input"
              data-add-offer-input="${stream.keitaro_id}"
              placeholder="Select offer by ID, name or geo..."
              value="${selectedAdd ? `${selectedAdd.id} — ${escapeHtml(selectedAdd.name)}` : ""}"
              autocomplete="off"
            />
            <div class="autocomplete-list hidden" data-add-offer-dropdown="${stream.keitaro_id}"></div>
          </div>
          <button
            type="button"
            class="btn btn-upper"
            data-action="add-offer"
            data-stream="${stream.keitaro_id}"
          >
            ADD
          </button>
          <span style="font-size:12px;color:var(--text-muted);align-self:center;">
            Available: ${((state.catalog && state.catalog.offers) || []).length - activeIds.size} offers
          </span>
        </div>
      </div>
    `;
  }

  function renderRedirectStreamCard(stream) {
    return `
      <div class="card">
        <div class="card-header">
          <div class="stream-header-meta">
            <div class="stream-title-row">
              <span class="stream-title">Stream: ${escapeHtml(stream.name)} (#${stream.position})</span>
              <span class="badge">${escapeHtml(stream.stream_type)}</span>
              <span class="badge badge-blue">${escapeHtml(stream.schema)}</span>
              <span class="badge badge-green">${escapeHtml(stream.state)}</span>
            </div>
            <div class="stream-subtitle">
              <span class="mono">stream_id: ${stream.keitaro_id}</span>
            </div>
          </div>
        </div>
        <div class="redirect-card-body">
          <div><strong>Action:</strong> <span class="mono">${escapeHtml(stream.action_type || "http")} → ${escapeHtml(stream.action_payload || "—")}</span></div>
          <div><strong>Filters:</strong> ${escapeHtml(renderFilterSummary(stream))}</div>
        </div>
      </div>
    `;
  }

  function renderEditorView() {
    const camp = state.currentCampaign;
    if (!camp) return;

    appEl.innerHTML = `
      <div class="breadcrumbs">
        <a href="/" data-nav="/">Campaigns</a>
        <span class="sep">/</span>
        <span style="font-weight:600;color:var(--primary);">${escapeHtml(camp.name)}</span>
        <span class="sep">/</span>
        <span class="current">Keitaro Streams</span>
        <span class="badge" style="margin-left:6px;">ID ${camp.keitaro_id}</span>
        ${camp.domain_name ? `<span class="badge">${escapeHtml(camp.domain_name)}</span>` : ""}
        ${camp.group_name ? `<span class="badge">${escapeHtml(camp.group_name)}</span>` : ""}
      </div>

      <div class="toolbar">
        <div class="toolbar-group">
          <button type="button" id="btn-fetch-streams" class="btn btn-upper">
            ↓ Fetch Streams from KT
          </button>
          <a href="${escapeHtml(camp.view_in_kt_url)}" target="_blank" rel="noopener" class="btn btn-upper">
            View in KT ↗
          </a>
        </div>
        <div class="toolbar-group">
          <button type="button" id="btn-show-all-offers" class="btn btn-upper">
            Show All Offers
          </button>
        </div>
      </div>

      ${camp.streams
        .map((s) => (s.is_offers_stream ? renderOffersStreamCard(camp, s) : renderRedirectStreamCard(s)))
        .join("")}
    `;

    document.getElementById("btn-fetch-streams").addEventListener("click", () => {
      loadEditorView(camp.keitaro_id, true);
    });

    document.getElementById("btn-show-all-offers").addEventListener("click", () => {
      openAllOffersModal(camp);
    });

    // Push / Cancel / Equalize
    appEl.querySelectorAll("[data-action='push']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        btn.disabled = true;
        btn.textContent = "Pushing...";
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/push`, "POST", null, "Changes pushed to Keitaro");
      });
    });

    appEl.querySelectorAll("[data-action='cancel']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/cancel`, "POST", null, "Local draft reverted to Keitaro state");
      });
    });

    appEl.querySelectorAll("[data-action='equalize']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/equalize`, "POST");
      });
    });

    // Remove / Bring Back / Toggle Pin
    appEl.querySelectorAll("[data-action='remove']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        const oid = Number(btn.getAttribute("data-offer"));
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/offers/${oid}/remove`, "POST");
      });
    });

    appEl.querySelectorAll("[data-action='bring-back']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        const oid = Number(btn.getAttribute("data-offer"));
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/offers/${oid}/bring-back`, "POST");
      });
    });

    appEl.querySelectorAll("[data-action='toggle-pin']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        const oid = Number(btn.getAttribute("data-offer"));
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/offers/${oid}/toggle-pin`, "POST");
      });
    });

    // Inline share editing
    appEl.querySelectorAll("[data-edit-share]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.editingShare = {
          streamId: Number(btn.getAttribute("data-stream")),
          offerId: Number(btn.getAttribute("data-edit-share")),
          value: btn.getAttribute("data-current-share"),
        };
        renderEditorView();
      });
    });

    appEl.querySelectorAll("[data-inline-share-form]").forEach((form) => {
      const inp = form.querySelector(".inline-share-input");
      if (inp) {
        inp.focus();
        inp.select();
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Escape") {
            state.editingShare = null;
            renderEditorView();
          }
        });
      }
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const sid = Number(form.getAttribute("data-stream"));
        const oid = Number(form.getAttribute("data-offer"));
        const val = Number(inp.value);
        if (!Number.isInteger(val) || val < 0 || val > 100) {
          showToast("Share must be an integer between 0 and 100", "error");
          return;
        }
        mutateStream(
          sid,
          `/api/campaigns/${camp.keitaro_id}/streams/${sid}/offers/${oid}/share`,
          "PUT",
          { share: val, pin: true }
        );
      });
    });

    appEl.querySelectorAll("[data-cancel-inline]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.editingShare = null;
        renderEditorView();
      });
    });

    // Preview offer details modal
    appEl.querySelectorAll("[data-preview-offer]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const oid = Number(link.getAttribute("data-preview-offer"));
        openOfferPreviewModal(oid);
      });
    });

    // Autocomplete & ADD per stream
    appEl.querySelectorAll("[data-add-offer-input]").forEach((inp) => {
      const sid = Number(inp.getAttribute("data-add-offer-input"));
      const dropdown = appEl.querySelector(`[data-add-offer-dropdown="${sid}"]`);
      const streamObj = camp.streams.find((s) => s.keitaro_id === sid);
      const activeIds = new Set(streamObj.offers.filter((o) => o.local_state === "active").map((o) => o.offer_id));
      const removedIds = new Set(streamObj.offers.filter((o) => o.local_state === "removed").map((o) => o.offer_id));

      function renderStreamAddList() {
        closeAllDropdowns(dropdown);
        // Note: filter without geo lock inside stream editor
        const offers = ((state.catalog && state.catalog.offers) || [])
          .filter((o) => !activeIds.has(o.id))
          .filter((o) => {
            const q = inp.value.trim().toLowerCase();
            if (!q) return true;
            return (
              String(o.id).includes(q) ||
              o.name.toLowerCase().includes(q) ||
              (o.country || []).some((c) => c.toLowerCase().includes(q))
            );
          })
          .slice(0, 40);

        if (!offers.length) {
          dropdown.innerHTML = `<div class="autocomplete-empty">No matching offers available</div>`;
        } else {
          dropdown.innerHTML = offers
            .map(
              (o) => `
            <div class="autocomplete-item" data-pick-offer="${o.id}">
              <span>
                <strong>#${o.id}</strong> ${escapeHtml(o.name)}
                ${removedIds.has(o.id) ? `<em style="color:var(--warning);font-size:11.5px;">(was removed)</em>` : ""}
              </span>
              <span class="badge badge-blue">${escapeHtml((o.country || []).join(",") || "ALL")} · $${o.payout_value}</span>
            </div>`
            )
            .join("");
        }
        dropdown.classList.remove("hidden");

        dropdown.querySelectorAll("[data-pick-offer]").forEach((row) => {
          row.addEventListener("mousedown", (e) => {
            e.preventDefault();
            const oid = Number(row.getAttribute("data-pick-offer"));
            const found = (state.catalog.offers || []).find((x) => x.id === oid) || { id: oid, name: `Offer #${oid}` };
            state.selectedAddOfferByStream[sid] = found;
            inp.value = `${found.id} — ${found.name}`;
            dropdown.classList.add("hidden");
            inp.blur();
          });
        });
      }

      inp.addEventListener("focus", renderStreamAddList);
      inp.addEventListener("input", () => {
        state.selectedAddOfferByStream[sid] = null;
        renderStreamAddList();
      });
      inp.addEventListener("keydown", (e) => {
        if (e.key === "Escape" || e.key === "Tab") {
          dropdown.classList.add("hidden");
        }
      });
      inp.addEventListener("blur", () => {
        setTimeout(() => dropdown.classList.add("hidden"), 150);
      });
    });

    appEl.querySelectorAll("[data-action='add-offer']").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.getAttribute("data-stream"));
        const inp = appEl.querySelector(`[data-add-offer-input="${sid}"]`);
        let oid = state.selectedAddOfferByStream[sid] ? state.selectedAddOfferByStream[sid].id : null;
        if (!oid && inp) {
          const m = inp.value.trim().match(/^(\d+)/);
          if (m) oid = Number(m[1]);
        }
        if (!oid) {
          showToast("Select an offer from the dropdown or enter its ID first.", "error");
          if (inp) inp.focus();
          return;
        }
        delete state.selectedAddOfferByStream[sid];
        mutateStream(sid, `/api/campaigns/${camp.keitaro_id}/streams/${sid}/offers`, "POST", { offer_id: oid });
      });
    });
  }

  // ---------------- Modals ----------------

  function openOfferPreviewModal(offerId) {
    const offer = ((state.catalog && state.catalog.offers) || []).find((o) => o.id === offerId);
    modalTitle.textContent = offer ? `Offer #${offer.id}` : `Offer #${offerId}`;
    if (!offer) {
      modalBody.innerHTML = `<p>Offer #${offerId} metadata is not present in cached catalog.</p>`;
    } else {
      modalBody.innerHTML = `
        <table class="data-table">
          <tbody>
            <tr><th>ID</th><td class="mono">${offer.id}</td></tr>
            <tr><th>Name</th><td><strong>${escapeHtml(offer.name)}</strong></td></tr>
            <tr><th>Geo</th><td>${escapeHtml((offer.country || []).join(", ") || "All")}</td></tr>
            <tr><th>Payout</th><td>$${offer.payout_value} ${escapeHtml(offer.payout_currency)} (${escapeHtml(offer.payout_type)})</td></tr>
            <tr><th>State</th><td><span class="badge badge-green">${escapeHtml(offer.state)}</span></td></tr>
            <tr><th>Offer / Action Type</th><td class="mono">${escapeHtml(offer.offer_type || "—")} / ${escapeHtml(offer.action_type || "—")}</td></tr>
            <tr><th>Affiliate Network ID</th><td class="mono">${offer.affiliate_network_id ?? "—"}</td></tr>
            <tr><th>Group ID</th><td class="mono">${offer.group_id ?? "—"}</td></tr>
            <tr><th>Notes</th><td>${escapeHtml(offer.notes || "—")}</td></tr>
          </tbody>
        </table>
      `;
    }
    modalRoot.classList.remove("hidden");
  }

  function openAllOffersModal(camp) {
    const offersStream = camp.streams.find((s) => s.is_offers_stream);
    const activeIds = new Set(offersStream ? offersStream.offers.filter((o) => o.local_state === "active").map((o) => o.offer_id) : []);
    modalTitle.textContent = `All Keitaro Offers (${((state.catalog && state.catalog.offers) || []).length})`;

    modalBody.innerHTML = `
      <div style="margin-bottom:12px;">
        <input type="text" id="modal-offer-search" class="input" placeholder="Search by ID, name or geo (e.g. CL, BR, Detoxin)..." />
      </div>
      <div id="modal-offers-table" class="table-wrap"></div>
    `;
    modalRoot.classList.remove("hidden");

    const searchInput = document.getElementById("modal-offer-search");
    const tableWrap = document.getElementById("modal-offers-table");

    function renderModalOffers() {
      const q = searchInput.value.trim().toLowerCase();
      const filtered = ((state.catalog && state.catalog.offers) || []).filter((o) => {
        if (!q) return true;
        return (
          String(o.id).includes(q) ||
          o.name.toLowerCase().includes(q) ||
          (o.country || []).some((c) => c.toLowerCase().includes(q))
        );
      });

      tableWrap.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Name</th>
              <th>Geo</th>
              <th>Payout</th>
              ${offersStream ? `<th>Action</th>` : ""}
            </tr>
          </thead>
          <tbody>
            ${filtered
              .slice(0, 100)
              .map((o) => {
                const isAdded = activeIds.has(o.id);
                return `
                <tr>
                  <td class="mono">${o.id}</td>
                  <td>${escapeHtml(o.name)}</td>
                  <td><span class="badge">${escapeHtml((o.country || []).join(",") || "ALL")}</span></td>
                  <td>$${o.payout_value}</td>
                  ${
                    offersStream
                      ? `<td>${
                          isAdded
                            ? `<span class="badge badge-green">In stream</span>`
                            : `<button type="button" class="btn btn-primary btn-sm" data-modal-add-offer="${o.id}">Add</button>`
                        }</td>`
                      : ""
                  }
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      `;

      tableWrap.querySelectorAll("[data-modal-add-offer]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const oid = Number(btn.getAttribute("data-modal-add-offer"));
          modalRoot.classList.add("hidden");
          await mutateStream(
            offersStream.keitaro_id,
            `/api/campaigns/${camp.keitaro_id}/streams/${offersStream.keitaro_id}/offers`,
            "POST",
            { offer_id: oid },
            `Added offer #${oid}`
          );
        });
      });
    }

    searchInput.addEventListener("input", renderModalOffers);
    renderModalOffers();
    searchInput.focus();
  }

  modalClose.addEventListener("click", () => modalRoot.classList.add("hidden"));
  modalRoot.addEventListener("click", (e) => {
    if (e.target === modalRoot) modalRoot.classList.add("hidden");
  });

  // Global click-outside & Escape handler for autocomplete dropdowns
  document.addEventListener("mousedown", (e) => {
    if (!e.target.closest(".autocomplete")) {
      closeAllDropdowns();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeAllDropdowns();
    }
  });

  // Global SPA link handler
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-nav]");
    if (!link) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(link.getAttribute("data-nav"));
  });

  window.addEventListener("popstate", routeAndRender);

  function routeAndRender() {
    const route = currentRoute();
    updateNavHighlight(route.name);
    if (route.name === "create") {
      loadCreatorView();
    } else if (route.name === "editor") {
      loadEditorView(route.campaignId, false);
    } else {
      loadCampaigns(false);
    }
  }

  checkHealth();
  routeAndRender();
})();
