let selectedBrand = '';
let favoritesOnly = false;
const favoritesByUser = new Map();

function favorites() {
  const key = 'laptop-favorites:' + currentUser.username;
  if (!favoritesByUser.has(key)) {
    let ids = [];
    try {
      const stored = JSON.parse(localStorage.getItem(key));
      if (Array.isArray(stored)) ids = stored;
    } catch { /* Хранилище браузера может быть отключено. */ }
    favoritesByUser.set(key, new Set(ids));
  }
  return favoritesByUser.get(key);
}

function toggleFavorite(id, button) {
  const saved = favorites();
  if (saved.has(id)) saved.delete(id);
  else saved.add(id);
  try {
    localStorage.setItem('laptop-favorites:' + currentUser.username, JSON.stringify([...saved]));
  } catch {
    showToast('Избранное доступно до обновления страницы');
  }
  if (favoritesOnly) renderCatalog();
  else button.setAttribute('aria-pressed', String(saved.has(id)));
}

function openCatalog(onlySaved = false) {
  favoritesOnly = onlySaved;
  selectedBrand = '';
  document.getElementById('catalogSearch').value = '';
  switchTab('alternatives');
  renderBrands();
  renderCatalog();
}

function searchCatalog() {
  if (!document.getElementById('tab-alternatives').classList.contains('active')) {
    favoritesOnly = false;
    selectedBrand = '';
    renderBrands();
    switchTab('alternatives');
  }
  renderCatalog();
  window.scrollTo(0, 0);
}

function renderBrands() {
  const brands = [...new Set(laptops.map(l => l.brand))].sort();
  if (!brands.includes(selectedBrand)) selectedBrand = '';
  const row = document.getElementById('brands');
  row.replaceChildren();
  for (const brand of ['', ...brands]) {
    const button = document.createElement('button');
    button.textContent = brand || 'Все бренды';
    button.setAttribute('aria-pressed', String(brand === selectedBrand));
    button.onclick = () => {
      selectedBrand = brand;
      for (const item of row.children) item.setAttribute('aria-pressed', String(item === button));
      renderCatalog();
    };
    row.append(button);
  }
}

function renderCatalog() {
  if (!currentUser) return;
  const query = document.getElementById('catalogSearch').value.trim().toLowerCase();
  const saved = favorites();
  const ranked = new Map(lastRankResponse?.results.map(r => [r.laptop.id, r]));
  const items = laptops.filter(l =>
    (!selectedBrand || selectedBrand === l.brand) &&
    (!favoritesOnly || saved.has(l.id)) &&
    [l.brand, l.name, l.notes].join(' ').toLowerCase().includes(query)
  );
  // Ограничения действуют на расчёт. В каталоге остаются и модели вне выборки.
  const rank = l => ranked.get(l.id)?.rank ?? laptops.length + 1;
  const sorts = {
    rank: (a, b) => rank(a) - rank(b),
    price: (a, b) => a.price - b.price,
    priceDesc: (a, b) => b.price - a.price,
    cpu: (a, b) => b.cpu_score - a.cpu_score,
    battery: (a, b) => b.battery_hours - a.battery_hours,
    weight: (a, b) => a.weight_kg - b.weight_kg
  };
  items.sort(sorts[document.getElementById('catalogSort').value]);
  document.getElementById('catalogTitle').textContent = favoritesOnly ? 'Избранное' : 'Ноутбуки';
  document.getElementById('showFavorites').setAttribute('aria-pressed', String(favoritesOnly));
  document.getElementById('catalogCount').textContent = items.length;
  document.getElementById('products').innerHTML = items.map(l =>
    laptopCard(l, ranked.get(l.id), saved.has(l.id))
  ).join('');
  document.getElementById('catalogEmpty').classList.toggle('hidden', items.length > 0);
  document.getElementById('emptyMessage').textContent = !laptops.length
    ? 'Каталог пока пуст'
    : favoritesOnly && !query && !selectedBrand
      ? 'Нажмите на сердце рядом с моделью, чтобы добавить её в избранное.'
      : 'По вашему запросу ничего не найдено';
}

function laptopCard(l, result, saved) {
  const name = l.name.toLowerCase().startsWith(l.brand.toLowerCase() + ' ')
    ? l.name.slice(l.brand.length + 1) : l.name;
  const number = value => value.toLocaleString('ru-RU');
  const label = result ? '№ ' + result.rank + ' в TOPSIS' : 'Вне рейтинга';
  return `
    <article class="product">
      <div class="product-head">
        <strong>${escapeHtml(l.brand)}</strong>
        <span class="rank-tag ${result?.rank === 1 ? 'winner' : ''}">${label}</span>
      </div>
      <h2>${escapeHtml(name)}</h2>
      <div class="processor">${escapeHtml(l.notes || 'CPU')} · ${number(l.cpu_score)} баллов</div>
      <dl>
        <div><dt>ОЗУ</dt><dd>${l.ram_gb} ГБ</dd></div>
        <div><dt>SSD</dt><dd>${l.ssd_gb} ГБ</dd></div>
        <div><dt>Автономность</dt><dd>${number(l.battery_hours)} ч</dd></div>
        <div><dt>Вес</dt><dd>${number(l.weight_kg)} кг</dd></div>
      </dl>
      <div class="price-line">
        <strong>${number(l.price * 1000)} ₽</strong>
        <span title="Оценка экрана из 10"><b>★</b> ${number(l.screen_score)} <small>экран</small></span>
      </div>
      <div class="actions">
        <button class="btn btn-success" onclick="showRank(${l.id})">${result ? 'В рейтинге' : 'К настройкам рейтинга'}</button>
        <button class="favorite" aria-label="Избранное — ${escapeHtml(l.name)}" aria-pressed="${saved}"
          onclick="toggleFavorite(${l.id}, this)"><svg><use href="#heart"/></svg></button>
      </div>
      ${currentUser.role === 'admin' ? `
        <div class="actions">
          <button class="btn btn-secondary btn-sm" onclick="startEditLaptop(${l.id})">Изменить</button>
          <button class="btn btn-danger btn-sm" onclick="deleteLaptop(${l.id})">Удалить</button>
        </div>` : ''}
    </article>`;
}

function showRank(id) {
  switchTab('ranking');
  document.querySelectorAll('.selected-row').forEach(row => row.classList.remove('selected-row'));
  const item = lastRankResponse?.results.find(r => r.laptop.id === id);
  if (!item) {
    document.getElementById('fMaxPrice').focus();
    showToast('Проверьте ограничения и пересчитайте рейтинг');
    return;
  }
  const pareto = document.getElementById('fOnlyPareto');
  if (pareto.checked && !item.is_pareto) {
    pareto.checked = false;
    renderRankingFromCache();
    showToast('Показаны все модели рейтинга');
  }
  const row = document.getElementById('result-' + id);
  row.classList.add('selected-row');
  row.scrollIntoView({ block: 'center', inline: 'start' });
}
