/**
 * CampaignIQ — Full-Stack Application Controller
 * PS-8 Banking Call Center Intelligence System
 */

// Application State
const state = {
  currentUser: {
    id: 1,
    username: "leader",
    full_name: "Vikram Malhotra",
    role: "leader"
  },
  activeView: "leader-dashboard",
  overviewCampaignId: "", // Empty = global overview
  activeCampaignId: 1,
  callingCustomer: null,
  callTimerInterval: null,
  callTimerSeconds: 0,
  predictionsPage: 1,
  predictionsPageSize: 10,
  customerPoolPage: 1,
  customerPoolPageSize: 10,
  customerFilters: {
    search: "",
    campaign_id: "",
    job: "",
    education: "",
    housing: "",
    status: ""
  },
  assignmentsCampaignId: "",
  agentQueueCampaignId: "",
  agentQueueStatusFilter: "all",
  agentDetailCustomer: null,
  activeAgentTab: "team",
  selectedCsvFile: null,
  lastImportId: null,
  viewingCustomerId: null,
  charts: {},
  chartSignatures: {},
  agentQueueById: {},
  viewRequestSeq: {},
  agentTabLoaded: { team: false, assignments: false },
  campaignsCache: {
    data: null,
    fetchedAt: 0,
    ttlMs: 30000,
    inFlight: null
  },
  analyticsCache: {
    key: null,
    data: null,
    fetchedAt: 0,
    ttlMs: 15000,
    inFlight: null
  }
};

// ============================================================================
// UTILITIES & API CLIENT
// ============================================================================

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function apiRequest(endpoint, options = {}) {
  try {
    const config = { ...options };
    const isFormData = config.body instanceof FormData;

    if (!isFormData) {
      config.headers = {
        "Content-Type": "application/json",
        ...(options.headers || {})
      };
      if (config.body && typeof config.body === "object") {
        config.body = JSON.stringify(config.body);
      }
    }

    const response = await fetch(endpoint, config);
    const data = await response.json();

    if (!response.ok) {
      const err = new Error(data.message || `Request failed with status ${response.status}`);
      err.payload = data;
      err.status = response.status;
      throw err;
    }

    return data;
  } catch (error) {
    console.error(`API Error on [${endpoint}]:`, error);
    if (!options.suppressToast) {
      showToast(error.message, "error");
    }
    throw error;
  }
}

function showToast(message, type = "success") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateX(100%)";
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}

function statusBadgeClass(status) {
  const s = (status || "").toLowerCase();
  if (s === "subscribed" || s === "completed") return "badge-success";
  if (s === "interested" || s === "prioritized" || s === "assigned") return "badge-med";
  if (s === "follow-up required" || s === "in progress") return "badge-warning";
  if (s === "not interested" || s === "unreachable") return "badge-danger";
  if (s === "new") return "badge-info";
  return "badge-draft";
}

// ============================================================================
// ROLE SWITCHING & WORKSPACE NAVIGATION
// ============================================================================

function switchUserRole(username, role) {
  const userMap = {
    leader: { id: 1, full_name: "Vikram Malhotra", role: "leader", initials: "VM" },
    agent1: { id: 2, full_name: "Rahul Sharma", role: "agent", initials: "RS" },
    agent2: { id: 3, full_name: "Priya Patel", role: "agent", initials: "PP" },
    agent3: { id: 4, full_name: "Amit Verma", role: "agent", initials: "AV" }
  };

  const target = userMap[username] || userMap.leader;
  state.currentUser = {
    id: target.id,
    username: username,
    full_name: target.full_name,
    role: target.role
  };

  document.getElementById("sidebarUserName").textContent = target.full_name;
  document.getElementById("sidebarAvatar").textContent = target.initials;

  const rolePill = document.getElementById("sidebarRolePill");
  const roleLabel = document.getElementById("sidebarRoleLabel");
  const navGroupLeader = document.getElementById("navGroupLeader");
  const navGroupAgent = document.getElementById("navGroupAgent");

  if (target.role === "leader") {
    rolePill.className = "role-pill leader";
    roleLabel.textContent = "Team Leader";
    navGroupLeader.style.display = "block";
    navGroupAgent.style.display = "none";
    document.getElementById("sidebarUserRole").textContent = "Call Center Leader";
    navigateToView("leader-dashboard");
  } else {
    rolePill.className = "role-pill agent";
    roleLabel.textContent = "Calling Agent";
    navGroupLeader.style.display = "none";
    navGroupAgent.style.display = "block";
    document.getElementById("sidebarUserRole").textContent = "Calling Agent Workspace";
    navigateToView("agent-dashboard");
  }

  closeModal("modalSwitchUser");
  showToast(`Switched workspace to ${target.full_name} (${target.role.toUpperCase()})`);
}

function navigateToView(viewId) {
  // Map legacy 'assignments' navigation calls into Agent Management -> Workload Assignments tab
  let resolvedView = viewId;
  if (viewId === "assignments") {
    resolvedView = "agents";
    state.activeAgentTab = "assignments";
  }

  state.activeView = resolvedView;

  document.querySelectorAll(".nav-item").forEach(item => {
    item.classList.toggle("active", item.getAttribute("data-view") === resolvedView);
  });

  document.querySelectorAll(".view-section").forEach(sec => {
    sec.classList.remove("active");
  });

  const targetSec = document.getElementById(`view-${resolvedView}`);
  if (targetSec) {
    targetSec.classList.add("active");
  }

  // Close mobile sidebar if open
  const sidebar = document.getElementById("appSidebar");
  if (sidebar) sidebar.classList.remove("open");

  const titles = {
    "leader-dashboard": "Operations Overview",
    "customers": "Customer Management",
    "campaigns": "Campaign Management",
    "predictions": "Customer Prioritization",
    "agents": "Agent Management & Workload",
    "calls": "Call Activities",
    "followups": "Follow-ups",
    "analytics": "Performance Analytics",
    "agent-dashboard": "Calling Agent Workspace",
    "agent-queue": "My Assigned Calling Queue",
    "agent-history": "My Call Disposition History",
    "agent-followups": "My Scheduled Follow-ups",
    "agent-performance": "My Conversion Metrics"
  };

  document.getElementById("pageTitle").textContent = titles[resolvedView] || "CampaignIQ";

  if (resolvedView === "agents") {
    setAgentManagementTab(state.activeAgentTab || "team", false);
  }

  loadViewData(resolvedView);
}

function setAgentManagementTab(tabName, shouldLoad = true) {
  state.activeAgentTab = tabName;
  document.querySelectorAll("[data-agent-tab]").forEach(btn => {
    btn.classList.toggle("active", btn.getAttribute("data-agent-tab") === tabName);
  });
  const teamPanel = document.getElementById("agentTabTeam");
  const assignPanel = document.getElementById("agentTabAssignments");
  if (teamPanel) teamPanel.classList.toggle("active", tabName === "team");
  if (assignPanel) assignPanel.classList.toggle("active", tabName === "assignments");

  if (shouldLoad) {
    if (tabName === "assignments") {
      if (!state.agentTabLoaded.assignments) loadAssignments();
    } else if (!state.agentTabLoaded.team) {
      loadAgents();
    }
  }
}

function loadViewData(viewId) {
  switch (viewId) {
    case "leader-dashboard":
      loadLeaderDashboard();
      break;
    case "customers":
      loadCustomerPool();
      break;
    case "campaigns":
      loadCampaigns();
      break;
    case "predictions":
      loadPrioritizationView();
      break;
    case "agents":
      if (state.activeAgentTab === "assignments") {
        loadAssignments();
      } else {
        loadAgents();
      }
      break;
    case "calls":
      loadCallLogs();
      break;
    case "followups":
      loadFollowups();
      break;
    case "analytics":
      loadAnalyticsView();
      break;
    case "agent-dashboard":
      loadAgentDashboard();
      break;
    case "agent-queue":
      loadAgentQueueFull();
      break;
    case "agent-history":
      loadAgentCallHistory();
      break;
    case "agent-followups":
      loadAgentFollowups();
      break;
    case "agent-performance":
      loadAgentPerformanceMetrics();
      break;
  }
}

// ============================================================================
// 1. OVERVIEW DASHBOARD & REUSABLE CLIENT CACHE
// ============================================================================

function nextRequestToken(viewKey) {
  state.viewRequestSeq[viewKey] = (state.viewRequestSeq[viewKey] || 0) + 1;
  return state.viewRequestSeq[viewKey];
}

function isLatestRequest(viewKey, token) {
  return state.viewRequestSeq[viewKey] === token;
}

function invalidateDataCaches({ campaigns = true, analytics = true } = {}) {
  if (campaigns) {
    state.campaignsCache.data = null;
    state.campaignsCache.fetchedAt = 0;
  }
  if (analytics) {
    state.analyticsCache.key = null;
    state.analyticsCache.data = null;
    state.analyticsCache.fetchedAt = 0;
  }
  state.agentTabLoaded.team = false;
  state.agentTabLoaded.assignments = false;
}

function applyCampaignDropdowns(campaigns) {
  if (campaigns.length && !campaigns.some(c => c.id === state.activeCampaignId)) {
    const firstActive = campaigns.find(c => c.status === "active") || campaigns[0];
    state.activeCampaignId = firstActive.id;
  }

  const overviewSelect = document.getElementById("overviewCampaignFilter");
  if (overviewSelect) {
    const currentVal = state.overviewCampaignId;
    overviewSelect.innerHTML = `<option value="">All Campaigns (Global)</option>` +
      campaigns.map(c => `<option value="${c.id}" ${String(c.id) === String(currentVal) ? "selected" : ""}>${escapeHtml(c.name)} (${c.status.toUpperCase()})</option>`).join("");
  }

  const prioSelect = document.getElementById("selectPrioritizationCampaign");
  if (prioSelect) {
    prioSelect.innerHTML = campaigns.map(c => `<option value="${c.id}" ${c.id === state.activeCampaignId ? "selected" : ""}>${escapeHtml(c.name)} (${c.total_prioritized} scored)</option>`).join("");
  }

  const custCampFilter = document.getElementById("filterCustCampaign");
  if (custCampFilter) {
    const cur = state.customerFilters.campaign_id || "";
    custCampFilter.innerHTML = `<option value="">All Campaigns</option>` +
      campaigns.map(c => `<option value="${c.id}" ${String(c.id) === String(cur) ? "selected" : ""}>${escapeHtml(c.name)}</option>`).join("");
  }

  const assignCampFilter = document.getElementById("assignmentsCampaignFilter");
  if (assignCampFilter) {
    const cur = state.assignmentsCampaignId || "";
    assignCampFilter.innerHTML = `<option value="">All Campaigns</option>` +
      campaigns.map(c => `<option value="${c.id}" ${String(c.id) === String(cur) ? "selected" : ""}>${escapeHtml(c.name)} (${c.status.toUpperCase()})</option>`).join("");
  }

  const agentQueueCampFilter = document.getElementById("agentQueueCampaignFilter");
  if (agentQueueCampFilter) {
    const cur = state.agentQueueCampaignId || "";
    agentQueueCampFilter.innerHTML = `<option value="">All Campaigns</option>` +
      campaigns.map(c => `<option value="${c.id}" ${String(c.id) === String(cur) ? "selected" : ""}>${escapeHtml(c.name)}</option>`).join("");
  }
}

async function fetchCampaignsCached(force = false, suppressToast = true) {
  const cache = state.campaignsCache;
  const now = Date.now();
  if (!force && cache.data && (now - cache.fetchedAt) < cache.ttlMs) {
    return cache.data;
  }
  if (!force && cache.inFlight) {
    return cache.inFlight;
  }

  const reqPromise = apiRequest("/api/campaigns", { suppressToast })
    .then(data => {
      const campaigns = data.campaigns || [];
      cache.data = campaigns;
      cache.fetchedAt = Date.now();
      return campaigns;
    })
    .finally(() => {
      if (cache.inFlight === reqPromise) {
        cache.inFlight = null;
      }
    });

  cache.inFlight = reqPromise;
  return reqPromise;
}

async function syncCampaignDropdowns(force = false) {
  try {
    const campaigns = await fetchCampaignsCached(force, true);
    applyCampaignDropdowns(campaigns);
    return campaigns;
  } catch (err) {
    return state.campaignsCache.data || [];
  }
}

async function fetchLeaderAnalyticsCached(campaignId = "", force = false) {
  const cache = state.analyticsCache;
  const key = String(campaignId || "");
  const now = Date.now();
  if (!force && cache.data && cache.key === key && (now - cache.fetchedAt) < cache.ttlMs) {
    return cache.data;
  }
  if (!force && cache.inFlight && cache.inFlightKey === key) {
    return cache.inFlight;
  }

  const campQuery = key ? `?campaign_id=${encodeURIComponent(key)}` : "";
  const reqPromise = apiRequest(`/api/analytics/leader-dashboard${campQuery}`)
    .then(data => {
      cache.key = key;
      cache.data = data;
      cache.fetchedAt = Date.now();
      return data;
    })
    .finally(() => {
      if (cache.inFlight === reqPromise) {
        cache.inFlight = null;
        cache.inFlightKey = null;
      }
    });

  cache.inFlight = reqPromise;
  cache.inFlightKey = key;
  return reqPromise;
}

