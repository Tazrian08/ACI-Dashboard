import { apiFetch } from './api.js';
import { esc, formatBDT, formatDate, formatNumber, movementBadge } from './format.js';

function loadPrefs(userId) {
  const defaults = { window_days: 90, fast_threshold: 10, low_stock_threshold: 3 };
  try {
    const raw = localStorage.getItem(`aci_yamaha_product_prefs_${userId}`);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    return {
      window_days: [30, 90, 365].includes(Number(parsed.window_days)) ? Number(parsed.window_days) : 90,
      fast_threshold: Math.max(1, Number(parsed.fast_threshold) || 10),
      low_stock_threshold: Math.max(0, Number.isFinite(Number(parsed.low_stock_threshold)) ? Number(parsed.low_stock_threshold) : 3),
    };
  } catch (_err) {
    return defaults;
  }
}

function savePrefs(userId, prefs) {
  try {
    localStorage.setItem(`aci_yamaha_product_prefs_${userId}`, JSON.stringify(prefs));
  } catch (_err) {
    // Ignore storage quota errors
  }
}

export async function renderProductsTab(container, ctx) {
  const { user, openingDate, showToast, openModal, closeModal, onSessionExpired } = ctx;
  const isManager = user.role === 'manager' || user.role === 'admin';

  let prefs = loadPrefs(user.id);
  let search = '';
  let categoryFilter = '';
  let movementFilter = '';
  let lowStockOnly = false;

  let products = [];
  let categories = [];
  let popularByCategory = [];
  let summary = { total_products: 0, fast_moving: 0, slow_moving: 0, non_moving: 0, low_stock: 0 };
  let activeConfig = { ...prefs, window_start: '', window_end: '' };
  let loading = true;
  let errorMsg = '';

  async function loadProducts() {
    loading = true;
    errorMsg = '';
    draw();
    try {
      const params = new URLSearchParams({
        window_days: String(prefs.window_days),
        fast_threshold: String(prefs.fast_threshold),
        low_stock_threshold: String(prefs.low_stock_threshold),
      });
      if (search) params.set('search', search);
      if (categoryFilter) params.set('category', categoryFilter);
      if (movementFilter) params.set('movement', movementFilter);
      if (lowStockOnly) params.set('low_stock', 'true');

      const data = await apiFetch(`/api/products?${params.toString()}`);
      products = data.products || [];
      categories = data.categories || [];
      popularByCategory = data.popular_by_category || [];
      summary = data.summary || summary;
      activeConfig = data.config || activeConfig;
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
      errorMsg = err.message || 'Could not load products.';
    } finally {
      loading = false;
      draw();
    }
  }

  function openProductModal(product = null) {
    openModal({
      title: product ? `Edit product (${product.code})` : 'Add product',
      bodyHtml: `
        <form id="product-form" class="auth-form">
          <div class="form-grid cols-2">
            <div class="field">
              <label for="prod-code">Product code</label>
              <input id="prod-code" name="code" type="text" required maxlength="64" ${product ? 'disabled' : ''} value="${esc(product ? product.code : '')}" placeholder="e.g. YAM-F310" />
            </div>
            <div class="field">
              <label for="prod-cat">Category</label>
              <input id="prod-cat" name="category" type="text" required maxlength="100" value="${esc(product ? product.category : '')}" placeholder="e.g. Acoustic Guitar" />
            </div>
          </div>
          <div class="field">
            <label for="prod-name">Product name</label>
            <input id="prod-name" name="name" type="text" required maxlength="200" value="${esc(product ? product.name : '')}" placeholder="e.g. Yamaha F310 Acoustic Guitar" />
          </div>
          <div class="form-grid cols-2">
            <div class="field">
              <label for="prod-stock">Opening stock (as of ${formatDate(openingDate)})</label>
              <input id="prod-stock" name="opening_stock" type="number" min="0" step="1" required value="${esc(product ? product.opening_stock : '0')}" />
            </div>
            <div class="field">
              <label for="prod-mrp">MRP (BDT)</label>
              <input id="prod-mrp" name="mrp" type="number" min="0" step="0.01" required value="${esc(product ? product.mrp : '')}" placeholder="0.00" />
            </div>
          </div>
          <div class="inline-controls" style="justify-content:flex-end;">
            <button type="button" class="btn btn-secondary" id="prod-cancel-btn">Cancel</button>
            <button type="submit" class="btn btn-primary">${product ? 'Save changes' : 'Add product'}</button>
          </div>
        </form>
      `,
      onMount: (root) => {
        root.querySelector('#prod-cancel-btn').addEventListener('click', closeModal);
        root.querySelector('#product-form').addEventListener('submit', async (event) => {
          event.preventDefault();
          const f = event.currentTarget;
          try {
            if (product) {
              await apiFetch(`/api/products/${encodeURIComponent(product.code)}`, {
                method: 'PATCH',
                body: {
                  name: f.name.value.trim(),
                  category: f.category.value.trim(),
                  opening_stock: Number(f.opening_stock.value),
                  mrp: Number(f.mrp.value),
                },
              });
              showToast('Product updated.', 'success');
            } else {
              await apiFetch('/api/products', {
                method: 'POST',
                body: {
                  code: f.code.value.trim().toUpperCase(),
                  name: f.name.value.trim(),
                  category: f.category.value.trim(),
                  opening_stock: Number(f.opening_stock.value),
                  mrp: Number(f.mrp.value),
                },
              });
              showToast('Product added.', 'success');
            }
            closeModal();
            await loadProducts();
          } catch (err) {
            showToast(err.message || 'Could not save product.', 'error');
          }
        });
      },
    });
  }

  function openImportModal() {
    let previewData = null;
    let lastStockFile = null;
    let lastProductFile = null;
    let stockOverride = {};
    let productOverride = {};

    function renderModalBody(root) {
      const body = root.querySelector('.modal-body');
      body.innerHTML = `
        <form id="import-upload-form" class="auth-form">
          <div class="form-grid cols-2">
            <div class="field">
              <label for="imp-stock-file">Stock file (.xlsx or .csv)</label>
              <input id="imp-stock-file" type="file" accept=".xlsx,.xlsm,.csv" />
              <span class="field-hint">Supplies product code and opening stock (${formatDate(openingDate)}).</span>
            </div>
            <div class="field">
              <label for="imp-product-file">Product list (.xlsx or .csv)</label>
              <input id="imp-product-file" type="file" accept=".xlsx,.xlsm,.csv" />
              <span class="field-hint">Supplies product code, name, category and MRP.</span>
            </div>
          </div>
          <div class="inline-controls">
            <button type="submit" class="btn btn-primary">Preview merged rows</button>
            <span class="field-hint">You can upload both files together or a single combined spreadsheet.</span>
          </div>
        </form>
        <div id="import-preview-area" style="margin-top:16px;"></div>
      `;

      const renderPreview = () => {
        const area = body.querySelector('#import-preview-area');
        if (!previewData) {
          area.innerHTML = '';
          return;
        }
        const { rows, summary: s, stock_columns, product_columns } = previewData;
        const importable = rows.filter((r) => r.status !== 'error');

        const buildMapSelects = (label, meta, overrideObj, onChange) => {
          if (!meta || !meta.headers || meta.headers.length === 0) return '';
          const fields = ['code', 'name', 'category', 'opening_stock', 'mrp'];
          return `
            <div style="margin-bottom:12px; padding:10px; border:1px solid var(--border); border-radius:var(--radius-sm); background:var(--surface-alt);">
              <div class="fw-600" style="margin-bottom:6px; font-size:12.5px;">${esc(label)} column mapping</div>
              <div class="form-grid" style="grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));">
                ${fields.map((f) => `
                  <div class="field">
                    <label>${esc(f.replace('_', ' '))}</label>
                    <select class="map-sel" data-target="${esc(onChange)}" data-field="${esc(f)}">
                      <option value="">(Not mapped)</option>
                      ${meta.headers.map((h) => {
                        const chosen = overrideObj[f] || meta.detected[f] || '';
                        return `<option value="${esc(h)}" ${h === chosen ? 'selected' : ''}>${esc(h)}</option>`;
                      }).join('')}
                    </select>
                  </div>
                `).join('')}
              </div>
            </div>
          `;
        };

        area.innerHTML = `
          ${buildMapSelects('Stock file', stock_columns, stockOverride, 'stock')}
          ${buildMapSelects('Product list', product_columns, productOverride, 'product')}

          <div class="stats-grid">
            <div class="stat-card"><div class="stat-label">Merged rows</div><div class="stat-value">${s.total}</div></div>
            <div class="stat-card success"><div class="stat-label">Ready to import</div><div class="stat-value">${s.valid_for_import}</div></div>
            <div class="stat-card warning"><div class="stat-label">Warnings</div><div class="stat-value">${s.warnings}</div></div>
            <div class="stat-card danger"><div class="stat-label">Errors (skipped)</div><div class="stat-value">${s.errors}</div></div>
          </div>

          <div class="table-wrap" style="max-height:320px; overflow:auto;">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Category</th>
                  <th class="text-right">Opening stock</th>
                  <th class="text-right">MRP</th>
                  <th>Status &amp; notes</th>
                </tr>
              </thead>
              <tbody>
                ${rows.map((r) => `
                  <tr>
                    <td class="mono fw-600">${esc(r.code)}</td>
                    <td>${esc(r.name || '—')}</td>
                    <td>${esc(r.category || '—')}</td>
                    <td class="text-right num">${r.opening_stock ?? '—'}</td>
                    <td class="text-right num">${r.mrp !== null ? formatBDT(r.mrp) : '—'}</td>
                    <td>
                      <span class="badge badge-${esc(r.status)}">${esc(r.status)}</span>
                      ${[...r.errors, ...r.warnings].map((m) => `<div style="font-size:11.5px; color:var(--text-muted); margin-top:2px;">${esc(m)}</div>`).join('')}
                    </td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>

          <div class="inline-controls" style="justify-content:flex-end; margin-top:14px;">
            <button type="button" class="btn btn-secondary" id="imp-cancel-btn">Cancel</button>
            <button type="button" class="btn btn-primary" id="imp-commit-btn" ${importable.length === 0 ? 'disabled' : ''}>
              Import ${importable.length} valid product${importable.length === 1 ? '' : 's'}
            </button>
          </div>
        `;

        area.querySelector('#imp-cancel-btn').addEventListener('click', closeModal);
        area.querySelectorAll('.map-sel').forEach((sel) => {
          sel.addEventListener('change', async () => {
            if (sel.dataset.target === 'stock') {
              stockOverride[sel.dataset.field] = sel.value;
            } else {
              productOverride[sel.dataset.field] = sel.value;
            }
            await runPreview();
          });
        });

        area.querySelector('#imp-commit-btn').addEventListener('click', async (event) => {
          const btn = event.currentTarget;
          btn.disabled = true;
          btn.textContent = 'Importing…';
          try {
            const payloadRows = importable.map((r) => ({
              code: r.code,
              name: r.name,
              category: r.category,
              opening_stock: r.opening_stock,
              mrp: r.mrp,
            }));
            const result = await apiFetch('/api/products/import/commit', {
              method: 'POST',
              body: { rows: payloadRows },
            });
            closeModal();
            showToast(`Imported ${result.imported} products (${result.created} created, ${result.updated} updated).`, 'success');
            await loadProducts();
          } catch (err) {
            showToast(err.message || 'Import failed.', 'error');
            btn.disabled = false;
            btn.textContent = `Import ${importable.length} valid products`;
          }
        });
      };

      const runPreview = async () => {
        if (!lastStockFile && !lastProductFile) {
          showToast('Please select a stock file or product list file first.', 'warning');
          return;
        }
        const fd = new FormData();
        if (lastStockFile) fd.append('stock_file', lastStockFile);
        if (lastProductFile) fd.append('product_file', lastProductFile);
        if (Object.keys(stockOverride).length > 0) fd.append('stock_mapping', JSON.stringify(stockOverride));
        if (Object.keys(productOverride).length > 0) fd.append('product_mapping', JSON.stringify(productOverride));
        try {
          previewData = await apiFetch('/api/products/import/preview', {
            method: 'POST',
            body: fd,
            isFormData: true,
          });
          renderPreview();
        } catch (err) {
          showToast(err.message || 'Could not preview import files.', 'error');
        }
      };

      body.querySelector('#import-upload-form').addEventListener('submit', async (event) => {
        event.preventDefault();
        const sInput = body.querySelector('#imp-stock-file');
        const pInput = body.querySelector('#imp-product-file');
        lastStockFile = sInput.files[0] || lastStockFile;
        lastProductFile = pInput.files[0] || lastProductFile;
        stockOverride = {};
        productOverride = {};
        await runPreview();
      });
    }

    openModal({
      title: 'Import stock & product list',
      bodyHtml: '',
      wide: true,
      onMount: (root) => renderModalBody(root),
    });
  }

  function draw() {
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Products &amp; Inventory Analytics</h2>
          <p class="page-subtitle">
            Stock = opening (${formatDate(openingDate)}) + purchases − sales.
            ${activeConfig.window_start ? `Analytics window: ${formatDate(activeConfig.window_start)} to ${formatDate(activeConfig.window_end)}.` : ''}
          </p>
        </div>
        ${isManager ? `
          <div class="inline-controls">
            <button type="button" class="btn btn-secondary" id="prod-import-btn">Import .xlsx / .csv</button>
            <button type="button" class="btn btn-primary" id="prod-add-btn">Add product</button>
          </div>
        ` : ''}
      </div>

      ${errorMsg ? `<div class="alert alert-error">${esc(errorMsg)}</div>` : ''}

      <div class="stats-grid">
        <div class="stat-card"><div class="stat-label">Total products</div><div class="stat-value">${summary.total_products}</div></div>
        <div class="stat-card success"><div class="stat-label">Fast-moving</div><div class="stat-value">${summary.fast_moving}</div><div class="stat-hint">&ge; ${prefs.fast_threshold} sold</div></div>
        <div class="stat-card warning"><div class="stat-label">Slow-moving</div><div class="stat-value">${summary.slow_moving}</div><div class="stat-hint">1–${Math.max(1, prefs.fast_threshold - 1)} sold</div></div>
        <div class="stat-card accent"><div class="stat-label">Non-moving</div><div class="stat-value">${summary.non_moving}</div><div class="stat-hint">0 sold in window</div></div>
        <div class="stat-card danger"><div class="stat-label">Low stock</div><div class="stat-value">${summary.low_stock}</div><div class="stat-hint">&le; ${prefs.low_stock_threshold} units</div></div>
      </div>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Analytics thresholds</h3>
            <p class="card-subtitle">Saved locally in this browser for your view.</p>
          </div>
          <div class="inline-controls">
            <label class="field" style="flex-direction:row; align-items:center; gap:6px;">
              <span>Window</span>
              <select id="pref-window">
                <option value="30" ${prefs.window_days === 30 ? 'selected' : ''}>30 days</option>
                <option value="90" ${prefs.window_days === 90 ? 'selected' : ''}>90 days</option>
                <option value="365" ${prefs.window_days === 365 ? 'selected' : ''}>365 days</option>
              </select>
            </label>
            <label class="field" style="flex-direction:row; align-items:center; gap:6px;">
              <span>Fast &ge;</span>
              <input id="pref-fast" type="number" min="1" step="1" style="width:74px;" value="${prefs.fast_threshold}" />
            </label>
            <label class="field" style="flex-direction:row; align-items:center; gap:6px;">
              <span>Low stock &le;</span>
              <input id="pref-low" type="number" min="0" step="1" style="width:74px;" value="${prefs.low_stock_threshold}" />
            </label>
            <button type="button" class="btn btn-secondary btn-sm" id="pref-apply-btn">Update rules</button>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Most popular product per category</h3>
            <p class="card-subtitle">Ranked by units sold during the selected ${prefs.window_days}-day window.</p>
          </div>
        </div>
        ${popularByCategory.length === 0 ? `
          <div class="empty-state">
            <strong>No categories yet</strong>
            <span>Add or import products to see category leaders.</span>
          </div>
        ` : `
          <div class="leader-grid">
            ${popularByCategory.map((entry) => `
              <div class="leader-card">
                <div class="leader-cat">${esc(entry.category)}</div>
                ${entry.product ? `
                  <div class="leader-name">${esc(entry.product.name)}</div>
                  <div class="leader-meta">
                    <span class="mono">${esc(entry.product.code)}</span> ·
                    <strong>${entry.product.window_sold_units}</strong> sold ·
                    ${formatBDT(entry.product.window_sold_value)}
                  </div>
                ` : `
                  <div class="leader-meta">No sales in the last ${prefs.window_days} days.</div>
                `}
              </div>
            `).join('')}
          </div>
        `}
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Product catalogue</h3>
            <p class="card-subtitle">Search by code or name and filter by category, movement or low stock.</p>
          </div>
          <div class="inline-controls">
            <input id="prod-search" type="search" placeholder="Search code or name…" value="${esc(search)}" />
            <select id="prod-cat-filter" aria-label="Filter by category">
              <option value="">All categories</option>
              ${categories.map((c) => `
                <option value="${esc(c)}" ${c === categoryFilter ? 'selected' : ''}>${esc(c)}</option>
              `).join('')}
            </select>
            <select id="prod-mv-filter" aria-label="Filter by movement">
              <option value="" ${movementFilter === '' ? 'selected' : ''}>All movement</option>
              <option value="fast" ${movementFilter === 'fast' ? 'selected' : ''}>Fast-moving</option>
              <option value="slow" ${movementFilter === 'slow' ? 'selected' : ''}>Slow-moving</option>
              <option value="non_moving" ${movementFilter === 'non_moving' ? 'selected' : ''}>Non-moving</option>
            </select>
            <label class="checkbox-label">
              <input id="prod-low-filter" type="checkbox" ${lowStockOnly ? 'checked' : ''} />
              Low stock only
            </label>
            <button type="button" class="btn btn-secondary btn-sm" id="prod-filter-btn">Filter</button>
          </div>
        </div>

        ${loading ? '<div class="empty-state"><p>Loading products…</p></div>' : products.length === 0 ? `
          <div class="empty-state">
            <strong>No products found</strong>
            <span>${summary.total_products === 0
              ? (isManager ? 'Use “Add product” or “Import .xlsx / .csv” to populate your catalogue.' : 'No products have been added yet.')
              : 'Try adjusting your search or filter settings.'}</span>
          </div>
        ` : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Product</th>
                  <th>Category</th>
                  <th class="text-right">MRP</th>
                  <th class="text-right">Opening</th>
                  <th class="text-right">Current stock</th>
                  <th class="text-right">Sold (${prefs.window_days}d)</th>
                  <th>Movement</th>
                  ${isManager ? '<th class="text-right">Actions</th>' : ''}
                </tr>
              </thead>
              <tbody>
                ${products.map((p) => `
                  <tr>
                    <td class="mono fw-600">${esc(p.code)}</td>
                    <td>${esc(p.name)}</td>
                    <td>${esc(p.category)}</td>
                    <td class="text-right num">${formatBDT(p.mrp)}</td>
                    <td class="text-right num">${formatNumber(p.opening_stock)}</td>
                    <td class="text-right num">
                      <span class="fw-700">${formatNumber(p.current_stock)}</span>
                      ${p.is_low_stock ? ' <span class="badge badge-low-stock">Low</span>' : ''}
                    </td>
                    <td class="text-right num">${formatNumber(p.window_sold_units)}</td>
                    <td>${movementBadge(p.movement)}</td>
                    ${isManager ? `
                      <td class="text-right">
                        <button type="button" class="btn btn-secondary btn-sm edit-prod-btn" data-code="${esc(p.code)}">Edit</button>
                      </td>
                    ` : ''}
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `}
      </section>
    `;

    const addBtn = container.querySelector('#prod-add-btn');
    if (addBtn) addBtn.addEventListener('click', () => openProductModal(null));
    const importBtn = container.querySelector('#prod-import-btn');
    if (importBtn) importBtn.addEventListener('click', openImportModal);

    container.querySelector('#pref-apply-btn').addEventListener('click', () => {
      const nextWindow = Number(container.querySelector('#pref-window').value);
      const nextFast = Math.max(1, parseInt(container.querySelector('#pref-fast').value, 10) || 10);
      const nextLow = Math.max(0, parseInt(container.querySelector('#pref-low').value, 10) || 0);
      prefs = {
        window_days: [30, 90, 365].includes(nextWindow) ? nextWindow : 90,
        fast_threshold: nextFast,
        low_stock_threshold: nextLow,
      };
      savePrefs(user.id, prefs);
      loadProducts();
    });

    const applyFilters = () => {
      search = container.querySelector('#prod-search').value.trim();
      categoryFilter = container.querySelector('#prod-cat-filter').value;
      movementFilter = container.querySelector('#prod-mv-filter').value;
      lowStockOnly = container.querySelector('#prod-low-filter').checked;
      loadProducts();
    };
    container.querySelector('#prod-filter-btn').addEventListener('click', applyFilters);
    container.querySelector('#prod-cat-filter').addEventListener('change', applyFilters);
    container.querySelector('#prod-mv-filter').addEventListener('change', applyFilters);
    container.querySelector('#prod-low-filter').addEventListener('change', applyFilters);
    container.querySelector('#prod-search').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        applyFilters();
      }
    });

    container.querySelectorAll('.edit-prod-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const product = products.find((p) => p.code === btn.dataset.code);
        if (product) openProductModal(product);
      });
    });
  }

  await loadProducts();
}
