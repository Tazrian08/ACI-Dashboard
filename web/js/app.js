import { apiFetch } from './api.js';
import { renderAuthScreen, renderPendingScreen } from './auth.js';
import { renderEmployeeTab } from './employee.js';
import { esc, roleLabel } from './format.js';
import { renderManageTab } from './manage.js';
import { renderPerformanceTab } from './performance.js';
import { renderProductsTab } from './products.js';
import { renderSalesTab } from './sales.js';

const THEME_KEY = 'aci_yamaha_theme';
const appRoot = document.getElementById('app');
const toastContainer = document.getElementById('toast-container');
const modalRoot = document.getElementById('modal-root');

const state = {
  user: null,
  todayDhaka: null,
  openingDate: '2026-12-28',
  activeTab: 'employee',
};

function getTheme() {
  return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
}

function toggleTheme() {
  const next = getTheme() === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch (_err) {
    // Ignore storage quota errors
  }
  const btn = document.getElementById('theme-toggle-btn');
  if (btn) btn.textContent = next === 'dark' ? 'Light mode' : 'Dark mode';
}

export function showToast(message, type = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = message;
  toastContainer.appendChild(el);
  window.setTimeout(() => {
    el.remove();
  }, 4200);
}

export function closeModal() {
  modalRoot.innerHTML = '';
}

export function openModal({ title, bodyHtml, footerHtml = '', wide = false, onMount }) {
  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop" role="dialog" aria-modal="true">
      <div class="modal-panel ${wide ? 'wide' : ''}">
        <div class="modal-header">
          <h3>${esc(title)}</h3>
          <button type="button" class="icon-btn" id="modal-close-btn" aria-label="Close">&times;</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ''}
      </div>
    </div>
  `;
  const backdrop = document.getElementById('modal-backdrop');
  const closeBtn = document.getElementById('modal-close-btn');
  closeBtn.addEventListener('click', closeModal);
  backdrop.addEventListener('click', (event) => {
    if (event.target === backdrop) closeModal();
  });
  if (typeof onMount === 'function') {
    onMount(backdrop);
  }
}

export function confirmDialog({ title = 'Confirm action', message, confirmLabel = 'Confirm', danger = true }) {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value) => {
      if (settled) return;
      settled = true;
      closeModal();
      resolve(value);
    };
    openModal({
      title,
      bodyHtml: `<p style="margin:0; line-height:1.6;">${esc(message)}</p>`,
      footerHtml: `
        <button type="button" class="btn btn-secondary" id="confirm-cancel-btn">Cancel</button>
        <button type="button" class="btn ${danger ? 'btn-danger' : 'btn-primary'}" id="confirm-ok-btn">${esc(confirmLabel)}</button>
      `,
      onMount: (root) => {
        root.querySelector('#confirm-cancel-btn').addEventListener('click', () => finish(false));
        root.querySelector('#modal-close-btn').addEventListener('click', () => finish(false));
        root.querySelector('#confirm-ok-btn').addEventListener('click', () => finish(true));
      },
    });
  });
}

function getAvailableTabs(user) {
  const isManager = user && (user.role === 'manager' || user.role === 'admin');
  const tabs = [{ id: 'employee', label: 'Employee' }];
  if (isManager) {
    tabs.push({ id: 'manage', label: 'Manage' });
  }
  tabs.push(
    { id: 'performance', label: 'Performance' },
    { id: 'sales', label: 'Sales' },
    { id: 'products', label: 'Products' },
  );
  return tabs;
}

function readHashTab(user) {
  const tabs = getAvailableTabs(user);
  const raw = window.location.hash.replace(/^#\/?/, '').trim().toLowerCase();
  const match = tabs.find((t) => t.id === raw);
  return match ? match.id : tabs[0].id;
}

async function handleLogout() {
  try {
    await apiFetch('/api/auth/logout', { method: 'POST' });
  } catch (_err) {
    // Proceed to clear local UI state
  }
  state.user = null;
  window.location.hash = '';
  renderAuth();
}

function renderAuth() {
  renderAuthScreen(appRoot, {
    getTheme,
    toggleTheme,
    onAuthenticated: async () => {
      await bootstrapSession();
    },
  });
}

function renderShell() {
  const tabs = getAvailableTabs(state.user);
  state.activeTab = readHashTab(state.user);
  if (!window.location.hash || window.location.hash.replace(/^#\/?/, '') !== state.activeTab) {
    window.history.replaceState(null, '', `#/${state.activeTab}`);
  }

  appRoot.innerHTML = `
    <header class="site-header">
      <div class="header-inner">
        <div class="header-top">
          <div class="brand">
            <div class="brand-mark">YM</div>
            <div>
              <h1 class="brand-title">ACI Motors · Yamaha Music</h1>
              <p class="brand-sub">Operations &amp; Performance Dashboard</p>
            </div>
          </div>
          <div class="header-actions">
            <div class="user-pill">
              <span>${esc(state.user.full_name)}</span>
              <span class="role-chip">${esc(roleLabel(state.user.role))}</span>
            </div>
            <button type="button" class="header-btn" id="theme-toggle-btn">
              ${getTheme() === 'dark' ? 'Light mode' : 'Dark mode'}
            </button>
            <button type="button" class="header-btn" id="logout-btn">Sign out</button>
          </div>
        </div>
        <nav class="nav-tabs" aria-label="Primary navigation">
          ${tabs.map((tab) => `
            <a href="#/${esc(tab.id)}" class="nav-tab ${state.activeTab === tab.id ? 'active' : ''}" data-tab="${esc(tab.id)}">
              ${esc(tab.label)}
            </a>
          `).join('')}
        </nav>
      </div>
    </header>
    <main id="tab-content" class="main-container"></main>
  `;

  document.getElementById('theme-toggle-btn').addEventListener('click', toggleTheme);
  document.getElementById('logout-btn').addEventListener('click', handleLogout);

  renderActiveTab();
}