async function loadLeaderDashboard(forceRefresh = false) {
  const token = nextRequestToken("leader-dashboard");
  try {
    const [, data] = await Promise.all([
      syncCampaignDropdowns(forceRefresh),
      fetchLeaderAnalyticsCached(state.overviewCampaignId, forceRefresh)
    ]);
    if (!isLatestRequest("leader-dashboard", token)) return;

    const analytics = data.analytics;
    const kpis = analytics.kpis;
    const custSummary = analytics.customer_summary || {};

    // 6 KPI Cards
    document.getElementById("kpiTotalCustomers").textContent = kpis.total_customers ?? kpis.total_pool;
    document.getElementById("kpiTotalCustomersSub").textContent =
      state.overviewCampaignId ? `In selected campaign (${kpis.total_pool} global pool)` : `${kpis.total_pool} registered in MySQL DB`;

    document.getElementById("kpiActiveCampaigns").textContent = kpis.active_campaigns ?? 0;
    document.getElementById("kpiActiveCampaignsSub").textContent = `Out of ${kpis.total_campaigns ?? 0} total campaigns`;

    const pDist = analytics.priority_distribution || { High: 0, Medium: 0, Low: 0 };
    document.getElementById("kpiHighPriorityLeads").textContent = kpis.total_predictions ?? kpis.customers_scored ?? 0;
    document.getElementById("kpiHighPrioritySub").textContent = `H: ${pDist.High || 0} | M: ${pDist.Medium || 0} | L: ${pDist.Low || 0}`;

    document.getElementById("kpiAssignedCustomers").textContent = kpis.assigned_customers ?? kpis.total_assigned;
    document.getElementById("kpiAssignedSub").textContent = `${kpis.unassigned_customers ?? 0} unassigned | ${kpis.pending_calls} pending`;

    document.getElementById("kpiCallsCompleted").textContent = kpis.calls_completed;
    document.getElementById("kpiCallsSub").textContent = `${kpis.conversion_rate}% conversion (${kpis.successful_subscriptions} subscribed)`;

    document.getElementById("kpiPendingFollowups").textContent = kpis.pending_followups;
    document.getElementById("kpiFollowupsSub").textContent = `${kpis.overdue_followups} overdue callbacks`;

    // Agent Workload Strip on Dashboard
    const workloadStrip = document.getElementById("dashboardAgentWorkloadStrip");
    if (workloadStrip) {
      const agents = analytics.agent_workload || analytics.agent_performance || [];
      workloadStrip.innerHTML = agents.length ? agents.map(a => {
        const cap = a.max_capacity || 50;
        const load = a.active_workload ?? a.pending_queue ?? 0;
        const pct = Math.min(100, Math.round((load / cap) * 100));
        return `
          <div class="workload-card">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.25rem;">
              <strong style="font-size:0.88rem;">${escapeHtml(a.agent_name)}</strong>
              <span class="badge ${a.is_active ? "badge-success" : "badge-draft"}">${a.is_active ? "ACTIVE" : "INACTIVE"}</span>
            </div>
            <div style="font-size:0.78rem; color:var(--color-text-secondary); display:flex; justify-content:space-between;">
              <span>Workload: <strong>${load} / ${cap}</strong></span>
              <span>${a.calls_completed} calls (${a.conversion_rate}% conv)</span>
            </div>
            <div class="workload-bar-track">
              <div class="workload-bar-fill" style="width:${pct}%; background:${pct >= 90 ? "var(--color-danger)" : pct >= 65 ? "var(--color-warning)" : "var(--color-primary)"};"></div>
            </div>
          </div>
        `;
      }).join("") : `<div class="empty-state" style="padding:1rem;">No agents found.</div>`;
    }

    // Customer Summary Card
    document.getElementById("custSummaryTotal").textContent = custSummary.total_customers ?? kpis.total_pool ?? 0;
    document.getElementById("custSummaryPrioritized").textContent = custSummary.prioritized_customers ?? 0;
    document.getElementById("custSummaryAssigned").textContent = custSummary.assigned_customers ?? 0;
    document.getElementById("custSummaryUnassigned").textContent = custSummary.unassigned_customers ?? 0;
    document.getElementById("custSummaryNew7d").textContent = custSummary.new_customers_7d ?? 0;
    const btnOverScore = document.getElementById("btnOverviewScoreAssignUnassigned");
    if (btnOverScore) {
      btnOverScore.style.display = (custSummary.unassigned_customers > 0) ? "inline-flex" : "none";
    }

    // Needs Attention Container
    const needsContainer = document.getElementById("needsAttentionContainer");
    if (analytics.needs_attention && analytics.needs_attention.length > 0) {
      needsContainer.innerHTML = analytics.needs_attention.map(item => `
        <div class="alert-card ${escapeHtml(item.severity)}">
          <div class="alert-body">
            <svg class="alert-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line>
            </svg>
            <div>
              <div class="alert-text-main">${escapeHtml(item.message)}</div>
              <div class="alert-text-sub">${item.due_date ? `Scheduled callback: ${new Date(item.due_date).toLocaleString()}` : "Operational action recommended"}</div>
            </div>
          </div>
          <button class="btn btn-sm btn-outline" onclick="navigateToView('${item.type.includes("followup") ? "followups" : "assignments"}')">
            Review
          </button>
        </div>
      `).join("");
    } else {
      needsContainer.innerHTML = `
        <div class="empty-state" style="padding: 1.5rem;">
          <p>All follow-ups are up to date and high-priority leads are balanced.</p>
        </div>
      `;
    }

    // Charts
    renderCampaignPerformanceChart(analytics.campaign_performance || []);
    renderPriorityDistributionChart(analytics.priority_distribution || { High: 0, Medium: 0, Low: 0 });
    renderAgentPerformanceChart(analytics.agent_performance || []);

    // Recent Call Activities
    renderRecentCallsTable(analytics.recent_calls || []);

    // Recent Campaign Activities
    renderRecentCampaignsTable(analytics.campaign_performance || []);
  } catch (err) {
    console.error("Leader dashboard load error", err);
    const needsContainer = document.getElementById("needsAttentionContainer");
    if (needsContainer && needsContainer.textContent.includes("Loading")) {
      needsContainer.innerHTML = `<div class="empty-state" style="padding: 1.5rem;"><p>Unable to load dashboard telemetry. Click Refresh to retry.</p></div>`;
    }
    const workloadStrip = document.getElementById("dashboardAgentWorkloadStrip");
    if (workloadStrip && workloadStrip.textContent.includes("Loading")) {
      workloadStrip.innerHTML = `<div class="empty-state" style="padding: 1rem;">Unable to load agent workload.</div>`;
    }
    const callsTbody = document.getElementById("recentCallsTbody");
    if (callsTbody && callsTbody.textContent.includes("Loading")) {
      callsTbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--color-text-muted); padding: 1.5rem;">Unable to load recent calls.</td></tr>`;
    }
    const campsTbody = document.getElementById("dashboardCampaignsTbody");
    if (campsTbody && campsTbody.textContent.includes("Loading")) {
      campsTbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--color-text-muted); padding: 1.5rem;">Unable to load campaigns.</td></tr>`;
    }
  }
}

function renderRecentCallsTable(calls) {
  const tbody = document.getElementById("recentCallsTbody");
  if (!tbody) return;
  if (!calls.length) {
    tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--color-text-muted); padding: 1.5rem;">No recent call activities recorded yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = calls.map(c => `
    <tr>
      <td>
        <strong>${escapeHtml(c.customer_name)}</strong>
        <div style="font-size: 0.72rem; color: var(--color-text-muted);">${escapeHtml(c.customer_phone)}</div>
      </td>
      <td style="font-size: 0.82rem;">${escapeHtml(c.agent_name || `Agent #${c.agent_id}`)}</td>
      <td><span class="badge ${statusBadgeClass(c.call_outcome)}">${escapeHtml(c.call_outcome)}</span></td>
      <td style="font-size: 0.76rem; color: var(--color-text-muted);">${c.called_at ? new Date(c.called_at).toLocaleString() : "--"}</td>
    </tr>
  `).join("");
}

function campaignStatusBadgeClass(status) {
  const s = (status || "").toLowerCase();
  if (s === "active") return "badge-success";
  if (s === "paused") return "badge-paused";
  if (s === "completed") return "badge-completed";
  return "badge-draft";
}

function renderRecentCampaignsTable(campaigns) {
  const tbody = document.getElementById("dashboardCampaignsTbody");
  if (!tbody) return;
  if (!campaigns.length) {
    tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--color-text-muted); padding: 1.5rem;">No campaigns found. Click "+ New Campaign" to create one.</td></tr>`;
    return;
  }
  tbody.innerHTML = campaigns.map(c => `
    <tr>
      <td>
        <strong>${escapeHtml(c.name)}</strong>
        <div style="font-size: 0.72rem; color: var(--color-text-muted);">${escapeHtml(c.product || "Term Deposit")} &bull; ${c.predicted_customers ?? c.total_prioritized} predicted</div>
      </td>
      <td>
        <strong>${c.calls_completed} / ${c.target_calls}</strong>
        <div style="font-size: 0.72rem; color: var(--color-text-muted);">${c.conversion_rate ?? 0}% conv (${c.successful_subscriptions ?? 0} sub)</div>
      </td>
      <td><span class="badge ${campaignStatusBadgeClass(c.status)}">${c.status.toUpperCase()}</span></td>
      <td>
        <button class="btn btn-sm btn-outline" onclick="openCampaignPerformanceModal(${c.id})">Stats</button>
      </td>
    </tr>
  `).join("");
}

// ============================================================================
// 2. CUSTOMER MANAGEMENT PAGE
// ============================================================================

async function loadCustomerPool() {
  const token = nextRequestToken("customers");
  const tbody = document.getElementById("customersTableTbody");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading customers from database...</td></tr>`;
  }
  try {
    const page = state.customerPoolPage || 1;
    const pageSize = state.customerPoolPageSize || 10;
    const f = state.customerFilters;

    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize)
    });
    if (f.search) params.set("search", f.search);
    if (f.campaign_id) params.set("campaign_id", f.campaign_id);
    if (f.job) params.set("job", f.job);
    if (f.education) params.set("education", f.education);
    if (f.housing) params.set("housing", f.housing);
    if (f.status) params.set("status", f.status);

    const [, data] = await Promise.all([
      syncCampaignDropdowns(false),
      apiRequest(`/api/customers?${params.toString()}`)
    ]);
    if (!isLatestRequest("customers", token)) return;
    const customers = data.customers || [];

    const totalPoolBadge = document.getElementById("customersTotalPoolBadge");
    if (totalPoolBadge) {
      totalPoolBadge.textContent = `${data.total_pool ?? data.total_count} Total Customers`;
    }

    const pageInfo = document.getElementById("customerPoolPageInfo");
    const btnPrev = document.getElementById("btnCustomerPrev");
    const btnNext = document.getElementById("btnCustomerNext");

    if (pageInfo) {
      pageInfo.textContent = `Page ${data.page} of ${data.total_pages} — Showing ${customers.length} of ${data.total_count} matching customers`;
      if (btnPrev) btnPrev.disabled = data.page <= 1;
      if (btnNext) btnNext.disabled = data.page >= data.total_pages;
    }

    if (!customers.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No customers match your current search or filter criteria.</td></tr>`;
      return;
    }

    tbody.innerHTML = customers.map(c => `
      <tr>
        <td><strong>#${c.id}</strong></td>
        <td>
          <div style="font-weight: 700; color: var(--color-text-primary);">${escapeHtml(c.name)}</div>
          <div style="font-size: 0.74rem; color: var(--color-text-muted);">${escapeHtml(c.education || "unknown")} &bull; ${escapeHtml(c.marital || "unknown")}</div>
        </td>
        <td>
          <div>${c.age} yrs</div>
          <span class="badge ${"badge-draft"}">${escapeHtml(c.job || "unknown")}</span>
        </td>
        <td>
          <div style="font-weight: 500;">${escapeHtml(c.phone)}</div>
          <div style="font-size: 0.73rem; color: var(--color-text-muted);">${escapeHtml(c.contact || "not specified")}</div>
        </td>
        <td>
          ${c.campaign_name ? `<span class="badge badge-info">${escapeHtml(c.campaign_name)}</span>` : `<span class="badge badge-draft">Global Pool</span>`}
          ${c.assigned_agent_name ? `<div style="font-size: 0.72rem; color: var(--color-text-muted); margin-top: 0.2rem;">Agent: ${escapeHtml(c.assigned_agent_name)}</div>` : ""}
        </td>
        <td>
          <span class="badge ${c.housing === "yes" ? "badge-med" : "badge-draft"}" title="Housing Loan">H: ${escapeHtml((c.housing || "no").toUpperCase())}</span>
          <span class="badge ${c.loan === "yes" ? "badge-danger" : "badge-draft"}" title="Personal Loan">P: ${escapeHtml((c.loan || "no").toUpperCase())}</span>
        </td>
        <td>
          <span class="badge ${statusBadgeClass(c.customer_status)}">${escapeHtml(c.customer_status || "New")}</span>
          ${c.latest_priority ? `<div style="font-size: 0.72rem; margin-top: 0.2rem;"><span class="badge ${c.latest_priority === "High" ? "badge-high" : c.latest_priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(c.latest_priority)} (${c.latest_probability}%)</span></div>` : ""}
        </td>
        <td style="text-align: right; white-space: nowrap;">
          <button class="btn btn-icon-sm btn-outline" onclick="openCustomerDetailModal(${c.id})" title="View Customer Details">View</button>
          <button class="btn btn-icon-sm btn-outline" onclick="openEditCustomerModal(${c.id})" title="Edit Customer">Edit</button>
          <button class="btn btn-icon-sm btn-danger-outline" onclick="openDeleteCustomerModal(${c.id}, '${escapeHtml(c.name).replace(/'/g, "\\'")}', '${escapeHtml(c.phone).replace(/'/g, "\\'")}')" title="Delete Customer">Delete</button>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load customers.</td></tr>`;
    }
  }
}

function clearCustomerFormErrors() {
  const alertBox = document.getElementById("custFormAlert");
  if (alertBox) {
    alertBox.style.display = "none";
    alertBox.textContent = "";
  }
  document.querySelectorAll("#modalCustomerForm .field-error").forEach(el => {
    el.textContent = "";
  });
  document.querySelectorAll("#modalCustomerForm .form-control").forEach(el => {
    el.classList.remove("is-invalid");
  });
}

function setFieldError(inputId, errorId, message) {
  const inp = document.getElementById(inputId);
  const err = document.getElementById(errorId);
  if (inp) inp.classList.add("is-invalid");
  if (err) err.textContent = message;
}

async function populateActiveCampaignSelect(selectId) {
  const select = document.getElementById(selectId);
  if (!select) return [];
  try {
    const data = await apiRequest("/api/campaigns?status=active", { suppressToast: true });
    const activeCamps = data.campaigns || [];
    if (!activeCamps.length) {
      select.innerHTML = `<option value="">No active campaigns available (create & activate one first)</option>`;
      return [];
    }
    select.innerHTML = activeCamps.map(c =>
      `<option value="${c.id}" ${c.id === state.activeCampaignId ? "selected" : ""}>${escapeHtml(c.name)} (${escapeHtml(c.product || "Term Deposit")})</option>`
    ).join("");
    return activeCamps;
  } catch (err) {
    select.innerHTML = `<option value="">Unable to load active campaigns</option>`;
    return [];
  }
}

async function openAddCustomerModal() {
  clearCustomerFormErrors();
  document.getElementById("customerModalTitle").textContent = "Add New Customer";
  document.getElementById("btnSubmitCustomerForm").textContent = "Save, Score & Assign";
  document.getElementById("custFormId").value = "";
  document.getElementById("customerFormElement").reset();
  document.getElementById("custDefault").value = "no";
  document.getElementById("custHousing").value = "no";
  document.getElementById("custLoan").value = "no";
  document.getElementById("custCampaign").value = "1";
  document.getElementById("custPdays").value = "999";
  document.getElementById("custPrevious").value = "0";
  document.getElementById("custPoutcome").value = "nonexistent";
  document.getElementById("custCampaignSelectGroup").style.display = "block";
  const activeCamps = await populateActiveCampaignSelect("custCampaignId");
  const alertBox = document.getElementById("custFormAlert");
  if (!activeCamps.length && alertBox) {
    alertBox.style.display = "block";
    alertBox.textContent = "No active campaigns found. Please create or activate a campaign before adding customers.";
  }
  openModal("modalCustomerForm");
}

