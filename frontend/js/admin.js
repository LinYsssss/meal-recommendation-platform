/* 管理员页面：全局统计 + 时间累计趋势 + 特征分析 + 模型对比 + 热门榜 */
const auth = requireRole("admin");
if (auth) initAdmin();

async function initAdmin() {
  try {
    const [overview, rating, category, province, feature, models, ts, top] = await Promise.all([
      api("/api/overview"),
      api("/api/rating-distribution"),
      api("/api/category-stats"),
      api("/api/provinces"),
      api("/api/feature-analysis"),
      api("/api/model-comparison"),
      api("/api/timeseries"),
      api("/api/top-meals?limit=15"),
    ]);
    renderOverview(overview.items);
    renderTrend(ts.items);
    renderRating(rating.items);
    renderCategory(category.items);
    renderProvince(province.items);
    renderFeature(feature.items);
    renderModels(models.items);
    renderTopMeals(top.items);
  } catch (e) {
    document.getElementById("overviewCards").innerHTML = `<div class="loading">加载失败：${e.message}</div>`;
  }
}

function renderOverview(items) {
  document.getElementById("overviewCards").innerHTML = items
    .map((m) => `<div class="card"><div class="label">${m.description}</div><div class="value">${fmt(m.value, 4)}</div></div>`).join("");
}

function renderTrend(items) {
  if (!items || !items.length) return;
  const periods = items.map((d) => d.period);
  const ctrl = renderEvolvingChart(document.getElementById("trendChart"), periods, [
    { name: "月订单量", data: items.map((d) => d.orders), type: "bar" },
    { name: "累计订单", data: cumulative(items, "orders"), type: "line", area: true },
    { name: "累计销售额(元)", data: cumulative(items, "gmv"), type: "line" },
  ]);
  document.getElementById("playBtn").onclick = () => ctrl.play();
  document.getElementById("allBtn").onclick = () => ctrl.showAll();
}

function renderRating(items) {
  const chart = echarts.init(document.getElementById("ratingChart"));
  chart.setOption({
    color: CHART_COLORS,
    tooltip: { trigger: "item" },
    series: [{
      type: "pie", radius: ["45%", "70%"], data: items.map((r) => ({ name: r.rating + " 星", value: r.count })),
      label: { formatter: "{b}: {d}%" },
    }],
  });
  window.addEventListener("resize", () => chart.resize());
}

function renderCategory(items) {
  barChart(document.getElementById("categoryChart"), items.map((c) => c.category), items.map((c) => c.rating_count), "订单量", { rotate: 30 });
}

function renderProvince(items) {
  const top = (items || []).slice(0, 12);
  barChart(document.getElementById("provinceChart"), top.map((p) => p.province), top.map((p) => p.order_count), "订单量", { rotate: 30 });
}

function renderFeature(items) {
  const t = document.getElementById("featureTable");
  if (!items || !items.length) { t.innerHTML = '<tbody><tr><td class="loading">暂无特征分析</td></tr></tbody>'; return; }
  t.innerHTML = `
    <thead><tr><th>特征</th><th>众数</th><th>中位数</th><th>标准差</th><th>结论</th></tr></thead>
    <tbody>${items.map((f) => `
      <tr><td><b>${f.feature}</b></td><td>${f.mode}</td><td>${f.median}</td><td>${fmt(f.std, 2)}</td>
      <td style="white-space:normal;max-width:360px">${f.conclusion}</td></tr>`).join("")}</tbody>`;
}

function renderModels(items) {
  const t = document.getElementById("modelTable");
  if (!items || !items.length) {
    t.innerHTML = '<tbody><tr><td class="loading">暂无模型对比数据，请先运行 spark/train_recommenders.py</td></tr></tbody>';
    return;
  }
  const cols = Object.keys(items[0]).filter((k) => k !== "is_selected");
  t.innerHTML = `
    <thead><tr>${cols.map((c) => `<th>${c}</th>`).join("")}<th>选用</th></tr></thead>
    <tbody>${items.map((row) => {
      const sel = row.is_selected === 1 || row.is_selected === true || row.is_selected === "True";
      return `<tr class="${sel ? "selected-row" : ""}">${cols.map((c) => `<td>${row[c] === null ? "-" : row[c]}</td>`).join("")}<td>${sel ? "✅" : ""}</td></tr>`;
    }).join("")}</tbody>`;
}

function renderTopMeals(items) {
  const t = document.getElementById("topMealsTable");
  t.innerHTML = `
    <thead><tr><th>#</th><th>菜品</th><th>品类</th><th>均分</th><th>评分数</th><th>综合得分</th></tr></thead>
    <tbody>${items.map((m) => `
      <tr><td>${m.rank_no}</td><td>${m.meal_name}</td><td>${m.category}</td>
      <td>${ratingPill(m.avg_rating)}</td><td>${fmt(m.rating_count, 0)}</td><td>${fmt(m.weighted_score, 3)}</td></tr>`).join("")}</tbody>`;
}
