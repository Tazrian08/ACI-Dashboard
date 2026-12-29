import { apiFetch } from './api.js';
import { esc, roleLabel } from './format.js';

export function renderAuthScreen(root, { onAuthenticated, getTheme, toggleTheme }) {
  let mode = 'login';
  let errorMsg = '';
  let submitting = false;

  function draw() {
    root.innerHTML = `
      <div class="auth-page">
        <div class="auth-card">
          <div class="auth-banner">
            <h1>ACI Motors · Yamaha Music</h1>
            <p>Team tasks, KPIs, sales &amp; inventory dashboard</p>
          </div>
          <div class="auth-body">
            <div class="auth-tabs" role="tablist">
              <button type="button" class="auth-tab ${mode === 'login' ? 'active' : ''}" data-mode="login">Sign in</button>
              <button type="button" class="auth-tab ${mode === 'signup' ? 'active' : ''}" data-mode="signup">Create account</button>
            </div>
            ${errorMsg ? `<div class="alert alert-error" role="alert">${esc(errorMsg)}</div>` : ''}
            <form id="auth-form" class="auth-form" novalidate>
              ${mode === 'signup' ? `
                <div class="field">
                  <label for="auth-name">Full name</label>
                  <input id="auth-name" name="full_name" type="text" required autocomplete="name" placeholder="e.g. Rafiq Hasan" />
                </div>
                <div class="field">
                  <label for="auth-designation">Designation</label>
                  <input id="auth-designation" name="designation" type="text" autocomplete="organization-title" placeholder="e.g. Sales Executive" />
                </div>
              ` : ''}
              <div class="field">
                <label for="auth-email">Email address</label>
                <input id="auth-email" name="email" type="email" required autocomplete="email" placeholder="name@example.com" />
              </div>
              <div class="field">
                <label for="auth-password">Password</label>
                <input id="auth-password" name="password" type="password" required autocomplete="${mode === 'login' ? 'current-password' : 'new-password'}" placeholder="${mode === 'login' ? 'Enter your password' : 'Minimum 8 characters'}" />
              </div>
              <button type="submit" class="btn btn-primary" ${submitting ? 'disabled' : ''}>
                ${submitting ? 'Please wait…' : (mode === 'login' ? 'Sign in' : 'Register account')}
              </button>
            </form>
            ${mode === 'signup' ? `
              <p class="field-hint" style="margin-top: 12px;">
                New accounts start as pending employees and must be approved by a manager before accessing team data.
              </p>
            ` : ''}
            <div class="auth-footer">
              <span>Asia/Dhaka time · BDT currency</span>
              <button type="button" class="btn btn-secondary btn-sm" id="auth-theme-btn">
                ${getTheme() === 'dark' ? 'Light mode' : 'Dark mode'}
              </button>
            </div>
          </div>
        </div>
      </div>
    `;

    root.querySelectorAll('.auth-tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        mode = btn.dataset.mode;
        errorMsg = '';
        draw();
      });
    });

    root.querySelector('#auth-theme-btn').addEventListener('click', () => {
      toggleTheme();
      draw();
    });

    root.querySelector('#auth-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      errorMsg = '';
      const form = event.currentTarget;
      const email = form.email.value.trim();
      const password = form.password.value;
      if (!email || !password) {
        errorMsg = 'Please enter your email address and password.';
        draw();
        return;
      }

      submitting = true;
      try {
        let data;
        if (mode === 'login') {
          data = await apiFetch('/api/auth/login', {
            method: 'POST',
            body: { email, password },
          });
        } else {
          const full_name = form.full_name.value.trim();
          const designation = form.designation.value.trim();
          if (!full_name) {
            errorMsg = 'Full name is required.';
            submitting = false;
            draw();
            return;
          }
          if (password.length < 8) {
            errorMsg = 'Password must be at least 8 characters long.';
            submitting = false;
            draw();
            return;
          }
          data = await apiFetch('/api/auth/signup', {
            method: 'POST',
            body: { full_name, designation, email, password },
          });
        }
        onAuthenticated(data.user);
      } catch (err) {
        errorMsg = err.message || 'Authentication failed.';
        submitting = false;
        draw();
      }
    });
  }

  draw();
}

export function renderPendingScreen(root, { user, onRefresh, onLogout, getTheme, toggleTheme }) {
  root.innerHTML = `
    <div class="auth-page">
      <div class="auth-card">
        <div class="auth-banner">
          <h1>Account awaiting approval</h1>
          <p>ACI Motors · Yamaha Music Dashboard</p>
        </div>
        <div class="auth-body">
          <div class="alert alert-warning">
            Hello <strong>${esc(user.full_name)}</strong>. Your account has been created and is currently waiting for a manager or administrator to approve access.
          </div>
          <p style="margin: 0 0 14px; color: var(--text-muted);">
            Once approved, you will be able to view your tasks, KPIs, products, and sales records.
          </p>
          <div style="padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface-alt); margin-bottom: 16px;">
            <div><strong>Email:</strong> ${esc(user.email)}</div>
            <div><strong>Designation:</strong> ${esc(user.designation || '—')}</div>
            <div><strong>Role:</strong> ${esc(roleLabel(user.role))}</div>
            <div><strong>Status:</strong> <span class="badge badge-pending">Pending approval</span></div>
          </div>
          <div class="inline-controls">
            <button type="button" class="btn btn-primary" id="pending-refresh-btn">Check approval status</button>
            <button type="button" class="btn btn-secondary" id="pending-logout-btn">Sign out</button>
            <button type="button" class="btn btn-secondary btn-sm" id="pending-theme-btn">
              ${getTheme() === 'dark' ? 'Light mode' : 'Dark mode'}
            </button>
          </div>
        </div>
      </div>
    </div>
  `;

  root.querySelector('#pending-refresh-btn').addEventListener('click', onRefresh);
  root.querySelector('#pending-logout-btn').addEventListener('click', onLogout);
  root.querySelector('#pending-theme-btn').addEventListener('click', () => {
    toggleTheme();
    renderPendingScreen(root, { user, onRefresh, onLogout, getTheme, toggleTheme });
  });
}
