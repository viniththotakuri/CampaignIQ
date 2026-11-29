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
    job: "",
    education: "",
    housing: "",
    status: ""
  },
  activeAgentTab: "team",
  selectedCsvFile: null,
  lastImportId: null,
  viewingCustomerId: null,
  charts: {}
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
    if (tabName === "assignments") loadAssignments();
    else loadAgents();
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
      loadAgents();
      loadAssignments();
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
// 1. OVERVIEW DASHBOARD
// ============================================================================

async function syncCampaignDropdowns() {
  try {
    const data = await apiRequest("/api/campaigns", { suppressToast: true });
    const campaigns = data.campaigns || [];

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

    return campaigns;
  } catch (err) {
    return [];
  }
}

async function loadLeaderDashboard() {
  try {
    await syncCampaignDropdowns();
    const campQuery = state.overviewCampaignId ? `?campaign_id=${state.overviewCampaignId}` : "";
    const data = await apiRequest(`/api/analytics/leader-dashboard${campQuery}`);
    const analytics = data.analytics;
    const kpis = analytics.kpis;
    const custSummary = analytics.customer_summary || {};

    // 6 KPI Cards
    document.getElementById("kpiTotalCustomers").textContent = kpis.total_pool ?? kpis.total_customers;
    document.getElementById("kpiTotalCustomersSub").textContent =
      state.overviewCampaignId ? `${kpis.customers_scored} scored in campaign` : "Registered in SQLite DB";

    document.getElementById("kpiActiveCampaigns").textContent = kpis.active_campaigns ?? 0;
    document.getElementById("kpiActiveCampaignsSub").textContent = `Out of ${kpis.total_campaigns ?? 0} total campaigns`;

    document.getElementById("kpiHighPriorityLeads").textContent = kpis.high_priority_leads ?? kpis.high_priority_remaining;
    document.getElementById("kpiHighPrioritySub").textContent = `${kpis.high_priority_remaining} uncontacted remaining`;

    document.getElementById("kpiAssignedCustomers").textContent = kpis.total_assigned;
    document.getElementById("kpiAssignedSub").textContent = `${kpis.pending_calls} pending in agent queues`;

    document.getElementById("kpiCallsCompleted").textContent = kpis.calls_completed;
    document.getElementById("kpiCallsSub").textContent = `${kpis.conversion_rate}% conversion (${kpis.successful_subscriptions} subscribed)`;

    document.getElementById("kpiPendingFollowups").textContent = kpis.pending_followups;
    document.getElementById("kpiFollowupsSub").textContent = `${kpis.overdue_followups} overdue callbacks`;

    // Customer Summary Card
    document.getElementById("custSummaryTotal").textContent = custSummary.total_customers ?? kpis.total_pool ?? 0;
    document.getElementById("custSummaryPrioritized").textContent = custSummary.prioritized_customers ?? 0;
    document.getElementById("custSummaryAssigned").textContent = custSummary.assigned_customers ?? 0;
    document.getElementById("custSummaryUnassigned").textContent = custSummary.unassigned_customers ?? 0;
    document.getElementById("custSummaryNew7d").textContent = custSummary.new_customers_7d ?? 0;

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
        <div style="font-size: 0.72rem; color: var(--color-text-muted);">${c.total_prioritized} prioritized leads</div>
      </td>
      <td>
        <strong>${c.calls_completed} / ${c.target_calls}</strong>
        <div style="font-size: 0.72rem; color: var(--color-text-muted);">${c.target_progress}% goal</div>
      </td>
      <td><span class="badge ${c.status === "active" ? "badge-success" : "badge-draft"}">${c.status.toUpperCase()}</span></td>
      <td>
        ${c.status === "draft" ? `
          <button class="btn btn-sm btn-primary" onclick="launchCampaignAction(${c.id})">Launch</button>
        ` : `
          <button class="btn btn-sm btn-outline" onclick="viewCampaignPredictions(${c.id})">View</button>
        `}
      </td>
    </tr>
  `).join("");
}

// ============================================================================
// 2. CUSTOMER MANAGEMENT PAGE
// ============================================================================

async function loadCustomerPool() {
  const tbody = document.getElementById("customersTableTbody");
  if (tbody) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; padding: 2rem; color: var(--color-text-muted);"><span class="spinner-inline spinner-dark"></span> Loading customers from SQLite...</td></tr>`;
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
    if (f.job) params.set("job", f.job);
    if (f.education) params.set("education", f.education);
    if (f.housing) params.set("housing", f.housing);
    if (f.status) params.set("status", f.status);

    const data = await apiRequest(`/api/customers?${params.toString()}`);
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
        <td>${c.age}</td>
        <td><span class="badge badge-draft">${escapeHtml(c.job || "unknown")}</span></td>
        <td>
          <div style="font-weight: 500;">${escapeHtml(c.phone)}</div>
          <div style="font-size: 0.73rem; color: var(--color-text-muted);">${escapeHtml(c.contact || "not specified")}</div>
        </td>
        <td>
          <span class="badge ${c.housing === "yes" ? "badge-med" : "badge-draft"}" title="Housing Loan">H: ${escapeHtml((c.housing || "no").toUpperCase())}</span>
          <span class="badge ${c.loan === "yes" ? "badge-danger" : "badge-draft"}" title="Personal Loan">P: ${escapeHtml((c.loan || "no").toUpperCase())}</span>
        </td>
        <td>
          <span class="badge ${statusBadgeClass(c.customer_status)}">${escapeHtml(c.customer_status || "New")}</span>
          ${c.latest_priority ? `<div style="font-size: 0.72rem; color: var(--color-text-muted); margin-top: 0.2rem;">ML: ${escapeHtml(c.latest_priority)} (${c.latest_probability}%)</div>` : ""}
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

function openAddCustomerModal() {
  clearCustomerFormErrors();
  document.getElementById("customerModalTitle").textContent = "Add New Customer";
  document.getElementById("btnSubmitCustomerForm").textContent = "Save Customer";
  document.getElementById("custFormId").value = "";
  document.getElementById("customerFormElement").reset();
  document.getElementById("custDefault").value = "no";
  document.getElementById("custHousing").value = "no";
  document.getElementById("custLoan").value = "no";
  document.getElementById("custCampaign").value = "1";
  document.getElementById("custPdays").value = "999";
  document.getElementById("custPrevious").value = "0";
  document.getElementById("custPoutcome").value = "nonexistent";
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

  if (!valid) return null;

  return {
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
  submitBtn.innerHTML = `<span class="spinner-inline"></span> Saving...`;

  try {
    const isEdit = Boolean(custId);
    const url = isEdit ? `/api/customers/${custId}` : "/api/customers";
    const method = isEdit ? "PUT" : "POST";

    const res = await apiRequest(url, {
      method,
      body: payload,
      suppressToast: true
    });

    showToast(res.message || (isEdit ? "Customer updated!" : "Customer added!"));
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

async function openCustomerDetailModal(customerId) {
  try {
    const res = await apiRequest(`/api/customers/${customerId}`);
    const c = res.customer;
    state.viewingCustomerId = c.id;

    document.getElementById("detailCustName").textContent = `${c.name} (ID #${c.id})`;
    document.getElementById("detailCustSub").textContent = `Phone: ${c.phone} | Status: ${c.customer_status || "New"}`;

    const predsHtml = (c.predictions && c.predictions.length)
      ? c.predictions.map(p => `
        <div style="display:flex; justify-content:space-between; padding:0.45rem 0; border-bottom:1px solid var(--color-border-subtle); font-size:0.83rem;">
          <span>Campaign #${p.campaign_id} &bull; ${escapeHtml(p.model_used)} (${escapeHtml(p.scenario)})</span>
          <span><strong>${p.subscription_percentage}%</strong> <span class="badge ${p.priority === "High" ? "badge-high" : p.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(p.priority)}</span></span>
        </div>
      `).join("")
      : `<div style="font-size:0.82rem; color:var(--color-text-muted);">No ML campaign predictions recorded yet. Launch or re-score a campaign to generate scores.</div>`;

    const callsHtml = (c.recent_calls && c.recent_calls.length)
      ? c.recent_calls.map(l => `
        <div style="display:flex; justify-content:space-between; padding:0.45rem 0; border-bottom:1px solid var(--color-border-subtle); font-size:0.82rem;">
          <span><span class="badge ${statusBadgeClass(l.call_outcome)}">${escapeHtml(l.call_outcome)}</span> by ${escapeHtml(l.agent_name || `Agent #${l.agent_id}`)}</span>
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

function openImportCsvModal() {
  state.selectedCsvFile = null;
  state.lastImportId = null;
  const input = document.getElementById("csvFileInput");
  if (input) input.value = "";
  document.getElementById("csvSelectedFileName").textContent = "Click to select a .csv file or drag & drop here";
  document.getElementById("btnUploadCsvSubmit").disabled = true;
  document.getElementById("csvImportReportContainer").style.display = "none";
  document.getElementById("impRejectedSection").style.display = "none";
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
  if (!state.selectedCsvFile) {
    showToast("Please choose a CSV file first.", "error");
    return;
  }

  const btn = document.getElementById("btnUploadCsvSubmit");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner-inline"></span> Importing...`;

  try {
    const formData = new FormData();
    formData.append("file", state.selectedCsvFile);

    const res = await apiRequest("/api/customers/import", {
      method: "POST",
      body: formData
    });

    const report = res.import_report;
    state.lastImportId = report.import_id;

    document.getElementById("impTotalRows").textContent = report.total_rows;
    document.getElementById("impSuccessCount").textContent = report.imported_count;
    document.getElementById("impDupCount").textContent = report.duplicates_skipped;
    document.getElementById("impInvalidCount").textContent = report.invalid_rows_count;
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

    showToast(res.message || "CSV import completed!");
    if (report.imported_count > 0) {
      loadCustomerPool();
    }
  } catch (err) {
    // Error toast shown in apiRequest
  } finally {
    btn.disabled = false;
    btn.textContent = "Upload & Import CSV";
  }
}

// ============================================================================
// 3. CAMPAIGNS, PRIORITIZATION, AGENTS, ASSIGNMENTS, CALLS, FOLLOWUPS, ANALYTICS
// ============================================================================

async function loadCampaigns() {
  try {
    const data = await apiRequest("/api/campaigns");
    const campaigns = data.campaigns || [];

    const tbody = document.getElementById("allCampaignsTbody");
    if (!campaigns.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No campaigns found. Create your first campaign above.</td></tr>`;
      return;
    }

    tbody.innerHTML = campaigns.map(c => `
      <tr>
        <td><strong>#${c.id}</strong></td>
        <td>
          <div style="font-weight: 700; color: var(--color-text-primary);">${escapeHtml(c.name)}</div>
          <div style="font-size: 0.75rem; color: var(--color-text-secondary);">${escapeHtml(c.description || "Target deposit campaign")}</div>
        </td>
        <td>
          <div style="font-weight: 700;">${c.calls_completed || 0} / ${c.target_calls}</div>
          <div style="font-size: 0.72rem; color: var(--color-text-secondary);">${c.target_progress || 0}% completed</div>
        </td>
        <td><span class="badge ${c.status === "active" ? "badge-success" : "badge-draft"}">${c.status.toUpperCase()}</span></td>
        <td><strong>${c.total_prioritized}</strong> scored</td>
        <td>
          <span class="badge badge-high">${c.high_priority_count} H</span>
          <span class="badge badge-med">${c.medium_priority_count} M</span>
          <span class="badge badge-low">${c.low_priority_count} L</span>
        </td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${c.created_at ? new Date(c.created_at).toLocaleDateString() : "--"}</td>
        <td style="white-space: nowrap;">
          ${c.status === "draft" ? `
            <button class="btn btn-sm btn-primary" onclick="launchCampaignAction(${c.id})">
              Launch & Prioritize
            </button>
          ` : `
            <button class="btn btn-sm btn-outline" onclick="viewCampaignPredictions(${c.id})">
              View Queue
            </button>
            <button class="btn btn-sm btn-outline" onclick="launchCampaignAction(${c.id})" title="Re-score all customers including newly imported records">
              Re-score Pool
            </button>
          `}
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Error loading campaigns", err);
  }
}

async function launchCampaignAction(campaignId) {
  try {
    showToast("Scoring customer pool via XGBoost ML models...", "info");
    const res = await apiRequest(`/api/campaigns/${campaignId}/launch`, { method: "POST" });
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
  await syncCampaignDropdowns();
  await loadPredictions();
}

async function loadPredictions() {
  try {
    const priority = document.getElementById("selectPriorityFilter").value;
    const page = state.predictionsPage || 1;
    const pageSize = state.predictionsPageSize || 10;

    let url = `/api/campaigns/${state.activeCampaignId || 1}/prioritized-customers?page=${page}&page_size=${pageSize}`;
    if (priority) url += `&priority=${encodeURIComponent(priority)}`;

    const data = await apiRequest(url);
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
          <div style="font-size: 0.75rem; color: var(--color-text-muted);">ID: ${c.customer_id}</div>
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
        <td style="font-size: 0.8rem;">${escapeHtml(c.model_used)}</td>
        <td style="font-size: 0.8rem; color: var(--color-text-secondary);">${escapeHtml(c.scenario)}</td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Predictions load error", err);
  }
}

async function loadAssignments() {
  try {
    const data = await apiRequest(`/api/assignments?campaign_id=${state.activeCampaignId || 1}`);
    const assignments = data.assignments || [];

    const total = assignments.length;
    const pending = assignments.filter(a => a.status === "pending").length;
    const completed = assignments.filter(a => a.status === "completed").length;

    document.getElementById("kpiAssignmentsTotal").textContent = total;
    document.getElementById("kpiAssignmentsPending").textContent = pending;
    document.getElementById("kpiAssignmentsCompleted").textContent = completed;

    const tbody = document.getElementById("assignmentsListTbody");
    if (!assignments.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No customers assigned yet. Click "Distribute Unassigned Customers" above.</td></tr>`;
      return;
    }

    tbody.innerHTML = assignments.map(a => `
      <tr>
        <td>#${a.id}</td>
        <td><strong>${escapeHtml(a.customer_name)}</strong></td>
        <td>${escapeHtml(a.customer_phone)}</td>
        <td><span class="badge badge-info">${escapeHtml(a.agent_name || `Agent #${a.agent_id}`)}</span></td>
        <td><span class="badge ${a.priority === "High" ? "badge-high" : a.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(a.priority)}</span></td>
        <td><span class="badge ${a.status === "completed" ? "badge-success" : "badge-warning"}">${escapeHtml(a.status.toUpperCase())}</span></td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${a.assigned_at ? new Date(a.assigned_at).toLocaleDateString() : "--"}</td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Assignments load error", err);
  }
}

async function loadAgents() {
  try {
    const data = await apiRequest("/api/agents");
    const agents = data.agents || [];
    const tbody = document.getElementById("agentsListTbody");

    tbody.innerHTML = agents.map(a => `
      <tr>
        <td>
          <div style="font-weight: 700; color: var(--color-text-primary);">${escapeHtml(a.full_name)}</div>
          <div style="font-size: 0.75rem; color: var(--color-text-muted);">Role: Calling Agent</div>
        </td>
        <td><code>${escapeHtml(a.username)}</code></td>
        <td>${escapeHtml(a.email || "--")}</td>
        <td><strong>${a.pending_load}</strong> pending</td>
        <td>${a.calls_completed} calls</td>
        <td><span class="badge badge-success">${a.subscriptions} Subscribed</span></td>
        <td><strong>${a.calls_completed > 0 ? Math.round((a.subscriptions / a.calls_completed) * 100) : 0}%</strong></td>
        <td><span class="badge ${a.is_active ? "badge-success" : "badge-draft"}">${a.is_active ? "ACTIVE" : "INACTIVE"}</span></td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agents load error", err);
  }
}

async function loadCallLogs() {
  try {
    const data = await apiRequest("/api/calls");
    const calls = data.calls || [];
    const tbody = document.getElementById("callLogsTbody");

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
  }
}

async function loadFollowups() {
  try {
    const data = await apiRequest("/api/followups");
    const followups = data.followups || [];
    const tbody = document.getElementById("followupsTbody");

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
  }
}

async function completeFollowupAction(id) {
  try {
    await apiRequest(`/api/followups/${id}/complete`, { method: "POST" });
    showToast("Follow-up marked as completed.");
    loadViewData(state.activeView);
  } catch (err) {
    // Handled in apiRequest
  }
}

async function loadAnalyticsView() {
  try {
    const campQuery = state.overviewCampaignId ? `?campaign_id=${state.overviewCampaignId}` : "";
    const data = await apiRequest(`/api/analytics/leader-dashboard${campQuery}`);
    renderAnalyticsAgentsChart(data.analytics.agent_performance || []);
    renderAnalyticsOutcomesChart(data.analytics.outcome_distribution || {});
  } catch (err) {
    console.error("Analytics view load error", err);
  }
}

// ============================================================================
// CALLING AGENT WORKSPACE METHODS (Preserved)
// ============================================================================

async function loadAgentDashboard() {
  try {
    const agentId = state.currentUser.id;
    const [analyticsData, nextCallData, queueData] = await Promise.all([
      apiRequest(`/api/analytics/agent-dashboard?agent_id=${agentId}`),
      apiRequest(`/api/agent/next-call?agent_id=${agentId}`),
      apiRequest(`/api/agent/queue?agent_id=${agentId}&status=pending`)
    ]);

    const kpis = analyticsData.analytics.personal_kpis;
    document.getElementById("kpiAgentTotalAssigned").textContent = kpis.total_assigned;
    document.getElementById("kpiAgentCallsCompleted").textContent = kpis.calls_completed;
    document.getElementById("kpiAgentSubscriptions").textContent = kpis.successful_subscriptions;
    document.getElementById("kpiAgentConversionRate").textContent = `${kpis.conversion_rate}%`;
    document.getElementById("kpiAgentFollowupsDue").textContent = kpis.followups_due;

    const nextCust = nextCallData.next_customer;
    if (nextCust) {
      state.callingCustomer = nextCust;
      document.getElementById("nextCallReason").textContent = nextCust.recommendation_reason || "Recommended Next Customer";
      document.getElementById("nextCallName").textContent = nextCust.customer_name;
      document.getElementById("nextCallPhone").textContent = `Phone: ${nextCust.customer_phone}`;
      document.getElementById("nextCallDemographics").textContent = `${nextCust.age} yrs | ${nextCust.job || "Client"}`;
      document.getElementById("nextCallPropensity").textContent = `Propensity: ${nextCust.subscription_percentage ? nextCust.subscription_percentage + "%" : "High"}`;
      document.getElementById("btnInitiateNextCall").style.display = "inline-flex";
    } else {
      state.callingCustomer = null;
      document.getElementById("nextCallReason").textContent = "Queue Completed";
      document.getElementById("nextCallName").textContent = "All Assigned Calls Completed!";
      document.getElementById("nextCallPhone").textContent = "No pending calls in queue.";
      document.getElementById("nextCallDemographics").textContent = "Check back when team leader distributes more leads.";
      document.getElementById("nextCallPropensity").textContent = "";
      document.getElementById("btnInitiateNextCall").style.display = "none";
    }

    const queue = queueData.queue || [];
    const tbody = document.getElementById("agentDashboardQueueTbody");

    if (!queue.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No pending calls remaining in your queue. Great job!</td></tr>`;
      return;
    }

    tbody.innerHTML = queue.slice(0, 5).map(q => `
      <tr>
        <td><strong>#${q.queue_position}</strong></td>
        <td><strong>${escapeHtml(q.customer_name)}</strong></td>
        <td>${escapeHtml(q.customer_phone)}</td>
        <td>${q.age} yrs, ${escapeHtml(q.job)}</td>
        <td><strong>${q.subscription_percentage ?? "--"}%</strong></td>
        <td><span class="badge ${q.priority === "High" ? "badge-high" : q.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(q.priority)}</span></td>
        <td>
          <button class="btn btn-sm btn-primary" onclick='initiateCallModal(${JSON.stringify(q).replace(/'/g, "&#39;")})'>
            Call Customer
          </button>
        </td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent dashboard load error", err);
  }
}

async function loadAgentQueueFull() {
  try {
    const data = await apiRequest(`/api/agent/queue?agent_id=${state.currentUser.id}&status=all`);
    const queue = data.queue || [];
    const tbody = document.getElementById("agentFullQueueTbody");

    if (!queue.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No customers assigned to you in this campaign yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = queue.map(q => `
      <tr>
        <td>#${q.queue_position}</td>
        <td>
          <strong>${escapeHtml(q.customer_name)}</strong>
          <div style="font-size:0.72rem; color:var(--color-text-muted);">${escapeHtml(q.marital || "")} &bull; ${escapeHtml(q.education || "")}</div>
        </td>
        <td>${escapeHtml(q.customer_phone)}</td>
        <td>${q.age} yrs, ${escapeHtml(q.job)}</td>
        <td>H: ${escapeHtml(q.housing_loan)} | L: ${escapeHtml(q.personal_loan)}</td>
        <td><strong>${q.subscription_percentage ?? "--"}%</strong></td>
        <td><span class="badge ${q.priority === "High" ? "badge-high" : q.priority === "Medium" ? "badge-med" : "badge-low"}">${escapeHtml(q.priority)}</span></td>
        <td>
          ${q.status === "pending" || q.status === "in_progress" ? `
            <button class="btn btn-sm btn-primary" onclick='initiateCallModal(${JSON.stringify(q).replace(/'/g, "&#39;")})'>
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
  }
}

async function loadAgentCallHistory() {
  try {
    const data = await apiRequest(`/api/calls?agent_id=${state.currentUser.id}`);
    const calls = data.calls || [];
    const tbody = document.getElementById("agentHistoryTbody");

    if (!calls.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">You have not completed any calls yet today.</td></tr>`;
      return;
    }

    tbody.innerHTML = calls.map(c => `
      <tr>
        <td>#${c.id}</td>
        <td><strong>${escapeHtml(c.customer_name)}</strong></td>
        <td>${escapeHtml(c.customer_phone)}</td>
        <td><span class="badge ${statusBadgeClass(c.call_outcome)}">${escapeHtml(c.call_outcome)}</span></td>
        <td>${c.duration_seconds} sec</td>
        <td style="font-size: 0.82rem; color: var(--color-text-secondary);">${escapeHtml(c.remarks || "--")}</td>
        <td style="font-size: 0.8rem; color: var(--color-text-muted);">${c.called_at ? new Date(c.called_at).toLocaleString() : "--"}</td>
      </tr>
    `).join("");
  } catch (err) {
    console.error("Agent history load error", err);
  }
}

async function loadAgentFollowups() {
  try {
    const data = await apiRequest(`/api/followups?agent_id=${state.currentUser.id}`);
    const followups = data.followups || [];
    const tbody = document.getElementById("agentFollowupsTbody");

    if (!followups.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No scheduled follow-up callbacks for your queue.</td></tr>`;
      return;
    }

    tbody.innerHTML = followups.map(f => `
      <tr>
        <td>#${f.id}</td>
        <td><strong>${escapeHtml(f.customer_name)}</strong></td>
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
    <span>${customer.age ? `${customer.age} yrs, ${escapeHtml(customer.job || "Client")}` : "Demographics verified"}</span>
    <span class="badge ${customer.priority === "High" ? "badge-high" : "badge-med"}">${escapeHtml(customer.priority || "Medium")} Propensity (${customer.subscription_percentage || 50}%)</span>
  `;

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
    const data = await apiRequest("/api/campaigns");
    const campaigns = data.campaigns || [];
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

    showToast(`Simulation complete: ${preview.total_to_assign} leads to distribute.`);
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

    showToast(`Successfully created ${data.data.total_assignments_created} assignments!`);
    closeModal("modalDistribute");
    state.activeCampaignId = parseInt(campId, 10);
    setAgentManagementTab("assignments", true);
    loadAgents();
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

  // New Campaign Modal
  const btnNewCamp = document.getElementById("btnOpenNewCampaignModal");
  if (btnNewCamp) btnNewCamp.addEventListener("click", () => openModal("modalNewCampaign"));
  const btnNewCamp2 = document.getElementById("btnOpenNewCampaignModal2");
  if (btnNewCamp2) btnNewCamp2.addEventListener("click", () => openModal("modalNewCampaign"));

  document.getElementById("btnCloseNewCampaignModal").addEventListener("click", () => closeModal("modalNewCampaign"));
  document.getElementById("btnCancelNewCampaignModal").addEventListener("click", () => closeModal("modalNewCampaign"));

  document.getElementById("btnSubmitNewCampaign").addEventListener("click", async () => {
    const name = document.getElementById("newCampName").value.trim();
    const desc = document.getElementById("newCampDescription").value.trim();
    const target = document.getElementById("newCampTarget").value;

    if (!name) {
      showToast("Please enter a campaign name.", "error");
      return;
    }

    try {
      await apiRequest("/api/campaigns", {
        method: "POST",
        body: { name, description: desc, target_calls: parseInt(target, 10) || 50 }
      });
      showToast("Campaign draft created!");
      document.getElementById("newCampName").value = "";
      document.getElementById("newCampDescription").value = "";
      closeModal("modalNewCampaign");
      loadViewData(state.activeView);
    } catch (err) {}
  });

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
  bindFilter("filterCustJob", "job");
  bindFilter("filterCustEducation", "education");
  bindFilter("filterCustHousing", "housing");
  bindFilter("filterCustStatus", "status");

  document.getElementById("btnClearCustomerFilters").addEventListener("click", () => {
    state.customerFilters = { search: "", job: "", education: "", housing: "", status: "" };
    document.getElementById("inputCustomerSearch").value = "";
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
    loadViewData(state.activeView);
    showToast("Dashboard synchronized with database.");
  });

  // Global table quick filter
  document.getElementById("globalSearchInput").addEventListener("input", (e) => {
    const term = e.target.value.toLowerCase().trim();
    const activeSec = document.querySelector(".view-section.active");
    if (!activeSec) return;
    activeSec.querySelectorAll("tbody tr").forEach(r => {
      const text = r.textContent.toLowerCase();
      r.style.display = text.includes(term) ? "" : "none";
    });
  });
}

// ============================================================================
// CHART.JS VISUALIZATION CONTROLLERS
// ============================================================================

function renderCampaignPerformanceChart(campaigns) {
  const ctx = document.getElementById("chartCampaignPerformance");
  if (!ctx) return;

  if (state.charts.campaignPerf) {
    state.charts.campaignPerf.destroy();
  }

  const slice = campaigns.slice(0, 5);
  const labels = slice.map(c => c.name.length > 16 ? c.name.slice(0, 15) + "…" : c.name);
  const callsData = slice.map(c => c.calls_completed);
  const subsData = slice.map(c => c.subscriptions);

  state.charts.campaignPerf = new Chart(ctx, {
    type: "bar",
    data: {
      labels: labels.length ? labels : ["No Campaigns"],
      datasets: [
        {
          label: "Calls Completed",
          data: callsData.length ? callsData : [0],
          backgroundColor: "#1e40af",
          borderRadius: 6
        },
        {
          label: "Subscriptions",
          data: subsData.length ? subsData : [0],
          backgroundColor: "#0d9488",
          borderRadius: 6
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "top", labels: { boxWidth: 12, font: { size: 11, family: "Inter" } } }
      },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0, font: { size: 11, family: "Inter" } }, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false }, ticks: { font: { size: 11, family: "Inter" } } }
      }
    }
  });
}

function renderPriorityDistributionChart(distribution) {
  const ctx = document.getElementById("chartPriorityDistribution");
  if (!ctx) return;

  if (state.charts.priorityDist) {
    state.charts.priorityDist.destroy();
  }

  state.charts.priorityDist = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["High Priority", "Medium Priority", "Low Priority"],
      datasets: [{
        data: [distribution.High || 0, distribution.Medium || 0, distribution.Low || 0],
        backgroundColor: ["#ef4444", "#f59e0b", "#64748b"],
        borderWidth: 2,
        borderColor: "#ffffff"
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11, family: "Inter" } } }
      },
      cutout: "66%"
    }
  });
}

function renderAgentPerformanceChart(agentPerformance) {
  const ctx = document.getElementById("chartAgentPerformance");
  if (!ctx) return;

  if (state.charts.agentPerf) {
    state.charts.agentPerf.destroy();
  }

  const labels = agentPerformance.map(a => a.agent_name.split(" ")[0]);
  const callsCompleted = agentPerformance.map(a => a.calls_completed);
  const subscriptions = agentPerformance.map(a => a.successful_subscriptions);

  state.charts.agentPerf = new Chart(ctx, {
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
      plugins: {
        legend: { position: "top", labels: { boxWidth: 12, font: { size: 11, family: "Inter" } } }
      },
      scales: {
        y: { beginAtZero: true, ticks: { precision: 0, font: { size: 11, family: "Inter" } }, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false }, ticks: { font: { size: 11, family: "Inter" } } }
      }
    }
  });
}

function renderAnalyticsAgentsChart(agentPerformance) {
  const ctx = document.getElementById("chartAnalyticsAgents");
  if (!ctx) return;

  if (state.charts.analyticsAgents) {
    state.charts.analyticsAgents.destroy();
  }

  state.charts.analyticsAgents = new Chart(ctx, {
    type: "bar",
    data: {
      labels: agentPerformance.map(a => a.agent_name),
      datasets: [{
        label: "Conversion Rate (%)",
        data: agentPerformance.map(a => a.conversion_rate),
        backgroundColor: "#0d9488",
        borderRadius: 6
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: { beginAtZero: true, max: 100, ticks: { callback: v => v + "%" }, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false } }
      }
    }
  });
}

function renderAnalyticsOutcomesChart(distribution) {
  const ctx = document.getElementById("chartAnalyticsOutcomes");
  if (!ctx) return;

  if (state.charts.analyticsOutcomes) {
    state.charts.analyticsOutcomes.destroy();
  }

  state.charts.analyticsOutcomes = new Chart(ctx, {
    type: "pie",
    data: {
      labels: Object.keys(distribution),
      datasets: [{
        data: Object.values(distribution),
        backgroundColor: ["#10b981", "#3b82f6", "#f59e0b", "#94a3b8", "#ef4444"],
        borderColor: "#ffffff",
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom" } }
    }
  });
}

// ============================================================================
// INITIALIZATION
// ============================================================================

document.addEventListener("DOMContentLoaded", () => {
  setupEventListeners();
  navigateToView("leader-dashboard");
});
