/*
 * 电商数据可视化分析展示系统主逻辑。
 * 前端读取 Python 分析流程生成的静态 JSON API，渲染多页面驾驶舱、联动筛选和交互图表。
 */

const paths = {
  summary: ['../outputs/api/summary.json', '../outputs/reports/summary.json'],
  dimensionOptions: ['../outputs/api/dimension_options.json'],
  salesCube: ['../outputs/api/sales_cube.json'],
  monthlySales: ['../outputs/api/monthly_sales.json', '../outputs/reports/monthly_sales.json'],
  categorySales: ['../outputs/api/category_sales.json', '../outputs/reports/category_sales.json'],
  citySales: ['../outputs/api/city_sales.json', '../outputs/reports/city_sales.json'],
  genderSales: ['../outputs/api/gender_sales.json', '../outputs/reports/gender_sales.json'],
  ageGroupSales: ['../outputs/api/age_group_sales.json', '../outputs/reports/age_group_sales.json'],
  topProducts: ['../outputs/api/top_products.json', '../outputs/reports/top_products.json'],
  rfmSegments: ['../outputs/api/rfm_segments.json', '../outputs/reports/rfm_segments.json'],
  userClusters: ['../outputs/api/user_clusters_summary.json', '../outputs/reports/user_clusters_summary.json'],
  insights: ['../outputs/api/insights.json', '../outputs/reports/insights.json'],
};

const figures = [
  { title: '月度销售额趋势', desc: '展示各月份销售额变化，并对照活跃用户规模。', src: '../outputs/figures/monthly_sales_trend.png', group: 'sales' },
  { title: '商品类别销售额排行', desc: '比较不同商品类别对销售额的贡献。', src: '../outputs/figures/category_sales_bar.png', group: 'product' },
  { title: '商品类别销售额占比', desc: '观察整体销售结构中的品类占比。', src: '../outputs/figures/category_sales_share.png', group: 'product' },
  { title: '热销商品 Top 15', desc: '按销售额展示重点商品排行。', src: '../outputs/figures/top_products_sales.png', group: 'product' },
  { title: '城市销售额排行', desc: '识别贡献较高的区域市场。', src: '../outputs/figures/city_sales_bar.png', group: 'sales' },
  { title: '性别消费分析', desc: '比较不同性别群体的销售额占比和人均消费。', src: '../outputs/figures/gender_sales.png', group: 'people' },
  { title: '年龄段消费分析', desc: '展示不同年龄段用户的消费金额分布。', src: '../outputs/figures/age_group_sales.png', group: 'people' },
  { title: 'RFM 用户价值分层', desc: '统计各价值分层的用户数量。', src: '../outputs/figures/rfm_segment_distribution.png', group: 'profile' },
  { title: '用户分层销售贡献', desc: '比较不同用户分层带来的销售贡献。', src: '../outputs/figures/rfm_value_contribution.png', group: 'profile' },
  { title: '用户聚类画像散点图', desc: '从交易频次和消费金额观察用户群体差异。', src: '../outputs/figures/user_cluster_scatter.png', group: 'profile' },
  { title: '用户群体特征雷达图', desc: '对比各聚类客群在消费能力、活跃度和品类广度上的差异。', src: '../outputs/figures/user_cluster_radar.png', group: 'profile' },
];

const fallback = {
  summary: {
    project_name: '电商数据可视化分析展示系统：销售分析与用户画像看板',
    data_file: 'data/ecommerce_data.csv',
    date_start: '2024-01-01',
    date_end: '2024-12-30',
    total_sales: 65501177.34,
    transaction_records: 15000,
    total_quantity: 44975,
    user_count: 7277,
    product_count: 13802,
    category_count: 7,
    city_count: 12,
    average_transaction_amount: 4366.745156,
    average_user_spend: 9001.123724062114,
  },
  dimensionOptions: { months: [], categories: [], cities: [], genders: [], age_groups: [], rfm_segments: [], clusters: [] },
  salesCube: [],
  monthlySales: [],
  categorySales: [],
  citySales: [],
  genderSales: [],
  ageGroupSales: [],
  topProducts: [],
  rfmSegments: [],
  userClusters: [],
  insights: [
    { title: '系统提示', value: '请先运行分析脚本', description: '执行 python src/pipeline.py 后刷新页面，即可读取最新分析结果。' },
  ],
};

