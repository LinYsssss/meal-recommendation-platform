/* 订餐人页面：个性化多模型推荐 + 偏好 + 评分历史 + 菜品搜索 */
const auth = requireRole("diner");
if (auth) initDiner();

async function initDiner() {
  const uid = auth.account;
  try {
    const [profile, recs] = await Promise.all([
      api(`/api/diner/profile?user_id=${encodeURIComponent(uid)}`),
      api(`/api/recommendations?user_id=${encodeURIComponent(uid)}&limit=8`),
    ]);
    renderCards(profile);
    renderPrefs(recs.preferences);
    renderRecs(recs);
    renderHistory(profile.history);
  } catch (e) {
    document.getElementById("recGrid").innerHTML = `<div class="loading">加载失败：${e.message}</div>`;
  }
  document.getElementById("searchBtn").onclick = doSearch;
  document.getElementById("searchInput").addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });
}

function renderCards(p) {
  const s = p.summary || {};
  const cards = [
    { label: "我的订单数", value: fmt(s.order_count, 0) },
    { label: "我的平均评分", value: fmt(s.avg_rating, 2) },
    { label: "我的平均客单价", value: fmt(s.avg_amount, 2) + " 元" },
    { label: "常购省份", value: p.province || "-" },
  ];
  document.getElementById("dinerCards").innerHTML = cards
    .map((c) => `<div class="card"><div class="label">${c.label}</div><div class="value">${c.value}</div></div>`).join("");
}

function renderPrefs(prefs) {
  const el = document.getElementById("prefTags");
  if (!prefs || !prefs.length) { el.innerHTML = '<span class="loading">暂无偏好数据</span>'; return; }
  el.innerHTML = prefs.map((p) => `<span class="tag">${p.category} · 均分${fmt(p.avg_rating, 2)} · ${p.rating_count}次</span>`).join("");
}

function recColumn(title, badge, items) {
  const body = (items && items.length)
    ? items.map((it) => `
        <div class="rec-item">
          <div class="name">${it.rank_no}. ${it.meal_name}</div>
          <div class="meta">${it.category} · 评分 ${fmt(it.recommend_score, 2)}</div>
        </div>`).join("")
    : '<div class="rec-item meta">暂无结果</div>';
  return `<div class="rec-col"><h4>${title}<span class="badge">${badge}</span></h4>${body}</div>`;
}

function renderRecs(recs) {
  const grid = document.getElementById("recGrid");
  grid.innerHTML = [
    recColumn("混合推荐", "Hybrid", recs.items),
    recColumn("内容推荐", "sklearn", recs.content_based),
    recColumn("深度模型", "PyTorch", recs.deep_based),
    recColumn("基于用户", "User-CF", recs.user_based),
    recColumn("基于物品", "Item-CF", recs.item_based),
  ].join("");
}

function renderHistory(history) {
  const t = document.getElementById("historyTable");
  if (!history || !history.length) { t.innerHTML = '<tbody><tr><td class="loading">暂无评分记录</td></tr></tbody>'; return; }
  t.innerHTML = `
    <thead><tr><th>日期</th><th>菜品</th><th>品类</th><th>商家</th><th>评分</th><th>金额(元)</th></tr></thead>
    <tbody>${history.map((h) => `
      <tr><td>${h.rating_date || "-"}</td><td>${h.meal_name || h.MealID}</td><td>${h.category || "-"}</td>
      <td>${h.merchant_name || "-"}</td><td>${ratingPill(h.Rating)}</td><td>${fmt(h.amount, 2)}</td></tr>`).join("")}</tbody>`;
}

async function doSearch() {
  const q = document.getElementById("searchInput").value.trim();
  const t = document.getElementById("searchTable");
  if (!q) { t.innerHTML = ""; return; }
  const data = await api(`/api/search-meals?q=${encodeURIComponent(q)}`);
  if (!data.items.length) { t.innerHTML = '<tbody><tr><td class="loading">无匹配菜品</td></tr></tbody>'; return; }
  t.innerHTML = `
    <thead><tr><th>菜品</th><th>品类</th><th>菜系</th><th>商家</th><th>均分</th><th>评分数</th></tr></thead>
    <tbody>${data.items.map((m) => `
      <tr><td>${m.meal_name}</td><td>${m.category}</td><td>${m.cuisine}</td><td>${m.merchant_name || "-"}</td>
      <td>${ratingPill(m.avg_rating)}</td><td>${fmt(m.rating_count, 0)}</td></tr>`).join("")}</tbody>`;
}