async function openEditCustomerModal(customerId) {
  clearCustomerFormErrors();
  try {
    const res = await apiRequest(`/api/customers/${customerId}`);
    const c = res.customer;
    document.getElementById("customerModalTitle").textContent = `Edit Customer #${c.id}`;
    document.getElementById("btnSubmitCustomerForm").textContent = "Update Customer";
    document.getElementById("custFormId").value = c.id;
    document.getElementById("custCampaignSelectGroup").style.display = "none";
    document.getElementById("custName").value = c.name || "";
    document.getElementById("custPhone").value = c.phone || "";
    document.getElementById("custAge").value = c.age ?? "";
    document.getElementById("custJob").value = c.job || "";
    document.getElementById("custMarital").value = c.marital || "";
    document.getElementById("custEducation").value = c.education || "";
    document.getElementById("custDefault").value = c.default || "no";
    document.getElementById("custHousing").value = c.housing || "no";
    document.getElementById("custLoan").value = c.loan || "no";
    document.getElementById("custContact").value = c.contact || "";
    document.getElementById("custMonth").value = c.month || "";
    document.getElementById("custDayOfWeek").value = c.day_of_week || "";
    document.getElementById("custCampaign").value = c.campaign ?? "";
    document.getElementById("custPdays").value = c.pdays ?? "";
    document.getElementById("custPrevious").value = c.previous ?? "";
    document.getElementById("custPoutcome").value = c.poutcome || "nonexistent";
    document.getElementById("custEmpVarRate").value = c.emp_var_rate ?? "";
    document.getElementById("custConsPriceIdx").value = c.cons_price_idx ?? "";
    document.getElementById("custConsConfIdx").value = c.cons_conf_idx ?? "";
    document.getElementById("custEuribor3m").value = c.euribor3m ?? "";
    document.getElementById("custNrEmployed").value = c.nr_employed ?? "";

    openModal("modalCustomerForm");
  } catch (err) {
    // Handled in apiRequest
  }
}

function collectAndValidateCustomerForm() {
  clearCustomerFormErrors();
  let valid = true;

  const name = document.getElementById("custName").value.trim();
  const phone = document.getElementById("custPhone").value.trim();
  const ageRaw = document.getElementById("custAge").value.trim();
  const job = document.getElementById("custJob").value;
  const marital = document.getElementById("custMarital").value;
  const education = document.getElementById("custEducation").value;
  const defVal = document.getElementById("custDefault").value;
  const housing = document.getElementById("custHousing").value;
  const loan = document.getElementById("custLoan").value;

  if (!name || name.length < 2) {
    setFieldError("custName", "errCustName", "Name must be at least 2 characters.");
    valid = false;
  }
  const phoneDigits = phone.replace(/\D/g, "");
  if (!phone || phoneDigits.length < 7 || phoneDigits.length > 15) {
    setFieldError("custPhone", "errCustPhone", "Enter a valid phone (7-15 digits).");
    valid = false;
  }
  const age = Number(ageRaw);
  if (!ageRaw || !Number.isInteger(age) || age < 17 || age > 100) {
    setFieldError("custAge", "errCustAge", "Age must be an integer between 17 and 100.");
    valid = false;
  }
  if (!job) {
    setFieldError("custJob", "errCustJob", "Please select a job.");
    valid = false;
  }
  if (!marital) {
    setFieldError("custMarital", "errCustMarital", "Please select marital status.");
    valid = false;
  }
  if (!education) {
    setFieldError("custEducation", "errCustEducation", "Please select education.");
    valid = false;
  }

  const optInt = (id, errId, min, max) => {
    const val = document.getElementById(id).value.trim();
    if (val === "") return null;
    const n = Number(val);
    if (!Number.isInteger(n) || n < min || n > max) {
      setFieldError(id, errId, `Must be an integer (${min}-${max}).`);
      valid = false;
      return null;
    }
    return n;
  };

  const optFloat = (id, errId, min, max) => {
    const val = document.getElementById(id).value.trim();
    if (val === "") return null;
    const n = Number(val);
    if (Number.isNaN(n) || n < min || n > max) {
      setFieldError(id, errId, `Must be between ${min} and ${max}.`);
      valid = false;
      return null;
    }
    return n;
  };

  const campaign = optInt("custCampaign", "errCustCampaign", 1, 100);
  const pdays = optInt("custPdays", "errCustPdays", 0, 999);
  const previous = optInt("custPrevious", "errCustPrevious", 0, 100);
  const emp_var_rate = optFloat("custEmpVarRate", "errCustEmpVarRate", -10, 10);
  const cons_price_idx = optFloat("custConsPriceIdx", "errCustConsPriceIdx", 80, 110);
  const cons_conf_idx = optFloat("custConsConfIdx", "errCustConsConfIdx", -60, 0);
  const euribor3m = optFloat("custEuribor3m", "errCustEuribor3m", 0, 15);
  const nr_employed = optFloat("custNrEmployed", "errCustNrEmployed", 4000, 6000);

  const isEdit = Boolean(document.getElementById("custFormId").value);
  let campaign_id = null;
  if (!isEdit) {
    const campVal = document.getElementById("custCampaignId").value;
    if (!campVal) {
      setFieldError("custCampaignId", "errCustCampaignId", "Please select an active campaign.");
      valid = false;
    } else {
      campaign_id = parseInt(campVal, 10);
    }
  }

  if (!valid) return null;

  return {
    ...(campaign_id ? { campaign_id } : {}),
    name,
    phone,
    age,
    job,
    marital,
    education,
    default: defVal,
    housing,
    loan,
    contact: document.getElementById("custContact").value || null,
    month: document.getElementById("custMonth").value || null,
    day_of_week: document.getElementById("custDayOfWeek").value || null,
    campaign,
    pdays,
    previous,
    poutcome: document.getElementById("custPoutcome").value || "nonexistent",
    emp_var_rate,
    cons_price_idx,
    cons_conf_idx,
    euribor3m,
    nr_employed
  };
}

async function submitCustomerForm(e) {
  e.preventDefault();
  const payload = collectAndValidateCustomerForm();
  if (!payload) return;

  const custId = document.getElementById("custFormId").value;
  const submitBtn = document.getElementById("btnSubmitCustomerForm");
  const originalText = submitBtn.textContent;
  submitBtn.disabled = true;
  submitBtn.innerHTML = `<span class="spinner-inline"></span> ${custId ? "Updating..." : "Scoring & Assigning..."}`;

  try {
    const isEdit = Boolean(custId);
    const url = isEdit ? `/api/customers/${custId}` : "/api/customers";
    const method = isEdit ? "PUT" : "POST";

    const res = await apiRequest(url, {
      method,
      body: payload,
      suppressToast: true
    });

    if (!isEdit && payload.campaign_id) {
      state.activeCampaignId = payload.campaign_id;
    }
    invalidateDataCaches();
    showToast(res.message || (isEdit ? "Customer updated!" : "Customer added, scored, and assigned!"));
    closeModal("modalCustomerForm");
    loadCustomerPool();
  } catch (err) {
    const alertBox = document.getElementById("custFormAlert");
    if (alertBox) {
      alertBox.style.display = "block";
      alertBox.textContent = err.message;
    }
    if (err.payload && err.payload.errors) {
      const map = {
        campaign_id: ["custCampaignId", "errCustCampaignId"],
        name: ["custName", "errCustName"],
        phone: ["custPhone", "errCustPhone"],
        age: ["custAge", "errCustAge"],
        job: ["custJob", "errCustJob"],
        marital: ["custMarital", "errCustMarital"],
        education: ["custEducation", "errCustEducation"]
      };
      Object.entries(err.payload.errors).forEach(([k, msg]) => {
        if (map[k]) setFieldError(map[k][0], map[k][1], msg);
      });
    }
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = originalText;
  }
}

async function scoreAndAssignUnassignedAction(campaignId = null) {
  try {
    const campId = campaignId || state.overviewCampaignId || state.customerFilters.campaign_id || null;
    showToast("Passing unassigned customers through XGBoost ML & balancing agents...", "info");
    const res = await apiRequest("/api/customers/score-and-assign-unassigned", {
      method: "POST",
      body: campId ? { campaign_id: parseInt(campId, 10) } : {}
    });
    invalidateDataCaches();
    showToast(res.message || "Unassigned customers scored and assigned!");
    loadViewData(state.activeView);
  } catch (err) {}
}

async function openCustomerDetailModal(customerId) {
  try {
    const res = await apiRequest(`/api/customers/${customerId}`);
    const c = res.customer;
    state.viewingCustomerId = c.id;

    document.getElementById("detailCustName").textContent = `${c.name} (ID #${c.id})`;
    document.getElementById("detailCustSub").textContent = `Phone: ${c.phone} | Campaign: ${c.campaign_name || "Global Pool"} | Status: ${c.customer_status || "New"}`;

    const predsHtml = (c.predictions && c.predictions.length)
      ? c.predictions.map(p => `
        <div style="display:flex; justify-content:space-between; padding:0.45rem 0; border-bottom:1px solid var(--color-border-subtle); font-size:0.83rem;">
          <span><strong>${escapeHtml(p.campaign_name || `Campaign #${p.campaign_id}`)}</strong> &bull; ${escapeHtml(p.model_used)} (${escapeHtml(p.scenario)})</span>
          <span><strong>${p.subscription_percentage}%</strong> <span class="badge ${p.priority === "High" ? "badge-high" : p.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(p.priority)}</span></span>
        </div>
      `).join("")
      : `<div style="font-size:0.82rem; color:var(--color-text-muted);">No ML campaign predictions recorded yet.</div>`;

    const callsHtml = (c.recent_calls && c.recent_calls.length)
      ? c.recent_calls.map(l => `
        <div style="display:flex; justify-content:space-between; padding:0.45rem 0; border-bottom:1px solid var(--color-border-subtle); font-size:0.82rem;">
          <span><span class="badge ${statusBadgeClass(l.call_outcome)}">${escapeHtml(l.call_outcome)}</span> by ${escapeHtml(l.agent_name || `Agent #${l.agent_id}`)} ${l.campaign_name ? `(${escapeHtml(l.campaign_name)})` : ""}</span>
          <span style="color:var(--color-text-muted);">${l.called_at ? new Date(l.called_at).toLocaleString() : "--"}</span>
        </div>
      `).join("")
      : `<div style="font-size:0.82rem; color:var(--color-text-muted);">No call logs recorded yet.</div>`;

    document.getElementById("customerDetailBody").innerHTML = `
      <div class="summary-metrics-grid" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
        <div class="summary-metric-tile"><div class="summary-metric-label">Age & Marital</div><div style="font-weight:700; margin-top:0.2rem;">${c.age} yrs &bull; ${escapeHtml(c.marital)}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Job & Education</div><div style="font-weight:700; margin-top:0.2rem;">${escapeHtml(c.job)} &bull; ${escapeHtml(c.education)}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Loans & Default</div><div style="font-weight:700; margin-top:0.2rem;">Default: ${escapeHtml(c.default)} | H: ${escapeHtml(c.housing)} | P: ${escapeHtml(c.loan)}</div></div>
      </div>
      <div style="background:var(--color-background); border-radius:var(--radius-md); padding:0.85rem 1rem; margin-bottom:1rem; font-size:0.82rem;">
        <strong>Campaign & Macro Features:</strong>
        Contact: ${escapeHtml(c.contact || "N/A")} | Month: ${escapeHtml(c.month || "N/A")} | Day: ${escapeHtml(c.day_of_week || "N/A")} |
        Campaign: ${c.campaign ?? "N/A"} | Pdays: ${c.pdays ?? "N/A"} | Previous: ${c.previous ?? "N/A"} | Poutcome: ${escapeHtml(c.poutcome || "N/A")}
      </div>
      <div class="form-section-heading">ML Propensity History</div>
      <div style="margin-bottom:1rem;">${predsHtml}</div>
      <div class="form-section-heading">Recent Call Logs</div>
      <div>${callsHtml}</div>
    `;

    openModal("modalCustomerDetail");
  } catch (err) {
    // Handled in apiRequest
  }
}

function openDeleteCustomerModal(customerId, name, phone) {
  document.getElementById("deleteCustId").value = customerId;
  document.getElementById("deleteCustName").textContent = name;
  document.getElementById("deleteCustPhone").textContent = phone;
  openModal("modalDeleteCustomer");
}

async function confirmDeleteCustomer() {
  const custId = document.getElementById("deleteCustId").value;
  if (!custId) return;

  const btn = document.getElementById("btnConfirmDeleteCustomer");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner-inline"></span> Deleting...`;

  try {
    const res = await apiRequest(`/api/customers/${custId}`, { method: "DELETE" });
    invalidateDataCaches();
    showToast(res.message || "Customer deleted.");
    closeModal("modalDeleteCustomer");
    loadCustomerPool();
  } catch (err) {
    // Error toast shown by apiRequest (e.g., 409 if historical call logs exist)
  } finally {
    btn.disabled = false;
    btn.textContent = "Delete Customer";
  }
}

// ============================================================================
// CSV BULK IMPORT CONTROLLER
// ============================================================================

async function openImportCsvModal() {
  state.selectedCsvFile = null;
  state.lastImportId = null;
  const input = document.getElementById("csvFileInput");
  if (input) input.value = "";
  document.getElementById("csvSelectedFileName").textContent = "Click to select a .csv file or drag & drop here";
  document.getElementById("btnUploadCsvSubmit").disabled = true;
  document.getElementById("csvImportReportContainer").style.display = "none";
  document.getElementById("impRejectedSection").style.display = "none";
  const prog = document.getElementById("csvImportProgress");
  if (prog) prog.classList.remove("active");
  const agBreak = document.getElementById("impAgentBreakdown");
  if (agBreak) agBreak.style.display = "none";
  await populateActiveCampaignSelect("csvImportCampaignId");
  openModal("modalImportCsv");
}

function handleCsvFileSelected(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".csv")) {
    showToast("Please select a valid .csv file.", "error");
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    showToast("File exceeds 5 MB limit.", "error");
    return;
  }
  state.selectedCsvFile = file;
  document.getElementById("csvSelectedFileName").textContent = `Selected: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
  document.getElementById("btnUploadCsvSubmit").disabled = false;
}

async function submitCsvImport() {
  const campaignId = document.getElementById("csvImportCampaignId").value;
  if (!campaignId) {
    showToast("Please select an active campaign before uploading CSV.", "error");
    return;
  }
  if (!state.selectedCsvFile) {
    showToast("Please choose a CSV file first.", "error");
    return;
  }

  const btn = document.getElementById("btnUploadCsvSubmit");
  const prog = document.getElementById("csvImportProgress");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner-inline"></span> Processing...`;
  if (prog) prog.classList.add("active");

  try {
    const formData = new FormData();
    formData.append("file", state.selectedCsvFile);
    formData.append("campaign_id", campaignId);

    const res = await apiRequest("/api/customers/import", {
      method: "POST",
      body: formData
    });

    const report = res.import_report;
    state.lastImportId = report.import_id;
    state.activeCampaignId = parseInt(campaignId, 10);

    document.getElementById("impTotalRows").textContent = report.total_rows;
    document.getElementById("impSuccessCount").textContent = report.imported_count;
    document.getElementById("impDupCount").textContent = report.duplicates_skipped;
    document.getElementById("impInvalidCount").textContent = report.invalid_rows_count;
    document.getElementById("impPredictedCount").textContent = report.predicted_count ?? 0;
    document.getElementById("impFailedPredCount").textContent = report.failed_predictions ?? 0;

    const assignSummary = report.assignment_summary || {};
    document.getElementById("impAssignedCount").textContent = assignSummary.total_assignments_created ?? 0;
    document.getElementById("impAwaitingCount").textContent = assignSummary.awaiting_assignment ?? 0;

    const agBreak = document.getElementById("impAgentBreakdown");
    if (agBreak) {
      const pBreak = report.priority_breakdown || {};
      const agList = assignSummary.agent_summary || [];
      let html = `<div style="margin-bottom:0.35rem;"><strong>Campaign:</strong> ${escapeHtml(report.campaign_name || "")} &bull; <strong>Priorities:</strong> <span class="badge badge-high">${pBreak.High || 0} High</span> <span class="badge badge-med">${pBreak.Medium || 0} Med</span> <span class="badge badge-low">${pBreak.Low || 0} Low</span></div>`;
      if (agList.length) {
        html += `<div><strong>Balanced Agent Allocation:</strong> ${agList.map(a => `${escapeHtml(a.agent_name)}: +${a.assigned_in_this_run} (Load ${a.active_workload}/${a.max_capacity})`).join(" &bull; ")}</div>`;
      } else if (assignSummary.note) {
        html += `<div style="color:var(--color-warning);">${escapeHtml(assignSummary.note)}</div>`;
      }
      agBreak.innerHTML = html;
      agBreak.style.display = "block";
    }

    document.getElementById("csvImportReportContainer").style.display = "block";

    const rejected = report.rejected_rows || [];
    const rejSection = document.getElementById("impRejectedSection");
    const rejTbody = document.getElementById("impRejectedTbody");

    if (rejected.length > 0) {
      rejSection.style.display = "block";
      rejTbody.innerHTML = rejected.slice(0, 50).map(r => `
        <tr>
          <td>Row ${r.row_number}</td>
          <td><span class="badge ${r.type === "duplicate" ? "badge-warning" : "badge-danger"}">${escapeHtml(r.type.toUpperCase())}</span></td>
          <td>${escapeHtml((r.raw_data && (r.raw_data.name || r.raw_data.phone)) || "--")}</td>
          <td style="font-size: 0.78rem; color: var(--color-text-secondary);">${escapeHtml(r.reason)}</td>
        </tr>
      `).join("");
    } else {
      rejSection.style.display = "none";
    }

    showToast(res.message || "CSV import, prediction & assignment completed!");
    if (report.imported_count > 0) {
      invalidateDataCaches();
      loadCustomerPool();
    }
  } catch (err) {
    // Error toast shown in apiRequest
  } finally {
    if (prog) prog.classList.remove("active");
    btn.disabled = false;
    btn.textContent = "Upload & Import CSV";
  }
}

