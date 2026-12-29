import { apiFetch } from './api.js';
import { esc, formatBDT, formatDate, formatNumber } from './format.js';

export async function renderSalesTab(container, ctx) {
  const { user, todayDhaka, openingDate, showToast, confirmDialog, onSessionExpired } = ctx;
  const isManager = user.role === 'manager' || user.role === 'admin';

  let transactions = [];
  let productPerf = [];
  let totals = { sales_amount: 0, units_sold: 0, purchase_amount: 0, units_purchased: 0 };
  let searchQuery = '';
  let typeFilter = '';
  let loading = true;
  let errorMsg = '';

  // Form state preserved across refreshes
  let txType = 'sale';
  let selectedCode = '';
  let unitsVal = 1;
  let amountVal = '';
  let amountManuallyEdited = false;
  let dateVal = (todayDhaka && todayDhaka >= openingDate) ? todayDhaka : openingDate;

  function calcDefaultSaleAmount(code, units) {
    const product = productPerf.find((p) => p.code === code);
    const qty = Number(units);
    if (!product || !Number.isFinite(qty) || qty <= 0) return '';
    return (Number(product.mrp) * qty).toFixed(2);
  }

  async function loadData() {
    loading = true;
    errorMsg = '';
    draw();
    try {
      const params = new URLSearchParams();
      if (searchQuery) params.set('search', searchQuery);
      if (typeFilter) params.set('type', typeFilter);
      const q = params.toString() ? `?${params.toString()}` : '';
      const data = await apiFetch(`/api/transactions${q}`);
      transactions = data.transactions || [];
      productPerf = data.product_performance || [];
      totals = data.totals || totals;

      if (!selectedCode && productPerf.length > 0) {
        selectedCode = productPerf[0].code;
      } else if (selectedCode && !productPerf.some((p) => p.code === selectedCode)) {
        selectedCode = productPerf[0]?.code || '';
      }
      if (txType === 'sale' && !amountManuallyEdited) {
        amountVal = calcDefaultSaleAmount(selectedCode, unitsVal);
      }
    } catch (err) {
      if (err.status === 401) return onSessionExpired();
      errorMsg = err.message || 'Could not load sales data.';
    } finally {
      loading = false;
      draw();
    }
  }

  function syncAmountPreview() {
    const amountInput = container.querySelector('#tx-amount');
    const stockHint = container.querySelector('#tx-stock-hint');
    const product = productPerf.find((p) => p.code === selectedCode);
    if (stockHint) {
      stockHint.textContent = product
        ? `Available stock: ${product.current_stock} · MRP: ${formatBDT(product.mrp)}`
        : 'Select a product to view available stock.';
    }
    if (txType === 'sale' && !amountManuallyEdited) {
      amountVal = calcDefaultSaleAmount(selectedCode, unitsVal);
      if (amountInput) amountInput.value = amountVal;
    }
  }

  function draw() {
    const activeProduct = productPerf.find((p) => p.code === selectedCode);

    container.innerHTML = `
      <div class="page-header">
        <div>
          <h2 class="page-title">Sales &amp; Purchases</h2>
          <p class="page-subtitle">Record sales and stock purchases from opening date <strong>${formatDate(openingDate)}</strong> onwards. All amounts in BDT.</p>
        </div>
      </div>

      ${errorMsg ? `<div class="alert alert-error">${esc(errorMsg)}</div>` : ''}

      <div class="stats-grid">
        <div class="stat-card success">
          <div class="stat-label">Sales order amount</div>
          <div class="stat-value" style="font-size:20px;">${formatBDT(totals.sales_amount)}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">Units sold</div>
          <div class="stat-value">${formatNumber(totals.units_sold)}</div>
        </div>
        <div class="stat-card accent">
          <div class="stat-label">Units purchased</div>
          <div class="stat-value">${formatNumber(totals.units_purchased)}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">Purchase value</div>
          <div class="stat-value" style="font-size:20px;">${formatBDT(totals.purchase_amount)}</div>
        </div>
      </div>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Record transaction</h3>
            <p class="card-subtitle">Sale amount defaults to MRP × units (editable). Purchase amount is entered manually.</p>
          </div>
        </div>
        ${productPerf.length === 0 ? `
          <div class="empty-state">
            <strong>No products available yet</strong>
            <span>Ask a manager to add or import products in the Products tab before recording transactions.</span>
          </div>
        ` : `
          <form id="tx-form" class="form-grid">
            <div class="field">
              <label for="tx-type">Type</label>
              <select id="tx-type" name="type">
                <option value="sale" ${txType === 'sale' ? 'selected' : ''}>Sale</option>
                <option value="purchase" ${txType === 'purchase' ? 'selected' : ''}>Purchase</option>
              </select>
            </div>
            <div class="field span-2">
              <label for="tx-product">Product</label>
              <select id="tx-product" name="product_code" required>
                ${productPerf.map((p) => `
                  <option value="${esc(p.code)}" ${p.code === selectedCode ? 'selected' : ''}>
                    ${esc(p.code)} — ${esc(p.name)} (Stock: ${p.current_stock})
                  </option>
                `).join('')}
              </select>
              <span class="field-hint" id="tx-stock-hint">
                ${activeProduct ? `Available stock: ${activeProduct.current_stock} · MRP: ${formatBDT(activeProduct.mrp)}` : ''}
              </span>
            </div>
            <div class="field">
              <label for="tx-units">Units</label>
              <input id="tx-units" name="units" type="number" min="1" step="1" required value="${esc(unitsVal)}" />
            </div>
            <div class="field">
              <label for="tx-amount">Amount (BDT)</label>
              <input id="tx-amount" name="amount" type="number" min="0" step="0.01" required value="${esc(amountVal)}" placeholder="0.00" />
            </div>
            <div class="field">
              <label for="tx-date">Transaction date</label>
              <input id="tx-date" name="transaction_date" type="date" required min="${esc(openingDate)}" value="${esc(dateVal)}" />
            </div>
            <div class="field">
              <button type="submit" class="btn btn-primary" id="tx-submit-btn">Record ${txType === 'sale' ? 'sale' : 'purchase'}</button>
            </div>
          </form>
        `}
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Product performance</h3>
            <p class="card-subtitle">Cumulative units, values and live derived stock per product.</p>
          </div>
        </div>
        ${loading ? '<div class="empty-state"><p>Loading performance…</p></div>' : productPerf.length === 0 ? `
          <div class="empty-state"><strong>No products yet</strong></div>
        ` : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Product</th>
                  <th>Category</th>
                  <th class="text-right">Sold units</th>
                  <th class="text-right">Sold value</th>
                  <th class="text-right">Purchased units</th>
                  <th class="text-right">Purchase value</th>
                  <th class="text-right">Current stock</th>
                </tr>
              </thead>
              <tbody>
                ${productPerf.map((p) => `
                  <tr>
                    <td class="mono fw-600">${esc(p.code)}</td>
                    <td>${esc(p.name)}</td>
                    <td>${esc(p.category)}</td>
                    <td class="text-right num">${formatNumber(p.sold_units)}</td>
                    <td class="text-right num">${formatBDT(p.sold_value)}</td>
                    <td class="text-right num">${formatNumber(p.purchased_units)}</td>
                    <td class="text-right num">${formatBDT(p.purchased_value)}</td>
                    <td class="text-right num fw-700">${formatNumber(p.current_stock)}</td>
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
            <h3 class="card-title">Transaction history</h3>
            <p class="card-subtitle">Search by product code, name, category, recorder or date.</p>
          </div>
          <div class="inline-controls">
            <input id="tx-search" type="search" placeholder="Search transactions…" value="${esc(searchQuery)}" />
            <select id="tx-type-filter" aria-label="Filter by type">
              <option value="" ${typeFilter === '' ? 'selected' : ''}>All types</option>
              <option value="sale" ${typeFilter === 'sale' ? 'selected' : ''}>Sales</option>
              <option value="purchase" ${typeFilter === 'purchase' ? 'selected' : ''}>Purchases</option>
            </select>
            <button type="button" class="btn btn-secondary btn-sm" id="tx-search-btn">Apply</button>
          </div>
        </div>

        ${loading ? '<div class="empty-state"><p>Loading transactions…</p></div>' : transactions.length === 0 ? `
          <div class="empty-state">
            <strong>No transactions found</strong>
            <span>Record a sale or purchase above, or clear your search filter.</span>
          </div>
        ` : `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Product</th>
                  <th>Type</th>
                  <th class="text-right">Units</th>
                  <th class="text-right">Amount</th>
                  <th>Recorded by</th>
                  ${isManager ? '<th class="text-right">Actions</th>' : ''}
                </tr>
              </thead>
              <tbody>
                ${transactions.map((tr) => `
                  <tr>
                    <td class="num">${formatDate(tr.transaction_date)}</td>
                    <td>
                      <span class="mono fw-600">${esc(tr.product_code)}</span>
                      <div class="text-muted" style="font-size:12px;">${esc(tr.product_name)}</div>
                    </td>
                    <td><span class="badge badge-${esc(tr.type)}">${tr.type === 'sale' ? 'Sale' : 'Purchase'}</span></td>
                    <td class="text-right num">${formatNumber(tr.units)}</td>
                    <td class="text-right num fw-600">${formatBDT(tr.amount)}</td>
                    <td>${esc(tr.recorded_by_name)}</td>
                    ${isManager ? `
                      <td class="text-right">
                        <button type="button" class="btn btn-danger btn-sm delete-tx-btn" data-id="${tr.id}">Delete</button>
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

    const txForm = container.querySelector('#tx-form');
    if (txForm) {
      const typeSel = container.querySelector('#tx-type');
      const prodSel = container.querySelector('#tx-product');
      const unitsInput = container.querySelector('#tx-units');
      const amountInput = container.querySelector('#tx-amount');
      const dateInput = container.querySelector('#tx-date');
      const submitBtn = container.querySelector('#tx-submit-btn');

      typeSel.addEventListener('change', () => {
        txType = typeSel.value;
        submitBtn.textContent = `Record ${txType === 'sale' ? 'sale' : 'purchase'}`;
        if (txType === 'sale') {
          amountManuallyEdited = false;
          amountVal = calcDefaultSaleAmount(selectedCode, unitsVal);
          amountInput.value = amountVal;
        } else {
          amountManuallyEdited = true;
          amountVal = '';
          amountInput.value = '';
        }
      });

      prodSel.addEventListener('change', () => {
        selectedCode = prodSel.value;
        if (txType === 'sale') amountManuallyEdited = false;
        syncAmountPreview();
      });

      unitsInput.addEventListener('input', () => {
        unitsVal = unitsInput.value;
        if (txType === 'sale') amountManuallyEdited = false;
        syncAmountPreview();
      });

      amountInput.addEventListener('input', () => {
        amountVal = amountInput.value;
        amountManuallyEdited = true;
      });

      dateInput.addEventListener('change', () => {
        dateVal = dateInput.value;
      });

      txForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        submitBtn.disabled = true;
        submitBtn.textContent = 'Saving…';
        try {
          await apiFetch('/api/transactions', {
            method: 'POST',
            body: {
              product_code: selectedCode,
              type: txType,
              units: Number(unitsInput.value),
              amount: Number(amountInput.value),
              transaction_date: dateInput.value,
            },
          });
          showToast(`${txType === 'sale' ? 'Sale' : 'Purchase'} recorded successfully.`, 'success');
          amountManuallyEdited = false;
          unitsVal = 1;
          await loadData();
        } catch (err) {
          if (err.status === 401) return onSessionExpired();
          showToast(err.message || 'Could not record transaction.', 'error');
          submitBtn.disabled = false;
          submitBtn.textContent = `Record ${txType === 'sale' ? 'sale' : 'purchase'}`;
        }
      });
    }

    const searchInput = container.querySelector('#tx-search');
    const typeFilterSel = container.querySelector('#tx-type-filter');
    const applySearch = () => {
      searchQuery = searchInput.value.trim();
      typeFilter = typeFilterSel.value;
      loadData();
    };
    container.querySelector('#tx-search-btn').addEventListener('click', applySearch);
    typeFilterSel.addEventListener('change', applySearch);
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        applySearch();
      }
    });

    container.querySelectorAll('.delete-tx-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tx = transactions.find((t) => t.id === Number(btn.dataset.id));
        if (!tx) return;
        const ok = await confirmDialog({
          title: 'Delete transaction',
          message: `Delete ${tx.type} of ${tx.units} unit(s) of ${tx.product_code} (${formatBDT(tx.amount)}) dated ${formatDate(tx.transaction_date)}?`,
          confirmLabel: 'Delete',
        });
        if (!ok) return;
        try {
          await apiFetch(`/api/transactions/${tx.id}`, { method: 'DELETE' });
          showToast('Transaction deleted.', 'success');
          await loadData();
        } catch (err) {
          showToast(err.message || 'Could not delete transaction.', 'error');
        }
      });
    });
  }

  await loadData();
}
