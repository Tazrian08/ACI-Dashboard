export function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function formatBDT(value) {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return 'BDT 0.00';
  return `BDT ${num.toLocaleString('en-GB', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatNumber(value, decimals = 0) {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return '0';
  return num.toLocaleString('en-GB', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatPct(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return '—';
  }
  return `${Number(value).toLocaleString('en-GB', {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })}%`;
}

export function formatDate(isoDate) {
  if (!isoDate) return '—';
  const match = String(isoDate).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return esc(isoDate);
  return `${match[3]}-${match[2]}-${match[1]}`;
}

export function priorityBadge(priority) {
  const label = priority ? priority.charAt(0).toUpperCase() + priority.slice(1) : '—';
  return `<span class="badge badge-${esc(priority)}">${esc(label)}</span>`;
}

export function statusBadge(status, isOverdue = false) {
  if (isOverdue) {
    return '<span class="badge badge-overdue">Overdue</span>';
  }
  const labels = {
    assigned: 'Assigned',
    pending: 'Pending',
    completed: 'Completed',
  };
  const label = labels[status] || status || '—';
  return `<span class="badge badge-${esc(status)}">${esc(label)}</span>`;
}

export function movementBadge(movement) {
  const labels = {
    fast: 'Fast-moving',
    slow: 'Slow-moving',
    non_moving: 'Non-moving',
  };
  return `<span class="badge badge-${esc(movement)}">${esc(labels[movement] || movement)}</span>`;
}

export function roleLabel(role) {
  const labels = {
    employee: 'Employee',
    manager: 'Manager',
    admin: 'Admin',
  };
  return labels[role] || role || 'Employee';
}

export function addDaysIso(isoDate, deltaDays) {
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return dt.toISOString().slice(0, 10);
}

export function shiftMonthIso(isoDate, deltaMonths) {
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1 + deltaMonths, 1));
  const lastDay = new Date(Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth() + 1, 0)).getUTCDate();
  dt.setUTCDate(Math.min(d, lastDay));
  return dt.toISOString().slice(0, 10);
}

export function scoreBar(score) {
  const num = Number(score ?? 0);
  const clamped = Math.max(0, Math.min(100, num));
  const cls = clamped >= 80 ? 'high' : clamped >= 50 ? 'mid' : 'low';
  return `<span class="score-bar"><span class="score-bar-fill ${cls}" style="width:${clamped}%"></span></span><span class="num fw-600">${formatPct(clamped)}</span>`;
}