// ============================================================================
// 3. CAMPAIGNS, PRIORITIZATION, AGENTS, ASSIGNMENTS, CALLS, FOLLOWUPS, ANALYTICS
// ============================================================================

function openNewCampaignModal() {
  document.getElementById("campaignModalTitle").textContent = "Create Telemarketing Campaign";
  document.getElementById("btnSubmitNewCampaign").textContent = "Create Campaign";
  document.getElementById("editCampId").value = "";
  document.getElementById("newCampName").value = "";
  document.getElementById("newCampProduct").value = "Term Deposit";
  document.getElementById("newCampDescription").value = "";
  document.getElementById("newCampStartDate").value = "";
  document.getElementById("newCampEndDate").value = "";
  document.getElementById("newCampTarget").value = "50";
  document.getElementById("newCampStatus").value = "active";
  document.getElementById("groupCampInitialStatus").style.display = "block";
  openModal("modalNewCampaign");
}

async function openEditCampaignModal(campaignId) {
  try {
    const res = await apiRequest(`/api/campaigns/${campaignId}`);
    const c = res.campaign;
    document.getElementById("campaignModalTitle").textContent = `Edit Campaign #${c.id}`;
    document.getElementById("btnSubmitNewCampaign").textContent = "Update Campaign";
    document.getElementById("editCampId").value = c.id;
    document.getElementById("newCampName").value = c.name || "";
    document.getElementById("newCampProduct").value = c.product || "Term Deposit";
    document.getElementById("newCampDescription").value = c.description || "";
    document.getElementById("newCampStartDate").value = c.start_date || "";
    document.getElementById("newCampEndDate").value = c.end_date || "";
    document.getElementById("newCampTarget").value = c.target_calls || 50;
    document.getElementById("groupCampInitialStatus").style.display = "none";
    openModal("modalNewCampaign");
  } catch (err) {}
}

async function changeCampaignStatus(campaignId, newStatus) {
  try {
    const res = await apiRequest(`/api/campaigns/${campaignId}/status`, {
      method: "POST",
      body: { status: newStatus }
    });
    invalidateDataCaches();
    showToast(res.message || `Campaign updated to ${newStatus.toUpperCase()}.`);
    await syncCampaignDropdowns(true);
    loadViewData(state.activeView);
  } catch (err) {}
}

async function openCampaignPerformanceModal(campaignId) {
  try {
    const res = await apiRequest(`/api/campaigns/${campaignId}/performance`);
    const p = res.performance;
    const agents = res.agent_breakdown || [];

    document.getElementById("perfCampTitle").textContent = `${p.name} — Performance`;
    document.getElementById("perfCampSub").textContent =
      `Product: ${p.product || "Term Deposit"} | Status: ${(p.status || "").toUpperCase()} | Schedule: ${p.start_date || "--"} to ${p.end_date || "--"}`;

    const agentRows = agents.length ? agents.map(a => `
      <tr>
        <td><strong>${escapeHtml(a.agent_name)}</strong></td>
        <td>${a.assigned_customers}</td>
        <td>${a.pending_calls}</td>
        <td>${a.completed_calls}</td>
        <td>${a.successful_subscriptions}</td>
        <td><strong>${a.conversion_rate}%</strong></td>
      </tr>
    `).join("") : `<tr><td colspan="6" style="text-align:center; color:var(--color-text-muted);">No agent activity recorded in this campaign yet.</td></tr>`;

    document.getElementById("campaignPerformanceBody").innerHTML = `
      <div class="summary-metrics-grid" style="grid-template-columns: repeat(5, minmax(0, 1fr));">
        <div class="summary-metric-tile"><div class="summary-metric-label">Total Customers</div><div class="summary-metric-value">${p.total_customers}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Predicted</div><div class="summary-metric-value">${p.predicted_customers}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">High Priority</div><div class="summary-metric-value" style="color:var(--priority-high-text);">${p.high_priority_count}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Medium Priority</div><div class="summary-metric-value" style="color:var(--priority-med-text);">${p.medium_priority_count}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Low Priority</div><div class="summary-metric-value">${p.low_priority_count}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Assigned</div><div class="summary-metric-value">${p.assigned_customers}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Pending Calls</div><div class="summary-metric-value">${p.pending_calls}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Completed Calls</div><div class="summary-metric-value">${p.completed_calls}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Subscriptions</div><div class="summary-metric-value" style="color:var(--color-success);">${p.successful_subscriptions}</div></div>
        <div class="summary-metric-tile"><div class="summary-metric-label">Conversion Rate</div><div class="summary-metric-value" style="color:var(--color-primary);">${p.conversion_rate}%</div></div>
      </div>
      <div class="form-section-heading">Agent Performance in Campaign</div>
      <div class="table-container">
        <table class="data-table">
          <thead>
            <tr><th>Agent</th><th>Assigned</th><th>Pending</th><th>Completed</th><th>Subscribed</th><th>Conversion</th></tr>
          </thead>
          <tbody>${agentRows}</tbody>
        </table>
      </div>
    `;
    openModal("modalCampaignPerformance");
  } catch (err) {}
}

async function loadCampaigns() {
  const token = nextRequestToken("campaigns");
  const tbody = document.getElementById("allCampaignsTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading campaigns...</td></tr>`;
  }
  try {
    const campaigns = await fetchCampaignsCached(false, false);
    if (!isLatestRequest("campaigns", token)) return;
    applyCampaignDropdowns(campaigns);

    if (!campaigns.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No campaigns found. Create your first campaign above.</td></tr>`;
      return;
    }

    tbody.innerHTML = campaigns.map(c => {
      const s = (c.status || "").toLowerCase();
      let lifecycleBtns = "";
      if (s === "created" || s === "draft" || s === "paused") {
        lifecycleBtns += `<button class="btn btn-sm btn-primary" onclick="changeCampaignStatus(${c.id}, 'active')">Activate</button> `;
      }
      if (s === "active") {
        lifecycleBtns += `<button class="btn btn-sm btn-outline" onclick="changeCampaignStatus(${c.id}, 'paused')">Pause</button> `;
      }
      if (s === "active" || s === "paused" || s === "created" || s === "draft") {
        lifecycleBtns += `<button class="btn btn-sm btn-outline" onclick="changeCampaignStatus(${c.id}, 'completed')">Complete</button> `;
      }

      return `
      <tr>
        <td><strong>#${c.id}</strong></td>
        <td>
          <div style="font-weight: 700; color: var(--color-text-primary);">${escapeHtml(c.name)}</div>
          <div style="font-size: 0.74rem; color: var(--color-primary); font-weight: 600;">${escapeHtml(c.product || "Term Deposit")}</div>
          <div style="font-size: 0.73rem; color: var(--color-text-secondary);">${escapeHtml(c.description || "Banking marketing campaign")}</div>
        </td>
        <td style="font-size: 0.78rem; color: var(--color-text-secondary); white-space: nowrap;">
          ${c.start_date ? escapeHtml(c.start_date) : "--"}<br>to ${c.end_date ? escapeHtml(c.end_date) : "--"}
        </td>
        <td><span class="badge ${campaignStatusBadgeClass(c.status)}">${c.status.toUpperCase()}</span></td>
        <td>
          <div><strong>${c.total_customers ?? c.total_prioritized}</strong> customers</div>
          <div style="font-size: 0.73rem; color: var(--color-text-muted);">${c.predicted_customers ?? c.total_prioritized} predicted &bull; ${c.assigned_customers ?? 0} assigned</div>
        </td>
        <td>
          <span class="badge badge-high">${c.high_priority_count} H</span>
          <span class="badge badge-med">${c.medium_priority_count} M</span>
          <span class="badge badge-low">${c.low_priority_count} L</span>
        </td>
        <td>
          <div style="font-weight: 700;">${c.completed_calls ?? c.calls_completed ?? 0} / ${c.target_calls} calls</div>
          <div style="font-size: 0.72rem; color: var(--color-text-secondary);">${c.conversion_rate ?? 0}% conv (${c.successful_subscriptions ?? 0} sub)</div>
        </td>
        <td style="white-space: nowrap;">
          ${lifecycleBtns}
          <button class="btn btn-sm btn-outline" onclick="openEditCampaignModal(${c.id})">Edit</button>
          <button class="btn btn-sm btn-outline" onclick="openCampaignPerformanceModal(${c.id})">Stats</button>
          <button class="btn btn-sm btn-outline" onclick="viewCampaignPredictions(${c.id})">Queue</button>
        </td>
      </tr>
      `;
    }).join("");
  } catch (err) {
    console.error("Error loading campaigns", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load campaigns.</td></tr>`;
    }
  }
}

async function launchCampaignAction(campaignId) {
  try {
    showToast("Scoring customer pool via XGBoost ML models...", "info");
    const res = await apiRequest(`/api/campaigns/${campaignId}/launch`, { method: "POST" });
    invalidateDataCaches();
    showToast(`Campaign scored! Prioritized ${res.data.total_customers_scored} customers.`);
    state.activeCampaignId = campaignId;
    if (state.activeView === "campaigns") loadCampaigns();
    if (state.activeView === "leader-dashboard") loadLeaderDashboard();
  } catch (err) {
    // Handled in apiRequest
  }
}

function viewCampaignPredictions(campaignId) {
  state.activeCampaignId = campaignId;
  state.predictionsPage = 1;
  navigateToView("predictions");
}

async function loadPrioritizationView() {
  if (state.campaignsCache.data) {
    await Promise.all([syncCampaignDropdowns(false), loadPredictions()]);
  } else {
    await syncCampaignDropdowns(false);
    await loadPredictions();
  }
}

