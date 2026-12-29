import { apiFetch } from './api.js';
import { esc, formatDate, priorityBadge, roleLabel, statusBadge } from './format.js';

export async function renderManageTab(container, ctx) {
  const { user, todayDhaka, showToast, openModal, closeModal, confirmDialog, onSessionExpired } = ctx;
  const isAdmin = user.role === 'admin';

  let tasks = [];
  let summary = { assigned: 0, pending: 0, completed: 0, overdue: 0 };
  let team = [];
  let filterEmployee = '';
  let filterStatus = '';
  let loading = true;
  let errorMsg = '';

  async function loadAll() {
    loading = true;
    errorMsg = '';
    draw();
    try {
      const params = new URLSearchParams();
      if (filterEmployee) params.set('employee_id', filterEmployee);
      if (filterStatus) params.set('status', filterStatus);
      const query = params.toString() ? `?${params.toString()}` : '';
      const [taskData, teamData] = await Promise.all([
        apiFetch(`/api/tasks${query}`),
        apiFetch('/api/team'),
      ]);
      tasks = taskData.tasks || [];
      summary = taskData.summary || summary;
      team = teamData.users || [];
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
      errorMsg = err.message || 'Could not load management data.';
    } finally {
      loading = false;
      draw();
    }
  }

  function openEditModal(task, approvedUsers) {
    openModal({
      title: 'Edit task',
      bodyHtml: `
        <form id="edit-task-form" class="auth-form">
          <div class="field">
            <label for="edit-desc">Description</label>
            <input id="edit-desc" name="description" type="text" required maxlength="500" value="${esc(task.description)}" />
          </div>
          <div class="form-grid cols-2">
            <div class="field">
              <label for="edit-assignee">Assigned to</label>
              <select id="edit-assignee" name="assigned_to" required>
                ${approvedUsers.map((u) => `
                  <option value="${u.id}" ${u.id === task.assigned_to ? 'selected' : ''}>${esc(u.full_name)} (${esc(roleLabel(u.role))})</option>
                `).join('')}
              </select>
            </div>
            <div class="field">
              <label for="edit-priority">Priority</label>
              <select id="edit-priority" name="priority">
                <option value="high" ${task.priority === 'high' ? 'selected' : ''}>High</option>
                <option value="medium" ${task.priority === 'medium' ? 'selected' : ''}>Medium</option>
                <option value="low" ${task.priority === 'low' ? 'selected' : ''}>Low</option>
              </select>
            </div>
            <div class="field">
              <label for="edit-deadline">Deadline</label>
              <input id="edit-deadline" name="deadline" type="date" required value="${esc(task.deadline)}" />
            </div>
            <div class="field">
              <label for="edit-status">Status</label>
              <select id="edit-status" name="status">
                <option value="assigned" ${task.status === 'assigned' ? 'selected' : ''}>Assigned</option>
                <option value="pending" ${task.status === 'pending' ? 'selected' : ''}>Pending</option>
                <option value="completed" ${task.status === 'completed' ? 'selected' : ''}>Completed</option>
              </select>
            </div>
          </div>
          <div class="inline-controls" style="justify-content:flex-end; margin-top:6px;">
            <button type="button" class="btn btn-secondary" id="edit-cancel-btn">Cancel</button>
            <button type="submit" class="btn btn-primary">Save changes</button>
          </div>
        </form>
      `,
      onMount: (root) => {
        root.querySelector('#edit-cancel-btn').addEventListener('click', closeModal);
        root.querySelector('#edit-task-form').addEventListener('submit', async (event) => {
          event.preventDefault();
          const f = event.currentTarget;
          try {
            await apiFetch(`/api/tasks/${task.id}`, {
              method: 'PATCH',
              body: {
                description: f.description.value.trim(),
                assigned_to: Number(f.assigned_to.value),
                priority: f.priority.value,
                deadline: f.deadline.value,
                status: f.status.value,
              },
            });
            closeModal();
            showToast('Task updated.', 'success');
            await loadAll();
          } catch (err) {
            showToast(err.message || 'Could not update task.', 'error');
          }
        });
      },
    });
  }

  function draw() {
    const approvedUsers = team.filter((u) => u.approved);
    const pendingUsers = team.filter((u) => !u.approved);

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Team &amp; Task Management</h2>
          <p class="page-subtitle">Assign tasks, track progress across the team, and approve new accounts.</p>
        </div>
      </div>

      ${errorMsg ? `<div class="alert alert-error">${esc(errorMsg)}</div>` : ''}

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">Assigned</div>
          <div class="stat-value">${summary.assigned}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">Pending</div>
          <div class="stat-value">${summary.pending}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">Completed</div>
          <div class="stat-value">${summary.completed}</div>
        </div>
        <div class="stat-card danger">
          <div class="stat-label">Overdue</div>
          <div class="stat-value">${summary.overdue}</div>
        </div>
        <div class="stat-card accent">
          <div class="stat-label">Awaiting approval</div>
          <div class="stat-value">${pendingUsers.length}</div>
        </div>
      </div>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Assign a task</h3>
            <p class="card-subtitle">Assign work to any approved team member.</p>
          </div>
        </div>
        <form id="assign-task-form" class="form-grid">
          <div class="field span-2">
            <label for="mgr-task-desc">Task description</label>
            <input id="mgr-task-desc" name="description" type="text" required maxlength="500" placeholder="e.g. Prepare monthly Yamaha digital piano sales report" />
          </div>
          <div class="field">
            <label for="mgr-task-assignee">Assign to</label>
            <select id="mgr-task-assignee" name="assigned_to" required>
              ${approvedUsers.length === 0 ? '<option value="">No approved users</option>' : approvedUsers.map((u) => `
                <option value="${u.id}">${esc(u.full_name)} (${esc(roleLabel(u.role))})</option>
              `).join('')}
            </select>
          </div>
          <div class="field">
            <label for="mgr-task-priority">Priority</label>
            <select id="mgr-task-priority" name="priority">
              <option value="high">High</option>
              <option value="medium" selected>Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <div class="field">
            <label for="mgr-task-deadline">Deadline</label>
            <input id="mgr-task-deadline" name="deadline" type="date" required value="${esc(todayDhaka || '')}" />
          </div>
          <div class="field">
            <button type="submit" class="btn btn-primary" ${approvedUsers.length === 0 ? 'disabled' : ''}>Assign task</button>
          </div>
        </form>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">All tasks</h3>
            <p class="card-subtitle">Sorted by priority (High → Medium → Low), then earliest deadline.</p>
          </div>
          <div class="inline-controls">
            <select id="filter-employee" aria-label="Filter by employee">
              <option value="">All employees</option>
              ${approvedUsers.map((u) => `
                <option value="${u.id}" ${String(u.id) === filterEmployee ? 'selected' : ''}>${esc(u.full_name)}</option>
              `).join('')}
            </select>
            <select id="filter-status" aria-label="Filter by status">
              <option value="" ${filterStatus === '' ? 'selected' : ''}>All statuses</option>
              <option value="assigned" ${filterStatus === 'assigned' ? 'selected' : ''}>Assigned</option>
              <option value="pending" ${filterStatus === 'pending' ? 'selected' : ''}>Pending</option>
              <option value="completed" ${filterStatus === 'completed' ? 'selected' : ''}>Completed</option>
              <option value="overdue" ${filterStatus === 'overdue' ? 'selected' : ''}>Overdue</option>
            </select>
            <button type="button" class="btn btn-secondary btn-sm" id="mgr-refresh-btn">Refresh</button>
          </div>
        </div>

        ${loading ? '<div class="empty-state"><p>Loading tasks…</p></div>' : tasks.length === 0 ? `
          <div class="empty-state">
            <strong>No tasks match the current filter</strong>
            <span>Adjust filters above or assign a new task.</span>
          </div>
        ` : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Assigned to</th>
                  <th>Priority</th>
                  <th>Deadline</th>
                  <th>State</th>
                  <th>Added by</th>
                  <th class="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                ${tasks.map((task) => `
                  <tr>
                    <td>${esc(task.description)}</td>
                    <td>
                      <div class="fw-600">${esc(task.assigned_to_name)}</div>
                      <div class="text-muted" style="font-size:12px;">${esc(task.assigned_to_designation || '')}</div>
                    </td>
                    <td>${priorityBadge(task.priority)}</td>
                    <td class="num">${formatDate(task.deadline)}</td>
                    <td>${statusBadge(task.status, task.is_overdue)}</td>
                    <td>${esc(task.added_by_label)}</td>
                    <td class="text-right">
                      <div class="inline-controls" style="justify-content:flex-end;">
                        <button type="button" class="btn btn-secondary btn-sm edit-task-btn" data-id="${task.id}">Edit</button>
                        <button type="button" class="btn btn-danger btn-sm delete-task-btn" data-id="${task.id}">Delete</button>
                      </div>
                    </td>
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
            <h3 class="card-title">Team directory &amp; approvals</h3>
            <p class="card-subtitle">${isAdmin ? 'Approve pending accounts and manage user roles.' : 'Approve pending accounts. Role changes require an administrator.'}</p>
          </div>
        </div>
        ${team.length === 0 ? '<div class="empty-state"><strong>No users found</strong></div>' : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Designation</th>
                  <th>Status</th>
                  <th>Role</th>
                  <th class="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                ${team.map((member) => `
                  <tr>
                    <td class="fw-600">${esc(member.full_name)}</td>
                    <td class="text-muted">${esc(member.email)}</td>
                    <td>${esc(member.designation || '—')}</td>
                    <td>
                      ${member.approved
                        ? '<span class="badge badge-approved">Approved</span>'
                        : '<span class="badge badge-pending">Pending</span>'}
                    </td>
                    <td>
                      ${isAdmin ? `
                        <select class="status-select role-select" data-user-id="${member.id}" aria-label="Role for ${esc(member.full_name)}">
                          <option value="employee" ${member.role === 'employee' ? 'selected' : ''}>Employee</option>
                          <option value="manager" ${member.role === 'manager' ? 'selected' : ''}>Manager</option>
                          <option value="admin" ${member.role === 'admin' ? 'selected' : ''}>Admin</option>
                        </select>
                      ` : `<span class="badge badge-neutral">${esc(roleLabel(member.role))}</span>`}
                    </td>
                    <td class="text-right">
                      ${!member.approved ? `
                        <button type="button" class="btn btn-success btn-sm approve-user-btn" data-user-id="${member.id}">Approve</button>
                      ` : '<span class="text-muted">—</span>'}
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `}
      </section>
    `;

    container.querySelector('#filter-employee').addEventListener('change', (e) => {
      filterEmployee = e.target.value;
      loadAll();
    });
    container.querySelector('#filter-status').addEventListener('change', (e) => {
      filterStatus = e.target.value;
      loadAll();
    });
    container.querySelector('#mgr-refresh-btn').addEventListener('click', loadAll);

    container.querySelector('#assign-task-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      try {
        await apiFetch('/api/tasks', {
          method: 'POST',
          body: {
            description: form.description.value.trim(),
            assigned_to: Number(form.assigned_to.value),
            priority: form.priority.value,
            deadline: form.deadline.value,
          },
        });
        showToast('Task assigned successfully.', 'success');
        await loadAll();
      } catch (err) {
        if (err.status === 401) return onSessionExpired();
        showToast(err.message || 'Could not assign task.', 'error');
      }
    });

    container.querySelectorAll('.edit-task-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const task = tasks.find((t) => t.id === Number(btn.dataset.id));
        if (task) openEditModal(task, approvedUsers);
      });
    });

    container.querySelectorAll('.delete-task-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const task = tasks.find((t) => t.id === Number(btn.dataset.id));
        if (!task) return;
        const ok = await confirmDialog({
          title: 'Delete task',
          message: `Delete "${task.description}" assigned to ${task.assigned_to_name}? This cannot be undone.`,
          confirmLabel: 'Delete',
        });
        if (!ok) return;
        try {
          await apiFetch(`/api/tasks/${task.id}`, { method: 'DELETE' });
          showToast('Task deleted.', 'success');
          await loadAll();
        } catch (err) {
          showToast(err.message || 'Could not delete task.', 'error');
        }
      });
    });

    container.querySelectorAll('.approve-user-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const userId = Number(btn.dataset.userId);
        btn.disabled = true;
        try {
          await apiFetch(`/api/team/${userId}/approve`, { method: 'POST' });
          showToast('Account approved.', 'success');
          await loadAll();
        } catch (err) {
          showToast(err.message || 'Could not approve account.', 'error');
          btn.disabled = false;
        }
      });
    });

    container.querySelectorAll('.role-select').forEach((select) => {
      select.addEventListener('change', async () => {
        const userId = Number(select.dataset.userId);
        const role = select.value;
        select.disabled = true;
        try {
          await apiFetch(`/api/team/${userId}/role`, {
            method: 'PATCH',
            body: { role },
          });
          showToast('User role updated.', 'success');
          await loadAll();
        } catch (err) {
          showToast(err.message || 'Could not update role.', 'error');
          await loadAll();
        }
      });
    });
  }

  await loadAll();
}
