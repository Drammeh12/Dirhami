/* Dirhami web app: public site and application in one page, English, Arabic and French. */
(() => {
  "use strict";
  const LANGS = { en: "English", ar: "العربية", fr: "Français" };
  const MONTHS = {
    en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    fr: ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    ar: ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
  };
  let L = {}, LANG = "en", ME = null, INFO = null;
  const root = document.getElementById("root");
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };

  // ------------------------------------------------------------ words
  const t = (k, p) => {
    let s = L[k];
    if (s === undefined) s = k;
    // In Arabic, isolate every inserted value so English names, references and amounts keep their own direction.
    return p ? s.replace(/\{(\w+)\}/g, (m, x) => (p[x] === undefined || p[x] === null ? m : LANG === "ar" && /[A-Za-z]/.test(String(p[x])) ? `\u2068${p[x]}\u2069` : p[x])) : s;
  };
  async function loadLang(lang) {
    if (!LANGS[lang]) lang = "en";
    const r = await fetch(`/i18n/${lang}.json`, { cache: "no-cache" });
    L = await r.json();
    LANG = lang;
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.getElementById("skip").textContent = t("nav.skip");
    store.set("dh_lang", lang);
  }
  function guessLang() {
    const s = store.get("dh_lang");
    if (s && LANGS[s]) return s;
    const n = (navigator.language || "en").slice(0, 2);
    return LANGS[n] ? n : "en";
  }
  async function setLang(l) {
    await loadLang(l);
    if (ME) { try { await api("PUT", "/api/me/language", { lang: l }); ME.user.lang = l; } catch { /* keep the local choice */ } }
    render();
  }

  // ------------------------------------------------------------ building the page
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style") el.style.cssText = v; // via CSSOM, which the strict style policy allows
      else if (k === "text") el.textContent = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "value") el.value = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    const add = (c) => {
      if (c === null || c === undefined || c === false) return;
      if (Array.isArray(c)) c.forEach(add);
      else el.append(c.nodeType ? c : document.createTextNode(String(c)));
    };
    kids.forEach(add);
    return el;
  }
  const bdi = (s) => h("bdi", {}, s ?? "");
  const link = (href, text, cls) => h("a", { href, "data-link": "", class: cls }, text);

  function money(v, cur = "AED") {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    const neg = n < 0;
    const [w, f] = Math.abs(n).toFixed(2).split(".");
    const groups = w.replace(/\B(?=(\d{3})+(?!\d))/g, LANG === "fr" ? " " : ",");
    if (LANG === "fr") return `${neg ? "-" : ""}${groups},${f} ${cur}`;
    if (LANG === "ar") return `${neg ? "-" : ""}${groups}.${f} ${cur === "AED" ? "د.إ" : cur}`;
    return `${neg ? "-" : ""}${cur} ${groups}.${f}`;
  }
  function fdate(iso) {
    if (!iso) return "—";
    const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number);
    return `${d} ${MONTHS[LANG][m - 1]} ${y}`;
  }
  function when(ts) {
    const d = new Date(ts * 1000);
    return `${fdate(d.toISOString())} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  function toast(msg) {
    const el = h("div", { class: "toast", role: "status" }, msg);
    document.body.append(el);
    setTimeout(() => el.remove(), 3200);
  }

  // ------------------------------------------------------------ talking to the server
  class ApiError extends Error { constructor(code, detail) { super(code); this.code = code; this.detail = detail; } }
  async function api(method, path, body, raw) {
    const opt = { method, headers: { "X-Dirhami": "1" }, credentials: "same-origin" };
    if (raw) { opt.body = raw.data; opt.headers["Content-Type"] = "application/octet-stream"; opt.headers["X-Filename"] = encodeURIComponent(raw.name); }
    else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
    let r;
    try { r = await fetch(path, opt); } catch { throw new ApiError("network"); }
    const ct = r.headers.get("Content-Type") || "";
    const data = ct.includes("json") ? await r.json() : await r.text();
    if (!r.ok) {
      if (r.status === 401 && data && data.error === "signed_out" && ME) { ME = null; go("/signin"); }
      throw new ApiError((data && data.error) || "server_error", data && data.detail);
    }
    return data;
  }
  const errText = (e) => {
    const code = e && e.code === "forbidden" && e.detail ? e.detail : (e && e.code) || "server_error";
    const k = "err." + code;
    return L[k] ? t(k) : t("err.server_error");
  };

  // ------------------------------------------------------------ routing
  function go(path, replace) {
    if (replace) history.replaceState(null, "", path); else history.pushState(null, "", path);
    render();
    window.scrollTo(0, 0);
  }
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-link]");
    if (a && !e.metaKey && !e.ctrlKey && a.origin === location.origin) { e.preventDefault(); go(a.getAttribute("href")); }
  });
  window.addEventListener("popstate", () => render());
  const params = () => new URLSearchParams(location.search);

  async function render() {
    const p = location.pathname.replace(/\/+$/, "") || "/";
    document.querySelectorAll(".modal-bg").forEach((m) => m.remove());
    try {
      if (p.startsWith("/app")) {
        if (!ME) { try { ME = await api("GET", "/api/me"); } catch { return go("/signin", true); } }
        if (ME.user.lang !== LANG && !store.get("dh_lang_set")) { await loadLang(ME.user.lang); }
        return await renderApp(p);
      }
      const pages = { "/": home, "/features": features, "/how-it-works": how, "/security": security, "/about": about, "/faq": faq,
        "/contact": contact, "/privacy": privacy, "/terms": terms, "/signin": signin, "/register": register };
      const fn = pages[p] || home;
      document.title = p === "/" ? `Dirhami: ${t("brand.tagline")}` : `${fn.title ? t(fn.title) : ""} · Dirhami`;
      root.replaceChildren(...fn());
    } catch (e) {
      root.replaceChildren(h("div", { class: "auth" }, h("div", { class: "card" }, h("p", {}, errText(e)), h("button", { class: "btn", onclick: () => render() }, t("app.retry")))));
    }
  }

  // ------------------------------------------------------------ public site
  function langMenu(dark) {
    const ul = h("ul", { hidden: true, role: "menu" }, Object.entries(LANGS).map(([k, name]) =>
      h("li", {}, h("button", { role: "menuitem", lang: k, "aria-current": k === LANG ? "true" : "false", onclick: () => { store.set("dh_lang_set", "1"); setLang(k); } }, name))));
    const btn = h("button", { "aria-haspopup": "true", "aria-label": t("nav.language"), onclick: (e) => { e.stopPropagation(); ul.hidden = !ul.hidden; } },
      h("span", { "aria-hidden": "true" }, "◐"), LANGS[LANG]);
    document.addEventListener("click", () => { ul.hidden = true; }, { once: true });
    return h("div", { class: "lang" + (dark ? " dark" : "") }, btn, ul);
  }
  function topNav(active) {
    const nav = h("nav", { class: "nav wrap", "aria-label": "Dirhami" },
      link("/", h("img", { src: "/img/logo-light.png", alt: "Dirhami" }), "brand"),
      h("div", { class: "links" }, [["/features", "nav.features"], ["/how-it-works", "nav.how"], ["/security", "nav.security"], ["/about", "nav.about"], ["/faq", "nav.faq"], ["/contact", "nav.contact"]]
        .map(([href, k]) => link(href, t(k), active === href ? "on" : null))),
      h("div", { class: "end" }, langMenu(false),
        ME ? link("/app", t("nav.app"), "btn light small") : [link("/signin", t("nav.signin"), "signin"), link("/register", t("nav.register"), "btn light small")],
        h("button", { class: "menu-btn", "aria-label": t("nav.menu"), onclick: () => nav.classList.toggle("open") }, "☰")));
    return h("header", { class: "top" }, nav);
  }
  const footer = () => h("footer", { class: "foot" }, h("div", { class: "wrap" },
    h("div", {}, h("div", {}, t("foot.rights")), h("div", {}, t("foot.disclaimer"))),
    h("nav", {}, link("/privacy", t("nav.privacy")), link("/terms", t("nav.terms")), link("/security", t("nav.security")), link("/contact", t("nav.contact")))));
  const pub = (active, ...main) => [topNav(active), h("main", { id: "main" }, ...main), footer()];

  function proofCard() {
    return h("div", { class: "proof", "aria-label": t("home.demo_label") },
      h("div", { class: "lbl" }, h("span", {}, t("home.demo_label")), h("span", { class: "sev high" }, t("sev.high"))),
      h("div", { class: "claim" }, t("home.demo_finding")),
      h("span", { class: "gap" }, t("home.demo_gap")),
      h("div", { class: "thread" },
        h("div", { class: "ev" }, h("b", {}, t("role.invoice")), t("home.demo_ev1")),
        h("div", { class: "ev" }, h("b", {}, t("role.bank_receipt")), t("home.demo_ev2"))),
      h("div", { class: "action" }, h("span", { class: "dot" }), t("home.demo_letter")),
      h("div", { class: "note" }, t("home.note_demo")));
  }
  function home() {
    return pub("/",
      h("section", { class: "hero" }, h("div", { class: "wrap" },
        h("div", {}, h("div", { class: "kicker" }, t("home.kicker")), h("h1", {}, t("home.title")), h("p", { class: "lead" }, t("home.lead")),
          h("div", { class: "cta" }, link(ME ? "/app" : "/register", t("home.cta_primary"), "btn teal"), link("/how-it-works", t("home.cta_secondary"), "btn light"))),
        proofCard())),
      h("section", { class: "sec" }, h("div", { class: "wrap" }, h("h2", {}, t("home.why_title")),
        h("div", { class: "why" }, [1, 2, 3].map((i) => h("div", {}, h("div", { class: "year" }, ["2018", "2023", "2027"][i - 1]), h("h3", {}, t(`home.why${i}_t`)), h("p", {}, t(`home.why${i}_p`))))))),
      h("section", { class: "sec alt" }, h("div", { class: "wrap" }, h("h2", {}, t("home.how_title")),
        h("ol", { class: "steps" }, [1, 2, 3, 4, 5].map((i) => h("li", {}, h("div", {}, h("h3", {}, t(`home.step${i}_t`)), h("p", {}, t(`home.step${i}_p`)))))))),
      h("section", { class: "sec" }, h("div", { class: "wrap" }, h("h2", {}, t("home.trust_title")),
        h("div", { class: "trust" }, [1, 2, 3].map((i) => h("div", {}, h("div", { class: "mark", "aria-hidden": "true" }, "✓"), h("h3", {}, t(`home.trust${i}_t`)), h("p", {}, t(`home.trust${i}_p`))))))),
      h("section", { class: "sec", style: "padding-top:0" }, h("div", { class: "wrap" }, h("div", { class: "close" },
        h("div", {}, h("h2", {}, t("home.close_title")), h("p", {}, t("home.close_p"))),
        h("div", {}, link(ME ? "/app" : "/register", t("home.cta_primary"), "btn teal"))))));
  }
  function features() {
    return pub("/features", h("div", { class: "page" }, h("div", { class: "wrap" },
      h("h1", {}, t("features.title")), h("p", { class: "lead" }, t("features.lead")),
      h("div", { class: "feat" }, [1, 2, 3, 4, 5, 6].map((i) => h("div", {}, h("h3", {}, t(`features.c${i}_t`)), h("p", {}, t(`features.c${i}_p`))))),
      h("h2", { style: "margin-top:48px;font-size:24px" }, t("features.extra_title")),
      h("ul", { class: "ticks" }, [1, 2, 3, 4, 5, 6].map((i) => h("li", {}, t(`features.e${i}`)))))));
  }
  features.title = "features.title";
  function how() {
    return pub("/how-it-works", h("div", { class: "page" }, h("div", { class: "wrap prose" },
      h("h1", {}, t("how.title")), h("p", { class: "lead" }, t("how.lead")),
      h("h2", {}, t("how.split_t")), h("p", {}, t("how.split_p")),
      h("h2", {}, t("how.tools_t")), h("div", { class: "tools" }, t("how.tools")),
      h("h2", {}, t("how.check_t")), h("p", {}, t("how.check_p")),
      h("h2", {}, t("how.model_t")), h("p", {}, t("how.model_p")))));
  }
  how.title = "how.title";
  function security() {
    return pub("/security", h("div", { class: "page" }, h("div", { class: "wrap" },
      h("h1", {}, t("security.title")), h("p", { class: "lead" }, t("security.lead")),
      h("div", { class: "feat" }, [1, 2, 3, 4, 5, 6].map((i) => h("div", {}, h("h3", {}, t(`security.s${i}_t`)), h("p", {}, t(`security.s${i}_p`))))))));
  }
  security.title = "security.title";
  function about() {
    return pub("/about", h("div", { class: "page" }, h("div", { class: "wrap prose" },
      h("h1", {}, t("about.title")), h("p", { class: "lead" }, t("about.p1")), h("p", {}, t("about.p2")), h("p", {}, t("about.p3")),
      h("h2", {}, t("about.principles_t")), h("ul", { class: "ticks", style: "columns:1" }, [1, 2, 3, 4].map((i) => h("li", {}, t(`about.pr${i}`)))),
      h("p", { class: "muted", style: "margin-top:28px" }, t("about.founder")))));
  }
  about.title = "about.title";
  function faq() {
    return pub("/faq", h("div", { class: "page" }, h("div", { class: "wrap faq" }, h("h1", {}, t("faq.title")),
      [1, 2, 3, 4, 5, 6, 7, 8].map((i) => h("details", {}, h("summary", {}, t(`faq.q${i}`)), h("p", {}, t(`faq.a${i}`)))))));
  }
  faq.title = "faq.title";
  function contact() {
    return pub("/contact", h("div", { class: "page" }, h("div", { class: "wrap prose" },
      h("h1", {}, t("contact.title")), h("p", { class: "lead" }, t("contact.lead")),
      h("p", {}, h("b", {}, t("contact.email_label") + ": "), h("a", { href: "mailto:saleem@bashcloud.io" }, bdi("saleem@bashcloud.io"))),
      h("p", { class: "muted" }, t("contact.response")))));
  }
  contact.title = "contact.title";
  const legal = (key, n, path) => () => pub(path, h("div", { class: "page" }, h("div", { class: "wrap prose" },
    h("h1", {}, t(`${key}.title`)), h("p", { class: "muted small" }, t(`${key}.updated`)), h("p", {}, t(`${key}.p1`)),
    Array.from({ length: n }, (_, i) => [h("h2", {}, t(`${key}.h${i + 2}`)), h("p", {}, t(`${key}.p${i + 2}`))]))));
  const privacy = legal("privacy", 5, "/privacy"); privacy.title = "privacy.title";
  const terms = legal("terms", 5, "/terms"); terms.title = "terms.title";

  function authCard(title, lead, form, foot) {
    return [topNav(null), h("main", { id: "main", class: "auth" }, h("div", { class: "card" }, h("h1", {}, title), lead ? h("p", { class: "muted" }, lead) : null, form, h("p", { class: "small muted", style: "margin:18px 0 0" }, foot)))];
  }
  function submitter(form, fn) {
    const errBox = h("div", { class: "err", role: "alert", hidden: true });
    form.prepend(errBox);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type=submit]");
      const label = btn.textContent;
      btn.disabled = true; btn.textContent = t("auth.working"); errBox.hidden = true;
      try { await fn(Object.fromEntries(new FormData(form))); } catch (err) { errBox.textContent = errText(err); errBox.hidden = false; } finally { btn.disabled = false; btn.textContent = label; }
    });
    return form;
  }
  const field = (label, input, hint) => h("label", { class: "f" }, h("span", {}, label), input, hint ? h("span", { class: "hint" }, hint) : null);
  function signin() {
    const form = submitter(h("form", {}, field(t("auth.email"), h("input", { class: "in", name: "email", type: "email", autocomplete: "username", required: true, dir: "ltr" })),
      field(t("auth.password"), h("input", { class: "in", name: "password", type: "password", autocomplete: "current-password", required: true })),
      h("button", { class: "btn", type: "submit", style: "width:100%;justify-content:center" }, t("auth.submit_signin"))), async (d) => {
      await api("POST", "/api/login", d); ME = null; go("/app");
    });
    return authCard(t("auth.signin_title"), null, form, [t("auth.no_account") + " ", link("/register", t("nav.register"))]);
  }
  signin.title = "nav.signin";
  function register() {
    const form = submitter(h("form", {},
      field(t("auth.name"), h("input", { class: "in", name: "name", required: true, autocomplete: "name" })),
      field(t("auth.email"), h("input", { class: "in", name: "email", type: "email", required: true, autocomplete: "email", dir: "ltr" })),
      field(t("auth.password"), h("input", { class: "in", name: "password", type: "password", required: true, minlength: 10, autocomplete: "new-password" }), t("auth.password_hint")),
      h("button", { class: "btn", type: "submit", style: "width:100%;justify-content:center" }, t("auth.submit_register"))), async (d) => {
      await api("POST", "/api/register", { ...d, lang: LANG }); ME = null; go("/app/setup");
    });
    return authCard(t("auth.register_title"), t("auth.register_lead"), form, [t("auth.have_account") + " ", link("/signin", t("nav.signin"))]);
  }
  register.title = "nav.register";

  // ------------------------------------------------------------ application shell
  async function renderApp(p) {
    const parts = p.split("/").filter(Boolean); // ["app", ...]
    if (parts[1] === "setup") return setupPage();
    if (ME.org.kind === "new" && ME.can.includes("manage_org")) return go("/app/setup", true);
    if (parts[1] === "e" && parts[2]) return engagementPage(parts[2], parts[3] || "overview");
    if (parts[1] === "clients") return shell("clients", [t(clientsWord())], await clientsPage());
    if (parts[1] === "settings") return shell("settings", [t("app.settings")], await settingsPage());
    if (parts[1] === "audit") return shell("audit", [t("app.audit_log")], await trailPage());
    return shell("dash", [t("app.dashboard")], await dashboard());
  }
  function shell(active, crumbs, ...content) {
    document.title = `${crumbs[crumbs.length - 1]} · Dirhami`;
    const nav = [["dash", "/app", "app.dashboard"], ["clients", "/app/clients", clientsWord()], ["audit", "/app/audit", "app.audit_log"], ["settings", "/app/settings", "app.settings"]];
    const side = h("aside", { class: "side" },
      link("/", h("img", { src: "/img/logo-light.png", alt: "Dirhami" }), "brand"),
      nav.filter(([k]) => k !== "audit" || ME.can.includes("view_audit_log")).map(([k, href, label]) => link(href, t(label), active === k ? "on" : null)),
      h("div", { class: "grow" }),
      h("div", { class: "who" }, h("b", {}, ME.user.name), h("span", {}, `${ME.org.name} · ${t("role." + ME.role)}`),
        h("div", { class: "model" + (ME.model ? " on" : ""), title: ME.model ? "" : t("app.model_off_hint") }, h("i"), ME.model ? t("app.model_on") : t("app.model_off")),
        h("button", { class: "link", style: "color:#cfd8f3", onclick: async () => { await api("POST", "/api/logout", {}); ME = null; go("/"); } }, t("app.signout"))));
    const bar = h("div", { class: "bar" }, h("div", { class: "crumb" }, crumbs.map((c, i) => [i ? " / " : "", i === crumbs.length - 1 ? h("b", {}, bdi(c)) : (c.nodeType ? c : bdi(c))])), langMenu(true));
    root.replaceChildren(h("div", { class: "app" }, side, h("div", { class: "main" }, bar, h("main", { id: "main", class: "content" }, ...content))));
  }
  function clientsWord() { return { sme: "app.company", enterprise: "app.entities" }[ME.org.kind] || "app.clients"; }
  function modal(title, body) {
    const bg = h("div", { class: "modal-bg", onclick: (e) => { if (e.target === bg) bg.remove(); } }, h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title }, h("h2", {}, title), body));
    document.body.append(bg);
    bg.querySelector("input, select, textarea, button")?.focus();
    return bg;
  }

  // ------------------------------------------------------------ dashboard and clients
  async function dashboard() {
    const es = await api("GET", "/api/engagements");
    const demoBtn = h("button", { class: "btn teal", onclick: async () => {
      demoBtn.disabled = true; demoBtn.replaceChildren(h("span", { class: "spin" }), t("dash.demo_loading"));
      try { const e = await api("POST", `/api/demo?lang=${LANG}`, {}); go(`/app/e/${e.id}/overview`); } catch (err) { toast(errText(err)); demoBtn.disabled = false; demoBtn.textContent = t("dash.demo"); }
    } }, t("dash.demo"));
    const can = ME.can.includes("create_engagement");
    const head = h("div", { class: "section-head" }, h("div", {}, h("h1", {}, t("dash.title")), h("p", {}, t({ sme: "dash.lead_sme", enterprise: "dash.lead_enterprise" }[ME.org.kind] || "dash.lead"))),
      can ? h("div", { class: "row" }, demoBtn, h("button", { class: "btn ghost", onclick: newEngagement }, t(ME.org.kind === "firm" || ME.org.kind === "company" ? "dash.new" : "dash.new_close"))) : null);
    if (!es.length) {
      return [head, h("div", { class: "panel empty" }, h("h2", {}, t("dash.empty_t")), h("p", {}, t("dash.empty_p")), h("p", { class: "small" }, t("dash.demo_hint")))];
    }
    return [head, h("div", { class: "panel", style: "padding:0 20px" }, h("div", { class: "list", style: "border-top:0" }, es.map((e) =>
      h("div", { class: "item", tabindex: "0", role: "link", onclick: () => go(`/app/e/${e.id}/overview`), onkeydown: (ev) => { if (ev.key === "Enter") go(`/app/e/${e.id}/overview`); } },
        h("div", {}, h("b", {}, bdi(e.client_name)), h("span", { class: "small muted" }, bdi(e.name), " · ", fdate(e.period_start), " – ", fdate(e.period_end), " · ", bdi(e.ref))),
        h("div", { class: "row", style: "justify-content:flex-end" },
          h("span", { class: "badge" }, t("dash.docs", { n: e.documents })),
          e.summary ? [h("span", { class: "badge" }, t("dash.findings", { n: e.summary.findings })), h("span", { class: "badge teal" }, t("dash.at_stake", { amount: money(e.summary.at_stake) }))]
            : h("span", { class: "badge" }, t("dash.not_run")))))))];
  }
  async function newEngagement() {
    const cs = await api("GET", "/api/clients");
    if (!cs.length) { return clientForm(() => newEngagement()); }
    const form = submitter(h("form", {},
      field(t("eng.client"), h("select", { class: "in", name: "client_id", required: true }, cs.map((c) => h("option", { value: c.id }, c.name)))),
      field(t("eng.name"), h("input", { class: "in", name: "name", placeholder: t("eng.name_ph") })),
      h("div", { class: "grid2" }, field(t("eng.period_start"), h("input", { class: "in", type: "date", name: "period_start" })), field(t("eng.period_end"), h("input", { class: "in", type: "date", name: "period_end" }))),
      h("div", { class: "row" }, h("button", { class: "btn", type: "submit" }, t("eng.create")), h("button", { class: "btn ghost", type: "button", onclick: () => m.remove() }, t("app.cancel")))), async (d) => {
      const e = await api("POST", "/api/engagements", d); m.remove(); go(`/app/e/${e.id}/documents`);
    });
    const m = modal(t("eng.new_title"), form);
  }
  function clientForm(after) {
    const form = submitter(h("form", {},
      field(t("client.name"), h("input", { class: "in", name: "name", required: true })),
      field(t("client.trn"), h("input", { class: "in", name: "trn", inputmode: "numeric", pattern: "1[0-9]{14}", dir: "ltr" }), t("client.trn_hint")),
      field(t("client.address"), h("input", { class: "in", name: "address" })),
      h("div", { class: "grid2" }, field(t("client.emirate"), h("input", { class: "in", name: "emirate" })), field(t("client.email"), h("input", { class: "in", name: "email", type: "email", dir: "ltr" }))),
      h("div", { class: "row" }, h("button", { class: "btn", type: "submit" }, t("app.save")), h("button", { class: "btn ghost", type: "button", onclick: () => m.remove() }, t("app.cancel")))), async (d) => {
      await api("POST", "/api/clients", d); m.remove(); after ? after() : render();
    });
    const m = modal(t("client.new"), form);
  }
  async function clientsPage() {
    const cs = await api("GET", "/api/clients");
    if (params().get("new") && ME.can.includes("manage_clients")) { history.replaceState(null, "", "/app/clients"); setTimeout(() => clientForm(() => newEngagement()), 0); }
    return [h("div", { class: "section-head" }, h("h1", {}, t(clientsWord())), ME.can.includes("manage_clients") ? h("button", { class: "btn", onclick: () => clientForm() }, t(ME.org.kind === "sme" || ME.org.kind === "enterprise" ? "client.new_company" : "client.new")) : null),
      h("div", { class: "panel" }, cs.length ? h("div", { class: "scroll" }, h("table", { class: "t" },
        h("tr", {}, [t("client.name"), t("client.trn"), t("client.emirate"), t("client.email")].map((x) => h("th", {}, x))),
        cs.map((c) => h("tr", {}, h("td", {}, h("b", {}, bdi(c.name))), h("td", {}, bdi(c.trn || "—")), h("td", {}, c.emirate || "—"), h("td", {}, bdi(c.email || "—")))))) : h("p", { class: "muted" }, t("client.empty")))];
  }

  // ------------------------------------------------------------ settings and audit trail
  async function settingsPage() {
    const prof = ME.profile || {};
    const out = [h("h1", {}, t("set.title"))];
    out.push(h("div", { class: "panel" }, h("h2", {}, t("set.language")), h("p", { class: "muted small" }, t("set.language_hint")),
      h("div", { class: "row" }, Object.entries(LANGS).map(([k, n]) => h("button", { class: "btn " + (k === LANG ? "" : "ghost"), lang: k, onclick: () => { store.set("dh_lang_set", "1"); setLang(k); } }, n)))));
    if (ME.can.includes("manage_org")) {
      const form = submitter(h("form", {},
        field(t("set.org_name"), h("input", { class: "in", name: "name", value: prof.name || ME.org.name })),
        h("div", { class: "grid2" }, field(t("set.signatory"), h("input", { class: "in", name: "signatory", value: prof.signatory || ME.user.name })),
          field(t("set.signatory_title"), h("input", { class: "in", name: "signatory_title", value: prof.signatory_title || "" }))),
        h("button", { class: "btn", type: "submit" }, t("app.save"))), async (d) => { ME.profile = await api("PUT", "/api/profile", d); toast(t("app.saved")); });
      out.push(h("div", { class: "panel" }, h("h2", {}, t("set.profile")), form));
      const ms = await api("GET", "/api/members");
      const cs = await api("GET", "/api/clients");
      const add = submitter(h("form", {},
        h("div", { class: "grid2" }, field(t("auth.name"), h("input", { class: "in", name: "name", required: true })), field(t("auth.email"), h("input", { class: "in", name: "email", type: "email", required: true, dir: "ltr" }))),
        h("div", { class: "grid2" }, field(t("app.role"), h("select", { class: "in", name: "role" }, ["auditor", "reviewer", "admin", "client"].map((r) => h("option", { value: r }, t("role." + r))))),
          field(t("set.temp_password"), h("input", { class: "in", name: "password", type: "text", required: true, minlength: 10 }), t("auth.password_hint"))),
        cs.length ? field(t("set.client_for"), h("select", { class: "in", name: "client_id" }, h("option", { value: "" }, "—"), cs.map((c) => h("option", { value: c.id }, c.name)))) : null,
        h("button", { class: "btn", type: "submit" }, t("set.add_member"))), async (d) => { if (!d.client_id) delete d.client_id; await api("POST", "/api/members", d); render(); });
      out.push(h("div", { class: "panel" }, h("h2", {}, t("set.members")), h("div", { class: "scroll" }, h("table", { class: "t" }, ms.map((m) =>
        h("tr", {}, h("td", {}, h("b", {}, m.name)), h("td", {}, bdi(m.email)), h("td", {}, t("role." + m.role)))))), h("h2", { style: "margin-top:20px" }, t("set.add_member")), add));
    }
    out.push(h("div", { class: "panel" }, h("h2", {}, t("set.security")), h("p", { class: "muted" }, ME.data_key_external ? t("set.key_external") : t("set.key_local"))));
    return out;
  }
  function trailTable(entries, verify) {
    return [h("p", {}, h("span", { class: "stat " + (verify.ok ? "good" : "bad") }, verify.ok ? t("trail.intact", { n: verify.checked }) : t("trail.broken", { n: verify.at }))),
      h("div", { class: "scroll" }, h("table", { class: "t" }, entries.map((e) => h("tr", {}, h("td", { class: "n small muted" }, `#${e.seq}`), h("td", { class: "small" }, when(e.at)),
        h("td", {}, bdi(e.who || "—")), h("td", {}, t("act." + e.action)), h("td", { class: "small muted" }, e.detail.file ? bdi(e.detail.file) : (e.detail.lang || e.detail.format || ""))))))];
  }
  async function trailPage() {
    const r = await api("GET", "/api/audit");
    return [h("div", { class: "section-head" }, h("div", {}, h("h1", {}, t("trail.title")), h("p", {}, t("trail.lead")))), h("div", { class: "panel" }, trailTable(r.entries, r.verify))];
  }

  // ------------------------------------------------------------ the engagement workspace
  let E = null; // { id, eng, run, letters }
  const TABS = ["overview", "documents", "findings", "reconciliation", "vat", "analysis", "sample", "letters", "ask", "trail"];
  async function engagementPage(id, tab) {
    if (!E || E.id !== id) {
      const [eng, run] = await Promise.all([api("GET", `/api/engagements/${id}`), api("GET", `/api/engagements/${id}/run`)]);
      E = { id, eng, run, letters: null, chat: null };
    }
    if (!TABS.includes(tab)) tab = "overview";
    const e = E.eng;
    const nF = E.run ? E.run.findings.filter((f) => f.status !== "resolved" && f.status !== "dismissed").length : 0;
    const tabs = h("nav", { class: "tabs", "aria-label": t("tab.overview") }, TABS.filter((k) => k !== "trail" || ME.can.includes("view_audit_log")).map((k) =>
      link(`/app/e/${id}/${k}`, [t("tab." + k), k === "findings" && E.run ? h("span", { class: "count" }, nF) : null, k === "documents" ? h("span", { class: "count" }, e.documents.length) : null], k === tab ? "on" : null)));
    const head = h("div", { class: "eng-head" },
      h("div", {}, h("h1", {}, bdi(e.client.name || "")), h("div", { class: "muted small" }, bdi(e.name), " · ", fdate(e.period_start), " – ", fdate(e.period_end), " · ", bdi(e.ref),
        e.client.name === "Rimal Trading LLC" ? [" · ", h("span", { class: "badge" }, t("demo.badge"))] : null)),
      runButton());
    const views = { overview, documents, findings, reconciliation, vat, analysis: analysisView, sample, letters, ask, trail: engTrail };
    let body;
    try { body = await views[tab](); } catch (err) { body = h("div", { class: "err" }, errText(err)); }
    shell("dash", [link("/app", t("app.dashboard")), e.client.name || ""], head, tabs, body);
  }
  function runButton() {
    if (!ME.can.includes("run_analysis")) return null;
    const b = h("button", { class: "btn teal", onclick: async () => {
      b.disabled = true; b.replaceChildren(h("span", { class: "spin" }), t("ov.running"));
      try { E.run = await api("POST", `/api/engagements/${E.id}/run`, {}); E.justRan = true; go(`/app/e/${E.id}/overview`); }
      catch (err) { toast(errText(err)); b.disabled = false; b.textContent = t("ov.run"); }
    } }, E.run ? t("ov.rerun") : t("ov.run"));
    if (!E.eng.documents.length) b.disabled = true;
    return b;
  }
  const traceText = (s) => (s.summary ? t(s.summary.code, Object.fromEntries(Object.entries(s.summary.params || {}).map(([k, v]) =>
    [k, Array.isArray(v) ? v.map((x) => (L["kind." + x] ? t("kind." + x) : x)).join(", ") : (k === "intent" ? v : v)]))) : "");
  function traceList(steps, live) {
    return h("ol", { class: "trace" + (live ? " live" : "") }, steps.map((s, i) => h("li", { style: live ? `animation-delay:${i * 110}ms` : null },
      h("span", { class: "st " + s.status, "aria-hidden": "true" }, s.status === "done" ? "✓" : "!"),
      h("div", {}, h("b", {}, t("tool." + s.tool)), h("span", { class: "muted small" }, traceText(s))),
      h("span", { class: "ms" }, `${s.ms} ms`))));
  }
  function kpis(S) {
    return h("div", { class: "kpis" },
      h("div", { class: "kpi" }, h("span", {}, t("ov.findings")), h("b", {}, S.findings), h("small", {}, `${S.high} ${t("sev.high")} · ${S.medium} ${t("sev.medium")} · ${S.low} ${t("sev.low")}`)),
      h("div", { class: "kpi" }, h("span", {}, t("ov.at_stake")), h("b", {}, bdi(money(S.at_stake)))),
      h("div", { class: "kpi" }, h("span", {}, t("ov.recoverable")), h("b", { class: "pos" }, bdi(money(S.recoverable)))),
      h("div", { class: "kpi" }, h("span", {}, t("ov.vat_payable")), h("b", {}, bdi(money(S.vat_payable || 0)))));
  }
  function findingTitle(f) { return f.text ? f.text.title : f.type; }

  async function overview() {
    const R = E.run;
    if (!R) {
      return h("div", { class: "panel empty" }, h("p", {}, E.eng.documents.length ? t("ov.ready", { n: E.eng.documents.length }) : t("ov.no_docs")),
        E.eng.documents.length ? runButton() : link(`/app/e/${E.id}/documents`, t("tab.documents"), "btn"));
    }
    const live = E.justRan; E.justRan = false;
    const S = R.summary;
    await ensureTexts();
    const top = R.findings.slice(0, 5);
    return [kpis(S), nextSteps(R),
      h("div", { class: "cols" },
        h("div", {}, h("div", { class: "panel" }, h("h2", {}, t("ov.trace_title")), h("p", { class: "small muted" }, t("ov.last_run", { when: when(R.at) })), traceList(R.trace, live)),
          h("div", { class: "panel" }, h("h2", {}, t("ov.top_title")), h("div", { class: "flist", style: "border:0" }, top.map((f) => findingRow(f, null))),
            h("p", { style: "margin:12px 0 0" }, link(`/app/e/${E.id}/findings`, [t("ov.see_all"), " ", h("span", { class: "flip" }, "→")])))),
        h("div", {}, h("div", { class: "panel" }, h("h2", {}, t("ov.checks_title")),
          h("p", { class: S.checks_passed ? "ok" : "err" }, S.checks_passed ? t("ov.checks_ok") : t("ov.checks_bad")),
          h("ul", { class: "checks" }, R.checks.map((c) => h("li", {}, h("span", { class: c.ok ? "y" : "n" }, c.ok ? "✓" : "✗"), t(c.code))))),
          ME.can.includes("export") ? h("div", { class: "panel" }, h("h2", {}, t("ov.exports")), h("div", { style: "display:grid;gap:8px" },
            h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/report.pdf?lang=${LANG}` }, t("ov.report_pdf")),
            h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/report.html?lang=${LANG}`, target: "_blank", rel: "noopener" }, t("ov.report_view")),
            h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/workpapers.xlsx?lang=${LANG}` }, t("ov.workpapers")))) : null))];
  }

  function nextSteps(R) {
    if (!R.actions || !R.actions.length) return null;
    const btn = (label, fn) => h("button", { class: "btn ghost small", onclick: fn }, label);
    const row = (a) => {
      let text, action = null;
      if (a.type === "fix_checks") text = t("next.fix_checks", { n: a.n });
      else if (a.type === "request_document") { text = t("next.request_document", { kind: t("kind." + a.kind) }); if (ME.can.includes("upload")) action = btn(t("next.upload"), () => go(`/app/e/${E.id}/documents`)); }
      else if (a.type === "review_high") { text = t("next.review_high", { n: a.n }); action = btn(t("next.review"), () => go(`/app/e/${E.id}/findings?filter=high`)); }
      else if (a.type === "review_vat") { text = t("next.review_vat", { n: a.n }); action = btn(t("next.open"), () => go(`/app/e/${E.id}/vat`)); }
      else if (a.type === "draft_letter") {
        text = t("next.draft_letter", { letter: t("letter." + a.letter), party: a.party || t("agent.the_provider"), amount: money(a.amount) });
        if (ME.can.includes("draft_letters")) {
          const b = btn(t("next.draft"), async () => {
            b.disabled = true;
            try { const L2 = await api("POST", `/api/engagements/${E.id}/letters`, { finding: a.finding, lang: LANG }); E.letters = null; go(`/app/e/${E.id}/letters?l=${L2.id}`); }
            catch (err) { toast(errText(err)); b.disabled = false; }
          });
          action = b;
        }
      } else return null;
      return h("li", {}, h("span", {}, text), action);
    };
    return h("div", { class: "panel next" }, h("h2", {}, t("next.title")), h("p", { class: "small muted" }, t("next.lead")), h("ul", {}, R.actions.map(row)));
  }

  // ------------------------------------------------------------ setup after sign-up
  const SETUP = { step: 1, kind: null, data: {} };
  function setupPage() {
    document.title = `${t("setup.title")} · Dirhami`;
    const S = SETUP, k = S.kind;
    const card = h("div", { class: "card setup" });
    const stepLbl = h("p", { class: "small muted", style: "margin:0 0 6px" }, t("setup.step", { n: S.step }));
    const nav = (back, next) => h("div", { class: "row", style: "justify-content:space-between;margin-top:22px" },
      back ? h("button", { class: "btn ghost", type: "button", onclick: back }, t("setup.back")) : h("span"), next);
    if (S.step === 1) {
      const err = h("p", { class: "small", role: "alert", hidden: true, style: "color:var(--bad,#a3271b)" }, t("setup.choose_kind"));
      const opts = h("div", { class: "kinds", role: "radiogroup", "aria-label": t("setup.kind_q") }, ["sme", "enterprise", "firm"].map((x) =>
        h("button", { type: "button", role: "radio", "aria-checked": String(k === x), class: "kind" + (k === x ? " on" : ""), onclick: () => { S.kind = x; setupPage(); } },
          h("b", {}, t(`setup.${x}_t`)), h("span", {}, t(`setup.${x}_p`)))));
      card.append(stepLbl, h("h1", {}, t("setup.kind_q")), opts, err,
        nav(null, h("button", { class: "btn", type: "button", onclick: () => { if (!S.kind) { err.hidden = false; return; } S.step = 2; setupPage(); } }, t("setup.next"))));
    } else if (S.step === 2) {
      const d = S.data;
      const months = Array.from({ length: 12 }, (_, i) => new Intl.DateTimeFormat(LANG === "ar" ? "ar-AE" : LANG, { month: "long" }).format(new Date(2026, i, 1)));
      const form = h("form", {},
        field(t(`setup.name_${k}`), h("input", { class: "in", name: "name", required: true, value: d.name || "", autocomplete: "organization" })),
        h("div", { class: "grid2" },
          field(t("setup.trn"), h("input", { class: "in", name: "trn", inputmode: "numeric", pattern: "1[0-9]{14}", dir: "ltr", value: d.trn || "" }), t("setup.trn_hint")),
          field(t("setup.emirate"), h("select", { class: "in", name: "emirate" }, h("option", { value: "" }, t("setup.emirate_none")),
            ["Abu Dhabi", "Dubai", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah"].map((em) => h("option", { value: em, selected: (d.emirate || "Dubai") === em }, t("em." + em)))))),
        k !== "firm" ? h("div", { class: "grid2" },
          field(t("setup.vat_registered"), h("select", { class: "in", name: "vat_registered" }, [["1", "setup.yes"], ["0", "setup.no"]].map(([v, l]) => h("option", { value: v, selected: String(d.vat_registered ?? "1") === v }, t(l))))),
          field(t("setup.vat_period"), h("select", { class: "in", name: "vat_period" }, ["quarterly", "monthly"].map((v) => h("option", { value: v, selected: (d.vat_period || "quarterly") === v }, t("setup." + v)))))) : null,
        k !== "firm" ? field(t("setup.fy_start"), h("select", { class: "in", name: "fy_start" }, months.map((m, i) => h("option", { value: String(i + 1), selected: String(d.fy_start || "1") === String(i + 1) }, m)))) : null,
        k === "enterprise" ? field(t("setup.entities"), h("textarea", { class: "in", name: "entities", rows: 4 }, d.entities || ""), t("setup.entities_hint")) : null,
        nav(() => { Object.assign(d, Object.fromEntries(new FormData(form))); S.step = 1; setupPage(); }, h("button", { class: "btn", type: "submit" }, t("setup.next"))));
      form.addEventListener("submit", (e) => { e.preventDefault(); Object.assign(d, Object.fromEntries(new FormData(form))); S.step = 3; setupPage(); });
      card.append(stepLbl, h("h1", {}, t("setup.details_t")), form);
    } else {
      const d = S.data;
      const goals = h("div", { class: "goals" }, ["close", "vat", "receivables", "audit", "letters"].map((g) =>
        h("label", {}, h("input", { type: "checkbox", value: g, checked: (d.goals || (k === "firm" ? ["audit", "letters"] : ["close", "vat"])).includes(g) }), h("span", {}, t("setup.goal_" + g)))));
      const errBox = h("div", { class: "err", role: "alert", hidden: true });
      const fin = h("button", { class: "btn teal", type: "button", onclick: async () => {
        fin.disabled = true; errBox.hidden = true;
        const body = { kind: k, name: d.name, trn: d.trn, emirate: d.emirate, vat_registered: d.vat_registered !== "0", vat_period: d.vat_period, fy_start: d.fy_start,
          entities: (d.entities || "").split("\n").map((x) => x.trim()).filter(Boolean), goals: [...goals.querySelectorAll("input:checked")].map((i) => i.value) };
        try { const r = await api("POST", "/api/setup", body); ME = null; SETUP.step = 1; SETUP.kind = null; SETUP.data = {}; go(r.next, true); }
        catch (err) { errBox.textContent = errText(err); errBox.hidden = false; fin.disabled = false; }
      } }, t("setup.finish"));
      card.append(stepLbl, h("h1", {}, t("setup.goals_t")), h("p", { class: "muted" }, t("setup.goals_hint")), errBox, goals,
        h("p", { class: "will" }, t("setup.will_" + k)), nav(() => { d.goals = [...goals.querySelectorAll("input:checked")].map((i) => i.value); S.step = 2; setupPage(); }, fin));
    }
    root.replaceChildren(topNav(null), h("main", { id: "main", class: "auth" }, card));
    card.querySelector("input, button.kind")?.focus();
  }

  // Finding words are built here from the same templates the server uses.
  async function ensureTexts() {
    if (!E.run) return;
    for (const f of E.run.findings) f.text = findingText(f);
  }
  function fparams(f) {
    const x = f.facts || {};
    const p = {};
    for (const [k, v] of Object.entries(x)) if (typeof v === "string" || typeof v === "number") p[k] = v;
    for (const k of ["expected", "received", "difference", "invoice_amount", "paid", "net", "gross", "fees", "amount", "bank_amount", "ledger_amount", "vat_due", "vat_stated", "stated", "expected_vat"])
      if (x[k] !== undefined && x[k] !== null && x[k] !== "") p[k] = money(x[k]);
    for (const k of ["invoice_date", "due_date", "payout_date", "date", "bank_date", "ledger_date", "period_end"]) if (x[k]) p[k] = fdate(x[k]);
    p.amount_aed = money(f.amount_aed);
    p.party = x.party || f.counterparty || "—";
    const and = { en: " and ", fr: " et ", ar: " و" }[LANG];
    const joinL = (a) => (a.length > 1 ? a.slice(0, -1).join(", ") + and + a[a.length - 1] : a[0] || "—");
    p.payment_refs = joinL(x.payment_refs || []);
    p.payment_dates = joinL((x.payment_dates || []).map(fdate));
    if (x.category) p.category = t("vat.blocked." + x.category);
    if (x.field) p.field = t("field." + x.field);
    return p;
  }
  function findingText(f) {
    const p = fparams(f);
    return { title: t(`f.${f.type}.title`, p), why: t(`f.${f.type}.why`, p), step: t("step." + f.next_step, p) };
  }
  function evText(e) {
    const w = e.where || {};
    const loc = [];
    if (w.page) loc.push(t("where.page", { n: w.page }));
    if (w.sheet && !/\.(csv|pdf)$/i.test(w.sheet)) loc.push(t("where.sheet", { name: w.sheet }));
    if (w.row) loc.push(t("where.row", { n: w.row }));
    return loc.join(", ");
  }
  function findingRow(f, selected, onclick) {
    return h("div", { class: "frow" + (selected === f.id ? " on" : ""), tabindex: "0", role: "button",
      onclick: onclick || (() => go(`/app/e/${E.id}/findings?f=${f.id}`)), onkeydown: (ev) => { if (ev.key === "Enter") ev.currentTarget.click(); } },
      h("div", {}, h("div", { class: "t" }, bdi(f.text.title)),
        h("div", { class: "m" }, h("span", { class: "sev " + f.severity }, t("sev." + f.severity)), h("span", {}, t("fd.risk", { n: f.risk })),
          f.status !== "open" ? h("span", { class: "badge" }, t("status." + f.status)) : null, f.letter ? h("span", { class: "badge teal" }, "✉") : null)),
      h("div", { class: "amt" }, Number(f.amount_aed) ? bdi(money(f.amount_aed)) : ""));
  }

  async function findings() {
    if (!E.run) return h("div", { class: "panel empty" }, h("p", {}, t("err.no_run")), runButton());
    await ensureTexts();
    const fs = E.run.findings;
    const filter = params().get("filter") || "all";
    const pass = { all: () => true, open: (f) => f.status === "open" || f.status === "investigating", high: (f) => f.severity === "high",
      vat: (f) => f.type.startsWith("vat_"), letters: (f) => !!f.letter }[filter] || (() => true);
    const shown = fs.filter(pass);
    const sel = params().get("f") || (shown[0] && shown[0].id);
    const f = fs.find((x) => x.id === sel);
    const filters = h("div", { class: "filters", role: "group" }, ["all", "open", "high", "vat", "letters"].map((k) =>
      h("button", { "aria-pressed": String(k === filter), onclick: () => go(`/app/e/${E.id}/findings?filter=${k}`) }, t("fd.filter_" + k))));
    return [filters, h("div", { class: "fsplit" },
      h("div", { class: "flist" }, shown.length ? shown.map((x) => findingRow(x, sel, () => go(`/app/e/${E.id}/findings?filter=${filter}&f=${x.id}`))) : h("p", { class: "empty" }, t("fd.empty"))),
      f ? findingDetail(f) : h("div"))];
  }
  function findingDetail(f) {
    const can = ME.can.includes("edit_findings");
    const status = h("select", { class: "in", style: "width:auto", disabled: !can, onchange: async () => {
      await api("PUT", `/api/engagements/${E.id}/findings/${f.id}`, { status: status.value }); f.status = status.value; toast(t("app.saved")); render();
    } }, ["open", "investigating", "resolved", "dismissed"].map((s) => h("option", { value: s, selected: s === f.status }, t("status." + s))));
    const note = h("textarea", { class: "in", placeholder: t("fd.note_ph"), rows: 3 });
    const langSel = h("select", { class: "in", style: "width:auto" }, Object.entries(LANGS).map(([k, n]) => h("option", { value: k, selected: k === LANG }, n)));
    const prep = h("button", { class: "btn teal", onclick: async () => {
      prep.disabled = true;
      try { const L2 = await api("POST", `/api/engagements/${E.id}/letters`, { finding: f.id, lang: langSel.value }); E.letters = null; go(`/app/e/${E.id}/letters?l=${L2.id}`); }
      catch (err) { toast(errText(err)); prep.disabled = false; }
    } }, t("fd.prepare_letter"));
    const recommend = f.letter && ME.can.includes("draft_letters") ? h("div", { class: "recommend" },
      h("p", {}, t("fd.recommend", { amount: money(f.amount_aed), letter: t("letter." + f.letter), party: f.counterparty || t("agent.the_provider") })),
      h("div", { class: "row" }, prep, h("span", { class: "small muted" }, t("fd.in_lang")), langSel)) : null;
    return h("div", { class: "fdetail" },
      h("div", { class: "row", style: "justify-content:space-between" }, h("span", { class: "sev " + f.severity }, t("sev." + f.severity)), h("span", { class: "small muted" }, t("fd.risk", { n: f.risk }))),
      h("h2", { style: "margin-top:10px" }, bdi(f.text.title)),
      Number(f.amount_aed) ? h("div", { class: "bigamt" }, bdi(money(f.amount_aed))) : null,
      h("h3", {}, t("fd.why")), h("p", {}, f.text.why),
      h("h3", {}, t("fd.evidence")),
      h("div", { class: "thread" }, f.evidence.map((e) => h("div", { class: "ev" }, h("b", {}, t("role." + e.role)),
        h("div", {}, bdi(e.description || ""), e.reference ? [" · ", bdi(e.reference)] : null),
        h("div", { class: "meta" }, e.date ? fdate(e.date) : "", e.amount ? [" · ", h("span", { class: "val" }, bdi(money(e.amount, e.currency || "AED")))] : null),
        h("div", { class: "meta" }, bdi(e.doc_name || ""), " ", evText(e) ? `(${evText(e)})` : "")))),
      h("h3", {}, t("fd.next")), h("p", {}, f.text.step),
      recommend || (["ledger_amount_error", "bank_charge_unrecorded", "vat_reverse_charge_missing", "vat_blocked_input", "payment_without_invoice", "date_inconsistency"].includes(f.type) ? h("p", { class: "small muted" }, t("fd.recommend_internal")) : null),
      h("h3", {}, t("fd.risk_factors")), h("ul", { class: "factors" }, f.risk_factors.map((r) => h("li", {}, `${t("risk." + r.code)}: +${r.points}`))),
      h("h3", {}, t("fd.confidence")), h("p", { class: "small" }, t("conf." + f.confidence)),
      h("h3", {}, t("fd.status")), h("div", { class: "row" }, status,
        can ? h("button", { class: "btn ghost small", disabled: f.review === "reviewed", onclick: async () => {
          await api("PUT", `/api/engagements/${E.id}/findings/${f.id}`, { review: "reviewed" }); f.review = "reviewed"; render();
        } }, f.review === "reviewed" ? t("fd.reviewed") : t("fd.mark_reviewed")) : null,
        h("button", { class: "btn ghost small", onclick: () => { E.prefill = `${t("intent.explain")}: ${f.facts.invoice_no || f.facts.payout_id || f.facts.reference || ""}`.trim(); go(`/app/e/${E.id}/ask`); } }, t("fd.ask_about"))),
      h("h3", {}, t("fd.notes")),
      h("div", { class: "notes" }, (f.notes || []).map((n) => h("div", { class: "n" }, n.text, h("small", {}, `${n.by} · ${when(n.at)}`)))),
      can ? h("div", {}, note, h("button", { class: "btn small", style: "margin-top:8px", onclick: async () => {
        if (!note.value.trim()) return;
        const st = await api("PUT", `/api/engagements/${E.id}/findings/${f.id}`, { note: note.value }); f.notes = st.notes; render();
      } }, t("fd.add"))) : null);
  }

  // ------------------------------------------------------------ documents
  async function documents() {
    const docs = E.eng.documents;
    const can = ME.can.includes("upload");
    const log = h("div", { class: "uploads", "aria-live": "polite" });
    const input = h("input", { type: "file", multiple: true, accept: ".pdf,.xlsx,.xlsm,.csv,.txt", class: "sr", onchange: () => send([...input.files]) });
    async function send(files) {
      for (const f of files) {
        const line = h("div", {}, h("span", { class: "spin dark" }), " ", t("doc.uploading", { name: f.name }));
        log.append(line);
        try {
          const r = await api("POST", `/api/engagements/${E.id}/documents`, undefined, { name: f.name, data: f });
          line.replaceChildren("✓ ", t("doc.uploaded", { name: f.name, n: r.records }), " · ", r.kinds.map((k) => t("kind." + k)).join(", "));
        } catch (err) { line.replaceChildren(h("span", { class: "neg" }, `✗ ${f.name}: ${errText(err)}`)); }
      }
      E.eng = await api("GET", `/api/engagements/${E.id}`);
      setTimeout(() => render(), 600);
    }
    const drop = can ? h("div", { class: "drop", ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
      ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); send([...e.dataTransfer.files]); } },
      h("b", {}, t("doc.drop")), h("p", { class: "muted small" }, t("doc.drop_hint")), h("label", { class: "btn" }, input, t("doc.choose")), log) : null;
    return [drop, h("div", { class: "panel", style: "margin-top:18px" }, docs.length ? docs.map((d) => h("div", { class: "doc" },
      h("div", {}, h("div", { class: "name" }, bdi(d.filename)),
        h("div", { class: "row", style: "margin-top:6px;gap:6px" }, d.parts.map((p) => h("span", { class: "badge " + (p.kind === "unknown" ? "" : "teal") },
          `${t("kind." + p.kind)} · ${t("doc.rows", { n: p.rows })} · ${t("doc.confidence", { n: Math.round(p.confidence * 100) })}`))),
        h("div", { class: "why" }, d.parts.map((p) => p.why.length ? `${t("doc.because")}: ${p.why.join(", ")}` : "").filter(Boolean).join(" · ")),
        d.parts[0] && d.parts[0].columns.length ? h("details", { class: "why" }, h("summary", {}, t("doc.columns")),
          h("div", {}, d.parts[0].columns.map((c, i) => `${c} → ${d.parts[0].mapped[i] || "—"}`).join(" · "))) : null),
      h("div", { class: "row" }, h("a", { class: "btn ghost small", href: `/api/engagements/${E.id}/documents/${d.id}/file` }, t("doc.open")),
        can ? h("button", { class: "btn danger small", onclick: async () => {
          if (!confirm(t("doc.delete_confirm", { name: d.filename }))) return;
          await api("DELETE", `/api/engagements/${E.id}/documents/${d.id}`); E.eng = await api("GET", `/api/engagements/${E.id}`); render();
        } }, t("doc.delete")) : null))) : h("p", { class: "muted" }, t("doc.empty")))];
  }

  // ------------------------------------------------------------ reconciliation
  let RECS = null;
  async function records() {
    if (!RECS || RECS.id !== E.id || RECS.n !== E.eng.documents.length) RECS = { id: E.id, n: E.eng.documents.length, ix: Object.fromEntries((await api("GET", `/api/engagements/${E.id}/records`)).map((r) => [r.id, r])) };
    return RECS.ix;
  }
  const amt = (v, cls) => h("td", { class: "n " + (cls || "") }, v === null || v === undefined || v === "" ? "—" : bdi(money(v)));
  function statusPill(s) {
    const cls = { paid: "good", received: "good", consistent: "good", paid_fx_difference: "info", short_paid: "bad", unpaid: "warn", overpaid: "warn", duplicate_payment: "bad", missing: "bad", differs: "bad", not_in_register: "warn" }[s] || "info";
    const label = L["inv." + s] ? t("inv." + s) : (L["rec." + s] ? t("rec." + s) : s);
    return h("span", { class: "stat " + cls }, label);
  }
  async function reconciliation() {
    if (!E.run) return h("div", { class: "panel empty" }, h("p", {}, t("err.no_run")), runButton());
    const ix = await records();
    const R = E.run.recon;
    const out = [];
    const bl = R.bank_vs_ledger;
    if (bl) {
      const showMatched = params().get("matched") === "1";
      const rows = [];
      const line = (b, l, rule, gap) => h("tr", {}, h("td", {}, fdate((b || l).date)), h("td", {}, bdi((b || l).reference)), h("td", {}, bdi((b || l).description)),
        amt(b ? b.amount : null), amt(l ? l.amount : null), h("td", {}, h("span", { class: "stat " + (rule.startsWith("reference_and") || rule === "amount_and_date" ? "good" : rule.includes("only") || rule.includes("differs") ? "bad" : "warn") }, t("rule." + rule), gap > 5 ? ` (${gap})` : "")));
      bl.mismatched.forEach((m) => rows.push(line(ix[m.bank], ix[m.ledger], m.rule)));
      bl.bank_only.forEach((i) => rows.push(line(ix[i], null, "bank_only")));
      bl.ledger_only.forEach((i) => rows.push(line(null, ix[i], "ledger_only")));
      bl.matched.filter((m) => m.date_gap > 5).forEach((m) => rows.push(line(ix[m.bank], ix[m.ledger], m.rule, m.date_gap)));
      if (showMatched) bl.matched.filter((m) => m.date_gap <= 5).forEach((m) => rows.push(line(ix[m.bank], ix[m.ledger], m.rule, m.date_gap)));
      out.push(h("div", { class: "panel" }, h("h2", {}, t("rec.bank_ledger")),
        h("div", { class: "kpis", style: "grid-template-columns:repeat(4,1fr)" },
          h("div", { class: "kpi" }, h("span", {}, t("rec.matched")), h("b", { class: "pos" }, bl.matched.length)),
          h("div", { class: "kpi" }, h("span", {}, t("rec.net_bank")), h("b", {}, bdi(money(bl.bank_net_movement)))),
          h("div", { class: "kpi" }, h("span", {}, t("rec.net_ledger")), h("b", {}, bdi(money(bl.ledger_net_movement)))),
          h("div", { class: "kpi" }, h("span", {}, t("rec.difference")), h("b", { class: Number(bl.difference) ? "neg" : "pos" }, bdi(money(bl.difference))))),
        h("div", { class: "scroll" }, h("table", { class: "t" }, h("tr", {}, [t("rec.col_date"), t("rec.col_ref"), t("rec.col_desc")].map((x) => h("th", {}, x)),
          h("th", { class: "n" }, t("rec.col_bank")), h("th", { class: "n" }, t("rec.col_ledger")), h("th", {}, t("rec.col_rule"))), rows)),
        h("p", { style: "margin:12px 0 0" }, h("button", { class: "link", onclick: () => go(`/app/e/${E.id}/reconciliation${showMatched ? "" : "?matched=1"}`) },
          showMatched ? t("rec.hide_matched") : t("rec.show_matched", { n: bl.matched.length })))));
    }
    const invTable = (title, items) => h("div", { class: "panel" }, h("h2", {}, title), h("div", { class: "scroll" }, h("table", { class: "t" },
      h("tr", {}, h("th", {}, t("rec.col_invoice")), h("th", {}, t("rec.col_party")), h("th", { class: "n" }, t("rec.col_expected")), h("th", {}, t("rec.col_rate")),
        h("th", { class: "n" }, t("rec.col_settled")), h("th", { class: "n" }, t("rec.col_diff")), h("th", {}, t("rec.col_status"))),
      items.filter((i) => !i.card_summary).map((i) => h("tr", {}, h("td", {}, bdi(i.invoice_no)), h("td", {}, bdi(i.counterparty)), amt(i.expected_aed),
        h("td", { class: "small muted" }, i.currency !== "AED" ? bdi(`${i.currency} ${i.gross} × ${i.conversion.rate} (${i.conversion.source})`) : "—"),
        amt(i.received_aed), amt(i.difference_aed, Number(i.difference_aed) ? "neg" : ""), h("td", {}, statusPill(i.status), i.overdue ? [" ", h("span", { class: "stat bad" }, t("risk.overdue"))] : null))))));
    out.push(invTable(t("rec.receivables"), R.receivables), invTable(t("rec.payables"), R.payables));
    if (R.provider) {
      out.push(h("div", { class: "panel" }, h("h2", {}, t("rec.provider")),
        R.card_sales ? h("p", { class: "small" }, t("rec.card_check", { register: money(R.card_sales.register_gross), provider: money(R.card_sales.provider_gross) }), " ",
          statusPill(Number(R.card_sales.difference) ? "differs" : "consistent")) : null,
        h("div", { class: "scroll" }, h("table", { class: "t" }, h("tr", {}, h("th", {}, t("rec.col_payout")), h("th", { class: "n" }, t("rec.col_fees")), h("th", { class: "n" }, t("rec.col_net")), h("th", {}, t("rec.col_status"))),
          R.provider.items.map((p) => h("tr", {}, h("td", {}, bdi(p.payout_id)), amt(p.fees), amt(p.net), h("td", {}, statusPill(p.status == "received" ? "received" : "missing"))))))));
    }
    if (R.documents && R.documents.length) {
      out.push(h("div", { class: "panel" }, h("h2", {}, t("rec.documents")), h("table", { class: "t" }, R.documents.map((d) => h("tr", {}, h("td", {}, bdi(d.invoice_no)),
        h("td", {}, statusPill(d.status)), h("td", { class: "small muted" }, d.differences.map((x) => `${x.field}: ${x.document} ≠ ${x.register}`).join("; ")))))));
    }
    return out;
  }

  // ------------------------------------------------------------ VAT
  async function vat() {
    if (!E.run) return h("div", { class: "panel empty" }, h("p", {}, t("err.no_run")), runButton());
    const V = E.run.vat, r = V.return;
    const boxes = ["1a", "1b", "1c", "1d", "1e", "1f", "1g", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14"];
    const vs = { ok: "good", info: "info", needs_evidence: "info", review: "warn", error: "bad" };
    return [h("div", { class: "section-head" }, h("div", {}, h("h1", { style: "font-size:22px" }, t("vat.title")), h("p", {}, t("vat.lead")))),
      h("div", { class: "kpis", style: "grid-template-columns:repeat(3,1fr)" },
        h("div", { class: "kpi" }, h("span", {}, t("vat.due")), h("b", {}, bdi(money(r["12"].vat)))),
        h("div", { class: "kpi" }, h("span", {}, t("vat.recoverable")), h("b", { class: "pos" }, bdi(money(r["13"].vat)))),
        h("div", { class: "kpi" }, h("span", {}, t("vat.payable")), h("b", {}, bdi(money(r["14"].vat))))),
      h("div", { class: "panel" }, h("h2", {}, t("rep.vat201")), h("div", { class: "scroll" }, h("table", { class: "t" },
          h("tr", {}, h("th", {}, t("rep.box")), h("th", {}, t("rep.description")), h("th", { class: "n" }, t("rep.amount_aed")), h("th", { class: "n" }, t("rep.vat_aed"))),
          boxes.filter((b) => r[b]).map((b) => h("tr", { class: ["8", "11", "14"].includes(b) ? "total" : null }, h("td", {}, b), h("td", {}, t("box." + b)),
            r[b].amount !== undefined ? amt(r[b].amount) : h("td"), amt(r[b].vat))))),
        h("p", { class: "tiny muted", style: "margin:10px 0 0" }, t("rep.draft_note"))),
      h("div", {},
        h("div", { class: "panel" }, h("h2", {}, t("vat.lines")), h("div", { class: "scroll" }, h("table", { class: "t" },
          h("tr", {}, h("th", {}, t("rec.col_invoice")), h("th", {}, t("vat.col_treatment")), h("th", {}, t("vat.col_method")), h("th", { class: "n" }, t("vat.col_due")), h("th", { class: "n" }, t("vat.col_rec")), h("th", {}, t("vat.col_status"))),
          V.lines.map((ln) => h("tr", {}, h("td", {}, h("b", {}, bdi(ln.invoice_no)), h("div", { class: "small muted" }, t("side." + ln.side), " · ", bdi(ln.party))),
            h("td", {}, t("treat." + ln.treatment), ln.box ? h("div", { class: "small muted" }, `${t("rep.box")} ${ln.box}`) : null),
            h("td", { class: "small", dir: "ltr" }, ln.method),
            amt(ln.vat_due), amt(ln.recoverable),
            h("td", {}, h("span", { class: "stat " + vs[ln.status] }, t("vstat." + ln.status)),
              ln.reasons.filter((x) => x.code !== "vat_fx_used").map((x) => h("div", { class: "small muted", style: "margin-top:4px" }, t("reason." + x.code), x.ref ? h("div", { class: "tiny" }, bdi(x.ref)) : null)))))))),
        h("div", {},
          h("div", { class: "panel" }, h("h2", {}, t("vat.rules")), h("p", { class: "small" }, V.rules.join(" · ")),
            V.pending.length ? [h("h3", { style: "font-size:14px" }, t("vat.pending")), V.pending.map((p) => h("p", { class: "small muted" }, bdi(p.reference), ": ", p.summary))] : null)))];
  }

  // ------------------------------------------------------------ analysis
  function cashChart(weeks) {
    const W = 640, H = 220, pad = 34, max = Math.max(1, ...weeks.flatMap((w) => [Number(w.in), Number(w.out)]));
    const bw = (W - pad * 2) / weeks.length;
    const y = (v) => H - 28 - (v / max) * (H - 50);
    const rtl = LANG === "ar";
    const x = (i) => (rtl ? W - pad - (i + 1) * bw : pad + i * bw);
    return h("div", {}, h("div", { class: "legend" }, h("span", {}, h("i", { style: "background:#0fb5a0" }), t("an.in")), h("span", {}, h("i", { style: "background:#0b2266" }), t("an.out"))),
      (() => {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("class", "chart"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", t("an.weekly"));
        const add = (tag, a, text) => { const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(a)) el.setAttribute(k, v); if (text) el.textContent = text; svg.append(el); return el; };
        add("line", { x1: pad, x2: W - pad, y1: H - 28, y2: H - 28, stroke: "#cbd3e4" });
        weeks.forEach((w, i) => {
          const gw = Math.min(26, bw / 3);
          const cx = x(i) + bw / 2;
          const inX = rtl ? cx + 1 : cx - gw - 1, outX = rtl ? cx - gw - 1 : cx + 1;
          const r1 = add("rect", { x: inX, y: y(Number(w.in)), width: gw, height: H - 28 - y(Number(w.in)), rx: 3, fill: "#0fb5a0" });
          add("title", {}, `${t("an.in")}: ${money(w.in)}`).remove(); r1.append(Object.assign(document.createElementNS("http://www.w3.org/2000/svg", "title"), { textContent: `${t("an.week_of", { date: fdate(w.week) })} · ${t("an.in")}: ${money(w.in)}` }));
          const r2 = add("rect", { x: outX, y: y(Number(w.out)), width: gw, height: H - 28 - y(Number(w.out)), rx: 3, fill: "#0b2266" });
          r2.append(Object.assign(document.createElementNS("http://www.w3.org/2000/svg", "title"), { textContent: `${t("an.week_of", { date: fdate(w.week) })} · ${t("an.out")}: ${money(w.out)}` }));
          add("text", { x: cx, y: H - 10, "text-anchor": "middle", "font-size": 11, fill: "#5a6687" }, fdate(w.week).split(" ").slice(0, 2).join(" "));
        });
        return svg;
      })());
  }
  async function analysisView() {
    if (!E.run) return h("div", { class: "panel empty" }, h("p", {}, t("err.no_run")), runButton());
    const A = E.run.analysis;
    if (A.empty) return h("div", { class: "panel" }, t("agent.no_cash"));
    const c = A.cash, fc = A.forecast, ind = A.indicators;
    const maxRev = Math.max(1, ...A.revenue_by_customer.map((r) => Number(r.amount)));
    const maxSp = Math.max(1, ...A.spend_by_account.map((r) => Number(r.amount)));
    const items = (arr) => arr.map((x) => `${t("label." + x.label)} ${money(x.amount)}`).join(", ") || "—";
    const assume = (a) => t("assume." + a.code, { amount: a.amount ? money(a.amount) : "", items: a.items ? items(a.items) : "", days: a.days });
    return [h("div", { class: "kpis" },
        h("div", { class: "kpi" }, h("span", {}, t("an.opening")), h("b", {}, bdi(money(c.opening)))),
        h("div", { class: "kpi" }, h("span", {}, t("an.in")), h("b", { class: "pos" }, bdi(money(c.inflow)))),
        h("div", { class: "kpi" }, h("span", {}, t("an.out")), h("b", {}, bdi(money(c.outflow)))),
        h("div", { class: "kpi" }, h("span", {}, t("an.closing")), h("b", {}, bdi(money(c.closing))))),
      h("div", { class: "cols" },
        h("div", {}, h("div", { class: "panel" }, h("h2", {}, t("an.weekly")), cashChart(A.cash_flow),
            h("p", { class: "small " + (A.balance_check.ok ? "pos" : "neg"), style: "margin:10px 0 0" }, A.balance_check.ok ? "✓ " + t("an.balance_ok") : t("an.balance_bad", { n: A.balance_check.breaks.length }))),
          h("div", { class: "panel" }, h("h2", {}, t("an.revenue")), h("div", { class: "bars" }, A.revenue_by_customer.map((r) => h("div", { class: "bar-row" }, bdi(r.customer),
            h("div", { class: "track" }, h("div", { class: "fill", style: `width:${(Number(r.amount) / maxRev) * 100}%;background:#0fb5a0` })), h("span", { class: "num small" }, bdi(money(r.amount)), ` · ${r.share}%`))))),
          h("div", { class: "panel" }, h("h2", {}, t("an.spend")), h("div", { class: "bars" }, A.spend_by_account.map((r) => h("div", { class: "bar-row" }, bdi(r.account),
            h("div", { class: "track" }, h("div", { class: "fill", style: `width:${(Number(r.amount) / maxSp) * 100}%` })), h("span", { class: "num small" }, bdi(money(r.amount)))))))),
        h("div", {}, fc ? h("div", { class: "panel" }, h("h2", {}, t("an.forecast")), h("p", { class: "small muted" }, t("an.forecast_lead")),
            h("ul", { class: "fc" }, h("li", {}, h("span", {}, t("an.starting")), h("b", { class: "num" }, bdi(money(fc.starting_cash)))),
              h("li", {}, h("span", {}, t("an.collections")), h("span", { class: "num pos" }, "+ ", bdi(money(fc.collections)))),
              h("li", {}, h("span", {}, t("an.payables")), h("span", { class: "num neg" }, "− ", bdi(money(fc.payables)))),
              h("li", {}, h("span", {}, t("an.recurring")), h("span", { class: "num neg" }, "− ", bdi(money(fc.recurring_outflows)))),
              h("li", {}, h("span", {}, t("an.vat")), h("span", { class: "num neg" }, "− ", bdi(money(fc.vat_payable)))),
              h("li", { class: "end" }, h("span", {}, t("an.ending")), h("span", { class: "num" }, bdi(money(fc.ending_cash))))),
            h("h3", { style: "font-size:14px;margin-top:16px" }, t("an.assumptions")), h("ul", { class: "small", style: "padding-inline-start:18px;color:var(--ink-2)" }, fc.assumptions.map((a) => h("li", {}, assume(a))))) : null,
          h("div", { class: "panel" }, h("h2", {}, t("an.ageing")), h("table", { class: "t" }, Object.entries(A.receivables_ageing).map(([k, v]) => h("tr", {}, h("td", {}, t("age." + k)), amt(v))))),
          h("div", { class: "panel" }, h("h2", {}, t("an.indicators")), h("table", { class: "t" },
            h("tr", {}, h("td", {}, t("ind.collection_rate")), h("td", { class: "n" }, ind.collection_rate ? `${ind.collection_rate}%` : "—")),
            h("tr", {}, h("td", {}, t("ind.top_customer_share")), h("td", { class: "n" }, `${ind.top_customer_share}%`)),
            h("tr", {}, h("td", {}, t("ind.cash_cover_months")), h("td", { class: "n" }, ind.cash_cover_months || "—")),
            h("tr", {}, h("td", {}, t("ind.net_cash_flow")), amt(ind.net_cash_flow))))))];
  }

  // ------------------------------------------------------------ audit sample
  async function sample() {
    if (!E.run) return h("div", { class: "panel empty" }, h("p", {}, t("err.no_run")), runButton());
    const S = E.run.sample;
    return h("div", { class: "panel" }, h("h2", {}, t("smp.title")), h("p", { class: "muted" }, t("smp.lead")),
      h("p", {}, h("b", {}, t("smp.summary", { n: S.sample_size, population: S.population, coverage: S.coverage }))),
      h("div", { class: "scroll" }, h("table", { class: "t" }, h("tr", {}, h("th", {}, t("rec.col_date")), h("th", {}, t("rec.col_ref")), h("th", {}, t("rec.col_desc")), h("th", { class: "n" }, t("fd.amount")),
        h("th", { class: "n" }, t("smp.score")), h("th", {}, t("smp.why"))),
        S.items.map((i) => h("tr", {}, h("td", {}, fdate(i.date)), h("td", {}, bdi(i.reference)), h("td", {}, bdi(i.description)), amt(i.amount), h("td", { class: "n" }, i.score),
          h("td", { class: "small" }, i.why.map((w) => t("why." + w.code)).join(" · ")))))));
  }

  // ------------------------------------------------------------ letters
  async function letters() {
    if (!E.letters) E.letters = await api("GET", `/api/engagements/${E.id}/letters`);
    const lid = params().get("l");
    if (lid) return letterEditor(await api("GET", `/api/engagements/${E.id}/letters/${lid}`));
    const ls = E.letters;
    return [h("div", { class: "section-head" }, h("div", {}, h("h1", { style: "font-size:22px" }, t("let.title")), h("p", {}, t("let.lead")))),
      h("div", { class: "panel" }, ls.length ? h("div", { class: "list", style: "border-top:0" }, ls.map((l) => h("div", { class: "item", onclick: () => go(`/app/e/${E.id}/letters?l=${l.id}`) },
        h("div", { lang: l.lang, dir: l.dir }, h("b", {}, bdi(l.subject)), h("span", { class: "small muted" }, bdi(l.recipient[0]), " · ", LANGS[l.lang])),
        h("span", { class: "stat " + (l.status === "draft" ? "warn" : "good") }, t("let." + l.status))))) : h("p", { class: "muted" }, t("let.empty")))];
  }
  function letterEditor(Lt) {
    const locked = Lt.status !== "draft";
    const canEdit = ME.can.includes("draft_letters") && !locked;
    const inp = (v, cls) => h("input", { class: "in " + (cls || "") + (/\[.*\]/.test(v) ? " gapfield" : ""), value: v, disabled: !canEdit });
    const subject = inp(Lt.subject);
    const recipient = Lt.recipient.map((r) => inp(r));
    const paras = Lt.paragraphs.map((p) => h("textarea", { class: "in", disabled: !canEdit, rows: Math.max(2, Math.ceil(p.length / 88)), style: "min-height:0" }, p));
    const signature = Lt.signature.map((s) => inp(s));
    const gaps = Lt.gaps && Lt.gaps.length ? h("div", { class: "err" }, t("let.gaps", { gaps: Lt.gaps.map((g) => t("gap." + g)).join(", ") })) : null;
    const save = async () => {
      const r = await api("PUT", `/api/engagements/${E.id}/letters/${Lt.id}`, { subject: subject.value, recipient: recipient.map((x) => x.value), paragraphs: paras.map((x) => x.value), signature: signature.map((x) => x.value) });
      E.letters = null; toast(t("app.saved")); return r;
    };
    const otherLangs = Object.keys(LANGS).filter((k) => k !== Lt.lang);
    const paper = h("article", { class: "paper", lang: Lt.lang, dir: Lt.dir },
      h("div", { class: "small" }, Lt.sender.map((s, i) => h("div", { style: i ? "" : "font-weight:600" }, bdi(s)))),
      h("p", { class: "small muted", style: "margin-top:12px" }, `${Lt.date_label}: ${Lt.date}`, h("br"), `${Lt.ref_label}: `, bdi(Lt.ref)),
      h("div", { style: "margin:14px 0" }, recipient),
      h("label", { class: "f" }, h("span", { class: "small muted" }, Lt.subject_label), subject),
      h("p", { style: "white-space:pre-line" }, Lt.salutation),
      paras,
      h("table", { class: "facts" }, Lt.facts.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, bdi(v))))),
      h("p", { class: "lock" }, "🔒 " + t("let.edit_hint")),
      h("p", {}, Lt.deadline), Lt.evidence_note ? h("p", {}, Lt.evidence_note) : null, h("p", {}, Lt.closing),
      h("div", { style: "margin-top:24px" }, signature),
      Lt.attachments.length ? [h("p", { style: "margin-top:16px;font-weight:600" }, Lt.attachments_label + ":"), h("ul", { class: "small" }, Lt.attachments.map((a) => h("li", {}, bdi(a))))] : null);
    const actions = h("div", { class: "side-card" },
      h("p", {}, h("span", { class: "stat " + (Lt.status === "draft" ? "warn" : "good") }, t("let." + Lt.status))),
      h("p", { class: "small muted" }, t("let.drafted_by", { name: Lt.drafted_by_name || "" }), Lt.approved_by ? [h("br"), t("let.approved_by", { name: Lt.approved_by })] : null),
      canEdit ? h("button", { class: "btn ghost", onclick: async () => { await save(); render(); } }, t("app.save")) : null,
      ME.can.includes("approve_letters") && Lt.status === "draft" ? h("button", { class: "btn teal", onclick: async () => {
        try { if (canEdit) await save(); await api("POST", `/api/engagements/${E.id}/letters/${Lt.id}/approve`, {}); E.letters = null; render(); } catch (err) { toast(errText(err)); }
      } }, t("let.approve")) : null,
      Lt.status === "approved" && ME.can.includes("approve_letters") ? h("button", { class: "btn ghost", onclick: async () => { await api("POST", `/api/engagements/${E.id}/letters/${Lt.id}/sent`, {}); E.letters = null; render(); } }, t("let.mark_sent")) : null,
      h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/letters/${Lt.id}/pdf` }, t("let.pdf")),
      h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/letters/${Lt.id}/docx` }, t("let.docx")),
      h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/letters/${Lt.id}/html`, target: "_blank", rel: "noopener" }, t("let.preview")),
      ME.can.includes("draft_letters") ? [h("p", { class: "small muted", style: "margin:12px 0 6px" }, t("let.same_in")), h("div", { class: "row" }, otherLangs.map((k) =>
        h("button", { class: "btn ghost small", style: "width:auto", lang: k, onclick: async () => {
          const n = await api("POST", `/api/engagements/${E.id}/letters`, { finding: Lt.finding, lang: k }); E.letters = null; go(`/app/e/${E.id}/letters?l=${n.id}`);
        } }, LANGS[k])))] : null,
      h("p", { class: "tiny muted", style: "margin-top:14px" }, t("let.never_sent")));
    return [h("p", {}, link(`/app/e/${E.id}/letters`, [h("span", { class: "flip" }, "←"), " ", t("let.title")])), gaps, h("div", { class: "letter-edit" }, paper, actions)];
  }

  // ------------------------------------------------------------ ask the agent
  async function ask() {
    if (!E.chat) E.chat = await api("GET", `/api/engagements/${E.id}/chat`);
    const msgs = h("div", { class: "msgs", "aria-live": "polite" });
    const renderMsg = (m) => {
      if (m.role === "user") return h("div", { class: "msg user", dir: "auto" }, m.text);
      const acts = (m.actions || []).map((a) => a.type === "open_finding" ? h("button", { class: "btn ghost small", onclick: () => go(`/app/e/${E.id}/findings?f=${a.id}`) }, t("ask.open_finding"))
        : a.type === "open_tab" ? h("button", { class: "btn ghost small", onclick: () => go(`/app/e/${E.id}/${a.tab}`) }, `${t("ask.open_tab")}: ${t("tab." + (a.tab === "sample" ? "sample" : a.tab))}`) : null);
      if (m.letter_id) acts.push(h("button", { class: "btn teal small", onclick: () => go(`/app/e/${E.id}/letters?l=${m.letter_id}`) }, t("ask.open_letter")));
      return h("div", { class: "msg bot", dir: "auto" }, m.text,
        m.by === "model" ? h("div", { class: "tiny muted", style: "margin-top:6px" }, t("ask.by_model")) : null,
        m.note ? h("div", { class: "note" }, m.note) : null,
        acts.length ? h("div", { class: "acts" }, acts) : null,
        m.trace && m.trace.length ? h("details", {}, h("summary", {}, `${t("ask.steps")} (${m.trace.length})`), traceList(m.trace)) : null);
    };
    E.chat.forEach((m) => msgs.append(renderMsg(m)));
    const input = h("input", { class: "in", placeholder: t("ask.placeholder"), "aria-label": t("ask.title"), value: E.prefill || "" });
    E.prefill = "";
    const btn = h("button", { class: "btn", type: "submit" }, t("ask.send"));
    const send = async (q) => {
      if (!q.trim()) return;
      msgs.append(renderMsg({ role: "user", text: q }));
      const wait = h("div", { class: "msg bot muted" }, h("span", { class: "spin dark" }), " ", t("ask.thinking"));
      msgs.append(wait); input.value = ""; btn.disabled = true;
      wait.scrollIntoView({ block: "end", behavior: "smooth" });
      try {
        const a = await api("POST", `/api/engagements/${E.id}/ask`, { question: q, lang: LANG });
        const m = { role: "assistant", ...a };
        wait.replaceWith(renderMsg(m));
        E.chat.push({ role: "user", text: q }, m);
        if (a.letter_id) E.letters = null;
      } catch (err) { wait.replaceWith(h("div", { class: "msg bot", dir: "auto" }, errText(err))); }
      btn.disabled = false; input.focus();
    };
    const form = h("form", { class: "askbox", onsubmit: (e) => { e.preventDefault(); send(input.value); } }, input, btn);
    const sugs = h("div", { class: "sugs" }, [1, 2, 3, 4, 5, 6].map((i) => h("button", { type: "button", onclick: () => send(t(`ask.suggest${i}`)) }, t(`ask.suggest${i}`))));
    setTimeout(() => { input.focus(); msgs.lastElementChild?.scrollIntoView({ block: "end" }); }, 50);
    return h("div", { class: "ask-wrap" }, h("div", {}, h("h1", { style: "font-size:22px" }, t("ask.title")), h("p", { class: "muted" }, t("ask.lead"))),
      E.run ? null : h("div", { class: "err" }, t("agent.no_run")), msgs, sugs, form);
  }

  async function engTrail() {
    const r = await api("GET", `/api/engagements/${E.id}/audit`);
    return h("div", { class: "panel" }, h("h2", {}, t("trail.title")), h("p", { class: "muted small" }, t("trail.lead")), trailTable(r.entries, r.verify));
  }

  // ------------------------------------------------------------ start
  (async () => {
    await loadLang(guessLang());
    try { INFO = await (await fetch("/api/info")).json(); } catch { /* offline */ }
    if (!location.pathname.startsWith("/app")) { try { ME = await api("GET", "/api/me"); } catch { ME = null; } }
    render();
  })();
})();