async function loadPredictions() {
  const token = nextRequestToken("predictions");
  const tbody = document.getElementById("prioritizedCustomersTbody");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading prioritized queue...</td></tr>`;
  }
  try {
    const priority = document.getElementById("selectPriorityFilter").value;
    const page = state.predictionsPage || 1;
    const pageSize = state.predictionsPageSize || 10;

    let url = `/api/campaigns/${state.activeCampaignId || 1}/prioritized-customers?page=${page}&page_size=${pageSize}`;
    if (priority) url += `&priority=${encodeURIComponent(priority)}`;

    const data = await apiRequest(url);
    if (!isLatestRequest("predictions", token)) return;
    const customers = data.customers || [];
    const tbody = document.getElementById("prioritizedCustomersTbody");
    const pageInfo = document.getElementById("predictionsPageInfo");
    const btnPrev = document.getElementById("btnPredictionsPrev");
    const btnNext = document.getElementById("btnPredictionsNext");

    if (pageInfo) {
      const totalCount = data.total_count !== undefined ? data.total_count : customers.length;
      const totalPages = data.total_pages || 1;
      pageInfo.textContent = `Showing page ${data.page || 1} of ${totalPages} (${totalCount} prioritized leads)`;
      if (btnPrev) btnPrev.disabled = (data.page || 1) <= 1;
      if (btnNext) btnNext.disabled = (data.page || 1) >= totalPages;
    }

    if (!customers.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No prioritized customers found for this campaign. Launch or re-score the campaign to score customers.</td></tr>`;
      return;
    }

    tbody.innerHTML = customers.map(c => `
      <tr>
        <td><strong>#${c.rank}</strong></td>
        <td>
          <div style="font-weight: 700;">${escapeHtml(c.customer_name)}</div>
          <div style="font-size: 0.75rem; color: var(--color-text-muted);">ID: ${c.customer_id} ${c.campaign_name ? `&bull; ${escapeHtml(c.campaign_name)}` : ""}</div>
        </td>
        <td>${c.customer_age} yrs, ${escapeHtml(c.customer_job)}</td>
        <td>${escapeHtml(c.customer_phone)}</td>
        <td>
          <div style="display: flex; align-items: center; gap: 0.6rem;">
            <div style="flex: 1; height: 7px; background: var(--color-border); border-radius: 4px; overflow: hidden; width: 80px;">
              <div style="width: ${c.subscription_percentage}%; height: 100%; background: ${c.priority === "High" ? "var(--color-danger)" : c.priority === "Medium" ? "var(--color-warning)" : "var(--color-secondary)"};"></div>
            </div>
            <strong>${c.subscription_percentage}%</strong>
          </div>
        </td>
        <td>
          <span class="badge ${c.priority === "High" ? "badge-high" : c.priority === "Medium" ? "badge-med" : "badge-low"}">
            ${escapeHtml(c.priority)}
          </span>
        </td>
        <td>
          ${c.assigned_agent_name ? `<span class="badge badge-info">${escapeHtml(c.assigned_agent_name)}</span>` : `<span class="badge badge-draft">Awaiting</span>`}
        </td>
        <td style="font-size: 0.8rem;">
          <div>${escapeHtml(c.model_used)}</div>
          <div style="font-size: 0.73rem; color: var(--color-text-muted);">${escapeHtml(c.scenario)}</div>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Predictions load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load prioritized customers.</td></tr>`;
    }
  }
}