const state = {
  summary: null,
  dimensionOptions: fallback.dimensionOptions,
  salesCube: [],
  rfmSegments: [],
  userClusters: [],
  filters: {
    month: 'all',
    category: 'all',
    city: 'all',
    gender: 'all',
    ageGroup: 'all',
  },
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));
const defaultPage = document.body?.dataset.page || $('.page')?.id || 'home';
const moneyMetrics = new Set(['销售额', '销售贡献', '平均总消费', '平均单次消费金额', '平均客单价']);

function setActiveNav() {
  $$('[data-page-link]').forEach((link) => {
    const isActive = link.dataset.pageLink === defaultPage;
    link.classList.toggle('active', isActive);
    if (isActive) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  const title = $('.page')?.dataset.pageTitle || '首页驾驶舱';
  document.title = `${title}｜电商数据可视化分析展示系统`;
}

function escapeHtml(value) {
  return String(value ?? '—')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatNumber(value, digits = 0) {
  const number = Number(value);
  if (Number.isNaN(number)) return value ?? '—';
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: digits }).format(number);
}

function formatCurrency(value) {
  const number = Number(value);
  if (Number.isNaN(number)) return '—';
  if (Math.abs(number) >= 100000000) return `${(number / 100000000).toFixed(2)} 亿元`;
  if (Math.abs(number) >= 10000) return `${(number / 10000).toFixed(2)} 万元`;
  return `${formatNumber(number, 2)} 元`;
}

function formatPercent(value) {
  const number = Number(value);
  if (Number.isNaN(number)) return '—';
  return `${(number * 100).toFixed(2)}%`;
}

function metricFormat(metric, value) {
  if (moneyMetrics.has(metric)) return formatCurrency(value);
  if (String(metric).includes('占比')) return formatPercent(value);
  return formatNumber(value, Number(value) % 1 === 0 ? 0 : 2);
}

async function fetchJson(candidates, fallbackValue, label = '数据文件') {
  const urls = Array.isArray(candidates) ? candidates : [candidates];
  for (const path of urls) {
    try {
      const response = await fetch(path, { cache: 'no-store' });
      if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
      return await response.json();
    } catch (error) {
      // 尝试下一个兼容路径。
    }
  }
  showToast(`读取 ${label} 失败，已使用内置或空数据。请先运行 python src/pipeline.py 并通过本地静态服务访问。`);
  return fallbackValue;
}

function renderSummary(summary) {
  const heroFields = [
    ['#heroDataset', summary.data_file, ['skeleton', 'text-skeleton']],
    ['#heroPeriod', `${summary.date_start} 至 ${summary.date_end}`, ['skeleton', 'text-skeleton']],
    ['#heroTotalSales', formatCurrency(summary.total_sales), ['skeleton', 'text-skeleton']],
    ['#heroRecords', formatNumber(summary.transaction_records)],
    ['#heroUsers', formatNumber(summary.user_count)],
    ['#heroProducts', formatNumber(summary.product_count)],
    ['#heroCities', formatNumber(summary.city_count)],
  ];
  heroFields.forEach(([selector, value, classes = []]) => {
    const element = $(selector);
    if (!element) return;
    if (classes.length) element.classList.remove(...classes);
    element.textContent = value;
  });
}

function renderFigures(filter = 'all') {
  const figureGrid = $('#figureGrid');
  if (!figureGrid) return;
  const visible = filter === 'all' ? figures : figures.filter((figure) => figure.group === filter);
  figureGrid.innerHTML = visible.map((figure) => `
    <article class="figure-card reveal" data-group="${figure.group}">
      <div class="figure-meta">
        <div class="card-title-row">
          <h3>${escapeHtml(figure.title)}</h3>
          <span class="pill">${groupLabel(figure.group)}</span>
        </div>
        <p>${escapeHtml(figure.desc)}</p>
      </div>
      <button class="image-button" type="button" data-img="${figure.src}" aria-label="放大查看${escapeHtml(figure.title)}">
        <img src="${figure.src}" alt="${escapeHtml(figure.title)}" loading="lazy" onerror="this.closest('.figure-card').classList.add('is-missing'); this.alt='图表文件未找到：${escapeHtml(figure.title)}'" />
      </button>
    </article>
  `).join('');
  bindImageButtons();
}

function groupLabel(group) {
  return { sales: '销售', product: '商品', people: '人群', profile: '画像' }[group] || '图表';
}

function fillSelect(selector, values, placeholder = '全部') {
  const select = $(selector);
  if (!select) return;
  const current = select.value || 'all';
  const options = ['all', ...new Set((values || []).filter(Boolean).map(String))];
  select.innerHTML = options.map((value) => `<option value="${escapeHtml(value)}">${value === 'all' ? placeholder : escapeHtml(value)}</option>`).join('');
  select.value = options.includes(current) ? current : 'all';
}

function bindDashboardFilters() {
  const mapping = [
    ['#filterMonth', 'month'],
    ['#filterCategory', 'category'],
    ['#filterCity', 'city'],
    ['#filterGender', 'gender'],
    ['#filterAgeGroup', 'ageGroup'],
  ];
  mapping.forEach(([selector, key]) => {
    const element = $(selector);
    if (!element || element.dataset.bound === 'true') return;
    element.dataset.bound = 'true';
    element.addEventListener('change', () => {
      state.filters[key] = element.value;
      renderSalesDashboard();
    });
  });
  const reset = $('#resetFilters');
  if (reset && reset.dataset.bound !== 'true') {
    reset.dataset.bound = 'true';
    reset.addEventListener('click', () => {
      state.filters = { month: 'all', category: 'all', city: 'all', gender: 'all', ageGroup: 'all' };
      mapping.forEach(([selector, key]) => {
        const element = $(selector);
        if (element) element.value = state.filters[key];
      });
      renderSalesDashboard();
      showToast('已重置全部筛选条件');
    });
  }
}

function renderSalesFilterOptions(options) {
  fillSelect('#filterMonth', options.months, '全部月份');
  fillSelect('#filterCategory', options.categories, '全部品类');
  fillSelect('#filterCity', options.cities, '全部城市');
  fillSelect('#filterGender', options.genders, '全部性别');
  fillSelect('#filterAgeGroup', options.age_groups, '全部年龄段');
  bindDashboardFilters();
}

function applySalesFilters(rows = state.salesCube, filters = state.filters) {
  return rows.filter((row) => (
    (filters.month === 'all' || String(row['月份']) === filters.month)
    && (filters.category === 'all' || String(row['商品类别']) === filters.category)
    && (filters.city === 'all' || String(row['用户城市']) === filters.city)
    && (filters.gender === 'all' || String(row['用户性别']) === filters.gender)
    && (filters.ageGroup === 'all' || String(row['年龄段']) === filters.ageGroup)
  ));
}

function aggregateBy(rows, dimension) {
  const bucket = new Map();
  rows.forEach((row) => {
    const key = String(row[dimension] ?? '未知');
    const current = bucket.get(key) || { name: key, 销售额: 0, 销量: 0, 交易记录数: 0, 活跃用户数: 0, 商品数: 0 };
    current.销售额 += Number(row['销售额'] || 0);
    current.销量 += Number(row['销量'] || 0);
    current.交易记录数 += Number(row['交易记录数'] || 0);
    current.活跃用户数 += Number(row['活跃用户数'] || 0);
    current.商品数 += Number(row['商品数'] || 0);
    bucket.set(key, current);
  });
  return Array.from(bucket.values());
}

function sumMetric(rows, metric) {
  return rows.reduce((sum, row) => sum + Number(row[metric] || 0), 0);
}

function setFilterValue(key, value) {
  const map = {
    month: '#filterMonth',
    category: '#filterCategory',
    city: '#filterCity',
    gender: '#filterGender',
    ageGroup: '#filterAgeGroup',
  };
  state.filters[key] = String(value);
  const element = $(map[key]);
  if (element) element.value = String(value);
  renderSalesDashboard();
}

function renderFilteredKpis(rows) {
  const totalSales = sumMetric(rows, '销售额');
  const records = sumMetric(rows, '交易记录数');
  const users = sumMetric(rows, '活跃用户数');
  const quantity = sumMetric(rows, '销量');
  const fields = [
    ['#filteredSales', formatCurrency(totalSales)],
    ['#filteredRecords', formatNumber(records)],
    ['#filteredUsers', formatNumber(users)],
    ['#filteredQuantity', formatNumber(quantity)],
  ];
  fields.forEach(([selector, value]) => {
    const element = $(selector);
    if (element) element.textContent = value;
  });
}

function renderEmptyChart(selector, message = '暂无数据') {
  const box = $(selector);
  if (!box) return;
  box.innerHTML = `<div class="chart-empty">${escapeHtml(message)}</div>`;
}

function renderLineChart(selector, rows, options) {
  const box = $(selector);
  if (!box) return;
  if (!rows.length) return renderEmptyChart(selector);
  const width = 720;
  const height = 280;
  const pad = { left: 54, right: 20, top: 24, bottom: 46 };
  const max = Math.max(...rows.map((row) => Number(row[options.valueKey] || 0)), 1);
  const points = rows.map((row, index) => {
    const x = pad.left + (rows.length === 1 ? 0 : index * (width - pad.left - pad.right) / (rows.length - 1));
    const y = height - pad.bottom - (Number(row[options.valueKey] || 0) / max) * (height - pad.top - pad.bottom);
    return { x, y, row };
  });
  const polyline = points.map((point) => `${point.x},${point.y}`).join(' ');
  const labels = points.map((point, index) => index % 2 === 0 || rows.length <= 8 ? `
    <text x="${point.x}" y="${height - 14}" text-anchor="middle" class="svg-label">${escapeHtml(point.row.name)}</text>
  ` : '').join('');
  box.innerHTML = `
    <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(options.title)}">
      <line x1="${pad.left}" y1="${height - pad.bottom}" x2="${width - pad.right}" y2="${height - pad.bottom}" class="axis-line"></line>
      <line x1="${pad.left}" y1="${pad.top}" x2="${pad.left}" y2="${height - pad.bottom}" class="axis-line"></line>
      <polyline points="${polyline}" class="trend-line"></polyline>
      ${points.map((point) => `<circle cx="${point.x}" cy="${point.y}" r="6" class="trend-dot" data-filter-key="${options.filterKey || ''}" data-filter-value="${escapeHtml(point.row.name)}"><title>${escapeHtml(point.row.name)}：${metricFormat(options.valueKey, point.row[options.valueKey])}</title></circle>`).join('')}
      ${labels}
    </svg>
  `;
  bindChartHotspots(box);
}

function renderBarChart(selector, rows, options) {
  const box = $(selector);
  if (!box) return;
  const data = rows.slice(0, options.limit || 8);
  if (!data.length) return renderEmptyChart(selector);
  const max = Math.max(...data.map((row) => Number(row[options.valueKey] || 0)), 1);
  box.innerHTML = `<div class="bar-list">${data.map((row, index) => {
    const percent = Math.max(2, (Number(row[options.valueKey] || 0) / max) * 100);
    return `
      <button class="bar-row" type="button" data-filter-key="${options.filterKey || ''}" data-filter-value="${escapeHtml(row.name)}">
        <span class="bar-rank">${String(index + 1).padStart(2, '0')}</span>
        <span class="bar-name">${escapeHtml(row.name)}</span>
        <span class="bar-track"><span style="width:${percent.toFixed(2)}%"></span></span>
        <strong>${metricFormat(options.valueKey, row[options.valueKey])}</strong>
      </button>
    `;
  }).join('')}</div>`;
  bindChartHotspots(box);
}

function renderShareChart(selector, rows, options) {
  const box = $(selector);
  if (!box) return;
  const data = rows.slice(0, options.limit || 6);
  const total = data.reduce((sum, row) => sum + Number(row[options.valueKey] || 0), 0);
  if (!data.length || !total) return renderEmptyChart(selector);
  box.innerHTML = `<div class="share-list">${data.map((row) => {
    const percent = Number(row[options.valueKey] || 0) / total;
    return `
      <button class="share-row" type="button" data-filter-key="${options.filterKey || ''}" data-filter-value="${escapeHtml(row.name)}">
        <span>${escapeHtml(row.name)}</span>
        <strong>${formatPercent(percent)}</strong>
        <i style="width:${Math.max(2, percent * 100).toFixed(2)}%"></i>
      </button>
    `;
  }).join('')}</div>`;
  bindChartHotspots(box);
}

function bindChartHotspots(root) {
  root.querySelectorAll('[data-filter-key]').forEach((button) => {
    const key = button.dataset.filterKey;
    const value = button.dataset.filterValue;
    if (!key || key === 'undefined') return;
    button.addEventListener('click', () => setFilterValue(key, value));
  });
}

function renderSalesDashboard() {
  if (!$('#filteredSales')) return;
  const rows = applySalesFilters();
  renderFilteredKpis(rows);

  const monthly = aggregateBy(rows, '月份').sort((a, b) => a.name.localeCompare(b.name));
  const categories = aggregateBy(rows, '商品类别').sort((a, b) => b.销售额 - a.销售额);
  const cities = aggregateBy(rows, '用户城市').sort((a, b) => b.销售额 - a.销售额);
  const peopleDimension = state.filters.gender === 'all' ? '用户性别' : '年龄段';
  const peopleFilterKey = peopleDimension === '用户性别' ? 'gender' : 'ageGroup';
  const people = aggregateBy(rows, peopleDimension).sort((a, b) => b.销售额 - a.销售额);

  renderLineChart('#chartMonthlyTrend', monthly, { title: '月度销售趋势', valueKey: '销售额', filterKey: 'month' });
  renderBarChart('#chartCategoryBar', categories, { valueKey: '销售额', filterKey: 'category', limit: 8 });
  renderBarChart('#chartCityBar', cities, { valueKey: '销售额', filterKey: 'city', limit: 8 });
  renderShareChart('#chartPeopleShare', people, { valueKey: '销售额', filterKey: peopleFilterKey, limit: 6 });
}

function renderTable(selector, rows, columns, formatters = {}) {
  const table = $(selector);
  if (!table) return;
  if (!rows || rows.length === 0) {
    table.querySelector('thead').innerHTML = '';
    table.querySelector('tbody').innerHTML = '<tr><td class="empty-cell">暂无数据，请先运行分析脚本。</td></tr>';
    return;
  }
  table.querySelector('thead').innerHTML = `<tr>${columns.map((col) => `<th>${escapeHtml(col)}</th>`).join('')}</tr>`;
  table.querySelector('tbody').innerHTML = rows.map((row) => `
    <tr>${columns.map((col) => {
      const value = row[col];
      const formatter = formatters[col];
      return `<td>${escapeHtml(formatter ? formatter(value) : value ?? '—')}</td>`;
    }).join('')}</tr>
  `).join('');
}

function renderProfileTables(segments, clusters) {
  renderTable('#segmentTable', segments, ['用户分层', '用户数', '销售贡献', '用户占比', '销售贡献占比'], {
    用户数: (v) => formatNumber(v),
    销售贡献: (v) => formatCurrency(v),
    用户占比: (v) => formatPercent(v),
    销售贡献占比: (v) => formatPercent(v),
  });
  renderTable('#clusterTable', clusters, ['客群名称', '用户数', '平均总消费', '平均交易记录数', '代表偏好品类'], {
    用户数: (v) => formatNumber(v),
    平均总消费: (v) => formatCurrency(v),
    平均交易记录数: (v) => formatNumber(v, 2),
  });
  if ($('#segmentStatus')) $('#segmentStatus').textContent = segments.length ? '已加载' : '待生成';
  if ($('#clusterStatus')) $('#clusterStatus').textContent = clusters.length ? '已加载' : '待生成';
}

function renderProfileCharts(segments, clusters) {
  const segmentUsers = segments.map((row) => ({ name: row['用户分层'], 用户数: row['用户数'] })).sort((a, b) => b.用户数 - a.用户数);
  const segmentSales = segments.map((row) => ({ name: row['用户分层'], 销售贡献: row['销售贡献'] })).sort((a, b) => b.销售贡献 - a.销售贡献);
  renderBarChart('#chartRfmSegments', segmentUsers, { valueKey: '用户数', limit: 8 });
  renderBarChart('#chartRfmContribution', segmentSales, { valueKey: '销售贡献', limit: 8 });
  renderClusterMatrix('#chartClusterMatrix', clusters);
}

function renderClusterMatrix(selector, clusters) {
  const box = $(selector);
  if (!box) return;
  if (!clusters.length) return renderEmptyChart(selector);
  const metrics = ['平均总消费', '平均交易记录数', '平均购买品类数', '平均客单价'];
  const maxValues = Object.fromEntries(metrics.map((metric) => [metric, Math.max(...clusters.map((row) => Number(row[metric] || 0)), 1)]));
  box.innerHTML = `<div class="cluster-matrix">${clusters.map((cluster) => `
    <article>
      <strong>${escapeHtml(cluster['客群名称'])}</strong>
      <small>${formatNumber(cluster['用户数'])} 人｜偏好 ${escapeHtml(cluster['代表偏好品类'])}</small>
      ${metrics.map((metric) => `
        <div class="matrix-row">
          <span>${escapeHtml(metric.replace('平均', ''))}</span>
          <i><b style="width:${Math.max(3, Number(cluster[metric] || 0) / maxValues[metric] * 100).toFixed(2)}%"></b></i>
          <em>${metricFormat(metric, cluster[metric])}</em>
        </div>
      `).join('')}
    </article>
  `).join('')}</div>`;
}

function renderInsights(insights) {
  const insightGrid = $('#insightGrid');
  if (!insightGrid) return;
  const items = [...(insights && insights.length ? insights : fallback.insights)];
  if (items.length < 6) {
    items.push({
      title: '运营行动建议',
      value: '分层触达',
      description: '围绕重点品类、核心城市和高价值客群制定差异化商品推荐、会员权益和复购激励策略。',
    });
  }
  insightGrid.innerHTML = items.slice(0, 6).map((item) => `
    <article class="glass-card reveal insight-card">
      <p class="eyebrow">Insight</p>
      <h3>${escapeHtml(item.title)}</h3>
      <strong>${escapeHtml(item.value)}</strong>
      <p>${escapeHtml(item.description)}</p>
    </article>
  `).join('');
}

function bindFilters() {
  $$('.filter-button').forEach((button) => {
    button.addEventListener('click', () => {
      $$('.filter-button').forEach((item) => {
        item.classList.remove('active');
        item.setAttribute('aria-selected', 'false');
      });
      button.classList.add('active');
      button.setAttribute('aria-selected', 'true');
      renderFigures(button.dataset.filter);
    });
  });
}

function bindImageButtons() {
  $$('.image-button').forEach((button) => {
    button.addEventListener('click', () => openImage(button.dataset.img));
  });
}

function openImage(src) {
  const dialog = $('#imageDialog');
  const image = $('#dialogImage');
  if (!dialog || !image) {
    window.open(src, '_blank', 'noreferrer');
    return;
  }
  image.src = src;
  if (typeof dialog.showModal === 'function') dialog.showModal();
  else window.open(src, '_blank', 'noreferrer');
}

function closeImage() {
  const dialog = $('#imageDialog');
  if (dialog?.open) dialog.close();
}

function showToast(message) {
  const toast = $('#toast');
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 4200);
}

