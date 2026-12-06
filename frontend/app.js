const API_BASE = "";

// Set default dates to today
document.addEventListener("DOMContentLoaded", () => {
  const today = new Date().toISOString().split("T")[0];
  if (document.getElementById("meal-date")) document.getElementById("meal-date").value = today;
  if (document.getElementById("planner-date")) document.getElementById("planner-date").value = today;
  if (document.getElementById("ctx-date")) document.getElementById("ctx-date").value = today;
  if (document.getElementById("pur-date")) document.getElementById("pur-date").value = today;

  checkHealth();
  loadMasterData();
  loadTodayMealLogs();
  loadAllReports();
  loadAuditLogs();
});

function switchTab(tabId) {
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  
  const target = document.getElementById(tabId);
  if (target) target.classList.add("active");

  const btn = Array.from(document.querySelectorAll(".tab-btn")).find(b => b.getAttribute("onclick").includes(tabId));
  if (btn) btn.classList.add("active");

  if (tabId === "tab-reports") loadAllReports();
  if (tabId === "tab-audit") loadAuditLogs();
}

async function checkHealth() {
  const badge = document.getElementById("system-status");
  try {
    const res = await fetch(`${API_BASE}/api/health`);
    const data = await res.json();
    if (data.mysql.status === "ok" && data.mongodb.status === "ok") {
      badge.className = "status-badge online";
      badge.textContent = "🟢 MySQL 8 + MongoDB Online";
    } else {
      badge.className = "status-badge error";
      badge.textContent = "⚠️ DB Connection Issue";
    }
  } catch (err) {
    badge.className = "status-badge error";
    badge.textContent = "🔴 Backend Offline";
  }
}

async function loadMasterData() {
  try {
    const [itemsRes, staffRes, vendorsRes, matsRes] = await Promise.all([
      fetch(`${API_BASE}/api/master/items`),
      fetch(`${API_BASE}/api/master/staff`),
      fetch(`${API_BASE}/api/master/vendors`),
      fetch(`${API_BASE}/api/master/raw-materials`)
    ]);

    const items = await itemsRes.json();
    const staff = await staffRes.json();
    const vendors = await vendorsRes.json();
    const materials = await matsRes.json();

    // Populate Food Items
    const itemSelect = document.getElementById("meal-item");
    if (itemSelect) {
      itemSelect.innerHTML = items.map(i => `<option value="${i.item_id}">${i.name} (${i.category} - ${i.unit})</option>`).join("");
    }
    const plannerItemSelect = document.getElementById("planner-item");
    if (plannerItemSelect) {
      plannerItemSelect.innerHTML = items.map(i => `<option value="${i.item_id}">${escapeHtml(i.name)} (${escapeHtml(i.category)} - ${escapeHtml(i.unit)})</option>`).join("");
    }

    // Populate Staff
    const staffSelect = document.getElementById("meal-staff");
    const fbStaffSelect = document.getElementById("fb-staff-id");
    const staffOptions = staff.map(s => `<option value="${s.staff_id}">${s.name} (${s.role})</option>`).join("");
    if (staffSelect) staffSelect.innerHTML = staffOptions;
    if (fbStaffSelect) fbStaffSelect.innerHTML = staffOptions;

    // Populate Vendors
    const vendorSelect = document.getElementById("pur-vendor");
    if (vendorSelect) {
      vendorSelect.innerHTML = vendors.map(v => `<option value="${v.vendor_id}">${v.name} (${v.item_category_supplied || 'Supplier'})</option>`).join("");
    }

    // Populate Raw Materials
    const matSelect = document.getElementById("pur-material");
    if (matSelect) {
      matSelect.innerHTML = materials.map(m => `<option value="${m.material_id}">${m.name} (${m.unit})</option>`).join("");
    }
  } catch (err) {
    console.error("Error loading master data:", err);
  }
}

