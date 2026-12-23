// 密码本扩展的后台：只做一件事——把 popup 的请求转给本机密码本。
// 走本机回环 HTTP（127.0.0.1），不联网、不缓存密码、不开长连接。

const PORTS = [47870, 47871, 47872, 47873, 47874];
const MARKER = "X-PwmVault-Bridge";
let baseUrl = null;

async function probe(port) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 600);
  try {
    const r = await fetch(`http://127.0.0.1:${port}/ping`, {
      headers: { [MARKER]: "1" },
      signal: ctl.signal,
      cache: "no-store",
    });
    return r.ok ? `http://127.0.0.1:${port}` : null;
  } catch (e) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function findBase(force) {
  if (baseUrl && !force) return baseUrl;
  baseUrl = null;
  for (const p of PORTS) {
    const got = await probe(p);
    if (got) { baseUrl = got; return got; }
  }
  return null;
}

function fail(error, hint) {
  return { ok: false, error, hint };
}

async function ask(request, timeoutMs = 4000) {
  if (!request || request.op === "ping" || request.op === "match") {
    let base = await findBase(false);
    if (!base) base = await findBase(true);       // 端口可能换过，再探一轮
    if (!base) return fail("app_not_running", "本机密码本没在运行");
    const path = request.op === "match"
      ? `/match?host=${encodeURIComponent(request.host || "")}`
      : "/ping";
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeoutMs);
    try {
      const r = await fetch(base + path, {
        headers: { [MARKER]: "1" },
        signal: ctl.signal,
        cache: "no-store",
      });
      if (r.status === 423) return fail("locked", "密码本还锁着，先在电脑上解锁");
      if (!r.ok) {
        if (r.status === 403 || r.status === 400) {
          return fail("bad_origin", "扩展身份没被密码本认可");
        }
        return fail("bad_status", `密码本返回 ${r.status}`);
      }
      return await r.json();
    } catch (e) {
      baseUrl = null;                              // 下次重新探端口
      return fail("timeout", "本机密码本没应答");
    } finally {
      clearTimeout(timer);
    }
  }
  return fail("bad_op", "不认识的请求");
}

function hostOf(url) {
  try {
    return new URL(url).hostname;
  } catch (e) {
    return "";
  }
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab || null;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    if (!msg || typeof msg !== "object") {
      sendResponse({ ok: false, error: "bad_request" });
      return;
    }
    if (msg.op === "status") {
      const tab = await activeTab();
      const res = await ask({ op: "ping" });
      sendResponse({ ...res, host: tab ? hostOf(tab.url || "") : "" });
      return;
    }
    if (msg.op === "match") {
      const tab = await activeTab();
      const host = tab ? hostOf(tab.url || "") : "";
      if (!host) {
        sendResponse({ ok: false, error: "no_host", hint: "这个页面没有站点（chrome:// 或本地文件）" });
        return;
      }
      const res = await ask({ op: "match", host });
      sendResponse({ ...res, host });
      return;
    }
    if (msg.op === "fill") {
      const tab = await activeTab();
      if (!tab || !tab.id) {
        sendResponse({ ok: false, error: "no_tab" });
        return;
      }
      try {
        const [out] = await chrome.scripting.executeScript({
          target: { tabId: tab.id, allFrames: false },
          func: fillInPage,
          args: [msg.account || "", msg.password || ""],
        });
        sendResponse(out && out.result ? out.result : { ok: false, error: "no_result" });
      } catch (e) {
        sendResponse({ ok: false, error: "no_permission", hint: String(e && e.message || e) });
      }
      return;
    }
    sendResponse({ ok: false, error: "bad_op" });
  })();
  return true; // 异步回
});

// 注入进页面的函数：在页里跑，按「密码框往前找账号框」的常规结构填。
// 注意：这个函数会被序列化，不能引用外面的变量。
function fillInPage(account, password) {
  const visible = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && st.display !== "none";
  };
  const pwds = Array.from(document.querySelectorAll('input[type="password"]')).filter(visible);
  const pwd = pwds[0];
  if (!pwd) return { ok: false, error: "no_password_field", hint: "这个页面没找到密码框" };

  const setVal = (el, v) => {
    const proto = Object.getPrototypeOf(el);
    const desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && desc.set) desc.set.call(el, v);
    else el.value = v;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };

  let user = null;
  const scope = pwd.form || document;
  const cands = Array.from(scope.querySelectorAll(
    'input[type="text"], input[type="email"], input[type="tel"], input:not([type])'
  )).filter(visible);
  for (const el of cands) {
    if (el.compareDocumentPosition(pwd) & Node.DOCUMENT_POSITION_FOLLOWING) user = el; // 在密码框之前
  }
  if (user && account) {
    user.focus();
    setVal(user, account);
  }
  pwd.focus();
  setVal(pwd, password);
  if (!user || !account) {
    // 有的站是分两步（先账号后密码），只填密码也算成
    return { ok: true, account: !!user, password: true };
  }
  return { ok: true, account: true, password: true };
}
