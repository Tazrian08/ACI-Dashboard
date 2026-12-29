import { apiFetch } from './api.js';
import {
  addDaysIso,
  esc,
  formatDate,
  formatNumber,
  formatPct,
  priorityBadge,
  roleLabel,
  scoreBar,
  shiftMonthIso,
  statusBadge,
} from './format.js';

export async function renderPerformanceTab(container, ctx) {
  const { user, todayDhaka, showToast, openModal, closeModal, confirmDialog, onSessionExpired } = ctx;
  const isManager = user.role === 'manager' || user.role === 'admin';

  let directory = [];
  let selectedEmployeeId = user.id;
  let periodType = 'month';
  let anchorDate = todayDhaka || new Date().toISOString().slice(0, 10);
  let data = null;
  let loading = true;
  let errorMsg = '';

  async function initDirectory() {
    if (!isManager) return;
    try {
      const dir = await apiFetch('/api/directory');
      directory = dir.users || [];
      if (!directory.some((u) => u.id === selectedEmployeeId) && directory.length > 0) {
        selectedEmployeeId = directory[0].id;
      }
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
    }
  }

  async function loadPerformance() {
    loading = true;
    errorMsg = '';
    draw();
    try {
      const params = new URLSearchParams({
        employee_id: String(selectedEmployeeId),
        period_type: periodType,
        anchor_date: anchorDate,
      });
      data = await apiFetch(`/api/performance?${params.toString()}`);
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
      errorMsg = err.message || 'Could not load performance data.';
      data = null;
    } finally {
      loading = false;
      draw();
    }
  }

  function openKpiModal(kpi = null) {
    openModal({
      title: kpi ? 'Update KPI' : 'Add KPI',
      bodyHtml: `
        <form id="kpi-form" class="auth-form">
          <div class="field">
            <label for="kpi-title">KPI title</label>
            <input id="kpi-title" name="title" type="text" required maxlength="200" value="${esc(kpi ? kpi.title : '')}" placeholder="e.g. Monthly guitar sales units" />
          </div>
          <div class="form-grid cols-2">
            <div class="field">
              <label for="kpi-target">Target</label>
              <input id="kpi-target" name="target" type="number" step="any" min="0.01" required value="${esc(kpi ? kpi.target : '')}" />
            </div>
            <div class="field">
              <label for="kpi-actual">Actual</label>
              <input id="kpi-actual" name="actual" type="number" step="any" min="0" required value="${esc(kpi ? kpi.actual : '0')}" />
            </div>
          </div>
          <p class="field-hint">Per-KPI score is capped at 100%: min(actual ÷ target, 1) × 100.</p>
          <div class="inline-controls" style="justify-content:flex-end;">
            <button type="button" class="btn btn-secondary" id="kpi-cancel-btn">Cancel</button>
            <button type="submit" class="btn btn-primary">${kpi ? 'Save changes' : 'Create KPI'}</button>
          </div>
        </form>
      `,
      onMount: (root) => {
        root.querySelector('#kpi-cancel-btn').addEventListener('click', closeModal);
        root.querySelector('#kpi-form').addEventListener('submit', async (event) => {
          event.preventDefault();
          const f = event.currentTarget;
          try {
            if (kpi) {
              await apiFetch(`/api/kpis/${kpi.id}`, {
                method: 'PATCH',
                body: {
                  title: f.title.value.trim(),
                  target: Number(f.target.value),
                  actual: Number(f.actual.value),
                },
              });
              showToast('KPI updated.', 'success');
            } else {
              await apiFetch('/api/kpis', {
                method: 'POST',
                body: {
                  employee_id: selectedEmployeeId,
                  title: f.title.value.trim(),
                  period_type: periodType,
                  anchor_date: anchorDate,
                  target: Number(f.target.value),
                  actual: Number(f.actual.value),
                },
              });
              showToast('KPI added.', 'success');
            }
            closeModal();
            await loadPerformance();
          } catch (err) {
            showToast(err.message || 'Could not save KPI.', 'error');
          }
        });
      },
    });
  }

  function draw() {
    const metrics = data?.metrics;
    const period = data?.period;
    const kpis = data?.kpis || [];
    const periodTasks = data?.tasks || [];

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Performance &amp; KPIs</h2>
          <p class="page-subtitle">Weekly periods run Sunday–Saturday; monthly periods cover the calendar month (Asia/Dhaka).</p>
        </div>
        <div class="inline-controls">
          ${isManager ? `
            <select id="perf-employee" aria-label="Select employee">
              ${directory.map((u) => `
                <option value="${u.id}" ${u.id === selectedEmployeeId ? 'selected' : ''}>${esc(u.full_name)} (${esc(roleLabel(u.role))})</option>
              `).join('')}
            </select>
          ` : ''}
          <select id="perf-period-type" aria-label="Period type">
            <option value="week" ${periodType === 'week' ? 'selected' : ''}>Weekly (Sun–Sat)</option>
            <option value="month" ${periodType === 'month' ? 'selected' : ''}>Monthly</option>
          </select>
          <button type="button" class="btn btn-secondary btn-sm" id="perf-prev-btn" aria-label="Previous period">&larr;</button>
          <input id="perf-anchor" type="date" value="${esc(anchorDate)}" aria-label="Period date" />
          <button type="button" class="btn btn-secondary btn-sm" id="perf-next-btn" aria-label="Next period">&rarr;</button>
        </div>
      </div>

      ${errorMsg ? `<div class="alert alert-error">${esc(errorMsg)}</div>` : ''}

      ${loading ? '<div class="empty-state"><p>Loading performance summary…</p></div>' : data ? `
        <div class="alert alert-info">
          Showing <strong>${esc(data.employee.full_name)}</strong> ·
          <strong>${period.period_type === 'week' ? 'Week' : 'Month'}</strong>:
          ${formatDate(period.period_start)} to ${formatDate(period.period_end)}
        </div>

        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-label">Tasks due</div>
            <div class="stat-value">${metrics.tasks_due}</div>
          </div>
          <div class="stat-card success">
            <div class="stat-label">Completed</div>
            <div class="stat-value">${metrics.completed}</div>
          </div>
          <div class="stat-card info">
            <div class="stat-label">Completion %</div>
            <div class="stat-value">${formatPct(metrics.completion_pct)}</div>
            <div class="stat-hint">Completed ÷ due</div>
          </div>
          <div class="stat-card warning">
            <div class="stat-label">On-time %</div>
            <div class="stat-value">${formatPct(metrics.on_time_pct)}</div>
            <div class="stat-hint">On or before deadline</div>
          </div>
          <div class="stat-card accent">
            <div class="stat-label">Overall KPI score</div>
            <div class="stat-value">${formatPct(metrics.overall_kpi_score)}</div>
            <div class="stat-hint">Equal-weight capped avg</div>
          </div>
        </div>

        <section class="card">
          <div class="card-header">
            <div>
              <h3 class="card-title">KPIs for this period</h3>
              <p class="card-subtitle">Each KPI score is capped at 100%.</p>
            </div>
            ${isManager ? '<button type="button" class="btn btn-primary btn-sm" id="add-kpi-btn">Add KPI</button>' : ''}
          </div>
          ${kpis.length === 0 ? `
            <div class="empty-state">
              <strong>No KPIs set for this period</strong>
              <span>${isManager ? 'Click “Add KPI” to record a target for this employee.' : 'Your manager has not assigned KPIs for this period yet.'}</span>
            </div>
          ` : `
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Title</th>
                    <th class="text-right">Target</th>
                    <th class="text-right">Actual</th>
                    <th>Capped score</th>
                    ${isManager ? '<th class="text-right">Actions</th>' : ''}
                  </tr>
                </thead>
                <tbody>
                  ${kpis.map((kpi) => `
                    <tr>
                      <td class="fw-600">${esc(kpi.title)}</td>
                      <td class="text-right num">${formatNumber(kpi.target, 2)}</td>
                      <td class="text-right num">${formatNumber(kpi.actual, 2)}</td>
                      <td>${scoreBar(kpi.score)}</td>
                      ${isManager ? `
                        <td class="text-right">
                          <div class="inline-controls" style="justify-content:flex-end;">
                            <button type="button" class="btn btn-secondary btn-sm edit-kpi-btn" data-id="${kpi.id}">Edit</button>
                            <button type="button" class="btn btn-danger btn-sm delete-kpi-btn" data-id="${kpi.id}">Delete</button>
                          </div>
                        </td>
                      ` : ''}
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `}
        </section>

        <section class="card">
          <div class="card-header">
            <div>
              <h3 class="card-title">Tasks due in this period</h3>
              <p class="card-subtitle">Tasks with a deadline between ${formatDate(period.period_start)} and ${formatDate(period.period_end)}.</p>
            </div>
          </div>
          ${periodTasks.length === 0 ? `
            <div class="empty-state">
              <strong>No tasks due in this period</strong>
              <span>Completion % is shown as “—” when no tasks are due.</span>
            </div>
          ` : `
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Task</th>
                    <th>Priority</th>
                    <th>Deadline</th>
                    <th>Status</th>
                    <th>Timeliness</th>
                  </tr>
                </thead>
                <tbody>
                  ${periodTasks.map((t) => `
                    <tr>
                      <td>${esc(t.description)}</td>
                      <td>${priorityBadge(t.priority)}</td>
                      <td class="num">${formatDate(t.deadline)}</td>
                      <td>${statusBadge(t.status, false)}</td>
                      <td>
                        ${t.status !== 'completed'
                          ? '<span class="text-muted">—</span>'
                          : (t.on_time
                            ? '<span class="badge badge-completed">On time</span>'
                            : '<span class="badge badge-overdue">Late</span>')}
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `}
        </section>
      ` : ''}
    `;

    const empSel = container.querySelector('#perf-employee');
    if (empSel) {
      empSel.addEventListener('change', () => {
        selectedEmployeeId = Number(empSel.value);
        loadPerformance();
      });
    }
    container.querySelector('#perf-period-type').addEventListener('change', (e) => {
      periodType = e.target.value;
      loadPerformance();
    });
    container.querySelector('#perf-anchor').addEventListener('change', (e) => {
      if (e.target.value) {
        anchorDate = e.target.value;
        loadPerformance();
      }
    });
    container.querySelector('#perf-prev-btn').addEventListener('click', () => {
      anchorDate = periodType === 'week' ? addDaysIso(anchorDate, -7) : shiftMonthIso(anchorDate, -1);
      loadPerformance();
    });
    container.querySelector('#perf-next-btn').addEventListener('click', () => {
      anchorDate = periodType === 'week' ? addDaysIso(anchorDate, 7) : shiftMonthIso(anchorDate, 1);
      loadPerformance();
    });

    const addKpiBtn = container.querySelector('#add-kpi-btn');
    if (addKpiBtn) addKpiBtn.addEventListener('click', () => openKpiModal(null));

    container.querySelectorAll('.edit-kpi-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const kpi = kpis.find((k) => k.id === Number(btn.dataset.id));
        if (kpi) openKpiModal(kpi);
      });
    });

    container.querySelectorAll('.delete-kpi-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const kpi = kpis.find((k) => k.id === Number(btn.dataset.id));
        if (!kpi) return;
        const ok = await confirmDialog({
          title: 'Delete KPI',
          message: `Delete KPI "${kpi.title}"?`,
          confirmLabel: 'Delete',
        });
        if (!ok) return;
        try {
          await apiFetch(`/api/kpis/${kpi.id}`, { method: 'DELETE' });
          showToast('KPI deleted.', 'success');
          await loadPerformance();
        } catch (err) {
          showToast(err.message || 'Could not delete KPI.', 'error');
        }
      });
    });
  }

  await initDirectory();
  await loadPerformance();
}
