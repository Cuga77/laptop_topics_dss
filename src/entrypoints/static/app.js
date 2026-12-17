const PRESETS = {
  balanced: { price: 20, cpu_score: 20, ram_gb: 15, ssd_gb: 10, battery_hours: 15, weight_kg: 10, screen_score: 10 },
  performance: { price: 10, cpu_score: 35, ram_gb: 25, ssd_gb: 15, battery_hours: 5, weight_kg: 2, screen_score: 8 },
  mobility: { price: 15, cpu_score: 10, ram_gb: 10, ssd_gb: 5, battery_hours: 30, weight_kg: 25, screen_score: 5 },
  budget: { price: 45, cpu_score: 15, ram_gb: 12, ssd_gb: 8, battery_hours: 10, weight_kg: 5, screen_score: 5 }
};

let criteria = [];
let users = [];
let laptops = [];
let currentUser = null;
let activeWeights = { ...PRESETS.balanced };
let weightsDirty = false;
let lastRankResponse = null;
let rankRequest = 0;

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function showToast(msg, type = 'info') {
  const el = document.getElementById('toast');
  (document.querySelector('dialog[open]') || document.body).append(el);
  el.textContent = msg;
  el.className = 'toast ' + (type === 'error' ? 'error' : type === 'success' ? 'success' : '');
  el.style.display = 'block';
  clearTimeout(el._timer);
  el._timer = setTimeout(() => { el.style.display = 'none'; }, 3200);
}

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (currentUser) {
    headers['X-User-Id'] = String(currentUser.id);
  }
  if (options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(url, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = Array.isArray(data.detail)
      ? data.detail.map(d => d.msg || JSON.stringify(d)).join("; ")
      : (data.detail || `Ошибка HTTP ${res.status}`);
    throw new Error(msg);
  }
  return data;
}

function switchTab(tabName) {
  window.scrollTo(0, 0);
  if (tabName !== 'alternatives') {
    favoritesOnly = false;
    document.getElementById('showFavorites').setAttribute('aria-pressed', 'false');
  }
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tab === tabName);
  });
  document.querySelectorAll('.tab-panel').forEach(panel => {
    panel.classList.toggle('active', panel.id === 'tab-' + tabName);
  });
}

function weightsToPercent(weightsObj) {
  const out = {};
  for (const c of criteria) {
    out[c.code] = Math.round((weightsObj[c.code] || 0) * 1000) / 10;
  }
  return out;
}

function renderSlidersInto(containerId) {
  const container = document.getElementById(containerId);
  container.innerHTML = '';
  criteria.forEach(c => {
    const val = activeWeights[c.code] ?? 10;
    const row = document.createElement('div');
    row.className = 'slider-row';
    row.innerHTML = `
      <div class="slider-head">
        <span>
          <strong>${escapeHtml(c.title)}</strong>
          <span class="dir-tag ${c.direction === 'min' ? 'dir-min' : 'dir-max'}">
            ${c.direction === 'min' ? 'min ↓' : 'max ↑'}
          </span>
        </span>
        <span data-wval="${escapeHtml(c.code)}">${val}</span>
      </div>
      <input type="range" aria-label="${escapeHtml(c.title)}" min="0" max="100" step="0.1" value="${val}" data-wcode="${escapeHtml(c.code)}" />
    `;
    row.querySelector('input').addEventListener('input', (e) => {
      const code = e.target.dataset.wcode;
      activeWeights[code] = Number(e.target.value);
      weightsDirty = true;
      syncAllSliders();
    });
    container.appendChild(row);
  });
}

function syncAllSliders() {
  document.querySelectorAll('input[data-wcode]').forEach(inp => {
    const code = inp.dataset.wcode;
    inp.value = activeWeights[code] ?? 0;
  });
  document.querySelectorAll('span[data-wval]').forEach(lbl => {
    const code = lbl.dataset.wval;
    lbl.textContent = activeWeights[code] ?? 0;
  });
}

function applyPreset(name) {
  activeWeights = { ...PRESETS[name] };
  weightsDirty = true;
  syncAllSliders();
  showToast('Веса критериев обновлены');
}

function loadCurrentUserWeights() {
  if (!currentUser) return;
  activeWeights = weightsToPercent(currentUser.weights);
  weightsDirty = false;
  syncAllSliders();
  runRanking();
}

