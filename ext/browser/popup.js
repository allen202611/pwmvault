// popup：列出当前站点匹配到的条目，点一条就填。这里只显示标题和账号，
// 密码一个字都不渲染到 DOM 里，点的时候直接从后台拿一次去填。

const body = document.getElementById("body");
const stateEl = document.getElementById("state");

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function say(text, cls) {
  body.replaceChildren(el("div", cls || "empty", text));
}

function hint(err) {
  const map = {
    locked: "密码本没解锁，先打开密码本解锁",
    app_not_running: "密码本没在运行，先把它打开",
    no_native_host: "还没装本机桥（跑一次 install.bat 注册）",
    no_token: "密码本还没运行过",
    timeout: "本机密码本没应答",
  };
  return map[err] || err || "不知道出了什么";
}

function fillWith(account, password) {
  stateEl.textContent = "正在填…";
  chrome.runtime.sendMessage(
    { op: "fill", account: account, password: password },
    (out) => {
      if (out && out.ok) {
        stateEl.textContent = "已填入";
        setTimeout(() => window.close(), 600);
      } else {
        stateEl.textContent = "没填上";
        say((out && (out.hint || out.error)) || "页面里没找到密码框", "bad");
      }
    }
  );
}

function render(res) {
  if (!res || res.ok === false) {
    stateEl.textContent = "未连上";
    say(hint(res && res.error), "bad");
    return;
  }
  stateEl.textContent = "已连上";
  const items = res.items || [];
  const site = el("div", "site", res.host || "");
  if (!items.length) {
    body.replaceChildren(site, el("div", "empty", "这个站点在库里没有条目"));
    return;
  }
  const frag = document.createDocumentFragment();
  frag.append(site);
  for (const it of items) {
    const box = el("div", "item");
    box.append(el("div", "t", it.title || "(没标题)"));
    const ways = Array.isArray(it.logins) ? it.logins : [];
    if (ways.length > 1) {
      // 同一条账号能拿邮箱/手机登：每种登录方式一行，密码都是同一套
      box.append(el("div", "a", `这账号有 ${ways.length} 种登录方式，点一行填它`));
      for (const one of ways) {
        const row = el("div", "idrow");
        row.append(el("span", "idlab", one.kind || "账号"));
        row.append(el("span", "idacc", one.value || "(没账号)"));
        row.addEventListener("click", (ev) => {
          ev.stopPropagation();
          fillWith(one.value || "", one.password || it.password || "");
        });
        box.append(row);
      }
    } else {
      box.append(el("div", "a", it.account || "(没账号)"));
      box.addEventListener("click", () => fillWith(it.account, it.password));
    }
    if (it.note) box.append(el("div", "n", it.note));
    if (it.totp) box.append(el("div", "n", "有动态码，去密码本里看"));
    frag.append(box);
  }
  body.replaceChildren(frag);
}

function load() {
  stateEl.textContent = "查询中…";
  say("正在问本机密码本…");
  chrome.runtime.sendMessage({ op: "match" }, (res) => {
    if (chrome.runtime.lastError) {
      stateEl.textContent = "出错";
      say(hint(chrome.runtime.lastError.message), "bad");
      return;
    }
    render(res);
  });
}

document.getElementById("retry").addEventListener("click", load);
load();