async function loadTodayMealLogs() {
  const dateInput = document.getElementById("meal-date");
  const date = dateInput ? dateInput.value : new Date().toISOString().split("T")[0];
  try {
    const res = await fetch(`${API_BASE}/api/meals/daily/${date}`);
    const logs = await res.json();
    
    const wastageSelect = document.getElementById("wastage-log-id");
    const fbSelect = document.getElementById("fb-log-id");
    
    if (logs && logs.length > 0) {
      const wastageOptions = logs.map(l => {
        const remaining = l.remaining_leftover !== undefined ? l.remaining_leftover : l.leftover_qty;
        const isExhausted = remaining <= 0;
        const statusText = isExhausted ? "(All Leftovers Accounted For)" : `(Remaining: ${remaining} / Total Leftover: ${l.leftover_qty})`;
        return `<option value="${l.log_id}" ${isExhausted ? "disabled" : ""}>#${l.log_id}: ${l.meal_type.toUpperCase()} - ${l.item_name} ${statusText}</option>`;
      }).join("");

      const fbOptions = logs.map(l => 
        `<option value="${l.log_id}">#${l.log_id}: ${l.meal_type.toUpperCase()} - ${l.item_name}</option>`
      ).join("");

      if (wastageSelect) wastageSelect.innerHTML = wastageOptions;
      if (fbSelect) fbSelect.innerHTML = fbOptions;
    } else {
      const fallback = '<option value="">No meals logged for this date yet</option>';
      if (wastageSelect) wastageSelect.innerHTML = fallback;
      if (fbSelect) fbSelect.innerHTML = fallback;
    }
  } catch (e) {
    console.error("Failed to load daily meal logs", e);
  }
}