async function loadAssignments() {
  const token = nextRequestToken("assignments");
  const tbody = document.getElementById("assignmentsListTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading assignments...</td></tr>`;
  }
  try {
    const campParam = state.assignmentsCampaignId ? `?campaign_id=${state.assignmentsCampaignId}` : "";
    const [, data] = await Promise.all([
      syncCampaignDropdowns(false),
      apiRequest(`/api/assignments${campParam}`)
    ]);
    if (!isLatestRequest("assignments", token)) return;
    state.agentTabLoaded.assignments = true;
    const assignments = data.assignments || [];
    const summary = data.summary || {};
    const workloads = data.agent_workload || [];

    document.getElementById("kpiAssignmentsTotal").textContent = summary.total_assigned ?? assignments.length;
    document.getElementById("kpiAssignmentsPending").textContent = summary.pending ?? assignments.filter(a => a.status === "pending").length;
    document.getElementById("kpiAssignmentsCompleted").textContent = summary.completed ?? assignments.filter(a => a.status === "completed").length;
    const awaitingEl = document.getElementById("kpiAssignmentsAwaiting");
    if (awaitingEl) awaitingEl.textContent = summary.awaiting_assignment ?? 0;

    const strip = document.getElementById("assignmentWorkloadStrip");
    if (strip) {
      strip.innerHTML = workloads.map(w => {
        const cap = w.max_capacity || 50;
        const pct = Math.min(100, Math.round((w.active_workload / cap) * 100));
        return `
          <div class="workload-card">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <strong style="font-size:0.86rem;">${escapeHtml(w.agent_name)}</strong>
              <span class="badge ${w.is_active ? "badge-success" : "badge-draft"}">${w.is_active ? "ACTIVE" : "INACTIVE"}</span>
            </div>
            <div style="font-size:0.76rem; color:var(--color-text-secondary); margin-top:0.25rem;">
              Assigned: <strong>${w.campaign_assigned}</strong> &bull; Active Load: <strong>${w.active_workload} / ${cap}</strong>
            </div>
            <div class="workload-bar-track">
              <div class="workload-bar-fill" style="width:${pct}%;"></div>
            </div>
          </div>
        `;
      }).join("");
    }

    const tbody = document.getElementById("assignmentsListTbody");
    if (!assignments.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No customers assigned yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = assignments.map(a => `
      <tr>
        <td>#${a.id}</td>
        <td>
          <strong>${escapeHtml(a.customer_name)}</strong>
          <div style="font-size:0.73rem; color:var(--color-text-muted);">${escapeHtml(a.customer_phone)}</div>
        </td>
        <td><span class="badge badge-info">${escapeHtml(a.campaign_name || `Campaign #${a.campaign_id}`)}</span></td>
        <td><span class="badge badge-info">${escapeHtml(a.agent_name || `Agent #${a.agent_id}`)}</span></td>
        <td><span class="badge ${a.priority === "High" ? "badge-high" : a.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(a.priority)}</span></td>
        <td><span class="badge ${a.status === "completed" ? "badge-success" : a.status === "in_progress" ? "badge-med" : "badge-warning"}">${escapeHtml(a.status.toUpperCase())}</span></td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${a.assigned_at ? new Date(a.assigned_at).toLocaleDateString() : "--"}</td>
        <td>
          ${a.status !== "completed" ? `
            <button class="btn btn-sm btn-outline" onclick="openReassignModal(${a.id}, '${escapeHtml(a.customer_name).replace(/'/g, "\\'")}', '${escapeHtml(a.agent_name || "").replace(/'/g, "\\'")}', ${a.agent_id})">Reassign</button>
          ` : `<span style="font-size:0.75rem; color:var(--color-text-muted);">Done</span>`}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Assignments load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load assignments.</td></tr>`;
    }
  }
}

async function openReassignModal(assignmentId, customerName, currentAgentName, currentAgentId) {
  document.getElementById("reassignAssignmentId").value = assignmentId;
  document.getElementById("reassignCustName").textContent = customerName;
  document.getElementById("reassignCurrentAgent").textContent = currentAgentName;
  try {
    const data = await apiRequest("/api/agents");
    const activeAgents = (data.agents || []).filter(a => a.is_active && a.id !== currentAgentId);
    const select = document.getElementById("reassignAgentSelect");
    if (!activeAgents.length) {
      select.innerHTML = `<option value="">No other active agents available</option>`;
      document.getElementById("btnConfirmReassign").disabled = true;
    } else {
      select.innerHTML = activeAgents.map(a =>
        `<option value="${a.id}">${escapeHtml(a.full_name)} (Load: ${a.active_workload}/${a.max_capacity})</option>`
      ).join("");
      document.getElementById("btnConfirmReassign").disabled = false;
    }
    openModal("modalReassignCustomer");
  } catch (err) {}
}

async function confirmManualReassign() {
  const assignmentId = document.getElementById("reassignAssignmentId").value;
  const newAgentId = document.getElementById("reassignAgentSelect").value;
  if (!assignmentId || !newAgentId) return;
  try {
    const res = await apiRequest(`/api/assignments/${assignmentId}/reassign`, {
      method: "POST",
      body: { agent_id: parseInt(newAgentId, 10) }
    });
    invalidateDataCaches({ campaigns: false, analytics: true });
    showToast(res.message || "Customer reassigned.");
    closeModal("modalReassignCustomer");
    loadAssignments();
  } catch (err) {}
}

async function toggleAgentActive(agentId, currentActive) {
  try {
    const res = await apiRequest(`/api/agents/${agentId}`, {
      method: "PUT",
      body: { is_active: !currentActive }
    });
    invalidateDataCaches({ campaigns: false, analytics: true });
    showToast(res.message || "Agent status updated.");
    loadAgents();
  } catch (err) {}
}

async function loadAgents() {
  const token = nextRequestToken("agents");
  const tbody = document.getElementById("agentsListTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading agents...</td></tr>`;
  }
  try {
    const data = await apiRequest("/api/agents");
    if (!isLatestRequest("agents", token)) return;
    state.agentTabLoaded.team = true;
    const agents = data.agents || [];

    tbody.innerHTML = agents.map(a => {
      const load = a.active_workload ?? a.pending_load ?? 0;
      const cap = a.max_capacity || 50;
      const pct = Math.min(100, Math.round((load / cap) * 100));
      return `
      <tr>
        <td>
          <div style="font-weight: 700; color: var(--color-text-primary);">${escapeHtml(a.full_name)}</div>
          <div style="font-size: 0.75rem; color: var(--color-text-muted);">${escapeHtml(a.email || "--")}</div>
        </td>
        <td><code>${escapeHtml(a.username)}</code></td>
        <td style="min-width:150px;">
          <div style="font-size:0.8rem;"><strong>${load} / ${cap}</strong> (${a.available_capacity ?? Math.max(0, cap - load)} free)</div>
          <div class="workload-bar-track"><div class="workload-bar-fill" style="width:${pct}%;"></div></div>
        </td>
        <td><strong>${a.pending_load}</strong> pending</td>
        <td>${a.calls_completed} calls</td>
        <td><span class="badge badge-success">${a.subscriptions} Subscribed</span></td>
        <td><strong>${a.conversion_rate ?? (a.calls_completed > 0 ? Math.round((a.subscriptions / a.calls_completed) * 100) : 0)}%</strong></td>
        <td style="white-space:nowrap;">
          <span class="badge ${a.is_active ? "badge-success" : "badge-draft"}">${a.is_active ? "ACTIVE" : "INACTIVE"}</span>
          <button class="btn btn-sm btn-outline" style="margin-left:0.35rem;" onclick="toggleAgentActive(${a.id}, ${a.is_active})">
            ${a.is_active ? "Deactivate" : "Activate"}
          </button>
        </td>
      </tr>
      `;
    }).join("");
  } catch (err) {
    console.error("Agents load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load agents.</td></tr>`;
    }
  }
}

async function loadCallLogs() {
  const token = nextRequestToken("calls");
  const tbody = document.getElementById("callLogsTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading call logs...</td></tr>`;
  }
  try {
    const data = await apiRequest("/api/calls");
    if (!isLatestRequest("calls", token)) return;
    const calls = data.calls || [];

    if (!calls.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No call dispositions logged yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = calls.map(c => `
      <tr>
        <td>#${c.id}</td>
        <td><strong>${escapeHtml(c.customer_name)}</strong></td>
        <td>${escapeHtml(c.customer_phone)}</td>
        <td>${escapeHtml(c.agent_name || `Agent #${c.agent_id}`)}</td>
        <td>
          <span class="badge ${statusBadgeClass(c.call_outcome)}">
            ${escapeHtml(c.call_outcome)}
          </span>
        </td>
        <td>${c.duration_seconds}s</td>
        <td style="font-size: 0.82rem; color: var(--color-text-secondary); max-width: 250px;">${escapeHtml(c.remarks || "--")}</td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${c.called_at ? new Date(c.called_at).toLocaleString() : "--"}</td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Call logs load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load call logs.</td></tr>`;
    }
  }
}

async function loadFollowups() {
  const token = nextRequestToken("followups");
  const tbody = document.getElementById("followupsTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading follow-ups...</td></tr>`;
  }
  try {
    const data = await apiRequest("/api/followups");
    if (!isLatestRequest("followups", token)) return;
    const followups = data.followups || [];

    if (!followups.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No scheduled follow-up callbacks.</td></tr>`;
      return;
    }

    tbody.innerHTML = followups.map(f => `
      <tr>
        <td>#${f.id}</td>
        <td><strong>${escapeHtml(f.customer_name)}</strong></td>
        <td>${escapeHtml(f.customer_phone)}</td>
        <td>${escapeHtml(f.agent_name || `Agent #${f.agent_id}`)}</td>
        <td>
          <strong>${f.scheduled_date ? new Date(f.scheduled_date).toLocaleString() : "--"}</strong>
          ${f.is_overdue ? '<span class="badge badge-danger" style="margin-left: 0.4rem;">OVERDUE</span>' : ""}
        </td>
        <td style="font-size: 0.82rem; color: var(--color-text-secondary);">${escapeHtml(f.notes || "--")}</td>
        <td><span class="badge ${f.status === "completed" ? "badge-success" : "badge-warning"}">${escapeHtml(f.status.toUpperCase())}</span></td>
        <td>
          ${f.status === "pending" ? `
            <button class="btn btn-sm btn-outline" onclick="completeFollowupAction(${f.id})">
              Mark Complete
            </button>
          ` : `
            <span style="font-size: 0.8rem; color: var(--color-text-muted);">Resolved</span>
          `}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Followups load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load follow-ups.</td></tr>`;
    }
  }
}

async function completeFollowupAction(id) {
  try {
    await apiRequest(`/api/followups/${id}/complete`, { method: "POST" });
    invalidateDataCaches({ campaigns: false, analytics: true });
    showToast("Follow-up marked as completed.");
    loadViewData(state.activeView);
  } catch (err) {
    // Handled in apiRequest
  }
}

async function loadAnalyticsView() {
  const token = nextRequestToken("analytics");
  try {
    const data = await fetchLeaderAnalyticsCached(state.overviewCampaignId, false);
    if (!isLatestRequest("analytics", token)) return;
    renderAnalyticsAgentsChart(data.analytics.agent_performance || []);
    renderAnalyticsOutcomesChart(data.analytics.outcome_distribution || {});
  } catch (err) {
    console.error("Analytics view load error", err);
  }
}

// ============================================================================
// CALLING AGENT WORKSPACE METHODS (Preserved)
// ============================================================================

function openAgentCustomerDetailById(assignmentId) {
  const q = state.agentQueueById[assignmentId];
  if (q) openAgentCustomerDetail(q);
}

function initiateCallModalById(assignmentId) {
  const q = state.agentQueueById[assignmentId];
  if (q) initiateCallModal(q);
}

async function loadAgentDashboard() {
  const token = nextRequestToken("agent-dashboard");
  const tbody = document.getElementById("agentDashboardQueueTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading calling queue...</td></tr>`;
  }
  try {
    const agentId = state.currentUser.id;
    const [analyticsData, nextCallData, queueData] = await Promise.all([
      apiRequest(`/api/analytics/agent-dashboard?agent_id=${agentId}`),
      apiRequest(`/api/agent/next-call?agent_id=${agentId}`),
      apiRequest(`/api/agent/queue?agent_id=${agentId}&status=pending`)
    ]);
    if (!isLatestRequest("agent-dashboard", token)) return;

    const kpis = analyticsData.analytics.personal_kpis;
    document.getElementById("kpiAgentTotalAssigned").textContent = kpis.total_assigned;
    document.getElementById("kpiAgentCallsCompleted").textContent = kpis.calls_completed;
    document.getElementById("kpiAgentSubscriptions").textContent = kpis.successful_subscriptions;
    document.getElementById("kpiAgentConversionRate").textContent = `${kpis.conversion_rate}%`;
    document.getElementById("kpiAgentFollowupsDue").textContent = kpis.followups_due;

    const nextCust = nextCallData.next_customer;
    const nextCampEl = document.getElementById("nextCallCampaign");
    if (nextCust) {
      state.callingCustomer = nextCust;
      document.getElementById("nextCallReason").textContent = nextCust.recommendation_reason || "Recommended Next Customer";
      document.getElementById("nextCallName").textContent = nextCust.customer_name;
      if (nextCampEl) {
        nextCampEl.textContent = `Campaign: ${nextCust.campaign_name || `#${nextCust.campaign_id}`}`;
        nextCampEl.style.display = "inline-flex";
      }
      document.getElementById("nextCallPhone").textContent = `Phone: ${nextCust.customer_phone}`;
      document.getElementById("nextCallDemographics").textContent = `${nextCust.age} yrs | ${nextCust.job || "Client"}`;
      document.getElementById("nextCallPropensity").textContent = `Propensity: ${nextCust.subscription_percentage ? nextCust.subscription_percentage + "%" : "High"} (${nextCust.priority || "High"})`;
      document.getElementById("btnInitiateNextCall").style.display = "inline-flex";
    } else {
      state.callingCustomer = null;
      document.getElementById("nextCallReason").textContent = "Queue Completed";
      document.getElementById("nextCallName").textContent = "All Assigned Calls Completed!";
      if (nextCampEl) nextCampEl.style.display = "none";
      document.getElementById("nextCallPhone").textContent = "No pending calls in queue.";
      document.getElementById("nextCallDemographics").textContent = "Check back when team leader distributes more leads.";
      document.getElementById("nextCallPropensity").textContent = "";
      document.getElementById("btnInitiateNextCall").style.display = "none";
    }

    const queue = queueData.queue || [];
    queue.forEach(q => {
      if (q.assignment_id) state.agentQueueById[q.assignment_id] = q;
    });

    if (!queue.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No pending calls remaining in your queue. Great job!</td></tr>`;
      return;
    }

    tbody.innerHTML = queue.slice(0, 5).map(q => `
      <tr>
        <td><strong>#${q.queue_position}</strong></td>
        <td>
          <strong>${escapeHtml(q.customer_name)}</strong>
          <div style="font-size:0.73rem; color:var(--color-text-muted);">${escapeHtml(q.customer_phone)} &bull; ${q.age} yrs, ${escapeHtml(q.job)}</div>
        </td>
        <td><span class="badge badge-info">${escapeHtml(q.campaign_name || `Campaign #${q.campaign_id}`)}</span></td>
        <td><strong>${q.subscription_percentage ?? "--"}%</strong></td>
        <td><span class="badge ${q.priority === "High" ? "badge-high" : q.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(q.priority)}</span></td>
        <td>
          <span class="badge ${statusBadgeClass(q.call_status)}">${escapeHtml(q.call_status || "Not Called")}</span>
          ${q.next_followup ? `<div style="font-size:0.71rem; color:var(--color-warning); margin-top:0.2rem;">Follow-up: ${new Date(q.next_followup.scheduled_date).toLocaleDateString()}</div>` : ""}
        </td>
        <td style="white-space:nowrap;">
          <button class="btn btn-sm btn-outline" onclick="openAgentCustomerDetailById(${q.assignment_id})">Details</button>
          <button class="btn btn-sm btn-primary" onclick="initiateCallModalById(${q.assignment_id})">
            Call
          </button>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent dashboard load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">Unable to load agent dashboard queue.</td></tr>`;
    }
  }
}

function openAgentCustomerDetail(q) {
  state.agentDetailCustomer = q;
  document.getElementById("agentDetailCustName").textContent = `${q.customer_name} (ID #${q.customer_id})`;
  document.getElementById("agentDetailCustSub").textContent =
    `Phone: ${q.customer_phone} | Campaign: ${q.campaign_name || `#${q.campaign_id}`} (${q.campaign_product || "Term Deposit"})`;

  const callsHtml = (q.previous_calls && q.previous_calls.length)
    ? q.previous_calls.map(c => `
      <div style="display:flex; justify-content:space-between; padding:0.45rem 0; border-bottom:1px solid var(--color-border-subtle); font-size:0.82rem;">
        <span>
          <span class="badge ${statusBadgeClass(c.call_outcome)}">${escapeHtml(c.call_outcome)}</span>
          ${c.campaign_name ? `<strong>${escapeHtml(c.campaign_name)}</strong>` : ""}
          &mdash; ${escapeHtml(c.remarks || "No notes")} (${c.duration_seconds}s)
        </span>
        <span style="color:var(--color-text-muted);">${c.called_at ? new Date(c.called_at).toLocaleString() : "--"}</span>
      </div>
    `).join("")
    : `<div style="font-size:0.82rem; color:var(--color-text-muted);">No previous call history recorded.</div>`;

  const fuHtml = q.next_followup
    ? `<div style="background:var(--color-warning-light); border:1px solid var(--color-warning-border); border-radius:var(--radius-md); padding:0.75rem 1rem; font-size:0.83rem;">
         <strong>Follow-up (${escapeHtml(q.next_followup.status.toUpperCase())}):</strong>
         ${q.next_followup.scheduled_date ? new Date(q.next_followup.scheduled_date).toLocaleString() : "--"}<br>
         <span style="color:var(--color-text-secondary);">${escapeHtml(q.next_followup.notes || "")}</span>
       </div>`
    : `<div style="font-size:0.82rem; color:var(--color-text-muted);">No follow-ups scheduled.</div>`;

  document.getElementById("agentCustomerDetailBody").innerHTML = `
    <div class="summary-metrics-grid" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
      <div class="summary-metric-tile"><div class="summary-metric-label">Prediction & Priority</div><div style="font-weight:700; margin-top:0.25rem;">${q.subscription_percentage ?? "--"}% <span class="badge ${q.priority === "High" ? "badge-high" : q.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(q.priority)}</span></div></div>
      <div class="summary-metric-tile"><div class="summary-metric-label">Demographics</div><div style="font-weight:700; margin-top:0.25rem;">${q.age} yrs &bull; ${escapeHtml(q.job)} &bull; ${escapeHtml(q.marital || "")}</div></div>
      <div class="summary-metric-tile"><div class="summary-metric-label">Call Status</div><div style="font-weight:700; margin-top:0.25rem;"><span class="badge ${statusBadgeClass(q.call_status)}">${escapeHtml(q.call_status || "Not Called")}</span></div></div>
    </div>
    <div style="background:var(--color-background); border-radius:var(--radius-md); padding:0.75rem 1rem; margin-bottom:1rem; font-size:0.82rem;">
      <strong>Education:</strong> ${escapeHtml(q.education || "N/A")} |
      <strong>Housing Loan:</strong> ${escapeHtml(q.housing_loan || "no")} |
      <strong>Personal Loan:</strong> ${escapeHtml(q.personal_loan || "no")} |
      <strong>Previous Outcome:</strong> ${escapeHtml(q.poutcome || "nonexistent")}
    </div>
    <div class="form-section-heading">Follow-up Details</div>
    <div style="margin-bottom:1rem;">${fuHtml}</div>
    <div class="form-section-heading">Previous Call History</div>
    <div>${callsHtml}</div>
  `;

  const callBtn = document.getElementById("btnAgentDetailCallNow");
  if (callBtn) {
    callBtn.style.display = (q.status === "pending" || q.status === "in_progress") ? "inline-flex" : "none";
  }
  openModal("modalAgentCustomerDetail");
}

async function loadAgentQueueFull() {
  const token = nextRequestToken("agent-queue");
  const tbody = document.getElementById("agentFullQueueTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading calling queue...</td></tr>`;
  }
  try {
    const campQ = state.agentQueueCampaignId ? `&campaign_id=${state.agentQueueCampaignId}` : "";
    const statusQ = state.agentQueueStatusFilter || "all";
    const [, data] = await Promise.all([
      syncCampaignDropdowns(false),
      apiRequest(`/api/agent/queue?agent_id=${state.currentUser.id}&status=${statusQ}${campQ}`)
    ]);
    if (!isLatestRequest("agent-queue", token)) return;
    const queue = data.queue || [];
    queue.forEach(q => {
      if (q.assignment_id) state.agentQueueById[q.assignment_id] = q;
    });

    if (!queue.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No customers match your current queue filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = queue.map(q => `
      <tr>
        <td>#${q.queue_position}</td>
        <td>
          <strong>${escapeHtml(q.customer_name)}</strong>
          <div style="font-size:0.73rem; color:var(--color-text-muted);">${escapeHtml(q.customer_phone)}</div>
        </td>
        <td><span class="badge badge-info">${escapeHtml(q.campaign_name || `Campaign #${q.campaign_id}`)}</span></td>
        <td>
          <div>${q.age} yrs, ${escapeHtml(q.job)}</div>
          <div style="font-size:0.72rem; color:var(--color-text-muted);">H: ${escapeHtml(q.housing_loan)} | L: ${escapeHtml(q.personal_loan)}</div>
        </td>
        <td><strong>${q.subscription_percentage ?? "--"}%</strong></td>
        <td><span class="badge ${q.priority === "High" ? "badge-high" : q.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(q.priority)}</span></td>
        <td>
          <span class="badge ${statusBadgeClass(q.call_status)}">${escapeHtml(q.call_status || "Not Called")}</span>
          ${q.next_followup ? `<div style="font-size:0.71rem; color:var(--color-warning); margin-top:0.2rem;">CB: ${new Date(q.next_followup.scheduled_date).toLocaleDateString()}</div>` : ""}
        </td>
        <td style="white-space:nowrap;">
          <button class="btn btn-sm btn-outline" onclick="openAgentCustomerDetailById(${q.assignment_id})">Details</button>
          ${q.status === "pending" || q.status === "in_progress" ? `
            <button class="btn btn-sm btn-primary" onclick="initiateCallModalById(${q.assignment_id})">
              Call Now
            </button>
          ` : `
            <span class="badge badge-success">COMPLETED</span>
          `}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent queue full load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load calling queue.</td></tr>`;
    }
  }
}

async function loadAgentCallHistory() {
  const token = nextRequestToken("agent-history");
  const tbody = document.getElementById("agentHistoryTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading call history...</td></tr>`;
  }
  try {
    const data = await apiRequest(`/api/calls?agent_id=${state.currentUser.id}`);
    if (!isLatestRequest("agent-history", token)) return;
    const calls = data.calls || [];

    if (!calls.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">You have not completed any calls yet today.</td></tr>`;
      return;
    }

    tbody.innerHTML = calls.map(c => `
      <tr>
        <td>#${c.id}</td>
        <td><strong>${escapeHtml(c.customer_name)}</strong></td>
        <td><span class="badge badge-info">${escapeHtml(c.campaign_name || `Campaign #${c.campaign_id || "--"}`)}</span></td>
        <td>${escapeHtml(c.customer_phone)}</td>
        <td><span class="badge ${statusBadgeClass(c.call_outcome)}">${escapeHtml(c.call_outcome)}</span></td>
        <td>${c.duration_seconds} sec</td>
        <td style="font-size: 0.82rem; color: var(--color-text-secondary);">${escapeHtml(c.remarks || "--")}</td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${c.called_at ? new Date(c.called_at).toLocaleString() : "--"}</td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent history load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load call history.</td></tr>`;
    }
  }
}

async function loadAgentFollowups() {
  const token = nextRequestToken("agent-followups");
  const tbody = document.getElementById("agentFollowupsTbody");
  if (tbody && !tbody.children.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading follow-ups...</td></tr>`;
  }
  try {
    const data = await apiRequest(`/api/followups?agent_id=${state.currentUser.id}`);
    if (!isLatestRequest("agent-followups", token)) return;
    const followups = data.followups || [];

    if (!followups.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No scheduled follow-up callbacks for your queue.</td></tr>`;
      return;
    }

    tbody.innerHTML = followups.map(f => `
      <tr>
        <td>#${f.id}</td>
        <td><strong>${escapeHtml(f.customer_name)}</strong></td>
        <td><span class="badge badge-info">${escapeHtml(f.campaign_name || `Campaign #${f.campaign_id || "--"}`)}</span></td>
        <td>${escapeHtml(f.customer_phone)}</td>
        <td><strong>${f.scheduled_date ? new Date(f.scheduled_date).toLocaleString() : "--"}</strong></td>
        <td style="font-size: 0.82rem;">${escapeHtml(f.notes || "--")}</td>
        <td><span class="badge ${f.status === "completed" ? "badge-success" : "badge-warning"}">${escapeHtml(f.status.toUpperCase())}</span></td>
        <td>
          ${f.status === "pending" ? `
            <button class="btn btn-sm btn-outline" onclick="completeFollowupAction(${f.id})">Resolve</button>
          ` : `<span style="color: var(--color-text-muted); font-size: 0.8rem;">Resolved</span>`}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent followups load error", err);
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Unable to load follow-ups.</td></tr>`;
    }
  }
}

async function loadAgentPerformanceMetrics() {
  try {
    const data = await apiRequest(`/api/analytics/agent-dashboard?agent_id=${state.currentUser.id}`);
    const kpis = data.analytics.personal_kpis;

    document.getElementById("kpiAgentPerfConv").textContent = `${kpis.conversion_rate}%`;
    document.getElementById("kpiAgentPerfCalls").textContent = kpis.calls_completed;
    document.getElementById("kpiAgentPerfPending").textContent = kpis.pending_queue;
  } catch (err) {
    console.error("Agent performance load error", err);
  }
}

// ============================================================================
// CALL DISPOSITION MODAL & TIMER
// ============================================================================

function initiateCallModal(customer) {
  state.callingCustomer = customer;

  document.getElementById("callModalCustName").textContent = customer.customer_name;
  document.getElementById("callModalCustPhone").textContent = customer.customer_phone;
  document.getElementById("callModalAssignmentId").value = customer.assignment_id || "";
  document.getElementById("callModalCustomerId").value = customer.customer_id;
  document.getElementById("callModalCampaignId").value = customer.campaign_id || state.activeCampaignId || 1;

  document.getElementById("callModalProfileDetails").innerHTML = `
    <span>${customer.age ? `${customer.age} yrs, ${escapeHtml(customer.job || "Client")}` : "Demographics verified"} &bull; <strong>${escapeHtml(customer.campaign_name || `Campaign #${customer.campaign_id || 1}`)}</strong></span>
    <span class="badge ${customer.priority === "High" ? "badge-high" : customer.priority === "Low" ? "badge-low" : "badge-med"}">${escapeHtml(customer.priority || "Medium")} Propensity (${customer.subscription_percentage ?? 50}%)</span>
  `;

  const snippetEl = document.getElementById("callModalHistorySnippet");
  if (snippetEl) {
    const prev = customer.previous_calls || [];
    if (prev.length) {
      const last = prev[0];
      snippetEl.textContent = `Last call: ${last.call_outcome} (${last.called_at ? new Date(last.called_at).toLocaleDateString() : "--"}) — ${last.remarks || "No notes"}`;
    } else if (customer.followup_notes) {
      snippetEl.textContent = `Follow-up note: ${customer.followup_notes}`;
    } else {
      snippetEl.textContent = "No prior call history.";
    }
  }

  document.querySelectorAll("input[name='callOutcomeRadio']").forEach(r => r.checked = false);
  document.getElementById("callModalRemarks").value = "";
  document.getElementById("callModalFollowupDate").value = "";
  document.getElementById("groupFollowupDate").style.display = "none";

  clearInterval(state.callTimerInterval);
  state.callTimerSeconds = 0;
  updateTimerDisplay();

  state.callTimerInterval = setInterval(() => {
    state.callTimerSeconds++;
    updateTimerDisplay();
  }, 1000);

  openModal("modalCallDisposition");
}

function updateTimerDisplay() {
  const m = String(Math.floor(state.callTimerSeconds / 60)).padStart(2, "0");
  const s = String(state.callTimerSeconds % 60).padStart(2, "0");
  document.getElementById("callModalTimer").textContent = `${m}:${s}`;
}

async function submitCallOutcome() {
  const outcomeRadio = document.querySelector("input[name='callOutcomeRadio']:checked");
  if (!outcomeRadio) {
    showToast("Please select a call disposition outcome.", "error");
    return;
  }

  const assignmentId = document.getElementById("callModalAssignmentId").value;
  const customerId = document.getElementById("callModalCustomerId").value;
  const campaignId = document.getElementById("callModalCampaignId").value;
  const remarks = document.getElementById("callModalRemarks").value;
  const followupDate = document.getElementById("callModalFollowupDate").value;

  const payload = {
    assignment_id: assignmentId ? parseInt(assignmentId, 10) : null,
    customer_id: parseInt(customerId, 10),
    agent_id: state.currentUser.id,
    campaign_id: campaignId ? parseInt(campaignId, 10) : 1,
    call_outcome: outcomeRadio.value,
    duration_seconds: state.callTimerSeconds,
    remarks: remarks,
    followup_date: followupDate || null
  };

  try {
    clearInterval(state.callTimerInterval);
    await apiRequest("/api/calls/log", {
      method: "POST",
      body: payload
    });

    invalidateDataCaches();
    showToast(`Call logged: ${outcomeRadio.value}!`);
    closeModal("modalCallDisposition");
    state.callingCustomer = null;
    await loadViewData(state.activeView);
  } catch (err) {
    // Handled in apiRequest
  }
}

// ============================================================================
// WORKLOAD DISTRIBUTION MODAL & PREVIEW
// ============================================================================

async function openWorkloadDistributionModal() {
  try {
    const campaigns = await fetchCampaignsCached(false, false);
    const select = document.getElementById("distributeCampSelect");

    select.innerHTML = campaigns.map(c => `
      <option value="${c.id}" ${c.id === state.activeCampaignId ? "selected" : ""}>${escapeHtml(c.name)} (${c.total_prioritized} prioritized)</option>
    `).join("");

    document.getElementById("distributionPreviewContainer").style.display = "none";
    document.getElementById("btnCommitDistribution").disabled = true;

    openModal("modalDistribute");
  } catch (err) {
    console.error("Open distribute modal error", err);
  }
}

async function generateWorkloadPreview() {
  const campId = document.getElementById("distributeCampSelect").value;
  const maxPerAgent = document.getElementById("distributeMaxPerAgent").value;

  try {
    const data = await apiRequest("/api/assignments/preview", {
      method: "POST",
      body: {
        campaign_id: parseInt(campId, 10),
        max_per_agent: maxPerAgent ? parseInt(maxPerAgent, 10) : null
      }
    });

    const preview = data.preview;
    const cardsContainer = document.getElementById("distributionPreviewCards");

    cardsContainer.innerHTML = preview.agent_distributions.map(a => `
      <div style="background-color: var(--color-background); border: 1px solid var(--color-border); border-radius: var(--radius-md); padding: 0.75rem 1rem; display: flex; align-items: center; justify-content: space-between;">
        <div>
          <div style="font-weight: 700;">${escapeHtml(a.agent_name)} (${escapeHtml(a.username)})</div>
          <div style="font-size: 0.75rem; color: var(--color-text-secondary);">Current Queue: ${a.current_pending_load} calls</div>
        </div>
        <div style="display: flex; gap: 0.5rem; align-items: center;">
          <span class="badge badge-high">+${a.high_priority} High</span>
          <span class="badge badge-med">+${a.medium_priority} Med</span>
          <span class="badge badge-low">+${a.low_priority} Low</span>
          <strong style="font-size: 0.95rem; margin-left: 0.5rem;">= ${a.simulated_total} Total</strong>
        </div>
      </div>
    `).join("");

    document.getElementById("distributionPreviewContainer").style.display = "block";
    document.getElementById("btnCommitDistribution").disabled = (preview.total_to_assign === 0);

    const mlNote = preview.predictions_to_generate > 0
      ? ` (${preview.predictions_to_generate} unpredicted will be scored by XGBoost ML)`
      : "";
    showToast(`Simulation complete: ${preview.total_to_assign} leads to distribute${mlNote}.`);
  } catch (err) {
    // Handled in apiRequest
  }
}

async function commitWorkloadDistribution() {
  const campId = document.getElementById("distributeCampSelect").value;
  const maxPerAgent = document.getElementById("distributeMaxPerAgent").value;

  try {
    const data = await apiRequest("/api/assignments/distribute", {
      method: "POST",
      body: {
        campaign_id: parseInt(campId, 10),
        max_per_agent: maxPerAgent ? parseInt(maxPerAgent, 10) : null
      }
    });

    invalidateDataCaches();
    showToast(data.message || `Successfully created ${data.data.total_assignments_created} assignments!`);
    closeModal("modalDistribute");
    state.activeCampaignId = parseInt(campId, 10);
    setAgentManagementTab("assignments", false);
    loadAssignments();
  } catch (err) {
    // Handled in apiRequest
  }
}

// ============================================================================
// MODAL CONTROLLERS & EVENT LISTENERS
// ============================================================================

function openModal(modalId) {
  const modal = document.getElementById(modalId);
  if (modal) modal.classList.add("active");
}

function closeModal(modalId) {
  const modal = document.getElementById(modalId);
  if (modal) modal.classList.remove("active");
  if (modalId === "modalCallDisposition") {
    clearInterval(state.callTimerInterval);
  }
}

function setupEventListeners() {
  // Sidebar navigation
  document.querySelectorAll(".nav-item").forEach(item => {
    item.addEventListener("click", () => {
      const viewId = item.getAttribute("data-view");
      if (viewId) navigateToView(viewId);
    });
  });

  // Mobile sidebar toggle
  const btnMobileMenu = document.getElementById("btnMobileMenu");
  if (btnMobileMenu) {
    btnMobileMenu.addEventListener("click", () => {
      document.getElementById("appSidebar").classList.toggle("open");
    });
  }

  // Overview buttons & campaign selector
  const btnOverCust = document.getElementById("btnOverviewManageCustomers");
  if (btnOverCust) btnOverCust.addEventListener("click", () => navigateToView("customers"));

  const btnCardCust = document.getElementById("btnCardManageCustomers");
  if (btnCardCust) btnCardCust.addEventListener("click", () => navigateToView("customers"));

  const btnOverScoreAssign = document.getElementById("btnOverviewScoreAssignUnassigned");
  if (btnOverScoreAssign) btnOverScoreAssign.addEventListener("click", () => scoreAndAssignUnassignedAction());

  const btnCustScoreAssign = document.getElementById("btnScoreAssignUnassigned");
  if (btnCustScoreAssign) btnCustScoreAssign.addEventListener("click", () => scoreAndAssignUnassignedAction());

  const overviewCampSelect = document.getElementById("overviewCampaignFilter");
  if (overviewCampSelect) {
    overviewCampSelect.addEventListener("change", (e) => {
      state.overviewCampaignId = e.target.value;
      loadLeaderDashboard();
    });
  }

  // Agent Management sub-tabs
  document.querySelectorAll("[data-agent-tab]").forEach(btn => {
    btn.addEventListener("click", () => {
      setAgentManagementTab(btn.getAttribute("data-agent-tab"), true);
    });
  });

  // Switch User Modal
  document.getElementById("btnQuickSwitch").addEventListener("click", () => openModal("modalSwitchUser"));
  document.getElementById("btnCloseSwitchUserModal").addEventListener("click", () => closeModal("modalSwitchUser"));
  document.querySelectorAll(".user-switch-card").forEach(card => {
    card.addEventListener("click", () => {
      switchUserRole(card.getAttribute("data-username"), card.getAttribute("data-role"));
    });
  });

  // New / Edit Campaign Modal
  const btnNewCamp = document.getElementById("btnOpenNewCampaignModal");
  if (btnNewCamp) btnNewCamp.addEventListener("click", openNewCampaignModal);
  const btnNewCamp2 = document.getElementById("btnOpenNewCampaignModal2");
  if (btnNewCamp2) btnNewCamp2.addEventListener("click", openNewCampaignModal);

  document.getElementById("btnCloseNewCampaignModal").addEventListener("click", () => closeModal("modalNewCampaign"));
  document.getElementById("btnCancelNewCampaignModal").addEventListener("click", () => closeModal("modalNewCampaign"));

  document.getElementById("btnSubmitNewCampaign").addEventListener("click", async () => {
    const editId = document.getElementById("editCampId").value;
    const name = document.getElementById("newCampName").value.trim();
    const product = document.getElementById("newCampProduct").value.trim() || "Term Deposit";
    const desc = document.getElementById("newCampDescription").value.trim();
    const start_date = document.getElementById("newCampStartDate").value || null;
    const end_date = document.getElementById("newCampEndDate").value || null;
    const target = document.getElementById("newCampTarget").value;
    const status = document.getElementById("newCampStatus").value || "active";

    if (!name) {
      showToast("Please enter a campaign name.", "error");
      return;
    }

    try {
      if (editId) {
        await apiRequest(`/api/campaigns/${editId}`, {
          method: "PUT",
          body: {
            name,
            product,
            description: desc,
            start_date,
            end_date,
            target_calls: parseInt(target, 10) || 50
          }
        });
        showToast("Campaign updated successfully!");
      } else {
        const res = await apiRequest("/api/campaigns", {
          method: "POST",
          body: {
            name,
            product,
            description: desc,
            start_date,
            end_date,
            target_calls: parseInt(target, 10) || 50,
            status
          }
        });
        if (res.campaign && res.campaign.status === "active") {
          state.activeCampaignId = res.campaign.id;
        }
        showToast(res.message || "Campaign created!");
      }
      invalidateDataCaches();
      closeModal("modalNewCampaign");
      await syncCampaignDropdowns(true);
      loadViewData(state.activeView);
    } catch (err) {}
  });

  // Campaign Performance & Reassign & Agent Detail Modals
  document.getElementById("btnCloseCampaignPerfModal").addEventListener("click", () => closeModal("modalCampaignPerformance"));
  document.getElementById("btnCloseCampaignPerfFooter").addEventListener("click", () => closeModal("modalCampaignPerformance"));
  document.getElementById("btnCloseReassignModal").addEventListener("click", () => closeModal("modalReassignCustomer"));
  document.getElementById("btnCancelReassignModal").addEventListener("click", () => closeModal("modalReassignCustomer"));
  document.getElementById("btnConfirmReassign").addEventListener("click", confirmManualReassign);

  document.getElementById("btnCloseAgentDetailModal").addEventListener("click", () => closeModal("modalAgentCustomerDetail"));
  document.getElementById("btnCloseAgentDetailFooter").addEventListener("click", () => closeModal("modalAgentCustomerDetail"));
  document.getElementById("btnAgentDetailCallNow").addEventListener("click", () => {
    const q = state.agentDetailCustomer;
    closeModal("modalAgentCustomerDetail");
    if (q) initiateCallModal(q);
  });

  const assignCampFilter = document.getElementById("assignmentsCampaignFilter");
  if (assignCampFilter) {
    assignCampFilter.addEventListener("change", (e) => {
      state.assignmentsCampaignId = e.target.value;
      loadAssignments();
    });
  }

  const agQueueCampFilter = document.getElementById("agentQueueCampaignFilter");
  if (agQueueCampFilter) {
    agQueueCampFilter.addEventListener("change", (e) => {
      state.agentQueueCampaignId = e.target.value;
      loadAgentQueueFull();
    });
  }
  const agQueueStatusFilter = document.getElementById("agentQueueStatusFilter");
  if (agQueueStatusFilter) {
    agQueueStatusFilter.addEventListener("change", (e) => {
      state.agentQueueStatusFilter = e.target.value;
      loadAgentQueueFull();
    });
  }

  // Workload Distribution Modal
  const btnOpenDist = document.getElementById("btnOpenDistributeModal");
  if (btnOpenDist) btnOpenDist.addEventListener("click", openWorkloadDistributionModal);
  document.getElementById("btnCloseDistributeModal").addEventListener("click", () => closeModal("modalDistribute"));
  document.getElementById("btnCancelDistributeModal").addEventListener("click", () => closeModal("modalDistribute"));
  document.getElementById("btnPreviewDistribution").addEventListener("click", generateWorkloadPreview);
  document.getElementById("btnCommitDistribution").addEventListener("click", commitWorkloadDistribution);

  // Call Disposition Modal
  document.getElementById("btnCloseCallModal").addEventListener("click", () => closeModal("modalCallDisposition"));
  document.getElementById("btnCancelCallModal").addEventListener("click", () => closeModal("modalCallDisposition"));
  document.getElementById("btnSaveCallOutcome").addEventListener("click", submitCallOutcome);

  document.querySelectorAll("input[name='callOutcomeRadio']").forEach(radio => {
    radio.addEventListener("change", (e) => {
      document.getElementById("groupFollowupDate").style.display =
        (e.target.value === "Follow-up Required") ? "block" : "none";
    });
  });

  // Agent Workspace Quick Actions
  const btnNextCall = document.getElementById("btnInitiateNextCall");
  if (btnNextCall) {
    btnNextCall.addEventListener("click", () => {
      if (state.callingCustomer) initiateCallModal(state.callingCustomer);
    });
  }
  const btnGoQueue = document.getElementById("btnGoToFullQueue");
  if (btnGoQueue) {
    btnGoQueue.addEventListener("click", () => navigateToView("agent-queue"));
  }

  // Prioritization Campaign & Priority Filters + Pagination
  const prioCampSelect = document.getElementById("selectPrioritizationCampaign");
  if (prioCampSelect) {
    prioCampSelect.addEventListener("change", (e) => {
      state.activeCampaignId = parseInt(e.target.value, 10) || 1;
      state.predictionsPage = 1;
      loadPredictions();
    });
  }
  const selectPriority = document.getElementById("selectPriorityFilter");
  if (selectPriority) {
    selectPriority.addEventListener("change", () => {
      state.predictionsPage = 1;
      loadPredictions();
    });
  }
  const btnPredPrev = document.getElementById("btnPredictionsPrev");
  if (btnPredPrev) {
    btnPredPrev.addEventListener("click", () => {
      if ((state.predictionsPage || 1) > 1) {
        state.predictionsPage--;
        loadPredictions();
      }
    });
  }
  const btnPredNext = document.getElementById("btnPredictionsNext");
  if (btnPredNext) {
    btnPredNext.addEventListener("click", () => {
      state.predictionsPage = (state.predictionsPage || 1) + 1;
      loadPredictions();
    });
  }

  // Customer Management Controls
  document.getElementById("btnOpenAddCustomerModal").addEventListener("click", openAddCustomerModal);
  document.getElementById("btnCloseCustomerFormModal").addEventListener("click", () => closeModal("modalCustomerForm"));
  document.getElementById("btnCancelCustomerFormModal").addEventListener("click", () => closeModal("modalCustomerForm"));
  document.getElementById("customerFormElement").addEventListener("submit", submitCustomerForm);

  document.getElementById("btnCloseCustomerDetailModal").addEventListener("click", () => closeModal("modalCustomerDetail"));
  document.getElementById("btnCloseCustomerDetailFooter").addEventListener("click", () => closeModal("modalCustomerDetail"));
  document.getElementById("btnDetailEditCustomer").addEventListener("click", () => {
    const id = state.viewingCustomerId;
    closeModal("modalCustomerDetail");
    if (id) openEditCustomerModal(id);
  });

  document.getElementById("btnCloseDeleteCustomerModal").addEventListener("click", () => closeModal("modalDeleteCustomer"));
  document.getElementById("btnCancelDeleteCustomer").addEventListener("click", () => closeModal("modalDeleteCustomer"));
  document.getElementById("btnConfirmDeleteCustomer").addEventListener("click", confirmDeleteCustomer);

  // CSV Template & Import Modal
  const downloadTemplate = () => {
    window.location.href = "/api/customers/template";
  };
  document.getElementById("btnDownloadCsvTemplate").addEventListener("click", downloadTemplate);
  document.getElementById("btnModalDownloadTemplate").addEventListener("click", downloadTemplate);
  document.getElementById("btnOpenImportCsvModal").addEventListener("click", openImportCsvModal);
  document.getElementById("btnCloseImportCsvModal").addEventListener("click", () => closeModal("modalImportCsv"));
  document.getElementById("btnCancelImportCsvModal").addEventListener("click", () => closeModal("modalImportCsv"));
  document.getElementById("btnUploadCsvSubmit").addEventListener("click", submitCsvImport);
  document.getElementById("btnDownloadRejectedCsv").addEventListener("click", () => {
    if (state.lastImportId) {
      window.location.href = `/api/customers/import/${encodeURIComponent(state.lastImportId)}/rejected`;
    }
  });

  const dropzone = document.getElementById("csvDropzone");
  const fileInput = document.getElementById("csvFileInput");
  dropzone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) handleCsvFileSelected(e.target.files[0]);
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) handleCsvFileSelected(e.dataTransfer.files[0]);
  });

  // Customer Search, Filters & Pagination
  let searchTimeout = null;
  document.getElementById("inputCustomerSearch").addEventListener("input", (e) => {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
      state.customerFilters.search = e.target.value.trim();
      state.customerPoolPage = 1;
      loadCustomerPool();
    }, 300);
  });

  const bindFilter = (id, key) => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("change", (e) => {
        state.customerFilters[key] = e.target.value;
        state.customerPoolPage = 1;
        loadCustomerPool();
      });
    }
  };
  bindFilter("filterCustCampaign", "campaign_id");
  bindFilter("filterCustJob", "job");
  bindFilter("filterCustEducation", "education");
  bindFilter("filterCustHousing", "housing");
  bindFilter("filterCustStatus", "status");

  document.getElementById("btnClearCustomerFilters").addEventListener("click", () => {
    state.customerFilters = { search: "", campaign_id: "", job: "", education: "", housing: "", status: "" };
    document.getElementById("inputCustomerSearch").value = "";
    const fCamp = document.getElementById("filterCustCampaign");
    if (fCamp) fCamp.value = "";
    document.getElementById("filterCustJob").value = "";
    document.getElementById("filterCustEducation").value = "";
    document.getElementById("filterCustHousing").value = "";
    document.getElementById("filterCustStatus").value = "";
    state.customerPoolPage = 1;
    loadCustomerPool();
  });

  document.getElementById("selectCustomerPageSize").addEventListener("change", (e) => {
    state.customerPoolPageSize = parseInt(e.target.value, 10) || 10;
    state.customerPoolPage = 1;
    loadCustomerPool();
  });

  document.getElementById("btnCustomerPrev").addEventListener("click", () => {
    if ((state.customerPoolPage || 1) > 1) {
      state.customerPoolPage--;
      loadCustomerPool();
    }
  });
  document.getElementById("btnCustomerNext").addEventListener("click", () => {
    state.customerPoolPage = (state.customerPoolPage || 1) + 1;
    loadCustomerPool();
  });

  // Refresh button
  document.getElementById("btnRefreshData").addEventListener("click", () => {
    invalidateDataCaches();
    if (state.activeView === "leader-dashboard") {
      loadLeaderDashboard(true);
    } else {
      loadViewData(state.activeView);
    }
    showToast("Dashboard synchronized with database.");
  });

  // Global table quick filter (debounced)
  let globalSearchTimeout = null;
  document.getElementById("globalSearchInput").addEventListener("input", (e) => {
    const term = e.target.value.toLowerCase().trim();
    clearTimeout(globalSearchTimeout);
    globalSearchTimeout = setTimeout(() => {
      const activeSec = document.querySelector(".view-section.active");
      if (!activeSec) return;
      activeSec.querySelectorAll("tbody tr").forEach(r => {
        const text = r.textContent.toLowerCase();
        r.style.display = text.includes(term) ? "" : "none";
      });
    }, 120);
  });
}

// ============================================================================
// CHART.JS VISUALIZATION CONTROLLERS
// ============================================================================

function formatChartCampaignLabel(name, id, hasDuplicateName) {
  const fullName = hasDuplicateName ? `${name} (#${id})` : name;
  if (fullName.length <= 24) return fullName;

  // Wrap long campaign names at word boundaries so full names display clearly on Y-axis without truncation
  const words = fullName.split(/\s+/);
  const lines = [];
  let current = "";
  for (const word of words) {
    if (!current) {
      current = word;
    } else if ((current + " " + word).length <= 24) {
      current += " " + word;
    } else {
      lines.push(current);
      current = word;
    }
  }
  if (current) lines.push(current);
  return lines.length > 1 ? lines : fullName;
}

function renderOrUpdateChart(key, canvasId, signature, buildConfig) {
  const ctx = document.getElementById(canvasId);
  if (!ctx) return;

  const existing = state.charts[key];
  if (existing && state.chartSignatures[key] === signature) {
    existing.resize();
    return;
  }

  const config = buildConfig();
  state.chartSignatures[key] = signature;

  if (existing && existing.canvas === ctx) {
    existing.data = config.data;
    existing.options = config.options;
    existing.update("none");
    existing.resize();
    return;
  }

  if (existing) {
    existing.destroy();
  }
  state.charts[key] = new Chart(ctx, config);
}

function renderCampaignPerformanceChart(campaigns) {
  const ctx = document.getElementById("chartCampaignPerformance");
  if (!ctx) return;

  const validCampaigns = Array.isArray(campaigns) ? campaigns.filter(Boolean) : [];
  const withActivity = validCampaigns.filter(
    c => Number(c.completed_calls ?? c.calls_completed ?? 0) > 0 || Number(c.successful_subscriptions ?? c.subscriptions ?? 0) > 0
  );
  const slice = (withActivity.length ? withActivity : validCampaigns).slice(0, 6);

  // Dynamically adjust chart wrapper height based on number of displayed campaigns
  const wrapper = ctx.parentElement;
  if (wrapper) {
    const rowCount = Math.max(1, slice.length);
    const dynamicHeight = Math.max(240, rowCount * 54 + 64);
    wrapper.style.height = `${dynamicHeight}px`;
  }

  // Detect duplicate campaign names in the visible slice so each row is uniquely labeled
  const nameCounts = {};
  slice.forEach(c => {
    const nm = (c.name || `Campaign #${c.id}`).trim();
    nameCounts[nm] = (nameCounts[nm] || 0) + 1;
  });

  const labels = slice.length
    ? slice.map(c => {
        const nm = (c.name || `Campaign #${c.id}`).trim();
        return formatChartCampaignLabel(nm, c.id, nameCounts[nm] > 1);
      })
    : ["No Campaigns"];

  const callsData = slice.length
    ? slice.map(c => Math.max(0, Number(c.completed_calls ?? c.calls_completed ?? 0) || 0))
    : [0];
  const subsData = slice.length
    ? slice.map(c => Math.max(0, Number(c.successful_subscriptions ?? c.subscriptions ?? 0) || 0))
    : [0];

  const maxValue = Math.max(0, ...callsData, ...subsData);
  const sig = JSON.stringify({
    labels,
    callsData,
    subsData,
    rates: slice.map(c => Number(c.conversion_rate ?? 0))
  });

  renderOrUpdateChart("campaignPerf", "chartCampaignPerformance", sig, () => ({
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Completed Calls",
          data: callsData,
          backgroundColor: "#1e40af",
          borderRadius: 5,
          barPercentage: 0.78,
          categoryPercentage: 0.76,
          maxBarThickness: 18
        },
        {
          label: "Subscriptions",
          data: subsData,
          backgroundColor: "#10b981",
          borderRadius: 5,
          barPercentage: 0.78,
          categoryPercentage: 0.76,
          maxBarThickness: 18
        }
      ]
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 100,
      interaction: {
        mode: "index",
        axis: "y",
        intersect: false
      },
      plugins: {
        legend: {
          position: "top",
          labels: { boxWidth: 12, font: { size: 11, family: "Inter" } }
        },
        tooltip: {
          callbacks: {
            title: (items) => {
              if (!items.length || !slice[items[0].dataIndex]) return items[0]?.label || "";
              const camp = slice[items[0].dataIndex];
              return `${camp.name} (#${camp.id})`;
            },
            label: (context) => {
              const val = context.parsed.x ?? 0;
              return ` ${context.dataset.label}: ${val}`;
            },
            afterBody: (items) => {
              if (!items.length || !slice[items[0].dataIndex]) return "";
              const camp = slice[items[0].dataIndex];
              const rate = Number(camp.conversion_rate ?? 0);
              return `Conversion Rate: ${rate}%`;
            }
          }
        }
      },
      scales: {
        x: {
          beginAtZero: true,
          suggestedMax: maxValue > 0 ? undefined : 5,
          ticks: {
            precision: 0,
            font: { size: 11, family: "Inter" }
          },
          grid: { color: "#f1f5f9" }
        },
        y: {
          grid: { display: false },
          ticks: {
            autoSkip: false,
            font: { size: 11, family: "Inter" }
          }
        }
      }
    }
  }));
}

function renderPriorityDistributionChart(distribution) {
  const values = [distribution.High || 0, distribution.Medium || 0, distribution.Low || 0];
  const sig = JSON.stringify(values);
  renderOrUpdateChart("priorityDist", "chartPriorityDistribution", sig, () => ({
    type: "doughnut",
    data: {
      labels: ["High Priority", "Medium Priority", "Low Priority"],
      datasets: [{
        data: values,
        backgroundColor: ["#ef4444", "#f59e0b", "#64748b"],
        borderWidth: 2,
        borderColor: "#ffffff"
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 100,
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11, family: "Inter" } } }
      },
      cutout: "66%"
    }
  }));
}

function renderAgentPerformanceChart(agentPerformance) {
  const labels = agentPerformance.map(a => a.agent_name.split(" ")[0]);
  const callsCompleted = agentPerformance.map(a => a.calls_completed);
  const subscriptions = agentPerformance.map(a => a.successful_subscriptions);
  const sig = JSON.stringify({ labels, callsCompleted, subscriptions });

  renderOrUpdateChart("agentPerf", "chartAgentPerformance", sig, () => ({
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Calls Completed",
          data: callsCompleted,
          backgroundColor: "#3b82f6",
          borderRadius: 6
        },
        {
          label: "Subscriptions",
          data: subscriptions,
          backgroundColor: "#10b981",
          borderRadius: 6
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 100,
      plugins: {
        legend: { position: "top", labels: { boxWidth: 12, font: { size: 11, family: "Inter" } } }
      },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0, font: { size: 11, family: "Inter" } }, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false }, ticks: { font: { size: 11, family: "Inter" } } }
      }
    }
  }));
}

function renderAnalyticsAgentsChart(agentPerformance) {
  const labels = agentPerformance.map(a => a.agent_name);
  const rates = agentPerformance.map(a => a.conversion_rate);
  const sig = JSON.stringify({ labels, rates });

  renderOrUpdateChart("analyticsAgents", "chartAnalyticsAgents", sig, () => ({
    type: "bar",
    data: {
      labels: labels,
      datasets: [{
        label: "Conversion Rate (%)",
        data: rates,
        backgroundColor: "#0d9488",
        borderRadius: 6
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 100,
      scales: {
        y: { beginAtZero: true, max: 100, ticks: { callback: v => v + "%" }, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false } }
      }
    }
  }));
}

function renderAnalyticsOutcomesChart(distribution) {
  const labels = Object.keys(distribution);
  const values = Object.values(distribution);
  const sig = JSON.stringify({ labels, values });

  renderOrUpdateChart("analyticsOutcomes", "chartAnalyticsOutcomes", sig, () => ({
    type: "pie",
    data: {
      labels: labels,
      datasets: [{
        data: values,
        backgroundColor: ["#10b981", "#3b82f6", "#f59e0b", "#94a3b8", "#ef4444"],
        borderColor: "#ffffff",
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      resizeDelay: 100,
      layout: { padding: 8 },
      plugins: {
        legend: {
          position: "bottom",
          labels: { boxWidth: 12, font: { size: 11, family: "Inter" } }
        }
      }
    }
  }));
}

// ============================================================================
// INITIALIZATION
// ============================================================================

document.addEventListener("DOMContentLoaded", () => {
  setupEventListeners();
  navigateToView("leader-dashboard");
});