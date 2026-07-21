/* 登录页逻辑：切换角色、加载下拉数据、调用 /api/login 后按角色跳转到对应界面 */
let currentRole = "diner";

async function init() {
  document.querySelectorAll(".role-tab").forEach((tab) => {
    tab.onclick = () => selectRole(tab.dataset.role);
  });
  document.getElementById("loginBtn").onclick = doLogin;
  document.getElementById("adminPassword").addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });

  try {
    const [users, merchants] = await Promise.all([api("/api/users?limit=200"), api("/api/merchants")]);
    document.getElementById("dinerSelect").innerHTML = users.items
      .map((u) => `<option value="${u.UserID}">${u.UserID}（${u.rating_count} 条评分）</option>`).join("");
    document.getElementById("merchantSelect").innerHTML = merchants.items
      .map((m) => `<option value="${m.merchant_id}">${m.merchant_name}（${m.meal_count}菜 / ${m.order_count}单）</option>`).join("");
  } catch (e) {
    document.getElementById("loginMsg").textContent = "无法连接后端，请确认服务已启动";
  }
  selectRole("diner");
}

function selectRole(role) {
  currentRole = role;
  document.querySelectorAll(".role-tab").forEach((t) => t.classList.toggle("active", t.dataset.role === role));
  document.getElementById("field-diner").style.display = role === "diner" ? "block" : "none";
  document.getElementById("field-merchant").style.display = role === "merchant" ? "block" : "none";
  document.getElementById("field-admin").style.display = role === "admin" ? "block" : "none";
  document.getElementById("loginMsg").textContent = "";
}

async function doLogin() {
  const body = { role: currentRole };
  if (currentRole === "diner") body.account = document.getElementById("dinerSelect").value;
  else if (currentRole === "merchant") body.account = document.getElementById("merchantSelect").value;
  else { body.account = document.getElementById("adminAccount").value; body.password = document.getElementById("adminPassword").value; }

  const msg = document.getElementById("loginMsg");
  msg.textContent = "登录中…";
  try {
    const res = await apiPost("/api/login", body);
    if (!res.ok) { msg.textContent = res.message || "登录失败"; return; }
    setAuth({ role: res.role, account: res.account, name: res.name });
    location.href = res.role === "diner" ? "/diner.html" : res.role === "merchant" ? "/merchant.html" : "/admin.html";
  } catch (e) {
    msg.textContent = "登录请求失败，请重试";
  }
}

init();