function updateRoleUI() {
  const isAdmin = currentUser && currentUser.role === 'admin';
  document.getElementById('kpiUser').textContent = currentUser ? currentUser.display_name : '—';
  document.getElementById('kpiUserRole').textContent = currentUser
    ? `Логин: ${currentUser.username} (${currentUser.role})`
    : 'Не авторизован';
  document.getElementById('prefUserLabel').textContent = currentUser
    ? `${currentUser.display_name} (${currentUser.role})`
    : '—';

  document.getElementById('addLaptop').classList.toggle('hidden', !isAdmin);
  document.getElementById('laptopSubmitBtn').disabled = !isAdmin;
  document.getElementById('userAdminNotice').classList.toggle('hidden', isAdmin);
  document.getElementById('userFormCard').classList.toggle('hidden', !isAdmin);

  renderUsersTable();
  renderCatalog();
}

function switchCurrentUser(userId) {
  const found = users.find(u => u.id === Number(userId));
  if (!found) return;
  currentUser = found;
  resetUserForm();
  resetLaptopForm();
  document.getElementById('authSelect').value = String(found.id);
  activeWeights = weightsToPercent(found.weights);
  weightsDirty = false;
  syncAllSliders();
  updateRoleUI();
  runRanking();
  showToast(`Вход выполнен: ${found.display_name} (${found.role})`, 'success');
}

async function loadUsers() {
  users = await apiFetch('/api/users');
  const select = document.getElementById('authSelect');
  select.innerHTML = users.map(u => `
    <option value="${u.id}">${escapeHtml(u.username)}</option>
  `).join('');

  if (!currentUser && users.length) {
    // По умолчанию входим под обычным пользователем (или первым доступным), чтобы наглядно показать профиль
    currentUser = users.find(u => u.username === 'ilya') || users.find(u => u.role === 'user') || users[0];
  } else if (currentUser) {
    currentUser = users.find(u => u.id === currentUser.id) || users[0];
  }

  if (currentUser) {
    select.value = String(currentUser.id);
    activeWeights = weightsToPercent(currentUser.weights);
    weightsDirty = false;
    syncAllSliders();
  }
  updateRoleUI();
}

function renderUsersTable() {
  const tbody = document.getElementById('usersTbody');
  const isAdmin = currentUser && currentUser.role === 'admin';
  tbody.innerHTML = users.map(u => {
    const isCurrent = currentUser && currentUser.id === u.id;
    return `
      <tr>
        <td>${u.id}</td>
        <td><strong>${escapeHtml(u.username)}</strong></td>
        <td>${escapeHtml(u.display_name)}</td>
        <td><span class="role-pill ${u.role === 'admin' ? 'role-admin' : 'role-user'}">${escapeHtml(u.role)}</span></td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="switchCurrentUser(${u.id})" ${isCurrent ? 'disabled' : ''}>
            ${isCurrent ? 'Активен' : 'Войти'}
          </button>
          ${isAdmin ? `
            <button class="btn btn-secondary btn-sm" onclick="startEditUser(${u.id})">Изм.</button>
            <button class="btn btn-danger btn-sm" onclick="deleteUser(${u.id})" ${isCurrent ? 'disabled' : ''}>Удалить</button>
          ` : ''}
        </td>
      </tr>
    `;
  }).join('');
}

function startEditUser(id) {
  const u = users.find(x => x.id === id);
  if (!u) return;
  document.getElementById('uEditId').value = u.id;
  document.getElementById('uUsername').value = u.username;
  document.getElementById('uUsername').disabled = true;
  document.getElementById('uDisplayName').value = u.display_name;
  document.getElementById('uRole').value = u.role;
  document.getElementById('userFormTitle').textContent = `Редактировать пользователя #${u.id}`;
  document.getElementById('userSubmitBtn').textContent = 'Сохранить';
  document.getElementById('userCancelBtn').classList.remove('hidden');
}

function resetUserForm() {
  document.getElementById('userForm').reset();
  document.getElementById('uEditId').value = '';
  document.getElementById('uUsername').disabled = false;
  document.getElementById('userFormTitle').textContent = 'Создать пользователя (Администратор)';
  document.getElementById('userSubmitBtn').textContent = 'Создать пользователя';
  document.getElementById('userCancelBtn').classList.add('hidden');
}