async function handleMealLog(e) {
  e.preventDefault();
  const btn = e.target.querySelector("button[type='submit']");
  const originalText = btn.textContent;
  btn.textContent = "⏳ Saving...";
  btn.disabled = true;

  const msg = document.getElementById("meal-log-msg");
  msg.style.display = "none";

  const payload = {
    meal_date: document.getElementById("meal-date").value,
    meal_type: document.getElementById("meal-type").value,
    item_id: parseInt(document.getElementById("meal-item").value),
    staff_id: parseInt(document.getElementById("meal-staff").value),
    qty_prepared: parseInt(document.getElementById("meal-qty-prep").value),
    qty_sold: parseInt(document.getElementById("meal-qty-sold").value),
    price_per_unit: parseFloat(document.getElementById("meal-price").value),
    customer_count_est: document.getElementById("meal-customers").value ? parseInt(document.getElementById("meal-customers").value) : null
  };

  try {
    const res = await fetch(`${API_BASE}/api/meals/log`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to save meal log");

    msg.className = "alert-msg success";
    msg.style.display = "block";
    msg.innerHTML = `✅ <strong>Recorded in MySQL!</strong><br>• Cumulative Prepared: <strong>${data.meal_log.qty_prepared}</strong> | Sold: <strong>${data.meal_log.qty_sold}</strong><br>• Current Leftover: <strong>${data.meal_log.leftover_qty}</strong> units<br>🔒 <strong>MongoDB Audit Hash:</strong> <code>${data.audit_hash.substring(0, 16)}...</code>`;
    loadTodayMealLogs();
  } catch (err) {
    msg.className = "alert-msg error";
    msg.style.display = "block";
    msg.textContent = `❌ ${err.message}`;
  } finally {
    btn.textContent = originalText;
    btn.disabled = false;
  }
}

async function handleWastage(e) {
  e.preventDefault();
  const btn = e.target.querySelector("button[type='submit']");
  const origText = btn.textContent;
  btn.textContent = "⏳ Logging...";
  btn.disabled = true;

  const msg = document.getElementById("wastage-msg");
  msg.style.display = "none";

  const logId = document.getElementById("wastage-log-id").value;
  if (!logId) {
    alert("Please select an active meal log first");
    btn.textContent = origText;
    btn.disabled = false;
    return;
  }

  const payload = {
    log_id: parseInt(logId),
    qty_wasted: parseInt(document.getElementById("wastage-qty").value),
    reason_code: document.getElementById("wastage-reason").value,
    disposal_method: document.getElementById("wastage-disposal").value
  };

  try {
    const res = await fetch(`${API_BASE}/api/meals/wastage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to log wastage");

    msg.className = "alert-msg success";
    msg.style.display = "block";
    msg.innerHTML = `✅ Wastage recorded! 🔒 Audit Hash: <code>${data.audit_hash.substring(0, 16)}...</code>`;
    document.getElementById("wastage-qty").value = "";
    loadTodayMealLogs();
  } catch (err) {
    msg.className = "alert-msg error";
    msg.style.display = "block";
    msg.textContent = `❌ ${err.message}`;
  } finally {
    btn.textContent = origText;
    btn.disabled = false;
  }
}

async function handleContext(e) {
  e.preventDefault();
  const msg = document.getElementById("ctx-msg");
  msg.style.display = "none";

  const payload = {
    date: document.getElementById("ctx-date").value,
    weather: document.getElementById("ctx-weather").value,
    is_holiday: document.getElementById("ctx-holiday").checked,
    exam_period: document.getElementById("ctx-exam").checked,
    special_event: document.getElementById("ctx-event").value,
    notes: document.getElementById("ctx-notes").value
  };

  try {
    const res = await fetch(`${API_BASE}/api/context`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error("Failed to save context");

    msg.className = "alert-msg success";
    msg.style.display = "block";
    msg.textContent = `✅ Saved context for ${data.date} in MongoDB DailyContext!`;
  } catch (err) {
    msg.className = "alert-msg error";
    msg.style.display = "block";
    msg.textContent = `❌ ${err.message}`;
  }
}

let lastPreparationPrediction = null;

async function handlePreparationPrediction(event) {
  event.preventDefault();
  const button = document.getElementById("planner-submit");
  const message = document.getElementById("planner-msg");
  const result = document.getElementById("planner-result");
  const originalText = button.textContent;
  button.disabled = true;
  button.textContent = "Calculating recommendation...";
  message.style.display = "none";
  result.innerHTML = "";

  const payload = {
    target_date: document.getElementById("planner-date").value,
    meal_type: document.getElementById("planner-meal-type").value,
    item_id: Number(document.getElementById("planner-item").value),
    weather: document.getElementById("planner-weather").value,
    is_holiday: document.getElementById("planner-holiday").checked,
    exam_period: document.getElementById("planner-exam").checked,
    special_event: document.getElementById("planner-event").value.trim(),
    notes: document.getElementById("planner-notes").value.trim()
  };

  try {
    const response = await fetch(`${API_BASE}/api/predictions/prepare`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Could not calculate a preparation recommendation.");
    lastPreparationPrediction = data;
    renderPreparationPrediction(data);
  } catch (error) {
    message.className = "alert-msg error";
    message.style.display = "block";
    message.textContent = `❌ ${error.message}`;
  } finally {
    button.disabled = false;
    button.textContent = originalText;
  }
}

function renderPreparationPrediction(data) {
  const result = document.getElementById("planner-result");
  const estimate = data.estimate;
  const itemName = escapeHtml(data.item.name);
  const unit = escapeHtml(data.item.unit);

  result.innerHTML = `
    <section class="card planner-recommendation">
      <div class="planner-result-heading">
        <div>
          <span class="planner-eyebrow">Preparation recommendation</span>
          <h2>${itemName} · ${escapeHtml(data.meal_type)} · ${escapeHtml(data.target_date)}</h2>
        </div>
        <span class="planner-confidence">${escapeHtml(estimate.confidence)}</span>
      </div>
      <div class="planner-metrics">
        <div class="planner-metric planner-primary-metric">
          <span>Recommended preparation</span>
          <strong>${formatNumber(estimate.recommended_preparation)} ${unit}</strong>
          <small>Suggested range: ${formatNumber(estimate.preparation_range[0])}–${formatNumber(estimate.preparation_range[1])} ${unit}</small>
        </div>
        <div class="planner-metric">
          <span>Estimated customers</span>
          <strong>${formatNumber(estimate.estimated_customers)}</strong>
          <small>Likely range: ${formatNumber(estimate.customers_range[0])}–${formatNumber(estimate.customers_range[1])}</small>
        </div>
        <div class="planner-metric">
          <span>Expected ${itemName} demand</span>
          <strong>${formatNumber(estimate.expected_item_demand)} ${unit}</strong>
          <small>Demand range: ${formatNumber(estimate.demand_range[0])}–${formatNumber(estimate.demand_range[1])} ${unit}</small>
        </div>
      </div>
      <button type="button" class="btn btn-primary" onclick="applyPreparationRecommendation()">Use recommendation in Meal Entry</button>
      <p class="planner-field-note">This only copies the suggested quantity into Meal Entry. It does not save a meal log or alter operational records.</p>
    </section>`;
}

function applyPreparationRecommendation() {
  if (!lastPreparationPrediction) return;
  const data = lastPreparationPrediction;
  document.getElementById("meal-date").value = data.target_date;
  document.getElementById("meal-type").value = data.meal_type;
  document.getElementById("meal-item").value = String(data.item.item_id);
  document.getElementById("meal-qty-prep").value = data.estimate.recommended_preparation;
  document.getElementById("meal-customers").value = data.estimate.estimated_customers;
  switchTab("tab-entry");
  document.getElementById("meal-qty-sold").focus();
}

async function handleFeedback(e) {
  e.preventDefault();
  const msg = document.getElementById("fb-msg");
  msg.style.display = "none";

  const logId = document.getElementById("fb-log-id").value;
  if (!logId) {
    alert("Please select a meal log to link feedback to");
    return;
  }

  const payload = {
    log_id: parseInt(logId),
    source: document.getElementById("fb-source").value,
    staff_id: document.getElementById("fb-source").value === "staff" ? parseInt(document.getElementById("fb-staff-id").value) : null,
    note_text: document.getElementById("fb-text").value
  };

  try {
    const res = await fetch(`${API_BASE}/api/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error("Failed to submit feedback");

    msg.className = "alert-msg success";
    msg.style.display = "block";
    msg.innerHTML = `✅ Feedback stored in MongoDB!<br>🏷️ Auto-matched tags: <strong>${data.tags.length ? data.tags.join(", ") : "None"}</strong>`;
    document.getElementById("fb-text").value = "";
  } catch (err) {
    msg.className = "alert-msg error";
    msg.style.display = "block";
    msg.textContent = `❌ ${err.message}`;
  }
}

async function handlePurchase(e) {
  e.preventDefault();
  const msg = document.getElementById("pur-msg");
  msg.style.display = "none";

  const payload = {
    purchase_date: document.getElementById("pur-date").value,
    vendor_id: parseInt(document.getElementById("pur-vendor").value),
    material_id: parseInt(document.getElementById("pur-material").value),
    qty_purchased: parseFloat(document.getElementById("pur-qty").value),
    cost: parseFloat(document.getElementById("pur-cost").value),
    batch_no: document.getElementById("pur-batch").value || null
  };

  try {
    const res = await fetch(`${API_BASE}/api/purchases`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to record purchase");

    msg.className = "alert-msg success";
    msg.style.display = "block";
    msg.innerHTML = `✅ Purchase recorded in MySQL! 🔒 Audit Hash: <code>${data.audit_hash.substring(0, 16)}...</code>`;
  } catch (err) {
    msg.className = "alert-msg error";
    msg.style.display = "block";
    msg.textContent = `❌ ${err.message}`;
  }
}

async function loadAllReports() {
  try {
    await Promise.all([loadMealAnalytics(), loadPurchaseAnalytics()]);
  } catch (err) {
    console.error("Error loading reports:", err);
  }
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

function tableRows(rows, mapper, emptyMessage, columns) {
  return rows.length ? rows.map(mapper).join("") :
    `<tr><td colspan="${columns}" style="text-align:center;">${emptyMessage}</td></tr>`;
}

async function loadMealAnalytics() {
  const res = await fetch(`${API_BASE}/api/analytics/meals`);
  const data = await res.json();
  const summary = data.summary || {};
  document.getElementById("meal-summary-cards").innerHTML = `
    <div class="summary-card"><span>Prepared</span><strong>${formatNumber(summary.total_prepared)}</strong></div>
    <div class="summary-card"><span>Sold / consumed</span><strong>${formatNumber(summary.total_sold)}</strong></div>
    <div class="summary-card"><span>Leftover</span><strong>${formatNumber(summary.total_leftover)}</strong></div>
    <div class="summary-card"><span>Sales revenue</span><strong>₹${formatNumber(summary.total_revenue)}</strong></div>
    <div class="summary-card"><span>Wasted</span><strong>${formatNumber(summary.total_wasted)}</strong></div>
    <div class="summary-card"><span>Wastage %</span><strong>${formatNumber(summary.wastage_percentage)}%</strong></div>`;

  document.getElementById("meal-item-table").innerHTML = tableRows(data.item_consumption || [],
    r => `<tr><td>${r.item_name}</td><td>${formatNumber(r.qty_prepared)}</td><td>${formatNumber(r.qty_sold)}</td><td>${formatNumber(r.qty_leftover)}</td></tr>`,
    "No meal data", 4);
  document.getElementById("meal-trend-table").innerHTML = tableRows(data.trends || [],
    r => `<tr><td>${r.meal_date}</td><td>${formatNumber(r.qty_prepared)}</td><td>${formatNumber(r.qty_sold)}</td><td>${formatNumber(r.qty_leftover)}</td></tr>`,
    "No meal trends", 4);
  document.getElementById("wastage-item-table").innerHTML = tableRows(data.wastage_by_item || [],
    r => `<tr><td>${r.item_name}</td><td>${formatNumber(r.qty_wasted)}</td></tr>`, "No wastage data", 2);
  document.getElementById("wastage-reason-table").innerHTML = tableRows(data.wastage_by_reason || [],
    r => `<tr><td>${r.reason_code}</td><td>${formatNumber(r.qty_wasted)}</td></tr>`, "No wastage reasons", 2);
  document.getElementById("wastage-trend-table").innerHTML = tableRows(data.wastage_trends || [],
    r => `<tr><td>${r.meal_date}</td><td>${formatNumber(r.qty_wasted)}</td></tr>`, "No wastage trends", 2);
  renderAnalyticsBars("meal-consumption-chart", data.item_consumption || [], "item_name", "qty_sold", "Sold");
  renderAnalyticsBars("meal-wastage-chart", data.wastage_by_item || [], "item_name", "qty_wasted", "Wasted");
}

async function loadPurchaseAnalytics() {
  const res = await fetch(`${API_BASE}/api/analytics/purchases`);
  const data = await res.json();
  const summary = data.summary || {};
  document.getElementById("purchase-summary-cards").innerHTML = `
    <div class="summary-card"><span>Total expenditure</span><strong>₹${formatNumber(summary.total_expenditure)}</strong></div>
    <div class="summary-card"><span>Total purchases</span><strong>${formatNumber(summary.total_purchases)}</strong></div>`;
  document.getElementById("purchase-material-table").innerHTML = tableRows(data.by_material || [],
    r => `<tr><td>${r.material_name}</td><td>${formatNumber(r.qty_purchased)} ${r.unit}</td><td>₹${formatNumber(r.total_expenditure)}</td></tr>`,
    "No purchase data", 3);
  document.getElementById("purchase-vendor-table").innerHTML = tableRows(data.by_vendor || [],
    r => `<tr><td>${r.vendor_name}</td><td>${formatNumber(r.purchase_count)}</td><td>₹${formatNumber(r.total_expenditure)}</td></tr>`,
    "No vendor data", 3);
  document.getElementById("purchase-month-table").innerHTML = tableRows(data.monthly || [],
    r => `<tr><td>${r.purchase_month}</td><td>${formatNumber(r.purchase_count)}</td><td>₹${formatNumber(r.total_expenditure)}</td></tr>`,
    "No monthly data", 3);
  document.getElementById("purchase-history-table").innerHTML = tableRows(data.history || [],
    r => `<tr><td>${r.purchase_date}</td><td>${r.vendor_name}</td><td>${r.material_name}</td><td>${formatNumber(r.qty_purchased)} ${r.unit}</td><td>₹${formatNumber(r.cost)}</td></tr>`,
    "No purchase history", 5);
  renderAnalyticsBars("purchase-material-chart", data.by_material || [], "material_name", "total_expenditure", "Spent", "₹");
}

function switchAnalyticsTab(tabName) {
  document.querySelectorAll(".analytics-tab").forEach(tab => {
    const selected = tab.id === `analytics-${tabName}`;
    tab.classList.toggle("active", selected);
    tab.hidden = !selected;
  });
  document.querySelectorAll(".secondary-tab").forEach(tab => {
    const selected = tab.dataset.analyticsTab === tabName;
    tab.classList.toggle("active", selected);
    tab.setAttribute("aria-selected", String(selected));
  });
}

const chatHistory = { meals: [], purchases: [] };

function renderAnalyticsBars(elementId, rows, labelKey, valueKey, metricLabel, prefix = "") {
  const container = document.getElementById(elementId);
  if (!container) return;
  const max = Math.max(...rows.map(row => Number(row[valueKey]) || 0), 0);
  if (!rows.length || !max) {
    container.innerHTML = `<p class="chart-empty">No ${metricLabel.toLowerCase()} data available.</p>`;
    return;
  }
  container.innerHTML = rows.slice(0, 5).map(row => {
    const value = Number(row[valueKey]) || 0;
    const width = Math.max((value / max) * 100, 2);
    return `<div class="chart-row">
      <span class="chart-label" title="${escapeHtml(row[labelKey])}">${escapeHtml(row[labelKey])}</span>
      <span class="chart-track"><span class="chart-bar" style="width:${width}%"></span></span>
      <strong class="chart-value">${escapeHtml(prefix)}${formatNumber(value)}</strong>
    </div>`;
  }).join("");
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#039;");
}

function appendChatMessage(context, role, content) {
  const container = document.getElementById(`${context === "meals" ? "meal" : "purchase"}-chat-messages`);
  const message = document.createElement("div");
  message.className = `chat-message ${role}`;
  message.innerHTML = content;
  container.appendChild(message);
  container.scrollTop = container.scrollHeight;
}

function renderStructuredReport(report) {
  let html = `<h4>${escapeHtml(report.title)}</h4>`;
  if (report.date_range) html += `<div class="report-range">${escapeHtml(report.date_range)}</div>`;
  if (report.summary && Object.keys(report.summary).length) {
    html += `<div class="report-summary">${Object.entries(report.summary).map(([key, value]) =>
      `<div><span>${escapeHtml(key)}</span><strong>${escapeHtml(typeof value === "number" ? formatNumber(value) : value)}</strong></div>`
    ).join("")}</div>`;
  }
  if (report.table) {
    html += `<div class="chat-table-wrap"><table><thead><tr>${report.table.columns.map(c => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead><tbody>`;
    html += report.table.rows.length ? report.table.rows.map(row =>
      `<tr>${row.map(cell => `<td>${escapeHtml(typeof cell === "number" ? formatNumber(cell) : cell)}</td>`).join("")}</tr>`
    ).join("") : `<tr><td colspan="${report.table.columns.length}">No matching records found.</td></tr>`;
    html += `</tbody></table></div>`;
  }
  html += `<p class="report-explanation">${escapeHtml(report.explanation || "")}</p>`;
  return html;
}

async function sendChat(event, context) {
  event.preventDefault();
  const inputId = context === "meals" ? "meal-chat-input" : "purchase-chat-input";
  const input = document.getElementById(inputId);
  const question = input.value.trim();
  if (!question) return;
  const priorHistory = chatHistory[context].slice(-6);
  appendChatMessage(context, "user", `<p>${escapeHtml(question)}</p>`);
  chatHistory[context].push({ role: "user", content: question });
  input.value = "";
  appendChatMessage(context, "assistant loading", "<p>Analyzing records...</p>");
  try {
    const res = await fetch(`${API_BASE}/api/analytics/assistant`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ context, question, history: priorHistory })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to generate report");
    const container = document.getElementById(`${context === "meals" ? "meal" : "purchase"}-chat-messages`);
    container.querySelector(".chat-message.loading")?.remove();
    appendChatMessage(context, "assistant", renderStructuredReport(data.report));
    chatHistory[context].push({ role: "assistant", report: data.report });
  } catch (err) {
    const container = document.getElementById(`${context === "meals" ? "meal" : "purchase"}-chat-messages`);
    container.querySelector(".chat-message.loading")?.remove();
    appendChatMessage(context, "assistant", `<p>${escapeHtml(err.message)}</p>`);
  }
}

function clearChat(context) {
  chatHistory[context] = [];
  document.getElementById(`${context === "meals" ? "meal" : "purchase"}-chat-messages`).innerHTML = "";
}

async function loadAuditLogs() {
  try {
    const res = await fetch(`${API_BASE}/api/audit/logs?limit=25`);
    const logs = await res.json();
    const tbody = document.querySelector("#tbl-audit tbody");
    if (tbody) {
      tbody.innerHTML = logs.map(l => `
        <tr>
          <td><span style="font-weight:600; color:#2563eb;">${l.action}</span></td>
          <td>${l.record_id}</td>
          <td>${new Date(l.timestamp).toLocaleString()}</td>
          <td class="hash-cell" title="${l.prev_hash}">${l.prev_hash}</td>
          <td class="hash-cell" title="${l.curr_hash}"><strong>${l.curr_hash}</strong></td>
        </tr>
      `).join("") || '<tr><td colspan="5" style="text-align:center;">Audit trail empty</td></tr>';
    }
  } catch (err) {
    console.error("Failed to load audit logs", err);
  }
}

async function verifyChain() {
  const banner = document.getElementById("audit-verify-result");
  banner.className = "verify-banner";
  banner.textContent = "Verifying cryptographic hash chain...";

  try {
    const res = await fetch(`${API_BASE}/api/audit/verify`);
    const result = await res.json();
    
    if (result.intact) {
      banner.className = "verify-banner valid";
      banner.innerHTML = `🛡️ <strong>Chain Verified Intact!</strong> ${result.message}<br><small>Verified ${result.total_records} records against SHA-256 block hashes.</small>`;
    } else {
      banner.className = "verify-banner invalid";
      banner.innerHTML = `🚨 <strong>Tamper Alert!</strong> ${result.reason} (Broken at record index ${result.broken_at_index}: ${result.record_id})`;
    }
    loadAuditLogs();
  } catch (err) {
    banner.className = "verify-banner invalid";
    banner.textContent = `Verification request failed: ${err.message}`;
  }
}

async function clearOldLogs() {
  const confirmed = confirm(
    "⚠️ ARE YOU SURE YOU WANT TO CLEAR OLD LOGS?\n\nThis will remove all transaction rows (meals, wastage, purchases, audit blocks, daily context, and feedback notes).\n\nYour Master Data (Food Menu, Staff, Vendors, Recipes, Raw Materials) will be safely KEPT intact."
  );
  if (!confirmed) return;

  try {
    const res = await fetch(`${API_BASE}/api/admin/clear-logs`, {
      method: "DELETE"
    });
    const data = await res.json();
    alert("✅ " + data.message);
    loadTodayMealLogs();
    loadAllReports();
    loadAuditLogs();
  } catch (err) {
    alert("❌ Error clearing logs: " + err.message);
  }
}