function bindChrome() {
  $('#themeToggle')?.addEventListener('click', () => {
    const root = document.documentElement;
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    root.dataset.theme = next;
    localStorage.setItem('dashboard-theme', next);
    showToast(next === 'light' ? '已切换为浅色主题' : '已切换为深色主题');
  });

  $('#refreshButton')?.addEventListener('click', () => {
    loadDashboard();
    showToast('正在重新读取分析结果文件…');
  });

  $('#closeDialog')?.addEventListener('click', closeImage);
  $('#imageDialog')?.addEventListener('click', (event) => {
    if (event.target.id === 'imageDialog') closeImage();
  });
  window.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeImage();
  });
}

function initTheme() {
  const saved = localStorage.getItem('dashboard-theme') || 'light';
  document.documentElement.dataset.theme = saved;
}

async function loadDashboard() {
  const [summary, dimensionOptions, salesCube, rfmSegments, userClusters, insights] = await Promise.all([
    fetchJson(paths.summary, fallback.summary, '系统摘要'),
    fetchJson(paths.dimensionOptions, fallback.dimensionOptions, '筛选维度'),
    fetchJson(paths.salesCube, fallback.salesCube, '销售数据立方'),
    fetchJson(paths.rfmSegments, fallback.rfmSegments, 'RFM 分层'),
    fetchJson(paths.userClusters, fallback.userClusters, '聚类画像'),
    fetchJson(paths.insights, fallback.insights, '运营洞察'),
  ]);

  state.summary = summary;
  state.dimensionOptions = dimensionOptions;
  state.salesCube = salesCube;
  state.rfmSegments = rfmSegments;
  state.userClusters = userClusters;

  renderSummary(summary);
  renderSalesFilterOptions(dimensionOptions);
  renderSalesDashboard();
  renderProfileTables(rfmSegments, userClusters);
  renderProfileCharts(rfmSegments, userClusters);
  renderInsights(insights);
}

function boot() {
  initTheme();
  bindChrome();
  bindFilters();
  setActiveNav();
  renderFigures('all');
  loadDashboard();
}

boot();