async function submitUserForm(e) {
  e.preventDefault();
  const editId = document.getElementById('uEditId').value;
  try {
    if (editId) {
      await apiFetch(`/api/users/${editId}`, {
        method: 'PUT',
        body: JSON.stringify({
          display_name: document.getElementById('uDisplayName').value,
          role: document.getElementById('uRole').value
        })
      });
      showToast('Пользователь обновлён', 'success');
    } else {
      await apiFetch('/api/users', {
        method: 'POST',
        body: JSON.stringify({
          username: document.getElementById('uUsername').value,
          display_name: document.getElementById('uDisplayName').value,
          role: document.getElementById('uRole').value
        })
      });
      showToast('Пользователь создан', 'success');
    }
    resetUserForm();
    await loadUsers();
    await runRanking();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function deleteUser(id) {
  try {
    await apiFetch(`/api/users/${id}`, { method: 'DELETE' });
    showToast('Пользователь удалён', 'success');
    await loadUsers();
    await runRanking();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function saveCurrentUserPreferences(goToRanking = false) {
  if (!currentUser) return;
  try {
    const updated = await apiFetch(`/api/users/${currentUser.id}/preferences`, {
      method: 'PUT',
      body: JSON.stringify({ weights: activeWeights })
    });
    if (currentUser.id !== updated.id) return;
    currentUser = updated;
    users = users.map(u => u.id === updated.id ? updated : u);
    activeWeights = weightsToPercent(updated.weights);
    weightsDirty = false;
    syncAllSliders();
    showToast(`Предпочтения для ${updated.display_name} сохранены в БД`, 'success');
    if (goToRanking) switchTab('ranking');
    await runRanking();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function loadLaptops() {
  laptops = await apiFetch('/api/laptops');
  renderBrands();
  renderCatalog();
}

function startEditLaptop(id) {
  const l = laptops.find(x => x.id === id);
  if (!l) return;
  document.getElementById('editLaptopId').value = l.id;
  document.getElementById('lName').value = l.name;
  document.getElementById('lBrand').value = l.brand;
  document.getElementById('lPrice').value = l.price;
  document.getElementById('lCpu').value = l.cpu_score;
  document.getElementById('lRam').value = l.ram_gb;
  document.getElementById('lSsd').value = l.ssd_gb;
  document.getElementById('lBattery').value = l.battery_hours;
  document.getElementById('lWeight').value = l.weight_kg;
  document.getElementById('lScreen').value = l.screen_score;
  document.getElementById('lNotes').value = l.notes || '';
  document.getElementById('laptopFormTitle').textContent = `Редактировать модель #${l.id}`;
  document.getElementById('laptopSubmitBtn').textContent = 'Сохранить изменения';
  document.getElementById('laptopDialog').showModal();
}

function resetLaptopForm() {
  document.getElementById('laptopForm').reset();
  document.getElementById('editLaptopId').value = '';
  document.getElementById('laptopFormTitle').textContent = 'Добавить ноутбук';
  document.getElementById('laptopSubmitBtn').textContent = 'Добавить ноутбук';
  document.getElementById('laptopDialog').close();
}

async function submitLaptopForm(e) {
  e.preventDefault();
  const editId = document.getElementById('editLaptopId').value;
  const body = {
    name: document.getElementById('lName').value,
    brand: document.getElementById('lBrand').value,
    price: Number(document.getElementById('lPrice').value),
    cpu_score: Number(document.getElementById('lCpu').value),
    ram_gb: Number(document.getElementById('lRam').value),
    ssd_gb: Number(document.getElementById('lSsd').value),
    battery_hours: Number(document.getElementById('lBattery').value),
    weight_kg: Number(document.getElementById('lWeight').value),
    screen_score: Number(document.getElementById('lScreen').value),
    notes: document.getElementById('lNotes').value
  };
  try {
    if (editId) {
      await apiFetch(`/api/laptops/${editId}`, { method: 'PUT', body: JSON.stringify(body) });
    } else {
      await apiFetch('/api/laptops', { method: 'POST', body: JSON.stringify(body) });
    }
    resetLaptopForm();
    showToast(editId ? 'Ноутбук обновлён' : 'Ноутбук добавлен', 'success');
    if (!editId) openCatalog();
    await loadLaptops();
    await runRanking();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function deleteLaptop(id) {
  if (!confirm('Удалить ноутбук из каталога?')) return;
  try {
    await apiFetch(`/api/laptops/${id}`, { method: 'DELETE' });
    if (document.getElementById('editLaptopId').value === String(id)) {
      resetLaptopForm();
    }
    showToast('Ноутбук удалён', 'success');
    await loadLaptops();
    await runRanking();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function resetFilters() {
  ['fMaxPrice', 'fMinRam', 'fMinSsd', 'fMaxWeight'].forEach(id => {
    document.getElementById(id).value = '';
  });
  document.getElementById('fOnlyPareto').checked = false;
  runRanking();
}

function clearRanking(message) {
  lastRankResponse = null;
  renderCatalog();
  for (const id of ['kpiLeader', 'kpiScore', 'kpiDistances', 'kpiPareto', 'kpiCount']) {
    document.getElementById(id).textContent = '—';
  }
  document.getElementById('kpiLeaderBrand').textContent = message;
  for (const id of ['rankingTbody', 'chartBox', 'idealGrid']) {
    document.getElementById(id).replaceChildren();
  }
}

async function runRanking() {
  const request = ++rankRequest;
  clearRanking('Расчёт…');
  const payload = {
    weights: weightsDirty ? activeWeights : null
  };
  const maxPrice = document.getElementById('fMaxPrice').value;
  const minRam = document.getElementById('fMinRam').value;
  const minSsd = document.getElementById('fMinSsd').value;
  const maxWeight = document.getElementById('fMaxWeight').value;

  if (maxPrice) payload.max_price = Number(maxPrice);
  if (minRam) payload.min_ram_gb = Number(minRam);
  if (minSsd) payload.min_ssd_gb = Number(minSsd);
  if (maxWeight) payload.max_weight_kg = Number(maxWeight);

  try {
    const result = await apiFetch('/api/rank', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
    if (request !== rankRequest) return;
    lastRankResponse = result;
    renderCatalog();
    renderRankingFromCache();
  } catch (err) {
    if (request !== rankRequest) return;
    clearRanking('Ошибка расчёта');
    showToast(err.message, 'error');
  }
  try {
    await loadEvents();
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function renderRankingFromCache() {
  if (!lastRankResponse) return;
  const allResults = lastRankResponse.results || [];
  const onlyPareto = document.getElementById('fOnlyPareto').checked;
  const visibleResults = onlyPareto ? allResults.filter(r => r.is_pareto) : allResults;

  if (allResults.length > 0) {
    const top = allResults[0];
    document.getElementById('kpiLeader').textContent = top.laptop.name;
    document.getElementById('kpiLeaderBrand').textContent = `${top.laptop.brand} • ${top.laptop.price} тыс. руб.`;
    document.getElementById('kpiScore').textContent = top.closeness.toFixed(4);
    document.getElementById('kpiDistances').textContent = `D+=${top.distance_ideal.toFixed(4)} / D−=${top.distance_anti_ideal.toFixed(4)}`;
    document.getElementById('kpiPareto').textContent = `${lastRankResponse.pareto_count} из ${allResults.length}`;
    document.getElementById('kpiCount').textContent = `Показано в таблице: ${visibleResults.length}`;
  } else {
    document.getElementById('kpiLeader').textContent = 'Нет вариантов';
    document.getElementById('kpiLeaderBrand').textContent = 'Ослабьте фильтры';
    document.getElementById('kpiScore').textContent = '—';
    document.getElementById('kpiDistances').textContent = '—';
    document.getElementById('kpiPareto').textContent = '0';
    document.getElementById('kpiCount').textContent = 'Выборка пуста';
  }

  const tbody = document.getElementById('rankingTbody');
  if (!visibleResults.length) {
    tbody.innerHTML = '<tr><td colspan="11" style="text-align:center;color:var(--muted)">Нет моделей, подходящих под условия.</td></tr>';
  } else {
    tbody.innerHTML = visibleResults.map(r => {
      const pct = Math.round(r.closeness * 100);
      return `
        <tr id="result-${r.laptop.id}">
          <td><span class="badge ${r.rank === 1 ? 'badge-rank-1' : 'badge-rank-other'}">#${r.rank}</span></td>
          <td>
            <strong>${escapeHtml(r.laptop.name)}</strong><br/>
            <span style="font-size:11.5px; color:var(--muted)">${escapeHtml(r.laptop.brand)}</span>
          </td>
          <td>
            ${r.is_pareto
              ? '<span class="badge badge-pareto">Парето</span>'
              : '<span class="badge badge-dom">Домин.</span>'}
          </td>
          <td>
            <div class="score-bar"><div class="score-fill" style="width:${pct}%"></div></div>
            <strong>${r.closeness.toFixed(4)}</strong>
          </td>
          <td style="font-size:12px; color:var(--muted)">${r.distance_ideal.toFixed(3)} / ${r.distance_anti_ideal.toFixed(3)}</td>
          <td>${r.laptop.price} т.р.</td>
          <td>${r.laptop.cpu_score}</td>
          <td>${r.laptop.ram_gb} / ${r.laptop.ssd_gb}</td>
          <td>${r.laptop.battery_hours} ч</td>
          <td>${r.laptop.weight_kg} кг</td>
          <td>${r.laptop.screen_score}</td>
        </tr>
      `;
    }).join('');
  }

  renderChart(visibleResults);
  renderIdealBoxes(lastRankResponse);
}

function renderChart(results) {
  const box = document.getElementById('chartBox');
  if (!results.length) {
    box.innerHTML = '<div style="color:var(--muted);font-size:13px">Нет данных для построения графика.</div>';
    return;
  }
  const rowH = 30;
  const labelW = 240;
  const barMaxW = 420;
  const svgW = labelW + barMaxW + 90;
  const svgH = results.length * rowH + 14;

  const bars = results.map((r, i) => {
    const y = i * rowH + 8;
    const w = Math.max(4, Math.round(r.closeness * barMaxW));
    const fill = r.rank === 1 ? '#df0038' : (r.is_pareto ? '#383941' : '#80838e');
    const shortName = r.laptop.name.length > 30 ? r.laptop.name.slice(0, 29) + '…' : r.laptop.name;
    return `
      <text x="${labelW - 10}" y="${y + 15}" text-anchor="end" font-size="12" fill="#1e293b">${escapeHtml(shortName)}</text>
      <rect x="${labelW}" y="${y + 2}" width="${w}" height="18" rx="4" fill="${fill}" opacity="0.9"></rect>
      <text x="${labelW + w + 8}" y="${y + 15}" font-size="11.5" font-weight="600" fill="#334155">${r.closeness.toFixed(3)}</text>
    `;
  }).join('');

  box.innerHTML = `
    <div style="font-size:11.5px;color:var(--muted);margin-bottom:6px">
      <span style="color:#df0038;font-weight:700">■ Лидер</span> &nbsp;
      <span style="color:#383941;font-weight:700">■ Парето-оптимальный</span> &nbsp;
      <span style="color:#80838e;font-weight:700">■ Доминируемый</span>
    </div>
    <svg width="100%" viewBox="0 0 ${svgW} ${svgH}" style="max-width:${svgW}px">${bars}</svg>
  `;
}

function renderIdealBoxes(data) {
  const grid = document.getElementById('idealGrid');
  const idealRaw = data.ideal_raw_values || {};
  const antiRaw = data.anti_ideal_raw_values || {};
  if (!Object.keys(idealRaw).length) {
    grid.innerHTML = '';
    return;
  }
  grid.innerHTML = criteria.map(c => `
    <div class="ideal-box">
      <div class="title">${escapeHtml(c.title)} (${escapeHtml(c.unit)})</div>
      <div>Лучшее значение: ${idealRaw[c.code] ?? '—'}</div>
      <div>Худшее значение: ${antiRaw[c.code] ?? '—'}</div>
      <div>После нормализации и взвешивания</div>
      <strong style="color:var(--success)">A* = ${data.ideal_solution[c.code]}</strong>
      <strong style="color:var(--danger)">A− = ${data.anti_ideal_solution[c.code]}</strong>
    </div>
  `).join('');
}

async function loadEvents() {
  const items = await apiFetch('/api/events');
  const el = document.getElementById('eventsBox');
  if (!items.length) {
    el.innerHTML = '<div style="color:var(--muted)">Событий пока нет.</div>';
    return;
  }
  el.innerHTML = items.slice(0, 15).map(ev => {
    let info = '';
    if (ev.event_type === 'RankingRecalculated') {
      info = `${escapeHtml(ev.username || '')}: лидер ${escapeHtml(ev.top_laptop_name)} (C*=${ev.top_closeness}, Парето=${ev.pareto_count}/${ev.alternatives_count})`;
    } else if (ev.event_type === 'UserPreferencesUpdated') {
      info = `Обновлены веса пользователя ${escapeHtml(ev.username)}`;
    } else if (ev.name) {
      info = escapeHtml(ev.name);
    } else if (ev.username) {
      info = `${escapeHtml(ev.username)} (${escapeHtml(ev.role || '')})`;
    } else {
      info = `id=${ev.laptop_id ?? ev.user_id ?? ''}`;
    }
    const timeStr = ev.occurred_at ? new Date(ev.occurred_at).toLocaleTimeString('ru-RU') : '';
    return `
      <div class="event-item">
        <div><span class="event-type">${escapeHtml(ev.event_type)}</span> — ${info}</div>
        <div style="color:var(--muted);white-space:nowrap">${escapeHtml(timeStr)}</div>
      </div>
    `;
  }).join('');
}

async function init() {
  criteria = await apiFetch('/api/criteria');
  renderSlidersInto('rankSlidersContainer');
  renderSlidersInto('prefSlidersContainer');
  await loadUsers();
  await loadLaptops();
  await runRanking();
}

init().catch(err => showToast(err.message, 'error'));
