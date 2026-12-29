import { apiFetch } from './api.js';
import { esc, formatDate, priorityBadge, statusBadge } from './format.js';

export async function renderEmployeeTab(container, ctx) {
  const { showToast, todayDhaka, onSessionExpired } = ctx;
  let tasks = [];
  let summary = { assigned: 0, pending: 0, completed: 0, overdue: 0 };
  let loading = true;
  let errorMsg = '';

  async function loadTasks() {
    loading = true;
    errorMsg = '';
    draw();
    try {
      const data = await apiFetch('/api/tasks/mine');
      tasks = data.tasks || [];
      summary = data.summary || summary;
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
      errorMsg = err.message || 'Could not load your tasks.';
    } finally {
      loading = false;
      draw();
    }
  }

  function draw() {
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">My Tasks</h2>
          <p class="page-subtitle">Track tasks assigned to you or add your own work items. Today (Dhaka): <strong>${formatDate(todayDhaka)}</strong></p>
        </div>
      </div>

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
      </div>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Add personal task</h3>
            <p class="card-subtitle">Starts as Assigned and is labelled as added by Self.</p>
          </div>
        </div>
        <form id="employee-task-form" class="form-grid">
          <div class="field span-2">
            <label for="emp-task-desc">Task description</label>
            <input id="emp-task-desc" name="description" type="text" required maxlength="500" placeholder="e.g. Follow up with Gulshan showroom regarding piano delivery" />
          </div>
          <div class="field">
            <label for="emp-task-priority">Priority</label>
            <select id="emp-task-priority" name="priority">
              <option value="high">High</option>
              <option value="medium" selected>Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <div class="field">
            <label for="emp-task-deadline">Deadline</label>
            <input id="emp-task-deadline" name="deadline" type="date" required value="${esc(todayDhaka || '')}" />
          </div>
          <div class="field">
            <button type="submit" class="btn btn-primary" id="emp-task-submit">Add task</button>
          </div>
        </form>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Your task list</h3>
            <p class="card-subtitle">Update the status of your tasks as work progresses.</p>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="emp-refresh-btn">Refresh</button>
        </div>

        ${errorMsg ? `<div class="alert alert-error">${esc(errorMsg)}</div>` : ''}
        ${loading ? '<div class="empty-state"><p>Loading your tasks…</p></div>' : tasks.length === 0 ? `
          <div class="empty-state">
            <strong>No tasks yet</strong>
            <span>Add a task above or check back once a manager assigns work to you.</span>
          </div>
        ` : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Description</th>
                  <th>Priority</th>
                  <th>Deadline</th>
                  <th>State</th>
                  <th>Added by</th>
                  <th>Update status</th>
                </tr>
              </thead>
              <tbody>
                ${tasks.map((task) => `
                  <tr>
                    <td>${esc(task.description)}</td>
                    <td>${priorityBadge(task.priority)}</td>
                    <td class="num">${formatDate(task.deadline)}</td>
                    <td>${statusBadge(task.status, task.is_overdue)}</td>
                    <td>${esc(task.added_by_label)}</td>
                    <td>
                      <select class="status-select" data-task-id="${task.id}" aria-label="Status for ${esc(task.description)}">
                        <option value="assigned" ${task.status === 'assigned' ? 'selected' : ''}>Assigned</option>
                        <option value="pending" ${task.status === 'pending' ? 'selected' : ''}>Pending</option>
                        <option value="completed" ${task.status === 'completed' ? 'selected' : ''}>Completed</option>
                      </select>
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `}
      </section>
    `;

    container.querySelector('#emp-refresh-btn').addEventListener('click', loadTasks);

    container.querySelector('#employee-task-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const submitBtn = container.querySelector('#emp-task-submit');
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving…';
      try {
        await apiFetch('/api/tasks', {
          method: 'POST',
          body: {
            description: form.description.value.trim(),
            priority: form.priority.value,
            deadline: form.deadline.value,
          },
        });
        showToast('Task added successfully.', 'success');
        await loadTasks();
      } catch (err) {
        if (err.status === 401) return onSessionExpired();
        showToast(err.message || 'Could not add task.', 'error');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Add task';
      }
    });

    container.querySelectorAll('.status-select').forEach((select) => {
      select.addEventListener('change', async () => {
        const taskId = Number(select.dataset.taskId);
        const newStatus = select.value;
        select.disabled = true;
        try {
          await apiFetch(`/api/tasks/${taskId}/status`, {
            method: 'PATCH',
            body: { status: newStatus },
          });
          showToast('Task status updated.', 'success');
          await loadTasks();
        } catch (err) {
          if (err.status === 401) return onSessionExpired();
          showToast(err.message || 'Could not update status.', 'error');
          await loadTasks();
        }
      });
    });
  }

  await loadTasks();
}
