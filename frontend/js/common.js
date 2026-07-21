/* 公共工具：API 请求、登录态、顶栏渲染、ECharts 助手（被各角色页面共用） */
const AUTH_KEY = "mealrec_auth";
const ROLE_LABELS = { diner: "订餐人", merchant: "商家", admin: "管理员" };
const CHART_COLORS = ["#4f46e5", "#06b6d4", "#f59e0b", "#16a34a", "#ec4899", "#8b5cf6", "#ef4444", "#0ea5e9"];

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error("请求失败: " + path);
  return res.json();
}
async function apiPost(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

function getAuth() {
  try { return JSON.parse(localStorage.getItem(AUTH_KEY)); } catch (e) { return null; }
}
function setAuth(a) { localStorage.setItem(AUTH_KEY, JSON.stringify(a)); }
function logout() { localStorage.removeItem(AUTH_KEY); location.href = "/"; }

/* 角色守卫：页面要求特定角色，未登录或角色不符则跳回登录页 */
function requireRole(role) {
  const auth = getAuth();
  if (!auth || auth.role !== role) { location.href = "/"; return null; }
  renderTopbar(auth);
  return auth;
}

function renderTopbar(auth) {
  const bar = document.getElementById("topbar");
  if (!bar) return;
  bar.innerHTML = `
    <div class="brand"><span class="dot"></span>餐饮平台菜品智能推荐系统</div>
    <div class="right">
      <span class="role-badge">${ROLE_LABELS[auth.role] || auth.role}</span>
      <span>${auth.name || auth.account}</span>
      <button class="btn-ghost" onclick="logout()">退出登录</button>
    </div>`;
}

function fmt(n, d = 2) {
  if (n === null || n === undefined || isNaN(n)) return "-";
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: d });
}
function ratingPill(v) {
  const c = v >= 4.2 ? "good" : (v >= 3.5 ? "mid" : "low");
  return `<span class="pill ${c}">${fmt(v, 2)}</span>`;
}
function cumulative(items, key) {
  let sum = 0;
  return items.map((it) => { sum += Number(it[key] || 0); return Number(sum.toFixed(2)); });
}

/*
 * 随时间累计变化的可视化：按月逐步揭示数据，模拟“数据随时间累计产生变化”。
 * seriesDefs: [{name, data:[...], type:'line'|'bar', area:bool}]
 * 返回 {chart, play, showAll}，页面可绑定“播放/显示全部”按钮。
 */
function renderEvolvingChart(dom, periods, seriesDefs, options) {
  const opts = Object.assign({ autoplay: true, interval: 160 }, options || {});
  const chart = echarts.init(dom);
  chart.setOption({
    color: CHART_COLORS,
    tooltip: { trigger: "axis" },
    legend: { top: 0 },
    grid: { left: 56, right: 24, top: 34, bottom: 40 },
    xAxis: { type: "category", data: [], boundaryGap: false },
    yAxis: { type: "value" },
    series: seriesDefs.map((s) => ({
      name: s.name, type: s.type || "line", smooth: true,
      areaStyle: s.area ? { opacity: 0.18 } : undefined, data: [],
    })),
  });
  let i = 0, timer = null;
  function step() {
    i += 1;
    chart.setOption({
      xAxis: { data: periods.slice(0, i) },
      series: seriesDefs.map((s) => ({ data: s.data.slice(0, i) })),
    });
    if (i >= periods.length) { clearInterval(timer); timer = null; }
  }
  function play() { if (timer) return; i = 0; timer = setInterval(step, opts.interval); }
  function showAll() {
    if (timer) { clearInterval(timer); timer = null; }
    chart.setOption({ xAxis: { data: periods }, series: seriesDefs.map((s) => ({ data: s.data })) });
  }
  if (opts.autoplay) play(); else showAll();
  window.addEventListener("resize", () => chart.resize());
  return { chart, play, showAll };
}

function barChart(dom, categories, values, name, opts) {
  const o = opts || {};
  const chart = echarts.init(dom);
  chart.setOption({
    color: CHART_COLORS,
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 56, right: 24, top: 20, bottom: o.rotate ? 70 : 40 },
    xAxis: { type: "category", data: categories, axisLabel: { rotate: o.rotate || 0 } },
    yAxis: { type: "value" },
    series: [{ name, type: "bar", data: values, itemStyle: { borderRadius: [6, 6, 0, 0] }, barMaxWidth: 36 }],
  });
  window.addEventListener("resize", () => chart.resize());
  return chart;
}