function renderActiveTab() {
  const container = document.getElementById('tab-content');
  if (!container || !state.user || !state.user.approved) return;

  const nextTab = readHashTab(state.user);
  state.activeTab = nextTab;

  document.querySelectorAll('.nav-tab').forEach((el) => {
    el.classList.toggle('active', el.dataset.tab === nextTab);
  });

  const ctx = {
    user: state.user,
    todayDhaka: state.todayDhaka,
    openingDate: state.openingDate,
    showToast,
    openModal,
    closeModal,
    confirmDialog,
    onSessionExpired: renderAuth,
  };

  if (nextTab === 'employee') {
    renderEmployeeTab(container, ctx);
  } else if (nextTab === 'manage') {
    renderManageTab(container, ctx);
  } else if (nextTab === 'performance') {
    renderPerformanceTab(container, ctx);
  } else if (nextTab === 'sales') {
    renderSalesTab(container, ctx);
  } else if (nextTab === 'products') {
    renderProductsTab(container, ctx);
  }
}

async function bootstrapSession() {
  try {
    const data = await apiFetch('/api/auth/me');
    state.user = data.user;
    state.todayDhaka = data.today_dhaka;
    state.openingDate = data.opening_date || '2026-12-28';

    if (!state.user.approved) {
      renderPendingScreen(appRoot, {
        user: state.user,
        getTheme,
        toggleTheme,
        onRefresh: () => bootstrapSession(),
        onLogout: handleLogout,
      });
      return;
    }

    renderShell();
  } catch (err) {
    if (err.status === 401) {
      renderAuth();
    } else {
      appRoot.innerHTML = `
        <div class="auth-page">
          <div class="auth-card">
            <div class="auth-banner"><h1>Unable to load dashboard</h1></div>
            <div class="auth-body">
              <div class="alert alert-error">${esc(err.message || 'Server error.')}</div>
              <button type="button" class="btn btn-primary" id="retry-boot-btn">Retry</button>
            </div>
          </div>
        </div>
      `;
      document.getElementById('retry-boot-btn').addEventListener('click', bootstrapSession);
    }
  }
}

window.addEventListener('hashchange', () => {
  if (state.user && state.user.approved) {
    renderActiveTab();
  }
});

bootstrapSession();
