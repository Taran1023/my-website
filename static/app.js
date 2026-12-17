(() => {
  "use strict";

  const USD_TO_INR = 85;
  const CURRENCY_STORAGE_KEY = "inventra360_currency";

  const state = {
    user: null,
    currency: localStorage.getItem(CURRENCY_STORAGE_KEY) === "USD" ? "USD" : "INR",
    activeView: "overview",
    dashboard: null,
    whatIfResult: null,
  };

  const VIEW_META = {
    overview: {
      title: "Executive Inventory Overview",
      subtitle: "Real-time capital health, stockout alerts, and replenishment telemetry",
    },
    inventory: {
      title: "Inventory & Master SKU Ledger",
      subtitle: "Unit economics, days of supply, ABC tiers, and excess capital exposure",
    },
    "purchase-orders": {
      title: "Purchase Orders & Replenishment",
      subtitle: "Supplier POs, ₹1,500 ordering cost optimization, and creator audit trails",
    },
    simulator: {
      title: "What-If Markdown & Demand Simulator",
      subtitle: "Model promotional discounts vs. trapped working capital recovery",
    },
    activity: {
      title: "Inventory Movement & Audit Log",
      subtitle: "Sales, restocks, and cycle count adjustments with user attribution",
    },
  };

  const FOOTER_INFO_DOCS = {
    eoq: {
      title: "EOQ & Reorder Engine",
      html: `<p>INVENTRA 360 computes Economic Order Quantity using annual demand velocity, a base ordering fee of <strong>₹1,500</strong> (or equivalent USD), and a 22% annual holding cost rate.</p>
             <p style="margin-top:10px">Reorder Points combine supplier lead time and safety stock days so urgent replenishment alerts trigger before stockouts occur.</p>`,
    },
    abc: {
      title: "ABC Revenue Tiering",
      html: `<p>SKUs are dynamically classified into <strong>Class A</strong> (top 70% of annualized revenue), <strong>Class B</strong> (next 20%), and <strong>Class C</strong> (remaining 10%) to prioritize safety stock and buyer focus.</p>`,
    },
    currency: {
      title: "Non-Destructive INR ⇄ USD Toggle",
      html: `<p>All underlying SQLite inventory unit costs, selling prices, and purchase order ledgers are stored canonically in <strong>Indian Rupees (₹ / INR)</strong>.</p>
             <p style="margin-top:10px">Toggling <strong>₹ INR ⇄ $ USD</strong> converts every KPI, table column, simulator output, and CSV export at <strong>1 USD = ₹85</strong> without altering stored records. Modal edits in USD mode automatically convert back to INR on save.</p>`,
    },
    capital: {
      title: "Excess Capital Recovery",
      html: `<p>Units exceeding each SKU's configured <em>Max Stock Days</em> ceiling are flagged as Excess Capital. Use the <strong>What-If Simulator</strong> to model targeted markdowns and free locked cash flow.</p>`,
    },
    exports: {
      title: "Currency-Aware CSV Exports",
      html: `<p>Clicking <strong>Export CSV</strong> calls <code>GET /api/export/inventory.csv?currency=INR|USD</code> so finance and ERP teams receive spreadsheets matching the active display currency.</p>`,
    },
    rbac: {
      title: "Role-Based Access Control (RBAC)",
      html: `<p><strong>OWNER</strong> &amp; <strong>MANAGER</strong>: Create/edit/delete SKUs, issue/receive/cancel Purchase Orders, advance simulated days, and reset demo data.</p>
             <p style="margin-top:10px"><strong>STAFF</strong>: View all analytics, run What-If simulations, export CSVs, and log sales or stock adjustments (403 Forbidden enforced server-side on policy mutations).</p>`,
    },
    sessions: {
      title: "PBKDF2 & HttpOnly Session Security",
      html: `<p>Passwords are salted with 16 random bytes and hashed with <strong>200,000 iterations of PBKDF2-HMAC-SHA256</strong> verified via constant-time <code>hmac.compare_digest</code>.</p>
             <p style="margin-top:10px">Sessions issue opaque tokens stored as SHA-256 digests in SQLite with a 7-day TTL and <code>HttpOnly; SameSite=Lax</code> cookies.</p>`,
    },
    audit: {
      title: "User Attribution Trails",
      html: `<p>Every stock movement and purchase order persists <code>created_by</code> attribution so operations leads can audit who logged sales, received shipments, or initiated reorders.</p>`,
    },
    api: {
      title: "REST API Reference",
      html: `<p>Authenticated endpoints include <code>/api/auth/*</code>, <code>/api/dashboard</code>, <code>/api/skus</code>, <code>/api/movements</code>, <code>/api/purchase-orders</code>, <code>/api/what-if</code>, and <code>/api/export/inventory.csv</code>.</p>`,
    },
    status: {
      title: "System Telemetry & SLA",
      html: `<p><strong>Status:</strong> All Systems Operational (99.98% Uptime SLA)</p>
             <p style="margin-top:8px"><strong>Engine:</strong> INVENTRA 360 v2.4 (StockPulse Core) • FastAPI + SQLite</p>
             <p style="margin-top:8px"><strong>Canonical Ledger:</strong> INR (₹) • FX Rate: 1 USD = ₹85</p>`,
    },
    about: {
      title: "About INVENTRA 360",
      html: `<p>INVENTRA 360 combines StockPulse's real-time inventory analytics engine with enterprise authentication, dual-currency financial views, and supplier PO governance.</p>`,
    },
    "case-study": {
      title: "Harbor Goods India Case Study",
      html: `<p>Harbor Goods India Pvt. Ltd. unified warehouse replenishment across 4 regional suppliers, cutting stockout risk by 38% while recovering trapped excess capital across packaging and hardware SKUs.</p>`,
    },
    support: {
      title: "24/7 Solutions Desk",
      html: `<p>Enterprise Support: <strong>support@inventra360.in</strong></p><p style="margin-top:8px">Dedicated onboarding available for multi-warehouse Indian &amp; global commerce teams.</p>`,
    },
    privacy: {
      title: "Privacy & Data Residency",
      html: `<p>Inventory ledgers and session records are stored locally in your dedicated SQLite datastore with zero third-party telemetry leakage.</p>`,
    },
    terms: {
      title: "Enterprise Terms of Service",
      html: `<p>INVENTRA 360 is licensed for authorized supply chain, inventory planning, and procurement operations under your organization's RBAC policies.</p>`,
    },
  };

  // -----------------------------------------------------------------------
  // Formatting & Currency Helpers
  // -----------------------------------------------------------------------
  function displayValue(inrAmount) {
    const val = Number(inrAmount) || 0;
    return state.currency === "USD" ? val / USD_TO_INR : val;
  }

  function toStoredInr(displayAmount) {
    const val = Number(displayAmount) || 0;
    return state.currency === "USD" ? Number((val * USD_TO_INR).toFixed(2)) : Number(val.toFixed(2));
  }

  function fmtMoney(inrAmount, decimals = 0) {
    const converted = displayValue(inrAmount);
    const isUsd = state.currency === "USD";
    const frac = isUsd ? 2 : decimals;
    return new Intl.NumberFormat(isUsd ? "en-US" : "en-IN", {
      style: "currency",
      currency: isUsd ? "USD" : "INR",
      minimumFractionDigits: frac,
      maximumFractionDigits: frac,
    }).format(converted);
  }

  function fmtMoneyShort(inrAmount) {
    const val = displayValue(inrAmount);
    if (state.currency === "USD") {
      if (Math.abs(val) >= 1_000_000) return `$${(val / 1_000_000).toFixed(2)}M`;
      if (Math.abs(val) >= 1_000) return `$${(val / 1_000).toFixed(1)}K`;
      return fmtMoney(inrAmount, 2);
    }
    if (Math.abs(val) >= 10_000_000) return `₹${(val / 10_000_000).toFixed(2)}Cr`;
    if (Math.abs(val) >= 100_000) return `₹${(val / 100_000).toFixed(2)}L`;
    if (Math.abs(val) >= 1_000) return `₹${(val / 1_000).toFixed(1)}K`;
    return fmtMoney(inrAmount, 0);
  }

  function currencySymbol() {
    return state.currency === "USD" ? "$" : "₹";
  }

  function escHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function roleBadgeHtml(role) {
    const r = String(role || "STAFF").toUpperCase();
    const cls = r === "OWNER" ? "role-owner" : r === "MANAGER" ? "role-manager" : "role-staff";
    return `<span class="role-chip ${cls}">${escHtml(r)}</span>`;
  }

  function statusBadgeHtml(status) {
    const map = {
      "Stockout Risk": "status-risk",
      "Low Stock": "status-low",
      Healthy: "status-healthy",
      Overstock: "status-overstock",
      PENDING: "status-pending",
      RECEIVED: "status-received",
      CANCELLED: "status-cancelled",
    };
    const cls = map[status] || "status-healthy";
    return `<span class="status-badge ${cls}">${escHtml(status)}</span>`;
  }

  function showToast(message, isError = false) {
    const container = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast${isError ? " toast-error" : ""}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
    if (resp.status === 401 && !url.startsWith("/api/auth/login") && !url.startsWith("/api/auth/register")) {
      state.user = null;
      renderAuthGate();
      throw new Error("Session expired. Please sign in.");
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data;
  }

  // -----------------------------------------------------------------------
  // Footer Mounting & Interactions
  // -----------------------------------------------------------------------
  function mountFooters() {
    const tpl = document.getElementById("inventra-footer-template");
    if (!tpl) return;

    ["auth-footer-slot", "dashboard-footer-slot"].forEach((slotId) => {
      const slot = document.getElementById(slotId);
      if (!slot) return;
      slot.innerHTML = "";
      slot.appendChild(tpl.content.cloneNode(true));
    });

    document.querySelectorAll("[data-footer-nav]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const targetView = link.getAttribute("data-footer-nav");
        if (!state.user) {
          showToast("Sign in to explore the live workspace view.");
          window.scrollTo({ top: 0, behavior: "smooth" });
          return;
        }
        switchView(targetView);
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });

    document.querySelectorAll("[data-footer-info]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const key = link.getAttribute("data-footer-info");
        const doc = FOOTER_INFO_DOCS[key];
        if (!doc) return;
        document.getElementById("info-modal-title").textContent = doc.title;
        document.getElementById("info-modal-body").innerHTML = doc.html;
        openModal("info-modal");
      });
    });

    document.querySelectorAll("[data-footer-top]").forEach((btn) => {
      btn.addEventListener("click", () => {
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });

    document.querySelectorAll("[data-footer-digest]").forEach((form) => {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const input = form.querySelector("input[type='email']");
        const email = input?.value?.trim();
        if (email) {
          showToast(`Subscribed ${email} to INVENTRA 360 release updates.`);
          input.value = "";
        }
      });
    });
  }

  // -----------------------------------------------------------------------
  // Auth Screen & Session Lifecycle
  // -----------------------------------------------------------------------
  function renderAuthGate() {
    const authScreen = document.getElementById("auth-screen");
    const appShell = document.getElementById("app-shell");
    if (state.user) {
      authScreen.classList.add("hidden");
      appShell.classList.remove("hidden");
      applyRoleVisibility();
    } else {
      appShell.classList.add("hidden");
      authScreen.classList.remove("hidden");
    }
  }

  function applyRoleVisibility() {
    if (!state.user) return;
    const isManagerOrOwner = state.user.role === "OWNER" || state.user.role === "MANAGER";

    document.getElementById("user-display-name").textContent = state.user.name;
    const badge = document.getElementById("user-role-badge");
    badge.textContent = state.user.role;
    badge.className = `role-chip ${
      state.user.role === "OWNER" ? "role-owner" : state.user.role === "MANAGER" ? "role-manager" : "role-staff"
    }`;
    document.getElementById("user-display-email").textContent = state.user.email;
    document.getElementById("user-display-business").textContent = state.user.business_name;

    document.querySelectorAll(".manager-only").forEach((el) => {
      el.classList.toggle("hidden", !isManagerOrOwner);
    });
  }

  async function checkSession() {
    try {
      const data = await apiFetch("/api/auth/me");
      state.user = data.user;
      renderAuthGate();
      await loadDashboard();
    } catch {
      state.user = null;
      renderAuthGate();
    }
  }

  // -----------------------------------------------------------------------
  // Dashboard Loading & Rendering
  // -----------------------------------------------------------------------
  async function loadDashboard() {
    const data = await apiFetch("/api/dashboard");
    state.dashboard = data;
    renderAll();
    if (!state.whatIfResult) {
      await runWhatIfSimulation();
    } else {
      renderWhatIf();
    }
  }

  function updateCurrencyUI() {
    const btn = document.getElementById("btn-currency-toggle");
    const pill = document.getElementById("currency-active-pill");
    const sym = currencySymbol();

    pill.textContent = state.currency;
    btn.classList.toggle("usd-active", state.currency === "USD");

    document.getElementById("th-unit-cost").textContent = `Unit Cost (${sym})`;
    document.getElementById("th-selling-price").textContent = `Selling Price (${sym})`;
    document.getElementById("th-excess-col").textContent = `Excess ${sym}`;
    document.getElementById("lbl-sku-cost").textContent = `Unit Cost (${sym})`;
    document.getElementById("lbl-sku-price").textContent = `Selling Price (${sym})`;

    if (state.activeView === "purchase-orders") {
      const orderingVal = state.dashboard?.summary?.ordering_cost_inr || 1500;
      document.getElementById("view-subtitle").textContent =
        `Supplier POs, ${fmtMoney(orderingVal)} ordering cost optimization, and creator audit trails`;
    }
  }

  function renderAll() {
    updateCurrencyUI();
    if (!state.dashboard) return;
    const { summary } = state.dashboard;

    document.getElementById("sidebar-sim-day").textContent = `Sim Day ${summary.sim_day}`;

    // Overview KPIs
    document.getElementById("kpi-total-value").textContent = fmtMoney(summary.total_inventory_value_inr);
    document.getElementById("kpi-total-units").textContent =
      `${summary.total_units.toLocaleString()} units across ${summary.sku_count} SKUs`;

    document.getElementById("kpi-excess-capital").textContent = fmtMoney(summary.total_excess_capital_inr);
    document.getElementById("kpi-overstock-count").textContent =
      `${summary.status_counts["Overstock"] || 0} overstocked SKUs`;

    const atRisk = (summary.status_counts["Stockout Risk"] || 0) + (summary.status_counts["Low Stock"] || 0);
    document.getElementById("kpi-at-risk").textContent = String(atRisk);
    document.getElementById("kpi-avg-dos").textContent = `Avg ${summary.avg_days_of_supply} days of supply`;

    document.getElementById("kpi-pending-po-val").textContent = fmtMoney(summary.pending_po_value_inr);
    document.getElementById("kpi-pending-po-count").textContent =
      `${summary.pending_po_count} pending purchase order(s)`;

    renderHealthAndCategories(summary);
    renderReorderAlerts(summary.reorder_alerts);
    renderSkuTable();
    renderSelectors();
    renderPurchaseOrders();
    renderActivityLog();
    updatePoLiveEstimate();
    if (state.whatIfResult) renderWhatIf();
  }

  function renderHealthAndCategories(summary) {
    const total = Math.max(1, summary.sku_count);
    const statuses = [
      { label: "Stockout Risk", color: "#e11d48", count: summary.status_counts["Stockout Risk"] || 0 },
      { label: "Low Stock", color: "#d97706", count: summary.status_counts["Low Stock"] || 0 },
      { label: "Healthy", color: "#10b981", count: summary.status_counts["Healthy"] || 0 },
      { label: "Overstock", color: "#0284c7", count: summary.status_counts["Overstock"] || 0 },
    ];

    document.getElementById("health-bars").innerHTML = statuses
      .map((s) => {
        const pct = Math.round((s.count / total) * 100);
        return `
          <div class="bar-row">
            <div class="bar-row-head">
              <span>${escHtml(s.label)}</span>
              <span class="mono">${s.count} SKUs (${pct}%)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width:${pct}%; background:${s.color};"></div>
            </div>
          </div>`;
      })
      .join("");

    document.getElementById("abc-summary").innerHTML = ["A", "B", "C"]
      .map(
        (cls) => `
        <div class="abc-box">
          <strong>${summary.abc_counts[cls] || 0}</strong>
          <span>Class ${cls} SKUs</span>
        </div>`
      )
      .join("");

    document.getElementById("category-breakdown").innerHTML = summary.categories
      .map(
        (c) => `
        <div class="category-item">
          <div>
            <strong>${escHtml(c.category)}</strong>
            <span class="sku-sub">${c.sku_count} SKUs</span>
          </div>
          <div style="text-align:right">
            <strong class="mono">${fmtMoney(c.value_inr)}</strong>
            <span class="sku-sub">Excess: ${fmtMoney(c.excess_inr)}</span>
          </div>
        </div>`
      )
      .join("");
  }

  function renderReorderAlerts(alerts) {
    const isManager = state.user && (state.user.role === "OWNER" || state.user.role === "MANAGER");
    const tbody = document.getElementById("reorder-alerts-body");
    if (!alerts.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="muted">No urgent reorder alerts — all SKUs are above safety thresholds.</td></tr>`;
      return;
    }

    tbody.innerHTML = alerts
      .map((s) => {
        const estValInr = s.suggested_reorder_qty * s.unit_cost + (state.dashboard.summary.ordering_cost_inr || 1500);
        return `
          <tr>
            <td class="mono"><strong>${escHtml(s.sku_code)}</strong></td>
            <td>${escHtml(s.name)}</td>
            <td>${escHtml(s.supplier_name)}</td>
            <td>${statusBadgeHtml(s.status)}</td>
            <td class="num">${s.available}</td>
            <td class="num">${s.days_of_supply}d</td>
            <td class="num"><strong>${s.suggested_reorder_qty}</strong></td>
            <td class="num">${fmtMoney(estValInr)}</td>
            <td class="${isManager ? "" : "hidden"}">
              <button type="button" class="btn btn-sm btn-outline" data-quick-po="${s.id}">Create PO</button>
            </td>
          </tr>`;
      })
      .join("");

    tbody.querySelectorAll("[data-quick-po]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const skuId = Number(btn.getAttribute("data-quick-po"));
        const sku = state.dashboard.skus.find((x) => x.id === skuId);
        if (!sku) return;
        switchView("purchase-orders");
        document.getElementById("po-supplier").value = String(sku.supplier_id);
        document.getElementById("po-sku").value = String(sku.id);
        document.getElementById("po-qty").value = String(Math.max(10, sku.suggested_reorder_qty || 20));
        updatePoLiveEstimate();
      });
    });
  }

  function renderSkuTable() {
    const isManager = state.user && (state.user.role === "OWNER" || state.user.role === "MANAGER");
    const q = document.getElementById("sku-search").value.trim().toLowerCase();
    const st = document.getElementById("sku-status-filter").value;
    const cat = document.getElementById("sku-category-filter").value;

    const filtered = state.dashboard.skus.filter((s) => {
      if (q && !`${s.sku_code} ${s.name} ${s.category}`.toLowerCase().includes(q)) return false;
      if (st && s.status !== st) return false;
      if (cat && s.category !== cat) return false;
      return true;
    });

    const tbody = document.getElementById("sku-table-body");
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="13" class="muted">No SKUs match your active filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered
      .map(
        (s) => `
        <tr>
          <td class="mono"><strong>${escHtml(s.sku_code)}</strong></td>
          <td>
            <strong>${escHtml(s.name)}</strong>
            <span class="sku-sub">${escHtml(s.category)}</span>
          </td>
          <td>${escHtml(s.supplier_name)}</td>
          <td><span class="abc-badge abc-${escHtml(s.abc_class)}">${escHtml(s.abc_class)}</span></td>
          <td>${statusBadgeHtml(s.status)}</td>
          <td class="num">${s.on_hand} <span class="sku-sub">(${s.available} avail)</span></td>
          <td class="num">${s.avg_daily_demand}/d</td>
          <td class="num">${s.days_of_supply >= 999 ? "∞" : `${s.days_of_supply}d`}</td>
          <td class="num">${fmtMoney(s.unit_cost)}</td>
          <td class="num">${fmtMoney(s.selling_price)}</td>
          <td class="num">${s.excess_capital_inr > 0 ? fmtMoney(s.excess_capital_inr) : fmtMoney(0)}</td>
          <td class="num"><strong>${fmtMoney(s.inventory_value_inr)}</strong></td>
          <td>
            <div class="actions-cell">
              <button type="button" class="btn btn-sm btn-secondary" data-move-sku="${s.id}">Log</button>
              ${
                isManager
                  ? `<button type="button" class="btn btn-sm btn-outline" data-edit-sku="${s.id}">Edit</button>
                     <button type="button" class="btn btn-sm btn-ghost-danger" data-del-sku="${s.id}">Del</button>`
                  : ""
              }
            </div>
          </td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll("[data-move-sku]").forEach((btn) => {
      btn.addEventListener("click", () => openMovementModal(Number(btn.getAttribute("data-move-sku"))));
    });
    tbody.querySelectorAll("[data-edit-sku]").forEach((btn) => {
      btn.addEventListener("click", () => openEditSkuModal(Number(btn.getAttribute("data-edit-sku"))));
    });
    tbody.querySelectorAll("[data-del-sku]").forEach((btn) => {
      btn.addEventListener("click", () => deleteSku(Number(btn.getAttribute("data-del-sku"))));
    });
  }

  function renderSelectors() {
    const { suppliers, skus } = state.dashboard;

    // Category filter
    const catSelect = document.getElementById("sku-category-filter");
    const prevCat = catSelect.value;
    const cats = [...new Set(skus.map((s) => s.category))].sort();
    catSelect.innerHTML =
      `<option value="">All Categories</option>` +
      cats.map((c) => `<option value="${escHtml(c)}">${escHtml(c)}</option>`).join("");
    catSelect.value = prevCat;

    // Supplier selectors
    const supOpts = suppliers
      .map((sup) => `<option value="${sup.id}">${escHtml(sup.name)} (${sup.lead_time_days}d LT)</option>`)
      .join("");
    ["sku-supplier", "po-supplier"].forEach((id) => {
      const el = document.getElementById(id);
      const cur = el.value;
      el.innerHTML = supOpts;
      if (cur) el.value = cur;
    });

    // SKU selectors
    const skuOpts = skus
      .map((s) => `<option value="${s.id}">${escHtml(s.sku_code)} — ${escHtml(s.name)}</option>`)
      .join("");
    ["po-sku", "mv-sku"].forEach((id) => {
      const el = document.getElementById(id);
      const cur = el.value;
      el.innerHTML = skuOpts;
      if (cur) el.value = cur;
    });

    const simSelect = document.getElementById("sim-sku-select");
    const prevSim = simSelect.value;
    simSelect.innerHTML = `<option value="">Entire Inventory Portfolio</option>` + skuOpts;
    simSelect.value = prevSim;
  }

  function updatePoLiveEstimate() {
    if (!state.dashboard) return;
    const skuId = Number(document.getElementById("po-sku").value);
    const qty = Math.max(0, Number(document.getElementById("po-qty").value) || 0);
    const sku = state.dashboard.skus.find((s) => s.id === skuId);
    const orderingCost = state.dashboard.summary.ordering_cost_inr || 1500;
    const estInr = sku ? sku.unit_cost * qty + orderingCost : orderingCost;
    document.getElementById("po-live-estimate").textContent = fmtMoney(estInr);
  }

  function renderPurchaseOrders() {
    const isManager = state.user && (state.user.role === "OWNER" || state.user.role === "MANAGER");
    const pos = state.dashboard.purchase_orders;
    const tbody = document.getElementById("po-table-body");

    if (!pos.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="muted">No purchase orders recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = pos
      .map((po) => {
        const itemsText = po.items.map((i) => `${i.sku_code} × ${i.quantity}`).join(", ");
        const creator = po.created_by_name
          ? `${escHtml(po.created_by_name)} ${roleBadgeHtml(po.created_by_role)}`
          : `<span class="muted">System</span>`;
        const actionsHtml =
          isManager && po.status === "PENDING"
            ? `<div class="actions-cell">
                 <button type="button" class="btn btn-sm btn-primary" data-recv-po="${po.id}">Receive</button>
                 <button type="button" class="btn btn-sm btn-ghost-danger" data-cancel-po="${po.id}">Cancel</button>
               </div>`
            : `<span class="muted">—</span>`;
        return `
          <tr>
            <td class="mono"><strong>${escHtml(po.po_number)}</strong></td>
            <td>${escHtml(po.supplier_name)}</td>
            <td>${escHtml(itemsText)}</td>
            <td>${statusBadgeHtml(po.status)}</td>
            <td>${creator}</td>
            <td class="num">${fmtMoney(po.ordering_cost_inr)}</td>
            <td class="num"><strong>${fmtMoney(po.total_inr)}</strong></td>
            <td class="num">Day ${po.expected_day}</td>
            <td class="${isManager ? "" : "hidden"}">${actionsHtml}</td>
          </tr>`;
      })
      .join("");

    tbody.querySelectorAll("[data-recv-po]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/purchase-orders/${btn.getAttribute("data-recv-po")}/receive`, { method: "POST" });
          showToast("Purchase order received and stock updated.");
          await loadDashboard();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });

    tbody.querySelectorAll("[data-cancel-po]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/purchase-orders/${btn.getAttribute("data-cancel-po")}/cancel`, { method: "POST" });
          showToast("Purchase order cancelled.");
          await loadDashboard();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  function renderActivityLog() {
    const movements = state.dashboard.movements;
    const tbody = document.getElementById("activity-table-body");
    if (!movements.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="muted">No inventory movements recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = movements
      .map((m) => {
        const actor = m.performed_by
          ? `${escHtml(m.performed_by)} ${roleBadgeHtml(m.performed_by_role)}`
          : `<span class="muted">System</span>`;
        const typeBadge =
          m.movement_type === "sale"
            ? `<span class="status-badge status-low">sale</span>`
            : m.movement_type === "restock"
              ? `<span class="status-badge status-healthy">restock</span>`
              : `<span class="status-badge status-overstock">adjustment</span>`;
        return `
          <tr>
            <td class="mono">Day ${m.sim_day}</td>
            <td>${typeBadge}</td>
            <td><strong>${escHtml(m.sku_code)}</strong> <span class="sku-sub">${escHtml(m.sku_name)}</span></td>
            <td class="num">${m.quantity}</td>
            <td class="num">${fmtMoney(m.unit_price_inr)}</td>
            <td>${escHtml(m.note)}</td>
            <td>${actor}</td>
            <td class="mono" style="font-size:0.76rem">${escHtml(m.created_at.replace("T", " ").slice(0, 19))}</td>
          </tr>`;
      })
      .join("");
  }

  // -----------------------------------------------------------------------
  // What-If Simulator
  // -----------------------------------------------------------------------
  async function runWhatIfSimulation() {
    const skuVal = document.getElementById("sim-sku-select").value;
    const payload = {
      discount_pct: Number(document.getElementById("sim-discount").value),
      demand_lift_pct: Number(document.getElementById("sim-lift").value),
      horizon_days: Number(document.getElementById("sim-horizon").value),
      sku_id: skuVal ? Number(skuVal) : null,
    };
    state.whatIfResult = await apiFetch("/api/what-if", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    renderWhatIf();
  }

  function renderWhatIf() {
    const res = state.whatIfResult;
    if (!res) return;

    document.getElementById("whatif-kpis").innerHTML = `
      <div class="sim-stat">
        <span>Projected Revenue</span>
        <strong>${fmtMoney(res.projected_revenue_inr)}</strong>
      </div>
      <div class="sim-stat">
        <span>Revenue Delta vs. Base</span>
        <strong>${res.revenue_delta_inr >= 0 ? "+" : ""}${fmtMoney(res.revenue_delta_inr)}</strong>
      </div>
      <div class="sim-stat">
        <span>Projected Gross Margin</span>
        <strong>${fmtMoney(res.projected_margin_inr)}</strong>
      </div>
      <div class="sim-stat">
        <span>Excess Capital Freed</span>
        <strong style="color:var(--accent-teal)">${fmtMoney(res.capital_freed_inr)}</strong>
      </div>
    `;

    document.getElementById("whatif-table-body").innerHTML = res.sku_projections
      .map(
        (p) => `
        <tr>
          <td class="mono"><strong>${escHtml(p.sku_code)}</strong></td>
          <td>${escHtml(p.name)}</td>
          <td class="num">${p.available_now}</td>
          <td class="num">${p.baseline_units_sold}</td>
          <td class="num"><strong>${p.projected_units_sold}</strong></td>
          <td class="num">${fmtMoney(p.discounted_price_inr)}</td>
          <td class="num">${fmtMoney(p.projected_revenue_inr)}</td>
          <td class="num" style="color:var(--accent-teal)"><strong>${fmtMoney(p.capital_freed_inr)}</strong></td>
        </tr>`
      )
      .join("");
  }

  // -----------------------------------------------------------------------
  // Modals & CRUD Handlers
  // -----------------------------------------------------------------------
  function openModal(id) {
    document.getElementById(id).classList.remove("hidden");
  }

  function closeModal(id) {
    document.getElementById(id).classList.add("hidden");
  }

  function openAddSkuModal() {
    document.getElementById("sku-edit-id").value = "";
    document.getElementById("sku-modal-title").textContent = "Add New SKU";
    document.getElementById("sku-code").disabled = false;
    document.getElementById("sku-code").value = "";
    document.getElementById("sku-name").value = "";
    document.getElementById("sku-category").value = "Hardware";
    document.getElementById("sku-unit-cost").value = state.currency === "USD" ? (1200 / USD_TO_INR).toFixed(2) : "1200";
    document.getElementById("sku-selling-price").value = state.currency === "USD" ? (1950 / USD_TO_INR).toFixed(2) : "1950";
    document.getElementById("sku-on-hand").value = "50";
    document.getElementById("sku-lead-time").value = "7";
    document.getElementById("sku-max-days").value = "45";
    updateCurrencyUI();
    openModal("sku-modal");
  }

  function openEditSkuModal(skuId) {
    const sku = state.dashboard.skus.find((s) => s.id === skuId);
    if (!sku) return;
    document.getElementById("sku-edit-id").value = String(sku.id);
    document.getElementById("sku-modal-title").textContent = `Edit ${sku.sku_code}`;
    document.getElementById("sku-code").value = sku.sku_code;
    document.getElementById("sku-code").disabled = true;
    document.getElementById("sku-name").value = sku.name;
    document.getElementById("sku-category").value = sku.category;
    document.getElementById("sku-supplier").value = String(sku.supplier_id);
    document.getElementById("sku-unit-cost").value =
      state.currency === "USD" ? (sku.unit_cost / USD_TO_INR).toFixed(2) : String(sku.unit_cost);
    document.getElementById("sku-selling-price").value =
      state.currency === "USD" ? (sku.selling_price / USD_TO_INR).toFixed(2) : String(sku.selling_price);
    document.getElementById("sku-on-hand").value = String(sku.on_hand);
    document.getElementById("sku-lead-time").value = String(sku.lead_time_days);
    document.getElementById("sku-max-days").value = String(sku.max_stock_days);
    updateCurrencyUI();
    openModal("sku-modal");
  }

  async function deleteSku(skuId) {
    try {
      await apiFetch(`/api/skus/${skuId}`, { method: "DELETE" });
      showToast("SKU deleted from catalog.");
      await loadDashboard();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function openMovementModal(preselectSkuId = null) {
    if (preselectSkuId) {
      document.getElementById("mv-sku").value = String(preselectSkuId);
    }
    document.getElementById("mv-qty").value = "5";
    document.getElementById("mv-note").value = "";
    openModal("movement-modal");
  }

  function switchView(viewName) {
    if (!VIEW_META[viewName]) return;
    state.activeView = viewName;

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${viewName}`);
    });

    document.getElementById("view-title").textContent = VIEW_META[viewName].title;
    if (viewName === "purchase-orders") {
      const orderingVal = state.dashboard?.summary?.ordering_cost_inr || 1500;
      document.getElementById("view-subtitle").textContent =
        `Supplier POs, ${fmtMoney(orderingVal)} ordering cost optimization, and creator audit trails`;
    } else {
      document.getElementById("view-subtitle").textContent = VIEW_META[viewName].subtitle;
    }
  }

  // -----------------------------------------------------------------------
  // Event Binding
  // -----------------------------------------------------------------------
  function bindEvents() {
    // Auth Tabs
    document.querySelectorAll(".auth-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const mode = tab.getAttribute("data-auth-tab");
        document.querySelectorAll(".auth-tab").forEach((t) => t.classList.toggle("active", t === tab));
        document.getElementById("login-form").classList.toggle("hidden", mode !== "login");
        document.getElementById("register-form").classList.toggle("hidden", mode !== "register");
        document.getElementById("auth-error").classList.add("hidden");
      });
    });

    // Demo 1-Click Role Fill
    document.querySelectorAll(".btn-demo").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("login-email").value = btn.getAttribute("data-demo-email");
        document.getElementById("login-password").value = btn.getAttribute("data-demo-pass");
      });
    });

    // Sign In
    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("auth-error");
      errBox.classList.add("hidden");
      try {
        const data = await apiFetch("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email: document.getElementById("login-email").value.trim(),
            password: document.getElementById("login-password").value,
          }),
        });
        state.user = data.user;
        renderAuthGate();
        await loadDashboard();
        showToast(`Welcome back, ${data.user.name} (${data.user.role}).`);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    });

    // Register
    document.getElementById("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("auth-error");
      errBox.classList.add("hidden");
      try {
        const data = await apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            name: document.getElementById("reg-name").value.trim(),
            role: document.getElementById("reg-role").value,
            business_name: document.getElementById("reg-business").value.trim(),
            email: document.getElementById("reg-email").value.trim(),
            password: document.getElementById("reg-password").value,
          }),
        });
        state.user = data.user;
        renderAuthGate();
        await loadDashboard();
        showToast(`Account created for ${data.user.name}.`);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    });

    // Logout
    document.getElementById("btn-logout").addEventListener("click", async () => {
      await apiFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
      state.user = null;
      state.dashboard = null;
      renderAuthGate();
      showToast("Signed out safely.");
    });

    // Navigation
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.getAttribute("data-view")));
    });

    // Currency Toggle
    document.getElementById("btn-currency-toggle").addEventListener("click", () => {
      state.currency = state.currency === "INR" ? "USD" : "INR";
      localStorage.setItem(CURRENCY_STORAGE_KEY, state.currency);
      renderAll();
      showToast(
        state.currency === "USD"
          ? "Display switched to $ USD (1 USD = ₹85). Stored INR data unchanged."
          : "Display switched to ₹ INR."
      );
    });

    // CSV Export
    document.getElementById("btn-export-csv").addEventListener("click", () => {
      window.location.href = `/api/export/inventory.csv?currency=${encodeURIComponent(state.currency)}`;
    });

    // Topbar actions
    document.getElementById("btn-add-sku").addEventListener("click", openAddSkuModal);
    document.getElementById("btn-record-movement").addEventListener("click", () => openMovementModal());

    document.getElementById("btn-advance-day").addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/sim/advance", {
          method: "POST",
          body: JSON.stringify({ days: 1 }),
        });
        showToast(`Advanced to Sim Day ${res.sim_day}.`);
        await loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    document.getElementById("btn-reset-demo").addEventListener("click", async () => {
      try {
        await apiFetch("/api/sim/reset", { method: "POST" });
        showToast("Demo inventory data reset to initial INR baseline.");
        await loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Filters
    ["sku-search", "sku-status-filter", "sku-category-filter"].forEach((id) => {
      document.getElementById(id).addEventListener("input", renderSkuTable);
    });

    // Save SKU Modal
    document.getElementById("sku-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const editId = document.getElementById("sku-edit-id").value;
      const payload = {
        name: document.getElementById("sku-name").value.trim(),
        category: document.getElementById("sku-category").value.trim(),
        supplier_id: Number(document.getElementById("sku-supplier").value),
        unit_cost: toStoredInr(document.getElementById("sku-unit-cost").value),
        selling_price: toStoredInr(document.getElementById("sku-selling-price").value),
        on_hand: Number(document.getElementById("sku-on-hand").value),
        lead_time_days: Number(document.getElementById("sku-lead-time").value),
        max_stock_days: Number(document.getElementById("sku-max-days").value),
      };

      try {
        if (editId) {
          await apiFetch(`/api/skus/${editId}`, { method: "PUT", body: JSON.stringify(payload) });
          showToast("SKU updated.");
        } else {
          payload.sku_code = document.getElementById("sku-code").value.trim().toUpperCase();
          await apiFetch("/api/skus", { method: "POST", body: JSON.stringify(payload) });
          showToast(`Created SKU ${payload.sku_code}.`);
        }
        closeModal("sku-modal");
        await loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Movement Modal
    document.getElementById("movement-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/movements", {
          method: "POST",
          body: JSON.stringify({
            sku_id: Number(document.getElementById("mv-sku").value),
            movement_type: document.getElementById("mv-type").value,
            quantity: Number(document.getElementById("mv-qty").value),
            note: document.getElementById("mv-note").value.trim(),
          }),
        });
        closeModal("movement-modal");
        showToast("Stock movement recorded.");
        await loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // PO Form
    ["po-sku", "po-qty"].forEach((id) => {
      document.getElementById(id).addEventListener("input", updatePoLiveEstimate);
    });

    document.getElementById("po-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/purchase-orders", {
          method: "POST",
          body: JSON.stringify({
            supplier_id: Number(document.getElementById("po-supplier").value),
            items: [
              {
                sku_id: Number(document.getElementById("po-sku").value),
                quantity: Number(document.getElementById("po-qty").value),
              },
            ],
            notes: document.getElementById("po-notes").value.trim(),
          }),
        });
        document.getElementById("po-notes").value = "";
        showToast(`Created ${res.purchase_order.po_number}.`);
        await loadDashboard();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // What-If Simulator
    document.getElementById("sim-discount").addEventListener("input", (e) => {
      document.getElementById("sim-discount-val").textContent = `${e.target.value}%`;
    });
    document.getElementById("sim-lift").addEventListener("input", (e) => {
      const v = Number(e.target.value);
      document.getElementById("sim-lift-val").textContent = `${v >= 0 ? "+" : ""}${v}%`;
    });
    document.getElementById("sim-horizon").addEventListener("input", (e) => {
      document.getElementById("sim-horizon-val").textContent = `${e.target.value} Days`;
    });
    document.getElementById("whatif-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await runWhatIfSimulation();
        showToast("Simulation updated.");
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Modal close buttons
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close-modal")));
    });
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) closeModal(backdrop.id);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    mountFooters();
    updateCurrencyUI();
    bindEvents();
    checkSession();
  });
})();
