/* 商家页面：经营概况 + 订单省份分布 + 随时间累计的经营趋势 + 菜品表现 */
const auth = requireRole("merchant");
if (auth) initMerchant();

async function initMerchant() {
  const mid = auth.account;
  try {
    const [summary, meals, province, ts] = await Promise.all([
      api(`/api/merchant/summary?merchant_id=${encodeURIComponent(mid)}`),
      api(`/api/merchant/meals?merchant_id=${encodeURIComponent(mid)}`),
      api(`/api/merchant/province?merchant_id=${encodeURIComponent(mid)}`),
      api(`/api/timeseries?merchant_id=${encodeURIComponent(mid)}`),
    ]);
    document.getElementById("merchantTitle").textContent = `${summary.merchant_name} · 经营看板`;
    renderCards(summary.summary);
    renderProvince(province.items);
    renderTrend(ts.items);
    renderMeals(meals.items);
  } catch (e) {
    document.getElementById("merchantCards").innerHTML = `<div class="loading">加载失败：${e.message}</div>`;
  }
}

function renderCards(s) {
  s = s || {};
  const cards = [
    { label: "菜品数", value: fmt(s.meal_count, 0) },
    { label: "累计订单", value: fmt(s.order_count, 0) },
    { label: "平均评分", value: fmt(s.avg_rating, 2) },
    { label: "好评率", value: fmt((s.good_rate || 0) * 100, 1) + "%" },
    { label: "销售额 GMV", value: fmt(s.gmv, 0) + " 元" },
    { label: "客单价", value: fmt(s.avg_amount, 2) + " 元" },
  ];
  document.getElementById("merchantCards").innerHTML = cards
    .map((c) => `<div class="card"><div class="label">${c.label}</div><div class="value">${c.value}</div></div>`).join("");
}

function renderProvince(items) {
  const top = (items || []).slice(0, 12);
  barChart(document.getElementById("provinceChart"), top.map((p) => p.province), top.map((p) => p.order_count), "订单量", { rotate: 30 });
}

function renderTrend(items) {
  if (!items || !items.length) { document.getElementById("trendChart").innerHTML = '<div class="loading">暂无趋势数据</div>'; return; }
  const periods = items.map((d) => d.period);
  const orders = items.map((d) => d.orders);
  const cum = cumulative(items, "orders");
  const ctrl = renderEvolvingChart(document.getElementById("trendChart"), periods, [
    { name: "月订单量", data: orders, type: "bar" },
    { name: "累计订单", data: cum, type: "line", area: true },
  ]);
  document.getElementById("playBtn").onclick = () => ctrl.play();
  document.getElementById("allBtn").onclick = () => ctrl.showAll();
}

function renderMeals(items) {
  const t = document.getElementById("mealsTable");
  if (!items || !items.length) { t.innerHTML = '<tbody><tr><td class="loading">暂无菜品数据</td></tr></tbody>'; return; }
  t.innerHTML = `
    <thead><tr><th>菜品</th><th>品类</th><th>菜系</th><th>订单量</th><th>均分</th><th>客单价(元)</th></tr></thead>
    <tbody>${items.map((m) => `
      <tr><td>${m.meal_name}</td><td>${m.category}</td><td>${m.cuisine}</td>
      <td>${fmt(m.order_count, 0)}</td><td>${ratingPill(m.avg_rating)}</td><td>${fmt(m.avg_amount, 2)}</td></tr>`).join("")}</tbody>`;
}
