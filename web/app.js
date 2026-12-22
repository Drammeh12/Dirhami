/* Dirhami web app: public site and application in one page, in English and Arabic. */
(() => {
  "use strict";
  const LANGS = { en: "English", ar: "العربية" };
  const MONTHS = {
    en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    fr: ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    ar: ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
  };
  let L = {}, LANG = "en", ME = null, INFO = null;
  const root = document.getElementById("root");
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };

  // ------------------------------------------------------------ install on a phone
  // Android and desktop Chrome offer an install prompt; iPhone and iPad need Share, then Add to Home Screen.
  let INSTALL = null;
  const standalone = () => { try { return matchMedia("(display-mode: standalone)").matches || navigator.standalone === true; } catch { return false; } };
  const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const canInstall = () => !standalone() && (!!INSTALL || isIOS());
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); INSTALL = e; if (location.pathname.startsWith("/app")) render(); });
  window.addEventListener("appinstalled", () => { INSTALL = null; store.set("dh_install_hidden", "1"); });
  if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  async function installApp() {
    if (INSTALL) { const e = INSTALL; INSTALL = null; e.prompt(); try { await e.userChoice; } catch { /* dismissed */ } render(); return; }
    if (isIOS()) toast(t("install.ios_steps"));
  }
  function installBanner() {
    if (!canInstall() || store.get("dh_install_hidden") === "1") return null;
    const bar = h("div", { class: "install-bar", role: "region", "aria-label": t("install.title") },
      h("img", { src: "/img/icon-192.png", alt: "", width: 40, height: 40 }),
      h("div", { class: "grow" }, h("b", {}, t("install.title")), h("span", { class: "small muted" }, isIOS() && !INSTALL ? t("install.ios_steps") : t("install.lead"))),
      INSTALL ? h("button", { class: "btn small", type: "button", onclick: installApp }, t("install.button")) : null,
      h("button", { class: "icon-btn", type: "button", "aria-label": t("install.hide"), onclick: () => { store.set("dh_install_hidden", "1"); bar.remove(); } }, "\u00d7"));
    return bar;
  }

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

  // ------------------------------------------------------------ Arabic digits
  // In Arabic, every number on screen is shown in Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩) with Arabic
  // separators. Codes that contain Latin letters (INV-2026-0142, emails, web addresses) stay as written.
  const AR_D = "٠١٢٣٤٥٦٧٨٩";
  function arDigits(s) {
    return s.replace(/\S+/g, (tok) => (/[A-Za-z@\/_]/.test(tok) ? tok
      : tok.replace(/(\d),(?=\d)/g, "$1٬").replace(/(\d)\.(?=\d)/g, "$1٫").replace(/(\d)%/g, "$1٪").replace(/\d/g, (d) => AR_D[d])));
  }
  const SKIP_DIGITS = "textarea,input,select,script,style,[data-keep-digits]";
  function fixText(n) {
    if (!/\d/.test(n.nodeValue)) return;
    const p = n.parentElement;
    if (p && p.closest(SKIP_DIGITS)) return;
    const v = arDigits(n.nodeValue);
    if (v !== n.nodeValue) n.nodeValue = v;
  }
  function fixTree(n) {
    if (n.nodeType === 3) return fixText(n);
    if (n.nodeType !== 1 || n.matches(SKIP_DIGITS)) return;
    const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT);
    const list = [];
    for (let x = w.nextNode(); x; x = w.nextNode()) list.push(x);
    list.forEach(fixText);
  }
  new MutationObserver((muts) => {
    if (LANG !== "ar") return;
    for (const m of muts) { if (m.type === "characterData") fixText(m.target); else m.addedNodes.forEach(fixTree); }
  }).observe(document.body, { subtree: true, childList: true, characterData: true });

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

  function money(v, cur = (typeof E !== "undefined" && E && E.run && E.run.summary && E.run.summary.currency) || "AED") {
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
        await renderApp(p);
        return agentSync();
      }
      if (p.startsWith("/invite/")) { root.replaceChildren(...(await invitePage(p.split("/")[2] || ""))); return agentSync(); }
      const pages = { "/": home, "/features": features, "/how-it-works": how, "/security": security, "/about": about, "/faq": faq,
        "/contact": contact, "/privacy": privacy, "/terms": terms, "/signin": signin, "/register": register };
      const fn = pages[p] || home;
      document.title = p === "/" ? `Dirhami: ${t("brand.tagline")}` : `${fn.title ? t(fn.title) : ""} · Dirhami`;
      root.replaceChildren(...fn());
      agentSync();
    } catch (e) {
      root.replaceChildren(h("div", { class: "auth" }, h("div", { class: "card" }, h("p", {}, errText(e)), h("button", { class: "btn", onclick: () => render() }, t("app.retry")))));
    }
  }

  // ------------------------------------------------------------ public site
  function langMenu(dark) {
    const ul = h("ul", { hidden: true, role: "menu" }, Object.entries(LANGS).map(([k, name]) =>
      h("li", {}, h("button", { role: "menuitem", lang: k, "aria-current": k === LANG ? "true" : "false", onclick: () => { store.set("dh_lang_set", "1"); setLang(k); } }, name))));
    const btn = h("button", { "aria-haspopup": "true", "aria-label": t("nav.language"), onclick: (e) => { e.stopPropagation(); ul.hidden = !ul.hidden; } },
      icon("globe", "lglobe"), h("span", { class: "lname" }, LANGS[LANG]), h("span", { class: "lcode", "aria-hidden": "true" }, LANG.toUpperCase()));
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
  const trustStrip = () => h("div", { class: "trust-strip", role: "note" }, h("span", { class: "lock" }, icon("lock")), h("span", {}, t("trust.strip"), " ", link("/security", t("trust.more"))));
  const footer = () => h("footer", { class: "foot" }, trustStrip(), h("div", { class: "wrap" },
    h("div", {}, h("div", {}, t("foot.rights")), h("div", {}, t("foot.disclaimer"))),
    h("nav", {}, link("/about", t("nav.about")), link("/privacy", t("nav.privacy")), link("/terms", t("nav.terms")), link("/security", t("nav.security")), link("/contact", t("nav.contact")))));
  const pub = (active, ...main) => [topNav(active), h("main", { id: "main" }, ...main), footer()];

  // Signed in: open the Croydon check now. Not yet: create an account first, then it opens.
  function croydonCta(cls) {
    const b = h("button", { class: cls, type: "button", onclick: () => {
      if (ME && ME.can.includes("create_engagement")) return loadCroydon(b);
      store.set("dh_after", "croydon"); go(ME ? "/app" : "/register");
    } }, t("home.cta_primary"));
    return b;
  }
  function proofCard() {
    return h("div", { class: "proof", "aria-label": t("home.demo_label") },
      h("div", { class: "lbl" }, h("span", {}, t("home.demo_label")), h("span", { class: "sev high" }, t("sev.high"))),
      h("div", { class: "claim" }, t("home.demo_finding")),
      h("span", { class: "gap" }, t("home.demo_gap")),
      h("div", { class: "thread" },
        h("div", { class: "ev" }, h("b", {}, t("home.demo_role1")), t("home.demo_ev1")),
        h("div", { class: "ev" }, h("b", {}, t("home.demo_role2")), t("home.demo_ev2"))),
      h("div", { class: "action" }, h("span", { class: "dot" }), t("home.demo_letter")),
      h("div", { class: "note" }, t("home.note_demo")));
  }
  // Human in the loop: shown before anyone signs in, so it is clear the agents advise and people decide.
  function hitl() {
    return h("div", { class: "hitl", role: "note", "aria-label": t("hitl.t") },
      h("div", { class: "hitl-head" }, icon("team"), h("b", {}, t("hitl.t"))),
      h("p", {}, t("hitl.p")),
      h("ol", { class: "hitl-steps" }, [["sparkle", 1], ["shield", 2], ["team", 3]].map(([ic, i]) =>
        h("li", { class: i === 3 ? "you" : "" }, icon(ic), h("span", {}, t(`hitl.s${i}`))))));
  }
  function home() {
    return pub("/",
      h("section", { class: "hero" }, h("div", { class: "wrap" },
        h("div", {}, h("div", { class: "kicker" }, t("home.kicker")), h("h1", {}, t("home.title")), h("p", { class: "lead" }, t("home.lead")), hitl(),
          h("div", { class: "cta" }, croydonCta("btn teal"),
            h("button", { class: "btn light", type: "button", onclick: demoModal }, icon("play"), t("demo.watch")))),
        proofCard())),
      h("section", { class: "sec" }, h("div", { class: "wrap" }, h("h2", {}, t("home.why_title")),
        h("div", { class: "why" }, [1, 2, 3].map((i) => h("div", {}, h("div", { class: "year" }, ["2018", "2023", "2027"][i - 1]), h("h3", {}, t(`home.why${i}_t`)), h("p", {}, t(`home.why${i}_p`))))))),
      h("section", { class: "sec alt" }, h("div", { class: "wrap" }, h("h2", {}, t("home.how_title")),
        h("ol", { class: "steps" }, [1, 2, 3, 4, 5].map((i) => h("li", {}, h("div", {}, h("h3", {}, t(`home.step${i}_t`)), h("p", {}, t(`home.step${i}_p`)))))))),
      h("section", { class: "sec" }, h("div", { class: "wrap" }, h("h2", {}, t("home.trust_title")),
        h("div", { class: "trust" }, [1, 2, 3].map((i) => h("div", {}, h("div", { class: "mark", "aria-hidden": "true" }, "✓"), h("h3", {}, t(`home.trust${i}_t`)), h("p", {}, t(`home.trust${i}_p`))))))),
      h("section", { class: "sec", style: "padding-top:0" }, h("div", { class: "wrap" }, h("div", { class: "close" },
        h("div", {}, h("h2", {}, t("home.close_title")), h("p", {}, t("home.close_p"))),
        h("div", {}, croydonCta("btn teal"))))));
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
    const list = (pre, n, cls) => h(cls === "ol" ? "ol" : "ul", { class: cls === "ol" ? "steps-ol" : "ticks", style: "columns:1" }, Array.from({ length: n }, (_, i) => h("li", {}, t(`${pre}${i + 1}`))));
    return pub("/about", h("div", { class: "page" }, h("div", { class: "wrap prose about" },
      h("img", { src: "/img/logo.png", alt: "Dirhami", class: "about-logo" }),
      h("h1", {}, t("about.title")), h("p", { class: "lead" }, t("about.lead")),
      h("h2", {}, t("about.problem_t")), h("p", {}, t("about.problem_p")),
      h("h2", {}, t("about.does_t")), list("about.d", 7),
      h("h2", {}, t("about.how_t")), list("about.h", 4, "ol"),
      h("h2", {}, t("about.safe_t")), list("about.s", 5),
      h("h2", {}, t("about.who_t")), h("p", {}, t("about.who_p")),
      h("h2", {}, t("about.principles_t")), list("about.pr", 4),
      h("h2", {}, t("about.sample_t")), h("p", {}, t("about.sample_p")),
      h("h2", {}, t("about.built_t")), h("p", {}, t("about.built_p")),
      h("p", { class: "muted" }, h("a", { href: "mailto:Saleem@bashcloud.io" }, t("about.contact"))),
      h("div", { class: "row", style: "margin-top:24px" }, h("button", { class: "btn", type: "button", onclick: demoModal }, icon("play"), t("demo.watch")), link("/register", t("nav.register"), "btn ghost")))));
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

  // The product demo: the viewer chooses English or Arabic before it plays.
  function demoModal() {
    // The demo on the real Croydon data. In Arabic: the app's Arabic screens with Arabic captions
    // (the narration stays in English: there is no Arabic computer voice yet). Other languages get the English one.
    const vl = LANG === "ar" ? "ar" : "en";
    const v = h("video", { controls: true, autoplay: true, playsinline: true, preload: "metadata", src: `/media/demo-${vl}.mp4?v=3`, lang: vl, "aria-label": t("demo.watch") });
    const body = h("div", { class: "demo-pick" }, v, h("div", { class: "row", style: "justify-content:flex-end;margin-top:12px" },
      h("button", { class: "btn ghost small", type: "button", onclick: () => m.remove() }, t("app.close_video"))));
    const m = modal(t("demo.watch"), body);
    m.querySelector(".modal").classList.add("wide");
    v.play().catch(() => {});
  }

  function authCard(title, lead, form, foot) {
    const points = h("ul", { class: "auth-points" }, [1, 2, 3, 4].map((i) => h("li", {}, icon("check"), h("span", {}, t("auth.point" + i)))));
    return [topNav(null), h("main", { id: "main", class: "auth" }, h("div", { class: "card" }, h("h1", {}, title), lead ? h("p", { class: "muted" }, lead) : null, form, h("p", { class: "small muted", style: "margin:18px 0 0" }, foot)), points), trustStrip()];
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
  // A password box with a Show / Hide button, so people can check what they typed.
  function pwInput(attrs) {
    const input = h("input", { ...attrs, type: "password", class: "in", spellcheck: "false", autocapitalize: "off" });
    const btn = h("button", { class: "pw-eye", type: "button", "aria-label": t("auth.show_password"), "aria-pressed": "false", title: t("auth.show_password") }, icon("eye"));
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      const label = t(show ? "auth.hide_password" : "auth.show_password");
      btn.setAttribute("aria-label", label); btn.title = label;
      btn.replaceChildren(icon(show ? "eyeoff" : "eye"));
      const end = input.value.length; input.focus(); try { input.setSelectionRange(end, end); } catch {}
    });
    return h("div", { class: "pw" }, input, btn);
  }
  function signin() {
    const form = submitter(h("form", {}, field(t("auth.email"), h("input", { class: "in", name: "email", type: "email", autocomplete: "username", required: true, dir: "ltr" })),
      field(t("auth.password"), pwInput({ name: "password", autocomplete: "current-password", required: true })),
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
      field(t("auth.password"), pwInput({ name: "password", required: true, minlength: 10, autocomplete: "new-password" }), t("auth.password_hint")),
      h("button", { class: "btn", type: "submit", style: "width:100%;justify-content:center" }, t("auth.submit_register"))), async (d) => {
      await api("POST", "/api/register", { ...d, lang: LANG }); ME = null; go("/app/setup");
    });
    return authCard(t("auth.register_title"), t("auth.register_lead"), form, [t("auth.have_account") + " ", link("/signin", t("nav.signin")),
      h("br"), h("button", { class: "link", type: "button", onclick: demoModal, style: "margin-top:8px" }, icon("play"), " ", t("demo.watch_first"))]);
  }
  register.title = "nav.register";

  // ------------------------------------------------------------ application shell
  const ICONS = {
    globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c2.5 2.5 3.8 5.5 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.5-3.8-9S9.5 5.5 12 3z",
    eye: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    eyeoff: "M3 3l18 18M10.6 5.1A10.9 10.9 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6A17.4 17.4 0 0 0 2 12s3.6 7 10 7a10.4 10.4 0 0 0 5.4-1.5M9.9 9.9a3 3 0 0 0 4.2 4.2",
    home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    docs: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4",
    reconcile: "M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4",
    shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4",
    vat: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6M9 16h3",
    chart: "M4 20V11M10 20V5M16 20v-6M2 20h20",
    reports: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
    ask: "M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.4A8 8 0 1 1 21 12zM9 11h.01M12 11h.01M15 11h.01",
    folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    team: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 3.5a4 4 0 0 1 0 7.5M19 14a5 5 0 0 1 3 4.6V21",
    building: "M4 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16M16 9h3a1 1 0 0 1 1 1v11M2 21h20M8 7h4M8 11h4M8 15h4",
    clock: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    settings: "M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4",
    search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4.2-4.2",
    bell: "M6 16v-5a6 6 0 1 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
    menu: "M4 6h16M4 12h16M4 18h16",
    upload: "M7 18a5 5 0 0 1-.6-10A6 6 0 0 1 18 9a4 4 0 0 1 0 9M12 12v8M9 15l3-3 3 3",
    wallet: "M4 7a2 2 0 0 1 2-2h12v4M4 7v10a2 2 0 0 0 2 2h14V9H6a2 2 0 0 1-2-2zM16 14h.01",
    check: "M20 6L9 17l-5-5",
    close: "M6 6l12 12M18 6L6 18",
    info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8h.01M12 11v5",
    mail: "M3 6h18v12H3zM3 7l9 6 9-6",
    play: "M8 5v14l11-7z",
    sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    arrow: "M5 12h14M13 6l6 6-6 6",
    out: "M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 16l-4-4 4-4M6 12h10",
    lock: "M6.5 10.5h11a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19v-7a1.5 1.5 0 0 1 1.5-1.5zM8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2",
  };
  const SVGNS = "http://www.w3.org/2000/svg";
  function svgEl(tag, attrs, ...kids) {
    const el = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) el.setAttribute(k, v);
    kids.flat().forEach((c) => c && el.append(c.nodeType ? c : document.createTextNode(String(c))));
    return el;
  }
  const icon = (name, cls) => svgEl("svg", { viewBox: "0 0 24 24", class: "ic " + (cls || ""), "aria-hidden": "true", fill: name === "play" || name === "sparkle" ? "currentColor" : "none",
    stroke: "currentColor", "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round" }, svgEl("path", { d: ICONS[name] }));

  // The engagement the person is working on: the last one opened, kept per browser.
  const cur = { get: () => store.get("dh_eng"), set: (id) => store.set("dh_eng", id) };
  let ENGS = null; // cached list for the switcher
  async function engagementsList(force) { if (!ENGS || force) ENGS = await api("GET", "/api/engagements"); return ENGS; }

  async function renderApp(p) {
    const parts = p.split("/").filter(Boolean); // ["app", ...]
    if (parts[1] === "setup") return setupPage();
    if (ME.org.kind === "new" && ME.can.includes("manage_org")) return go("/app/setup", true);
    if (parts[1] === "e" && parts[2]) return engagementPage(parts[2], parts[3] || "overview");
    if (parts[1] === "clients") return shell("clients", t(clientsWord()), await clientsPage());
    if (parts[1] === "team") return shell("team", t("team.title"), await teamPage());
    if (parts[1] === "settings") return shell("settings", t("app.settings"), await settingsPage());
    if (parts[1] === "audit") return shell("audit", t("app.audit_log"), await trailPage());
    if (parts[1] === "engagements") return shell("engagements", t(engWord()), await dashboard());
    // The home of the app is the dashboard of the current engagement.
    const es = await engagementsList(true);
    const pick = es.find((e) => e.id === cur.get()) || es[0];
    if (pick) return go(`/app/e/${pick.id}/overview`, true);
    return shell("overview", t("nav2.overview"), await emptyHome());
  }
  function clientsWord() { return { sme: "app.company", enterprise: "app.entities" }[ME.org.kind] || "app.clients"; }
  function engWord() { return ME.org.kind === "sme" || ME.org.kind === "enterprise" ? "app.periods" : "app.engagements"; }
  const firstName = () => (ME.user.name || "").trim().split(/\s+/)[0] || "";

  const NAV = [
    ["overview", "home", "nav2.overview"], ["documents", "docs", "nav2.records"], ["reconciliation", "reconcile", "nav2.reconcile"],
    ["findings", "shield", "nav2.audit"], ["vat", "vat", "nav2.vat"], ["analysis", "chart", "nav2.analysis"],
    ["reports", "reports", "nav2.reports"], ["ask", "ask", "nav2.ask"],
  ];
  function shell(active, title, ...content) {
    document.title = `${title} · Dirhami`;
    const eid = E && E.id ? E.id : cur.get();
    const engHref = (k) => (eid ? `/app/e/${eid}/${k}` : "/app");
    const navLink = (href, ic, label, on, extra) => link(href, [icon(ic), h("span", {}, label), extra || null], on ? "on" : null);
    const badge = (k) => {
      if (!E || !E.run) return null;
      if (k === "findings" && E.run.summary.high && seenGet("find:" + E.id) !== findSig()) return h("i", { class: "pill" }, E.run.summary.high);
      return null;
    };
    const items = NAV.map(([k, ic, label]) => navLink(engHref(k), ic, t(label), active === k, badge(k)));
    const ai = h("div", { class: "ai-card" }, h("span", { class: "ai-ic" }, icon("sparkle", "spark")),
      h("div", { class: "ai-txt" }, h("b", {}, t("side.powered")),
        h("span", { class: "model" + (ME.model ? " on" : ""), title: ME.model ? t("ai.providers", { list: ((ME.ai && ME.ai.providers) || []).join(" → ") }) : t("app.model_off_hint") }, h("i"),
          ME.model ? (ME.ai && ME.ai.providers && ME.ai.providers.length ? t("ai.on_with", { name: ME.ai.providers.join(" + ") }) : t("app.model_on")) : t("app.model_off"))));
    const side = h("aside", { class: "side", id: "side" },
      h("div", { class: "side-top" }, link("/", h("img", { src: "/img/logo-light.png", alt: "Dirhami" }), "brand"),
        h("button", { class: "icon-btn close-side", "aria-label": t("app.close"), onclick: () => document.body.classList.remove("nav-open") }, icon("close"))),
      h("nav", { "aria-label": "Dirhami" }, items, h("hr"),
        navLink("/app/engagements", "folder", t(engWord()), active === "engagements"),
        navLink("/app/clients", "building", t(clientsWord()), active === "clients"),
        ME.can.includes("view_audit_log") ? navLink("/app/audit", "clock", t("app.audit_log"), active === "audit") : null,
        navLink("/app/team", "team", t("team.title"), active === "team"),
        navLink("/app/settings", "settings", t("app.settings"), active === "settings"),
        navLink("/about", "info", t("app.about"), false)),
      h("div", { class: "grow" }), ai);
    const scrim = h("div", { class: "scrim", onclick: () => document.body.classList.remove("nav-open") });
    const bottom = h("nav", { class: "bottom-nav", "aria-label": t("nav.menu") },
      [["overview", "home", "nav2.overview"], ["reconciliation", "reconcile", "nav2.reconcile_short"], ["findings", "shield", "nav2.audit_short"], ["ask", "ask", "nav2.ask_short"]]
        .map(([k, ic, label]) => link(engHref(k), [icon(ic), h("span", {}, t(label))], active === k ? "on" : null)),
      h("button", { onclick: () => document.body.classList.add("nav-open") }, icon("more"), h("span", {}, t("nav2.more"))));
    root.replaceChildren(h("div", { class: "app" }, side, scrim, h("div", { class: "main" }, topBar(), h("main", { id: "main", class: "content" }, installBanner(), ...content, trustStrip())), bottom));
    document.body.classList.remove("nav-open");
  }

  function topBar() {
    const menuBtn = h("button", { class: "icon-btn menu-open", "aria-label": t("nav.menu"), onclick: () => document.body.classList.add("nav-open") }, icon("menu"));
    // Search: findings, documents and pages; or ask the agent the question.
    const q = h("input", { type: "search", placeholder: t("top.search"), "aria-label": t("top.search"), autocomplete: "off" });
    const res = h("div", { class: "search-res", hidden: true, role: "listbox" });
    const close = () => { res.hidden = true; };
    const results = () => {
      const s = q.value.trim().toLowerCase();
      if (!s) return close();
      const out = [];
      const eid = E && E.id;
      if (eid && E.run) {
        ensureTextsSync();
        E.run.findings.filter((f) => (f.text.title + " " + JSON.stringify(f.facts)).toLowerCase().includes(s)).slice(0, 5)
          .forEach((f) => out.push([icon("shield"), f.text.title, () => go(`/app/e/${eid}/findings?f=${f.id}`)]));
      }
      if (eid) {
        E.eng.documents.filter((d) => d.filename.toLowerCase().includes(s)).slice(0, 3).forEach((d) => out.push([icon("docs"), d.filename, () => go(`/app/e/${eid}/documents`)]));
        NAV.filter(([, , l]) => t(l).toLowerCase().includes(s)).forEach(([k, ic, l]) => out.push([icon(ic), t(l), () => go(`/app/e/${eid}/${k}`)]));
        out.push([icon("sparkle"), t("top.ask_about", { q: q.value.trim() }), () => { E.autoAsk = q.value.trim(); go(`/app/e/${eid}/ask`); }]);
      }
      res.replaceChildren(...(out.length ? out.map(([ic, label, fn]) => h("button", { type: "button", role: "option", onclick: () => { close(); q.value = ""; fn(); } }, ic, h("span", {}, bdi(label))))
        : [h("p", { class: "muted small" }, t("top.no_results"))]));
      res.hidden = false;
    };
    q.addEventListener("input", results);
    q.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); res.querySelector("button:last-child")?.click(); } if (e.key === "Escape") close(); });
    q.addEventListener("blur", () => setTimeout(close, 180));
    const search = h("div", { class: "search" }, icon("search"), q, res);
    // Notifications are only real things that need a person: open high-risk findings,
    // checks that did not pass, and letters waiting for approval. Suggestions stay on the Overview.
    const real = [];
    if (E && E.run) {
      const hi = (E.run.findings || []).filter((f) => f.severity === "high" && (f.status || "open") === "open").length;
      if (hi) real.push({ n: hi, text: t("top.n_high", { n: hi }), to: `/app/e/${E.id}/findings` });
      const bad = Object.values(E.run.checks || {}).filter((c) => !c.ok).length;
      if (bad) real.push({ n: bad, text: t("top.n_checks", { n: bad }), to: `/app/e/${E.id}/overview` });
    }
    if (E && Array.isArray(E.letters) && ME.can.includes("approve_letters")) {
      const wait = E.letters.filter((l) => l.status === "draft").length;
      if (wait) real.push({ n: wait, text: t("top.n_letters", { n: wait }), to: `/app/e/${E.id}/reports` });
    }
    const total = real.reduce((a, r) => a + r.n, 0);
    const bellSig = E ? `${E.run ? E.run.at : ""}:` + real.map((r) => r.text).join("|") : "";
    const unseen = total && seenGet("bell:" + (E ? E.id : "")) !== bellSig;
    const panel = h("div", { class: "drop-panel", hidden: true }, h("b", {}, t("top.alerts")),
      real.length ? real.map((r) => h("button", { type: "button", onclick: () => { panel.hidden = true; go(r.to); } }, h("span", {}, r.text))) : h("p", { class: "muted small" }, t("top.no_alerts")));
    const bell = h("div", { class: "pop" }, h("button", { class: "icon-btn", "aria-label": t("top.alerts") + (total ? " (" + total + ")" : ""), onclick: (e) => { e.stopPropagation(); panel.hidden = !panel.hidden;
        if (!panel.hidden && E) { seenSet("bell:" + E.id, bellSig); const d = e.currentTarget.querySelector(".dot-count"); if (d) d.remove(); } } },
      icon("bell"), unseen ? h("i", { class: "dot-count" }, String(total)) : null), panel);
    const who = h("div", { class: "drop-panel", hidden: true },
      h("div", { class: "who" }, h("b", {}, ME.user.name), h("span", { class: "small muted" }, bdi(ME.org.name), " · ", t("role." + ME.role))),
      (ME.orgs || []).length > 1 ? [h("p", { class: "tiny muted", style: "margin:6px 12px 2px" }, t("team.switch")),
        ME.orgs.filter((o) => o.id !== ME.org.id).map((o) => h("button", { type: "button", onclick: async () => {
          await api("PUT", "/api/me/org", { org_id: o.id }); ME = null; E = null; ENGS = null; cur.set(""); go("/app"); } },
          icon("building"), h("span", {}, bdi(o.name), " · ", t("role." + o.role))))] : null,
      h("button", { type: "button", onclick: () => go("/app/team") }, icon("team"), h("span", {}, t("team.title"))),
      h("button", { type: "button", onclick: () => go("/app/settings") }, icon("settings"), h("span", {}, t("app.settings"))),
      canInstall() ? h("button", { type: "button", onclick: installApp }, icon("home"), h("span", {}, t("install.menu"))) : null,
      h("button", { type: "button", onclick: async () => { await api("POST", "/api/logout", {}); ME = null; E = null; go("/"); } }, icon("out"), h("span", {}, t("app.signout"))));
    const avatar = h("div", { class: "pop" }, h("button", { class: "avatar", "aria-label": ME.user.name, onclick: (e) => { e.stopPropagation(); who.hidden = !who.hidden; } }, (firstName()[0] || "D").toUpperCase()), who);
    document.addEventListener("click", () => { panel.hidden = true; who.hidden = true; }, { once: true });
    return h("header", { class: "topbar" }, menuBtn, search, h("div", { class: "grow" }), engSwitch(), bell, langMenu(true), avatar);
  }
  function engSwitch() {
    if (!E || !ENGS || ENGS.length < 2) return null;
    const sel = h("select", { class: "eng-switch", "aria-label": t(engWord()), onchange: () => go(`/app/e/${sel.value}/overview`) },
      ENGS.map((e) => h("option", { value: e.id, selected: e.id === E.id }, `${e.client_name} · ${e.name}`)));
    return sel;
  }
  function modal(title, body) {
    const bg = h("div", { class: "modal-bg", onclick: (e) => { if (e.target === bg) bg.remove(); } }, h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title }, h("h2", {}, title), body));
    document.body.append(bg);
    bg.querySelector("input, select, textarea, button")?.focus({ preventScroll: true });
    return bg;
  }

  // ------------------------------------------------------------ dashboard and clients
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
  // ------------------------------------------------------------ team
  const TEAM_ROLES = ["auditor", "reviewer", "viewer", "admin"];
  function roleGuide() {
    return h("div", { class: "role-guide" }, TEAM_ROLES.map((r) => h("div", { class: "rg" }, h("b", {}, t("role." + r)), h("span", {}, t("team.does_" + r)))));
  }
  async function teamPage() {
    const admin = ME.can.includes("manage_members");
    const [ms, invs, cs] = await Promise.all([api("GET", "/api/members"), admin ? api("GET", "/api/invites") : [], admin ? api("GET", "/api/clients") : []]);
    const out = [h("div", { class: "section-head" }, h("div", {}, h("h1", {}, t("team.title")), h("p", {}, t("team.lead"))))];
    if (admin) {
      const result = h("div");
      const roleSel = h("select", { class: "in", name: "role" }, [...TEAM_ROLES, ...(cs.length ? ["client"] : [])].map((r) => h("option", { value: r }, t("role." + r))));
      const clientSel = cs.length ? h("select", { class: "in", name: "client_id" }, cs.map((c) => h("option", { value: c.id }, c.name))) : null;
      const clientField = clientSel ? field(t("set.client_for"), clientSel) : null;
      const syncClient = () => { if (clientField) clientField.hidden = roleSel.value !== "client"; };
      roleSel.addEventListener("change", syncClient); syncClient();
      const form = submitter(h("form", { class: "invite-form" },
        h("div", { class: "grid2" }, field(t("auth.email"), h("input", { class: "in", name: "email", type: "email", required: true, dir: "ltr", autocomplete: "off" })), field(t("app.role"), roleSel)),
        clientField, h("button", { class: "btn teal", type: "submit" }, icon("mail"), t("team.create_link"))), async (d) => {
        if (d.role !== "client") delete d.client_id;
        const inv = await api("POST", "/api/invites", d);
        const url = `${location.origin}/invite/${inv.token}`;
        const msg = t("team.share_text", { org: ME.org.name, role: t("role." + inv.role), url });
        const copy = h("button", { class: "btn", type: "button", onclick: async () => {
          try { await navigator.clipboard.writeText(url); copy.textContent = t("team.copied"); } catch (e) { input.select(); } } }, t("team.copy"));
        const input = h("input", { class: "in", value: url, readonly: true, dir: "ltr", "data-keep-digits": "", onfocus: (e) => e.target.select() });
        result.replaceChildren(h("div", { class: "invite-ready", role: "status" },
          h("p", {}, h("b", {}, t("team.link_ready", { email: inv.email, role: t("role." + inv.role) }))), input,
          h("div", { class: "row" }, copy,
            h("a", { class: "btn ghost", href: "https://wa.me/?text=" + encodeURIComponent(msg), target: "_blank", rel: "noopener" }, t("team.share_whatsapp")),
            h("a", { class: "btn ghost", href: `mailto:${inv.email}?subject=${encodeURIComponent(t("team.mail_subject", { org: ME.org.name }))}&body=${encodeURIComponent(msg)}` }, t("team.share_email"))),
          h("p", { class: "tiny muted" }, t("team.link_note"))));
        form.reset(); syncClient();
        const fresh = await api("GET", "/api/invites"); pending.replaceChildren(...pendingRows(fresh));
      });
      const pendingRows = (list) => list.length ? list.map((i) => h("div", { class: "item" },
        h("div", {}, h("b", {}, bdi(i.email)), h("span", { class: "small muted" }, t("role." + i.role), " · ", t("team.expires", { date: fdate(new Date(i.expires_at * 1000).toISOString().slice(0, 10)) }))),
        h("button", { class: "btn ghost small", onclick: async () => { await api("DELETE", `/api/invites/${i.id}`); toast(t("team.cancelled")); render(); } }, t("team.cancel"))))
        : [h("p", { class: "muted small" }, t("team.no_pending"))];
      const pending = h("div", { class: "list", style: "border-top:0" }, pendingRows(invs));
      out.push(h("div", { class: "panel" }, h("h2", {}, t("team.invite")), h("p", { class: "muted small" }, t("team.invite_lead")), form, result));
      out.push(h("div", { class: "panel" }, h("h2", {}, t("team.pending")), pending));
    }
    const rows = ms.map((m) => {
      const me = m.id === ME.user.id;
      let roleCell = h("span", {}, t("role." + m.role));
      let action = null;
      if (admin) {
        const sel = h("select", { class: "in", style: "width:auto", "aria-label": t("app.role"), onchange: async () => {
          try { await api("PUT", `/api/members/${m.id}`, { role: sel.value, client_id: m.client_id }); toast(t("app.saved")); if (me) ME = null; render(); }
          catch (err) { toast(errText(err)); sel.value = m.role; } } },
          [...TEAM_ROLES, ...(m.role === "client" ? ["client"] : [])].map((r) => h("option", { value: r, selected: r === m.role }, t("role." + r))));
        roleCell = sel;
        if (!me) {
          const rm = h("button", { class: "btn ghost small", onclick: async () => {
            if (!rm.dataset.sure) { rm.dataset.sure = "1"; rm.textContent = t("team.remove_sure"); rm.classList.add("danger"); return; }
            try { await api("DELETE", `/api/members/${m.id}`); toast(t("team.removed")); render(); } catch (err) { toast(errText(err)); } } }, t("team.remove"));
          action = rm;
        }
      }
      return h("tr", {}, h("td", {}, h("b", {}, m.name), me ? h("span", { class: "small muted" }, " ", t("team.you")) : null),
        h("td", {}, bdi(m.email)), h("td", {}, roleCell), admin ? h("td", { class: "n" }, action) : null);
    });
    out.push(h("div", { class: "panel" }, h("h2", {}, t("team.people", { n: ms.length })), h("div", { class: "scroll" }, h("table", { class: "t team-t" }, rows))));
    out.push(h("div", { class: "panel" }, h("h2", {}, t("team.roles")), roleGuide(), h("p", { class: "muted small", style: "margin-top:12px" }, t("team.four_eyes"))));
    return out;
  }
  async function invitePage(token) {
    let info;
    try { info = await api("GET", `/api/invite/${encodeURIComponent(token)}`); }
    catch (e) { return authCard(t("team.bad_link_title"), t("team.bad_link"), h("div"), [link("/signin", t("nav.signin"))]); }
    document.title = `${t("team.join", { org: info.org })} · Dirhami`;
    const fields = [field(t("auth.email"), h("input", { class: "in", value: info.email, readonly: true, dir: "ltr" }))];
    if (!info.has_account) fields.push(field(t("auth.name"), h("input", { class: "in", name: "name", required: true, autocomplete: "name" })));
    fields.push(field(t("auth.password"), pwInput({ name: "password", required: true, minlength: info.has_account ? null : 10,
      autocomplete: info.has_account ? "current-password" : "new-password" }), info.has_account ? t("team.use_your_password") : t("auth.password_hint")));
    const form = submitter(h("form", {}, ...fields, h("button", { class: "btn", type: "submit", style: "width:100%;justify-content:center" },
      info.has_account ? t("team.join_signin") : t("team.join_create"))), async (d) => {
      await api("POST", `/api/invite/${encodeURIComponent(token)}/accept`, d); ME = null; E = null; ENGS = null; cur.set(""); go("/app");
    });
    const lead = t("team.invited_by", { name: info.invited_by, org: info.org, role: t("role." + info.role) }) + " " + t("team.does_" + (info.role === "client" ? "client" : info.role));
    return authCard(t("team.join", { org: info.org }), lead, form, [t("team.wrong_person")]);
  }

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
      out.push(h("div", { class: "panel" }, h("h2", {}, t("team.title")), h("p", { class: "muted" }, t("team.lead")),
        h("button", { class: "btn", onclick: () => go("/app/team") }, icon("team"), t("team.open"))));
    }
    if (ME.can.includes("manage_org")) {
      // Which language models answer, tested one by one, with each provider's own reason when one does not.
      const res = h("div", {});
      const b = h("button", { class: "btn ghost", type: "button", onclick: async () => {
        b.disabled = true; res.replaceChildren(h("p", { class: "muted small" }, h("span", { class: "spin" }), " ", t("ai.testing")));
        try {
          const r = await api("POST", "/api/ai/test", {});
          res.replaceChildren(r.providers.length ? h("ul", { class: "checks" }, r.providers.map((x) => h("li", {}, h("span", { class: x.ok ? "y" : "n" }, x.ok ? "✓" : "✗"),
            h("span", {}, h("b", {}, x.name), x.model ? [" · ", bdi(x.model)] : null, " — ", x.ok ? t("ai.test_ok") : bdi(x.error || ""))))) : h("p", { class: "muted" }, t("ai.test_none")));
        } catch (err) { res.replaceChildren(h("p", {}, errText(err))); }
        b.disabled = false;
      } }, icon("sparkle"), " ", t("ai.test"));
      out.push(h("div", { class: "panel" }, h("h2", {}, t("ai.conn_t")), h("p", { class: "muted small" }, t("ai.conn_p")), b, res));
    }
    out.push(h("div", { class: "panel" }, h("h2", {}, t("set.security")), h("p", { class: "muted" }, ME.data_key_external ? t("set.key_external") : t("set.key_local"))));
    return out;
  }
  function trailTable(entries, verify) {
    return [h("p", {}, h("span", { class: "stat " + (verify.ok ? "good" : "bad") }, verify.ok ? t("trail.intact", { n: verify.checked }) : t("trail.broken", { n: verify.at }))),
      h("div", { class: "scroll" }, h("table", { class: "t" }, entries.map((e) => h("tr", {}, h("td", { class: "n small muted" }, `#${e.seq}`), h("td", { class: "small" }, when(e.at)),
        h("td", {}, bdi(e.who || "—")), h("td", {}, t("act." + e.action)), h("td", { class: "small muted" }, e.detail.file ? bdi(e.detail.file) : e.detail.email ? bdi(e.detail.email) : (e.detail.lang || e.detail.format || ""))))))];
  }
  async function trailPage() {
    const r = await api("GET", "/api/audit");
    return [h("div", { class: "section-head" }, h("div", {}, h("h1", {}, t("trail.title")), h("p", {}, t("trail.lead")))), h("div", { class: "panel" }, trailTable(r.entries, r.verify))];
  }

  // ------------------------------------------------------------ engagements and the empty home
  // Real public data: Croydon Council's September payment run, checked against August before paying.
  async function loadCroydon(b) {
    if (b) { b.disabled = true; b.replaceChildren(h("span", { class: "spin" }), t("croydon.loading")); }
    try { const e = await api("POST", `/api/demo/croydon?lang=${LANG}`, {}); ENGS = null; cur.set(e.id); go(`/app/e/${e.id}/findings`); }
    catch (err) { toast(errText(err)); if (b) { b.disabled = false; b.textContent = t("croydon.button"); } }
  }
  function croydonButton(cls) {
    const b = h("button", { class: "btn " + (cls || "teal"), onclick: () => loadCroydon(b) }, t("croydon.button"));
    return b;
  }
  // Someone pressed "See the real Croydon check" before they had an account: open it once they do.
  function croydonIntent() {
    if (store.get("dh_after") !== "croydon" || !ME.can.includes("create_engagement")) return;
    store.set("dh_after", ""); loadCroydon(null);
  }
  function sampleButton(cls) {
    const b = h("button", { class: "btn " + (cls || "teal"), onclick: async () => {
      b.disabled = true; b.replaceChildren(h("span", { class: "spin" }), t("dash.demo_loading"));
      try { const e = await api("POST", `/api/demo?lang=${LANG}`, {}); ENGS = null; cur.set(e.id); go(`/app/e/${e.id}/documents`); } catch (err) { toast(errText(err)); b.disabled = false; b.textContent = t("dash.demo"); }
    } }, t("dash.demo"));
    return b;
  }
  async function emptyHome() {
    const can = ME.can.includes("create_engagement");
    croydonIntent();
    return [welcome(null),
      h("div", { class: "cta-band" }, icon("upload", "big"), h("div", {}, h("h2", {}, t(can ? "home2.start_t" : "home2.wait_t")), h("p", {}, t(can ? "home2.start_p" : "home2.wait_p", { org: ME.org.name }))),
        can ? h("div", { class: "row" }, croydonButton(), h("button", { class: "btn ghost", onclick: newEngagement }, t(ME.org.kind === "firm" ? "dash.new" : "dash.new_close")), sampleButton("ghost")) : null)];
  }
  async function dashboard() {
    croydonIntent();
    const es = await engagementsList(true);
    const can = ME.can.includes("create_engagement");
    const head = h("div", { class: "section-head" }, h("div", {}, h("h1", {}, t(engWord())), h("p", {}, t({ sme: "dash.lead_sme", enterprise: "dash.lead_enterprise" }[ME.org.kind] || "dash.lead"))),
      can ? h("div", { class: "row" }, croydonButton(), sampleButton("ghost"), h("button", { class: "btn ghost", onclick: newEngagement }, t(ME.org.kind === "firm" || ME.org.kind === "company" ? "dash.new" : "dash.new_close"))) : null);
    if (!es.length) return [head, h("div", { class: "panel empty" }, h("h2", {}, t("dash.empty_t")), h("p", {}, t("dash.empty_p")), h("p", { class: "small" }, t("dash.demo_hint")))];
    return [head, h("div", { class: "panel", style: "padding:0 20px" }, h("div", { class: "list", style: "border-top:0" }, es.map((e) =>
      h("div", { class: "item", tabindex: "0", role: "link", onclick: () => go(`/app/e/${e.id}/overview`), onkeydown: (ev) => { if (ev.key === "Enter") go(`/app/e/${e.id}/overview`); } },
        h("div", {}, h("b", {}, bdi(e.client_name)), h("span", { class: "small muted" }, bdi(e.name), " · ", fdate(e.period_start), " – ", fdate(e.period_end))),
        h("div", { class: "row", style: "justify-content:flex-end" },
          h("span", { class: "badge" }, t("dash.docs", { n: e.documents })),
          e.summary && e.summary.findings !== null && e.summary.findings !== undefined ? [h("span", { class: "badge" }, t("dash.findings", { n: e.summary.findings })), e.summary.at_stake ? h("span", { class: "badge teal" }, t("dash.at_stake", { amount: money(e.summary.at_stake) })) : null]
            : h("span", { class: "badge" }, e.summary ? t("dash.partly") : t("dash.not_run")))))))];
  }
  async function newEngagement() {
    const cs = await api("GET", "/api/clients");
    if (!cs.length) { return clientForm(() => newEngagement()); }
    const form = submitter(h("form", {},
      field(t("eng.client"), h("select", { class: "in", name: "client_id", required: true }, cs.map((c) => h("option", { value: c.id }, c.name)))),
      field(t("eng.name"), h("input", { class: "in", name: "name", placeholder: t("eng.name_ph") })),
      h("div", { class: "grid2" }, field(t("eng.period_start"), h("input", { class: "in", type: "date", name: "period_start" })), field(t("eng.period_end"), h("input", { class: "in", type: "date", name: "period_end" }))),
      h("div", { class: "row" }, h("button", { class: "btn", type: "submit" }, t("eng.create")), h("button", { class: "btn ghost", type: "button", onclick: () => m.remove() }, t("app.cancel")))), async (d) => {
      const e = await api("POST", "/api/engagements", d); m.remove(); ENGS = null; cur.set(e.id); go(`/app/e/${e.id}/documents`);
    });
    const m = modal(t("eng.new_title"), form);
  }

  // ------------------------------------------------------------ the engagement workspace
  let E = null; // { id, eng, run, letters }
  const VIEWS = ["overview", "documents", "reconciliation", "findings", "sample", "vat", "analysis", "reports", "letters", "ask", "trail"];
  // The rules answer at once; the AI agents add their part a little later. While they work, look again
  // every few seconds and redraw the page the person is on when they are done.
  let aiWatch = null;
  function watchAi() {
    if (aiWatch || !E || !E.run || !(E.run.ai && E.run.ai.pending)) return;
    const id = E.id, started = Date.now();
    aiWatch = setInterval(async () => {
      if (!E || E.id !== id || Date.now() - started > 180000) { clearInterval(aiWatch); aiWatch = null; return; }
      try {
        const run = await api("GET", `/api/engagements/${id}/run`);
        if (run && !(run.ai && run.ai.pending)) {
          clearInterval(aiWatch); aiWatch = null;
          if (E && E.id === id) {
            E.run = run;
            // Redraw only when it cannot interrupt: no open dialog and no one typing.
            const busy = document.querySelector(".modal-bg") || (document.activeElement && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName));
            if (location.pathname.startsWith(`/app/e/${id}`) && !busy) render();
          }
        }
      } catch (_) { /* try again on the next tick */ }
    }, 3000);
  }
  async function engagementPage(id, view) {
    if (!E || E.id !== id) {
      const [eng, run] = await Promise.all([api("GET", `/api/engagements/${id}`), api("GET", `/api/engagements/${id}/run`)]);
      E = { id, eng, run, letters: null, chat: null };
    }
    watchAi();
    cur.set(id);
    await engagementsList();
    if (view === "letters") view = "reports";
    if (!VIEWS.includes(view)) view = "overview";
    const views = { overview, documents, reconciliation, findings, sample, vat, analysis: analysisView, reports, ask, trail: engTrail };
    let body;
    try { body = await views[view](); } catch (err) { body = h("div", { class: "err" }, errText(err)); }
    const e = E.eng;
    const head = view === "overview" ? null : h("div", { class: "eng-head" },
      h("div", {}, h("h1", {}, t(VIEW_TITLE[view] || "nav2.overview")),
        h("div", { class: "muted small" }, bdi(e.client.name || ""), " · ", bdi(e.name), " · ", fdate(e.period_start), " – ", fdate(e.period_end),
          e.client.name === "Rimal Trading LLC" ? [" · ", h("span", { class: "badge" }, t("demo.badge"))] : null)));
    shell(view === "sample" ? "findings" : view === "trail" ? "audit" : view, t(VIEW_TITLE[view] || "nav2.overview"), head, body);
  }
  const VIEW_TITLE = { overview: "nav2.overview", documents: "nav2.records", reconciliation: "nav2.reconcile", findings: "nav2.audit", sample: "tab.sample",
    vat: "nav2.vat", analysis: "nav2.analysis", reports: "nav2.reports", ask: "nav2.ask", trail: "tab.trail" };

  // The person decides what the agent does. Each task runs only the tools it needs.
  const BASE_TASKS = [["reconcile", "reconcile", "reconciliation"], ["audit", "shield", "findings"], ["vat", "vat", "vat"], ["analyse", "chart", "analysis"]];
  // "Check before paying" appears once there is a supplier payments file.
  const hasPayments = () => !!(E && E.eng && E.eng.documents.some((d) => (d.kinds || []).includes("payments")));
  const TASKS_FOR = () => (hasPayments() ? [["pay", "shield", "findings"], ...BASE_TASKS] : BASE_TASKS);
  // "Seen" marks are kept per viewer, so a badge goes away once the person has looked.
  // A new run or a new item changes the mark, and the badge comes back.
  const SEEN = {};
  const seenGet = (k) => { try { return localStorage.getItem("dh_seen_" + k) || SEEN[k] || ""; } catch (e) { return SEEN[k] || ""; } };
  const seenSet = (k, v) => { SEEN[k] = v; try { localStorage.setItem("dh_seen_" + k, v); } catch (e) { /* private window */ } };
  const findSig = () => (E && E.run ? `${E.run.at}:${E.run.summary.high}` : "");
  // Why there is, or is not, a letter to write, in this exact engagement.
  function letterReason() {
    if (!done("findings")) return { key: "let.why_not_run", task: "audit" };
    const fs = E.run.findings || [];
    if (!fs.length) return { key: "let.why_clean" };
    const n = fs.filter((f) => f.letter).length;
    if (!n) return { key: "let.why_no_need", n: fs.length };
    return { key: "let.why_ready", n };
  }
  function letterReasonBox() {
    const r = letterReason();
    return h("div", { class: "empty" }, h("p", {}, t(r.key, { n: r.n })),
      r.task && ME.can.includes("run_analysis") ? taskButton(r.task, "small") : null,
      r.key === "let.why_ready" ? h("button", { class: "btn teal small", onclick: () => go(`/app/e/${E.id}/findings?filter=letters`) }, t("let.see_suggested")) : null);
  }
  const done = (k) => !!(E && E.run && (E.run.done || ["reconcile", "vat", "analysis", "findings", "sample"]).includes(k));
  const TASK_NEEDS = { reconcile: "reconcile", audit: "findings", vat: "vat", analyse: "analysis", pay: "findings" };
  async function runTask(task, btn, stay) {
    if (btn) { btn.disabled = true; btn.dataset.label = btn.textContent; btn.replaceChildren(h("span", { class: "spin" }), t("task.running")); }
    try {
      E.run = await api("POST", `/api/engagements/${E.id}/run`, { task }); E.justRan = true; ENGS = null;
      const target = { reconcile: "reconciliation", audit: "findings", vat: "vat", analyse: "analysis", all: "overview", pay: "findings" }[task];
      go(`/app/e/${E.id}/${stay ? location.pathname.split("/")[4] || "overview" : target}`);
    } catch (err) { toast(errText(err)); if (btn) { btn.disabled = false; btn.textContent = btn.dataset.label; } }
  }
  function taskButton(task, cls, label) {
    if (!ME.can.includes("run_analysis")) return null;
    const b = h("button", { class: "btn " + (cls || ""), disabled: !E.eng.documents.length, onclick: () => runTask(task, b) },
      label || t((done(TASK_NEEDS[task]) ? "task.again_" : "task.do_") + task));
    return b;
  }
  function taskBar(compact) {
    if (!ME.can.includes("run_analysis")) return null;
    if (!E.eng.documents.length) return h("div", { class: "panel tasks" }, h("h2", {}, t("task.title")), h("p", { class: "muted small" }, t("task.need_docs")),
      link(`/app/e/${E.id}/documents`, [icon("upload"), " ", t("task.upload")], "btn"));
    return h("div", { class: "panel tasks" + (compact ? " compact" : "") },
      h("div", { class: "tasks-head" }, h("div", {}, h("h2", {}, t("task.title")), h("p", { class: "muted small" }, t("task.lead"))),
        taskButton("all", "teal", t("task.do_all"))),
      h("div", { class: "task-grid" }, TASKS_FOR().map(([k, ic, view]) => {
        const ok = done(TASK_NEEDS[k]);
        return h("div", { class: "task" + (ok ? " ok" : "") }, h("span", { class: "task-ic" }, icon(ic)),
          h("div", {}, h("b", {}, t("task.name_" + k)), h("span", { class: "small muted" }, ok ? t("task.done") : t("task.desc_" + k))),
          h("div", { class: "row" }, ok ? link(`/app/e/${E.id}/${view}`, t("task.view"), "btn ghost small") : null, taskButton(k, ok ? "ghost small" : "small")));
      })));
  }
  // A check ran, but the files it needs were not uploaded (a payments-only check has no bank statement,
  // ledger or invoices): say what is missing instead of drawing empty tables.
  function nothingToCheck(what) {
    return [h("div", { class: "panel empty need" }, icon(what === "vat" ? "vat" : "reconcile", "big"), h("h2", {}, t("empty.t_" + what)),
      h("p", { class: "muted" }, t("empty.body_" + what)), link(`/app/e/${E.id}/documents`, t("task.upload"), "btn"))];
  }

  function needTask(task) {
    return [h("div", { class: "panel empty need" }, icon(TASKS_FOR().find((x) => x[0] === task)[1], "big"), h("h2", {}, t("task.need_t_" + task)), h("p", { class: "muted" }, t("task.desc_" + task)),
      E.eng.documents.length ? taskButton(task, "teal") : link(`/app/e/${E.id}/documents`, t("task.upload"), "btn"))];
  }

  const traceText = (s) => (s.summary ? t(s.summary.code, Object.fromEntries(Object.entries(s.summary.params || {}).map(([k, v]) =>
    [k, Array.isArray(v) ? v.map((x) => (x && typeof x === "object" && x.reason ? `${x.n} ${t("why." + x.reason)}` : L["kind." + x] ? t("kind." + x) : x)).join(", ")
      : k === "agents" ? String(v).split(", ").map((x) => (L["agent." + x] ? t("agent." + x) : x)).join(", ")
      : k === "to" && L["agent." + v] ? t("agent." + v) : (v === "yes" || v === "no") ? t("setup." + v).toLowerCase() : k === "amount" && /^-?\d+(\.\d+)?$/.test(String(v)) ? money(v) : v]))) : "");
  function traceList(steps, live) {
    return h("ol", { class: "trace" + (live ? " live" : "") }, steps.map((s, i) => h("li", { style: live ? `animation-delay:${i * 110}ms` : null },
      h("span", { class: "st " + s.status, "aria-hidden": "true" }, s.status === "done" ? "✓" : "!"),
      h("div", {}, s.agent ? h("span", { class: "agent-tag" }, t("agent." + s.agent)) : null,
        s.by ? h("span", { class: "ai-tag", title: t("ai.tag_hint") }, icon("sparkle"), " ", t("ai.tag"), " · ", bdi(s.by)) : null,
        h("b", {}, t("tool." + s.tool)), h("span", { class: "muted small" }, traceText(s))),
      h("span", { class: "ms" }, `${s.ms} ms`))));
  }
  function findingTitle(f) { return f.text ? f.text.title : f.type; }

  function welcome(S) {
    let line;
    if (!S) line = t("home2.line_empty");
    else if (S.findings === null || S.findings === undefined) line = S.exceptions ? t("home2.line_recon", { n: S.exceptions }) : t("home2.line_ready");
    else if (S.high) line = t("home2.line_high", { n: S.high });
    else line = t("home2.line_good");
    const svg = svgEl("svg", { class: "swoosh", viewBox: "0 0 600 160", "aria-hidden": "true" },
      svgEl("defs", {}, svgEl("linearGradient", { id: "sw", x1: "0", x2: "1" }, svgEl("stop", { offset: "0", "stop-color": "#2457f5", "stop-opacity": "0" }), svgEl("stop", { offset: "1", "stop-color": "#3fe0c5" }))),
      svgEl("path", { d: "M10 150 C 200 120, 380 70, 560 30", stroke: "url(#sw)", "stroke-width": "14", fill: "none", "stroke-linecap": "round" }),
      svgEl("path", { d: "M560 6 l6 18 18 6 -18 6 -6 18 -6 -18 -18 -6 18 -6z", fill: "#ffffff" }));
    return h("section", { class: "welcome" }, svg,
      h("div", {}, h("h1", {}, t("home2.welcome"), " ", h("span", {}, firstName()), "!"), h("p", {}, line)),
      h("p", { class: "motto" }, t("home2.motto")));
  }
  function spark(values, color) {
    const v = values.map(Number).filter((x) => !isNaN(x));
    if (v.length < 2) return null;
    const W = 120, H = 36, min = Math.min(...v), max = Math.max(...v), span = max - min || 1;
    const pts = v.map((x, i) => [(i / (v.length - 1)) * W, H - 4 - ((x - min) / span) * (H - 8)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    return svgEl("svg", { class: "spark", viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true", preserveAspectRatio: "none" },
      svgEl("path", { d: d + ` L${W} ${H} L0 ${H}Z`, fill: color, opacity: ".12" }), svgEl("path", { d, stroke: color, "stroke-width": "2", fill: "none", "stroke-linecap": "round" }));
  }
  function kcard(ic, tone, label, value, sub, sp, href) {
    const c = h(href ? "a" : "div", { class: "kcard", href: href || null, "data-link": href ? "" : null }, h("span", { class: "kic " + tone }, icon(ic)),
      h("div", { class: "kbody" }, h("span", { class: "klabel" }, label), h("b", { class: "kval" }, value), sub ? h("span", { class: "ksub" }, sub) : null), sp);
    return c;
  }
  function balanceChart(series) {
    const pts = series.map((p) => ({ d: p.date, v: Number(p.balance) }));
    if (pts.length < 2) return h("p", { class: "muted small" }, t("home2.no_balance"));
    const W = 720, H = 260, L0 = 64, R0 = 16, T0 = 16, B0 = 36;
    const rtl = LANG === "ar";
    let min = Math.min(...pts.map((p) => p.v)), max = Math.max(...pts.map((p) => p.v));
    const step = Math.pow(10, Math.floor(Math.log10(Math.max(1, max - min || max)))) ;
    min = Math.floor(min / step) * step; max = Math.ceil(max / step) * step; if (max === min) max = min + step;
    const xs = (i) => { const x = L0 + (i / (pts.length - 1)) * (W - L0 - R0); return rtl ? W - x + L0 - R0 : x; };
    const ys = (v) => T0 + (1 - (v - min) / (max - min)) * (H - T0 - B0);
    const g = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "linechart", role: "img", "aria-label": t("home2.chart_t"), direction: "ltr" });
    g.append(svgEl("defs", {}, svgEl("linearGradient", { id: "fillb", x1: "0", y1: "0", x2: "0", y2: "1" }, svgEl("stop", { offset: "0", "stop-color": "#2457f5", "stop-opacity": ".22" }), svgEl("stop", { offset: "1", "stop-color": "#2457f5", "stop-opacity": "0" }))));
    for (let k = 0; k <= 4; k++) {
      const v = min + ((max - min) * k) / 4, y = ys(v);
      g.append(svgEl("line", { x1: L0, x2: W - R0, y1: y, y2: y, stroke: "#e2e7f1" }));
      g.append(svgEl("text", { x: rtl ? W - 8 : 8, y: y + 4, "font-size": 11, fill: "#5a6687", "text-anchor": rtl ? "end" : "start" }, (v >= 1000 ? Math.round(v / 1000) + (LANG === "ar" ? " ألف" : "k") : Math.round(v))));
    }
    const d = pts.map((p, i) => (i ? "L" : "M") + xs(i).toFixed(1) + " " + ys(p.v).toFixed(1)).join(" ");
    g.append(svgEl("path", { d: d + ` L${xs(pts.length - 1)} ${H - B0} L${xs(0)} ${H - B0}Z`, fill: "url(#fillb)" }));
    g.append(svgEl("path", { d, stroke: "#2457f5", "stroke-width": "2.5", fill: "none", "stroke-linejoin": "round" }));
    const ticks = [0, Math.floor((pts.length - 1) / 3), Math.floor((2 * (pts.length - 1)) / 3), pts.length - 1];
    const lastI = pts.length - 1;
    [...new Set(ticks)].forEach((i) => g.append(svgEl("text", { x: xs(i), y: H - 12, "font-size": 11, fill: "#5a6687",
      "text-anchor": i === 0 ? (rtl ? "end" : "start") : i === lastI ? (rtl ? "start" : "end") : "middle" }, fdate(pts[i].d).split(" ").slice(0, 2).join(" "))));
    const dot = svgEl("circle", { r: 5, fill: "#fff", stroke: "#2457f5", "stroke-width": 2.5, cx: xs(pts.length - 1), cy: ys(pts[pts.length - 1].v) });
    const vline = svgEl("line", { stroke: "#8a94ad", "stroke-dasharray": "3 3", y1: T0, y2: H - B0, x1: xs(pts.length - 1), x2: xs(pts.length - 1) });
    g.append(vline, dot);
    const tip = h("div", { class: "tip" }, h("b", {}, bdi(money(pts[pts.length - 1].v))), h("span", {}, fdate(pts[pts.length - 1].d)));
    const wrap = h("div", { class: "chart-wrap" }, g, tip);
    const place = (i) => {
      const x = xs(i), y = ys(pts[i].v);
      dot.setAttribute("cx", x); dot.setAttribute("cy", y); vline.setAttribute("x1", x); vline.setAttribute("x2", x);
      tip.replaceChildren(h("b", {}, bdi(money(pts[i].v))), h("span", {}, fdate(pts[i].d)));
      const pct = (x / W) * 100;
      tip.style.cssText = `left:${Math.min(86, Math.max(14, pct))}%;top:${(y / H) * 100}%`;
    };
    const pick = (clientX) => { const r = g.getBoundingClientRect(); let fx = ((clientX - r.left) / r.width) * W; let best = 0, bd = 1e9; pts.forEach((_, i) => { const dd = Math.abs(xs(i) - fx); if (dd < bd) { bd = dd; best = i; } }); place(best); };
    g.addEventListener("pointermove", (e) => pick(e.clientX));
    setTimeout(() => place(pts.length - 1), 0);
    return wrap;
  }
  const ACT_ICON = { engagement_created: ["folder", "info"], agent_asked: ["ask", "violet"], task_reconcile: ["reconcile", "good"], task_vat: ["vat", "info"], task_audit: ["shield", "violet"], task_analyse: ["chart", "info"], task_all: ["sparkle", "good"],
    analysis_run: ["sparkle", "good"], document_uploaded: ["upload", "info"], letter_drafted: ["mail", "violet"], letter_approved: ["check", "good"], report_exported: ["reports", "violet"] };
  async function recentActivity() {
    let r;
    try { r = await api("GET", `/api/engagements/${E.id}/audit`); } catch { return null; }
    const items = r.entries.slice(0, 5);
    return h("div", { class: "panel activity" }, h("div", { class: "panel-head" }, h("h2", {}, icon("clock"), t("home2.activity")),
        ME.can.includes("view_audit_log") ? link(`/app/e/${E.id}/trail`, [t("home2.view_all"), " ", h("span", { class: "flip" }, "→")], "small") : null),
      items.length ? h("ul", {}, items.map((x) => {
        const [ic, tone] = ACT_ICON[x.action] || ["info", "info"];
        return h("li", {}, h("span", { class: "kic sm " + tone }, icon(ic)), h("div", {}, h("b", {}, t("act." + x.action)),
          h("span", { class: "small muted" }, x.detail.file ? [bdi(x.detail.file), " · "] : null, when(x.at))));
      })) : h("p", { class: "muted small" }, t("home2.no_activity")));
  }

  function num(n) { return Number(n || 0).toLocaleString(LANG === "ar" ? "ar-AE" : LANG); }

  function aiPending() {
    return h("div", { class: "panel ai-brief pending", role: "status" }, h("div", { class: "ai-head" }, h("span", { class: "spin" }), h("h2", {}, t("ai.pending_t"))),
      h("p", { class: "small muted" }, t("ai.pending_body")));
  }

  async function overview() {
    const R = E.run, S = R ? R.summary : null;
    const live = E.justRan; E.justRan = false;
    if (R) await ensureTexts();
    const series = (S && S.balance_series) || [];
    const bal = S && S.bank_closing;
    const recon = S && S.bank_matched !== null && S.bank_matched !== undefined && S.bank_lines ? Math.round((S.bank_matched / S.bank_lines) * 100) : null;
    const letters = E.letters || (E.letters = await api("GET", `/api/engagements/${E.id}/letters`).catch(() => []));
    const cards = h("div", { class: "kgrid" },
      kcard("wallet", "blue", t("home2.k_balance"), bal ? bdi(money(bal)) : "—", bal && series.length ? t("home2.k_balance_sub", { date: fdate(series[series.length - 1].date) }) : t("home2.k_balance_none"),
        null, `/app/e/${E.id}/analysis`),
      kcard("check", "teal", t("home2.k_recon"), recon === null ? "—" : `${recon}%`,
        recon === null ? t("home2.k_recon_none") : t("home2.k_recon_sub", { m: S.bank_matched, n: S.bank_lines }), null, `/app/e/${E.id}/reconciliation`),
      kcard("shield", "violet", t("home2.k_issues"), S && S.findings !== null && S.findings !== undefined ? S.findings : "—",
        S && S.findings !== null && S.findings !== undefined ? t("home2.k_issues_sub", { n: S.high, amount: money(S.at_stake) }) : t("home2.k_issues_none"), null, `/app/e/${E.id}/findings`),
      kcard("reports", "green", t("home2.k_reports"), String((S && S.findings !== null && S.findings !== undefined ? 3 : 0) + letters.length),
        t("home2.k_reports_sub", { n: letters.length }), null, `/app/e/${E.id}/reports`));
    // A payment-run check has no bank statement: show what it checked instead of empty bank boxes.
    const payOnly = !!(S && !S.bank_lines && S.to_pay);
    const held = payOnly ? (R.findings || []).filter((f) => f.type === "hold_payment_already_paid") : [];
    const heldAmount = held.reduce((a, f) => a + Number(f.amount_aed || 0), 0).toFixed(2);
    const others = payOnly ? (S.findings || 0) - held.length : 0;
    const payCards = payOnly ? h("div", { class: "kgrid" },
      kcard("reports", "blue", t("home2.k_topay"), num(S.to_pay), t("home2.k_topay_sub", { n: num(S.paid_before) }), null, `/app/e/${E.id}/records`),
      kcard("check", "teal", t("home2.k_cleared"), num(S.cleared), t("home2.k_cleared_sub"), null, `/app/e/${E.id}/findings`),
      kcard("shield", "violet", t("home2.k_held"), held.length, t(others ? "home2.k_held_sub_more" : "home2.k_held_sub", { amount: money(heldAmount), n: others }), null, `/app/e/${E.id}/findings`),
      kcard("reports", "green", t("home2.k_reports"), String(3 + letters.length), t("home2.k_reports_sub", { n: letters.length }), null, `/app/e/${E.id}/reports`)) : null;
    const payPanel = payOnly ? h("div", { class: "panel chart-panel" }, h("div", { class: "panel-head" }, h("h2", {}, icon("shield"), t("home2.pay_t")),
      h("span", { class: "chip" }, fdate(E.eng.period_start), " – ", fdate(E.eng.period_end))),
      h("p", {}, t(others ? "home2.pay_body_more" : "home2.pay_body", { pay: num(S.to_pay), paid: num(S.paid_before), held: held.length, more: others, cleared: num(S.cleared) })),
      h("p", { class: "small muted" }, t("home2.pay_note"))) : null;
    const chart = h("div", { class: "panel chart-panel" }, h("div", { class: "panel-head" }, h("h2", {}, icon("chart"), t("home2.chart_t")),
      h("span", { class: "chip" }, fdate(E.eng.period_start), " – ", fdate(E.eng.period_end))), balanceChart(series));
    const act = await recentActivity();
    const brief = R && R.briefing ? h("div", { class: "panel ai-brief" }, h("div", { class: "ai-head" }, icon("sparkle"), h("h2", {}, t("ai.briefing_t"))),
      h("p", {}, bdi(R.briefing.text)), h("p", { class: "tiny muted" }, t("ai.briefing_note", { by: R.briefing.by }))) : null;
    const out = [welcome(S)];
    if (brief) out.push(brief);
    else if (R && R.ai && R.ai.pending) out.push(aiPending());
    out.push(payOnly ? payCards : cards, h("div", { class: "dash-cols" }, payOnly ? payPanel : chart, act), taskBar());
    if (R) {
      out.push(nextSteps(R));
      out.push(h("div", { class: "cols" },
        h("div", {}, h("div", { class: "panel" }, h("h2", {}, t("ov.trace_title")), h("p", { class: "small muted" }, t("ov.last_run", { when: when(R.at) }), R.task ? [" · ", t("task.name_" + R.task)] : null), traceList(R.trace, live)),
          R.findings.length ? h("div", { class: "panel" }, h("h2", {}, t("ov.top_title")), h("div", { class: "flist", style: "border:0" }, R.findings.slice(0, 5).map((f) => findingRow(f, null))),
            h("p", { style: "margin:12px 0 0" }, link(`/app/e/${E.id}/findings`, [t("ov.see_all"), " ", h("span", { class: "flip" }, "→")]))) : null),
        h("div", {}, h("div", { class: "panel" }, h("h2", {}, t("ov.checks_title")),
          h("p", { class: S.checks_passed ? "ok" : "err" }, S.checks_passed ? t("ov.checks_ok") : t("ov.checks_bad")),
          h("ul", { class: "checks" }, R.checks.map((c) => h("li", {}, h("span", { class: c.ok ? "y" : "n" }, c.ok ? "✓" : "✗"), t(c.code))))))));
    }
    out.push(h("div", { class: "cta-band" }, icon("upload", "big"), h("div", {}, h("h2", {}, t("home2.cta_t")), h("p", {}, t("home2.cta_p"))),
      link(`/app/e/${E.id}/documents`, [t("home2.cta_btn"), " ", h("span", { class: "flip" }, "→")], "btn")));
    return out;
  }

  function actionText(a) {
    if (a.type === "fix_checks") return t("next.fix_checks", { n: a.n });
    if (a.type === "request_document") return t("next.request_document", { kind: t("kind." + a.kind) });
    if (a.type === "review_high") return t("next.review_high", { n: a.n });
    if (a.type === "review_vat") return t("next.review_vat", { n: a.n });
    if (a.type === "draft_letter") return t("next.draft_letter", { letter: t("letter." + a.letter), party: a.party || t("agent.the_provider"), amount: money(a.amount) });
    if (a.type === "run_task") return t("next.run_" + a.task);
    return "";
  }
  async function doAction(a, btn) {
    if (a.type === "request_document") return go(`/app/e/${E.id}/documents`);
    if (a.type === "review_high") return go(`/app/e/${E.id}/findings?filter=high`);
    if (a.type === "review_vat") return go(`/app/e/${E.id}/vat`);
    if (a.type === "run_task") return runTask(a.task, btn);
    if (a.type === "draft_letter") {
      if (btn) btn.disabled = true;
      try { const L2 = await api("POST", `/api/engagements/${E.id}/letters`, { finding: a.finding, lang: LANG }); E.letters = null; go(`/app/e/${E.id}/letters?l=${L2.id}`); }
      catch (err) { toast(errText(err)); if (btn) btn.disabled = false; }
    }
  }
  function nextSteps(R) {
    if (!R.actions || !R.actions.length) return null;
    const label = { request_document: "next.upload", review_high: "next.review", review_vat: "next.open", draft_letter: "next.draft", run_task: "next.run" };
    const allowed = (a) => (a.type === "draft_letter" ? ME.can.includes("draft_letters") : a.type === "run_task" ? ME.can.includes("run_analysis") : a.type === "request_document" ? ME.can.includes("upload") : true);
    return h("div", { class: "panel next" }, h("h2", {}, icon("sparkle", "spark-ink"), t("next.title")), h("p", { class: "small muted" }, t("next.lead")),
      h("ul", {}, R.actions.map((a) => {
        const b = label[a.type] && allowed(a) ? h("button", { class: "btn ghost small", onclick: () => doAction(a, b) }, t(label[a.type])) : null;
        return h("li", {}, h("span", {}, actionText(a)), b);
      })));
  }

  // ------------------------------------------------------------ the floating agent
  // A small robot in the corner, always ready. Tap it and it greets you, says what it knows about
  // the current records, and offers to reconcile, audit, check VAT or answer a question.
  function robotSvg(cls) {
    // Solid colours only (no gradients to look up), so every browser draws the face the same way.
    // The eyes are always open and lit; a lid passes over them now and then, which is the blink.
    return svgEl("svg", { viewBox: "0 0 120 120", class: "robot " + (cls || ""), "aria-hidden": "true" },
      svgEl("line", { x1: 60, y1: 24, x2: 60, y2: 11, stroke: "#8fa2cc", "stroke-width": 3, "stroke-linecap": "round" }),
      svgEl("path", { class: "rb-spark", d: "M60 1 l2.6 6.4 6.4 2.6 -6.4 2.6 -2.6 6.4 -2.6 -6.4 -6.4 -2.6 6.4 -2.6z", fill: "#3fe0c5" }),
      svgEl("rect", { x: 11, y: 50, width: 14, height: 30, rx: 7, fill: "#2457f5" }),
      svgEl("rect", { x: 95, y: 50, width: 14, height: 30, rx: 7, fill: "#2457f5" }),
      svgEl("rect", { x: 20, y: 24, width: 80, height: 76, rx: 36, fill: "#ffffff", stroke: "#aebbd9", "stroke-width": 2 }),
      svgEl("rect", { x: 31, y: 41, width: 58, height: 42, rx: 20, fill: "#0b2266" }),
      svgEl("path", { d: "M38 48 q10 -5 22 -4", stroke: "#ffffff", "stroke-opacity": ".4", "stroke-width": 3, fill: "none", "stroke-linecap": "round" }),
      svgEl("rect", { x: 40, y: 50, width: 17, height: 23, rx: 8.5, fill: "#3fe0c5", opacity: ".28" }),
      svgEl("rect", { x: 63, y: 50, width: 17, height: 23, rx: 8.5, fill: "#3fe0c5", opacity: ".28" }),
      svgEl("rect", { x: 43, y: 53, width: 11, height: 17, rx: 5.5, fill: "#5ff0d6" }),
      svgEl("rect", { x: 66, y: 53, width: 11, height: 17, rx: 5.5, fill: "#5ff0d6" }),
      svgEl("rect", { x: 45, y: 55, width: 4, height: 5, rx: 2, fill: "#ffffff", opacity: ".85" }),
      svgEl("rect", { x: 68, y: 55, width: 4, height: 5, rx: 2, fill: "#ffffff", opacity: ".85" }),
      svgEl("rect", { class: "rb-lid", x: 40, y: 50, width: 17, height: 23, rx: 8.5, fill: "#0b2266" }),
      svgEl("rect", { class: "rb-lid", x: 63, y: 50, width: 17, height: 23, rx: 8.5, fill: "#0b2266" }),
      svgEl("ellipse", { cx: 60, cy: 110, rx: 22, ry: 5, fill: "#0b2266", opacity: ".16" }));
  }
  const BOT = { el: null, open: false, msgs: [], key: "" };
  function agentSync() {
    const p = location.pathname;
    const hide = /^\/(signin|register)$/.test(p) || p.startsWith("/invite/") || p.startsWith("/app/setup") || /\/ask$/.test(p);
    if (!BOT.el) {
      BOT.btn = h("button", { class: "bot-btn", type: "button", "aria-expanded": "false", onclick: () => toggleBot() }, h("span", { class: "bot-ring" }), robotSvg());
      BOT.nudge = h("div", { class: "bot-nudge", hidden: true }, "");
      BOT.panel = h("div", { class: "bot-panel", role: "dialog", "aria-modal": "false", hidden: true });
      BOT.el = h("div", { class: "bot" }, BOT.panel, BOT.nudge, BOT.btn);
      document.body.append(BOT.el);
      document.addEventListener("keydown", (e) => { if (e.key === "Escape" && BOT.open) toggleBot(false); });
    }
    BOT.el.hidden = hide;
    BOT.el.classList.toggle("in-app", p.startsWith("/app"));
    BOT.btn.setAttribute("aria-label", t("bot.open"));
    const key = (E && E.id) + "|" + LANG + "|" + (ME ? "in" : "out");
    if (key !== BOT.key) { BOT.key = key; BOT.msgs = []; if (BOT.open) drawBot(); }
    if (!hide && !BOT.open && !store.get("dh_bot_seen")) {
      BOT.nudge.textContent = t("bot.nudge"); BOT.nudge.hidden = false;
      store.set("dh_bot_seen", "1"); // say hello once, not on every page
      clearTimeout(BOT.nt); BOT.nt = setTimeout(() => { BOT.nudge.hidden = true; }, 6000);
    }
  }
  function toggleBot(force) {
    BOT.open = force === undefined ? !BOT.open : force;
    BOT.panel.hidden = !BOT.open; BOT.nudge.hidden = true;
    BOT.btn.setAttribute("aria-expanded", String(BOT.open));
    BOT.el.classList.toggle("open", BOT.open);
    store.set("dh_bot_seen", "1");
    if (BOT.open) drawBot();
  }
  function botGreeting() {
    if (!ME) return [t("bot.hi_public")];
    const lines = [t("bot.hi", { name: firstName(), org: ME.org.name })];
    const inEng = E && location.pathname.startsWith("/app/e/");
    if (!inEng) lines.push(t(ENGS && ENGS.length ? "bot.ctx_pick" : "bot.ctx_none"));
    else if (!E.eng.documents.length) lines.push(t("bot.ctx_nodocs", { client: E.eng.client.name }));
    else if (!E.run) lines.push(t("bot.ctx_ready", { client: E.eng.client.name }));
    else if (E.run.summary.findings !== null && E.run.summary.findings !== undefined) lines.push(t("bot.ctx_found", { client: E.eng.client.name, n: E.run.summary.findings, high: E.run.summary.high }));
    else lines.push(t("bot.ctx_partial", { client: E.eng.client.name }));
    return lines;
  }
  function botChips() {
    const chip = (label, fn) => h("button", { type: "button", class: "bot-chip", onclick: fn }, label);
    if (!ME) return [chip(t("bot.c_demo"), () => { toggleBot(false); demoModal(); }), chip(t("bot.c_try"), () => { toggleBot(false); go("/register"); }),
      chip(t("bot.c_how"), () => { toggleBot(false); go("/how-it-works"); }), chip(t("nav.about"), () => { toggleBot(false); go("/about"); }),
      chip(t("nav.security"), () => { toggleBot(false); go("/security"); }), chip(t("nav.privacy"), () => { toggleBot(false); go("/privacy"); }),
      chip(t("nav.signin"), () => { toggleBot(false); go("/signin"); })];
    const inEng = E && location.pathname.startsWith("/app/e/");
    if (!inEng) {
      const out = [];
      if (ENGS && ENGS.length) out.push(chip(t("bot.c_open", { name: ENGS[0].client_name }), () => { toggleBot(false); go(`/app/e/${ENGS[0].id}/overview`); }));
      if (ME.can.includes("create_engagement")) out.push(chip(t("bot.c_new"), () => { toggleBot(false); newEngagement(); }), chip(t("bot.c_sample"), async () => {
        toggleBot(false); try { const e = await api("POST", `/api/demo?lang=${LANG}`, {}); ENGS = null; cur.set(e.id); go(`/app/e/${e.id}/documents`); } catch (err) { toast(errText(err)); }
      }));
      return out;
    }
    if (!E.eng.documents.length) return [chip(t("task.upload"), () => { toggleBot(false); go(`/app/e/${E.id}/documents`); })];
    const out = [];
    if (ME.can.includes("run_analysis")) {
      [["reconcile", "reconcile"], ["audit", "findings"], ["vat", "vat"]].forEach(([task, need]) => {
        if (!done(need)) out.push(chip(t("task.do_" + task), () => { toggleBot(false); runTask(task); }));
      });
    }
    if (done("reconcile")) out.push(chip(t("bot.q_discrepancies"), () => botAsk(t("bot.q_discrepancies"))));
    if (done("findings")) out.push(chip(t("bot.q_summary"), () => botAsk(t("bot.q_summary"))), chip(t("bot.q_owe"), () => botAsk(t("bot.q_owe"))));
    if (done("findings") && ME.can.includes("draft_letters")) out.push(chip(t("bot.q_letter"), () => botAsk(t("bot.q_letter"))));
    return out;
  }
  function drawBot() {
    const head = h("div", { class: "bot-head" }, robotSvg("mini"), h("div", {}, h("b", {}, t("bot.title")), h("span", {}, ME && ME.model ? t("app.model_on") : t("bot.ready"))),
      h("button", { class: "icon-btn", type: "button", "aria-label": t("bot.close"), onclick: () => toggleBot(false) }, icon("close")));
    const log = h("div", { class: "bot-log", "aria-live": "polite" },
      botGreeting().map((x) => h("div", { class: "bot-msg", dir: "auto" }, x)),
      BOT.msgs.map((m) => h("div", { class: "bot-msg " + (m.me ? "me" : ""), dir: "auto" }, m.text,
        m.task && ME.can.includes("run_analysis") ? h("button", { class: "btn teal small", type: "button", onclick: () => { toggleBot(false); runTask(m.task); } }, t("task.do_" + m.task)) : null,
        m.more ? link(`/app/e/${E.id}/ask`, [t("bot.open_ask"), " ", h("span", { class: "flip" }, "→")], "small") : null)));
    const chips = h("div", { class: "bot-chips" }, botChips());
    let form = null;
    if (ME && E && location.pathname.startsWith("/app/e/") && E.eng.documents.length) {
      const input = h("input", { class: "in", placeholder: t("bot.ask_ph"), "aria-label": t("bot.ask_ph"), maxlength: 500 });
      form = h("form", { class: "bot-form", onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (q) botAsk(q); } }, input,
        h("button", { class: "btn small", type: "submit" }, t("ask.send")));
    }
    BOT.panel.setAttribute("aria-label", t("bot.title"));
    BOT.panel.replaceChildren(head, log, chips, form || "");
    log.scrollTop = log.scrollHeight;
  }
  async function botAsk(q) {
    BOT.msgs.push({ me: true, text: q }, { text: t("bot.thinking"), wait: true });
    drawBot();
    try {
      const r = await api("POST", `/api/engagements/${E.id}/ask`, { question: q, lang: LANG });
      const task = (r.actions || []).find((a) => a.type === "run_task");
      BOT.msgs[BOT.msgs.length - 1] = { text: r.text, task: task && task.task, more: true };
      E.chat = null;
    } catch (err) { BOT.msgs[BOT.msgs.length - 1] = { text: errText(err) }; }
    drawBot();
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
        try {
          const r = await api("POST", "/api/setup", body); ME = null; SETUP.step = 1; SETUP.kind = null; SETUP.data = {};
          // They came from "See the real Croydon check": open it now instead of the empty workspace.
          if (store.get("dh_after") === "croydon") { store.set("dh_after", ""); fin.replaceChildren(h("span", { class: "spin" }), t("croydon.loading")); return loadCroydon(null); }
          go(r.next, true);
        }
        catch (err) { errBox.textContent = errText(err); errBox.hidden = false; fin.disabled = false; }
      } }, t("setup.finish"));
      card.append(stepLbl, h("h1", {}, t("setup.goals_t")), h("p", { class: "muted" }, t("setup.goals_hint")), errBox, goals,
        h("p", { class: "will" }, t("setup.will_" + k)), nav(() => { d.goals = [...goals.querySelectorAll("input:checked")].map((i) => i.value); S.step = 2; setupPage(); }, fin));
    }
    root.replaceChildren(topNav(null), h("main", { id: "main", class: "auth" }, card));
    card.querySelector("input, button.kind")?.focus({ preventScroll: true });
  }

  // Finding words are built here from the same templates the server uses.
  async function ensureTexts() { ensureTextsSync(); }
  function ensureTextsSync() {
    if (!E || !E.run) return;
    for (const f of E.run.findings) if (!f.text || f.text.lang !== LANG) f.text = { ...findingText(f), lang: LANG };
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
    p.paid_dates = joinL((x.paid_dates || []).map(fdate));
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
    if (!done("findings")) return needTask("audit");
    await ensureTexts();
    const fs = E.run.findings;
    seenSet("find:" + E.id, findSig()); // the person is looking at the findings now
    const filter = params().get("filter") || "all";
    const pass = { all: () => true, open: (f) => f.status === "open" || f.status === "investigating", high: (f) => f.severity === "high",
      vat: (f) => f.type.startsWith("vat_"), letters: (f) => !!f.letter }[filter] || (() => true);
    const shown = fs.filter(pass);
    const sel = params().get("f") || (shown[0] && shown[0].id);
    const f = fs.find((x) => x.id === sel);
    const filters = h("div", { class: "filters", role: "group" }, ["all", "open", "high", "vat", "letters"].map((k) =>
      h("button", { "aria-pressed": String(k === filter), onclick: () => go(`/app/e/${E.id}/findings?filter=${k}`) }, t("fd.filter_" + k))));
    return [auditTabs("findings"), filters, h("div", { class: "fsplit" },
      h("div", { class: "flist" }, shown.length ? shown.map((x) => findingRow(x, sel, () => go(`/app/e/${E.id}/findings?filter=${filter}&f=${x.id}`))) : (filter === "letters" ? letterReasonBox() : h("p", { class: "empty" }, t("fd.empty")))),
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
      h("div", { class: "row", style: "justify-content:space-between" }, h("span", {}, h("span", { class: "sev " + f.severity }, t("sev." + f.severity)), f.verdict ? [" ", h("span", { class: "badge teal" }, t("verdict." + f.verdict))] : null), h("span", { class: "small muted" }, t("fd.risk", { n: f.risk }))),
      f.verified_by ? h("p", { class: "small muted" }, t("fd.verified")) : null,
      h("h2", { style: "margin-top:10px" }, bdi(f.text.title)),
      Number(f.amount_aed) ? h("div", { class: "bigamt" }, bdi(money(f.amount_aed))) : null,
      h("h3", {}, t("fd.why")), h("p", {}, f.text.why),
      f.ai_review ? h("div", { class: "ai-box " + f.ai_review.opinion, role: "note" },
        h("div", { class: "ai-head" }, icon("sparkle"), h("b", {}, t("ai.second_opinion")), h("span", { class: "badge " + (f.ai_review.opinion === "agree" ? "teal" : "") }, t("ai." + f.ai_review.opinion))),
        h("p", {}, bdi(f.ai_review.reason)),
        h("p", { class: "tiny muted" }, t("ai.review_note", { by: f.ai_review.by }))) : null,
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
    return [drop, docs.length ? taskBar(true) : null, h("div", { class: "panel", style: "margin-top:18px" }, docs.length ? docs.map((d) => h("div", { class: "doc" },
      h("div", {}, h("div", { class: "name" }, bdi(d.filename)),
        h("div", { class: "row", style: "margin-top:6px;gap:6px" }, d.parts.map((p) => h("span", { class: "badge " + (p.kind === "unknown" ? "" : "teal") },
          `${t("kind." + p.kind)} · ${t("doc.rows", { n: p.rows })} · ${t("doc.confidence", { n: Math.round(p.confidence * 100) })}`))),
        h("div", { class: "why" }, d.parts.map((p) => p.why.length ? `${t("doc.because")}: ${p.why.join(", ")}` : "").filter(Boolean).join(" · ")),
        d.parts[0] && d.parts[0].columns.length ? h("details", { class: "why" }, h("summary", {}, t("doc.columns")),
          h("div", {}, d.parts[0].columns.map((c, i) => `${c} → ${d.parts[0].mapped[i] || "—"}`).join(" · "))) : null),
      (d.kinds || []).includes("payments") ? h("label", { class: "topay" + (d.to_pay ? " on" : "") }, h("input", { type: "checkbox", checked: !!d.to_pay, disabled: !can, onchange: async (ev) => {
        try { await api("PUT", `/api/engagements/${E.id}/documents/${d.id}`, { to_pay: ev.target.checked }); E.eng = await api("GET", `/api/engagements/${E.id}`); render(); }
        catch (err) { toast(errText(err)); ev.target.checked = !ev.target.checked; }
      } }), h("span", {}, h("b", {}, t("doc.to_pay")), " ", h("span", { class: "muted small" }, t("doc.to_pay_hint")))) : null,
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
    if (!done("reconcile")) return needTask("reconcile");
    const R = E.run.recon || {};
    if (!R.bank_vs_ledger && !(R.receivables || []).length && !(R.payables || []).length && !R.provider && !(R.documents || []).length) return nothingToCheck("recon");
    const ix = await records();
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
    if ((R.receivables || []).length) out.push(invTable(t("rec.receivables"), R.receivables));
    if ((R.payables || []).length) out.push(invTable(t("rec.payables"), R.payables));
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
    if (!done("vat")) return needTask("vat");
    const V = E.run.vat || {}, r = V.return || {};
    if (!r["12"] || !(V.lines || []).length) return nothingToCheck("vat");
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
    if (!done("analysis")) return needTask("analyse");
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
  function auditTabs(on) {
    return h("div", { class: "subtabs" }, link(`/app/e/${E.id}/findings`, t("fd.title_short"), on === "findings" ? "on" : null),
      link(`/app/e/${E.id}/sample`, t("tab.sample"), on === "sample" ? "on" : null), taskButton("audit", "ghost small"));
  }
  async function sample() {
    if (!done("sample")) return needTask("audit");
    const S = E.run.sample;
    return [auditTabs("sample"), h("div", { class: "panel" }, h("h2", {}, t("smp.title")), h("p", { class: "muted" }, t("smp.lead")),
      h("p", {}, h("b", {}, t("smp.summary", { n: S.sample_size, population: S.population, coverage: S.coverage }))),
      h("div", { class: "scroll" }, h("table", { class: "t" }, h("tr", {}, h("th", {}, t("rec.col_date")), h("th", {}, t("rec.col_ref")), h("th", {}, t("rec.col_desc")), h("th", { class: "n" }, t("fd.amount")),
        h("th", { class: "n" }, t("smp.score")), h("th", {}, t("smp.why"))),
        S.items.map((i) => h("tr", {}, h("td", {}, fdate(i.date)), h("td", {}, bdi(i.reference)), h("td", {}, bdi(i.description)), amt(i.amount), h("td", { class: "n" }, i.score),
          h("td", { class: "small" }, i.why.map((w) => t("why." + w.code)).join(" · ")))))))];
  }

  // ------------------------------------------------------------ letters
  async function reports() {
    if (params().get("l")) return letters();
    const audited = done("findings");
    const exp = ME.can.includes("export") ? h("div", { class: "panel" }, h("h2", {}, t("ov.exports")),
      audited ? h("div", { class: "export-grid" },
        h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/report.pdf?lang=${LANG}` }, icon("reports"), t("ov.report_pdf")),
        h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/report.html?lang=${LANG}`, target: "_blank", rel: "noopener" }, icon("docs"), t("ov.report_view")),
        h("a", { class: "btn ghost", href: `/api/engagements/${E.id}/workpapers.xlsx?lang=${LANG}` }, icon("chart"), t("ov.workpapers")))
        : [h("p", { class: "muted small" }, t("rep2.need_audit")), taskButton("audit", "small")]) : null;
    return [exp, ...(await letters())];
  }
  async function letters() {
    if (!E.letters) E.letters = await api("GET", `/api/engagements/${E.id}/letters`);
    const lid = params().get("l");
    if (lid) return letterEditor(await api("GET", `/api/engagements/${E.id}/letters/${lid}`));
    const ls = E.letters;
    return [h("div", { class: "section-head" }, h("div", {}, h("h1", { style: "font-size:22px" }, t("let.title")), h("p", {}, t("let.lead")))),
      h("div", { class: "panel" }, ls.length ? h("div", { class: "list", style: "border-top:0" }, ls.map((l) => h("div", { class: "item", onclick: () => go(`/app/e/${E.id}/letters?l=${l.id}`) },
        h("div", { lang: l.lang, dir: l.dir }, h("b", {}, bdi(l.subject)), h("span", { class: "small muted" }, bdi(l.recipient[0]), " · ", LANGS[l.lang])),
        h("span", { class: "stat " + (l.status === "draft" ? "warn" : "good") }, t("let." + l.status))))) : letterReasonBox())];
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
    return [h("p", {}, link(`/app/e/${E.id}/reports`, [h("span", { class: "flip" }, "←"), " ", t("nav2.reports")])), gaps, h("div", { class: "letter-edit" }, paper, actions)];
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
        m.actions && m.actions.some((a) => a.type === "run_task") && ME.can.includes("run_analysis") ? h("div", { class: "acts" },
        m.actions.filter((a) => a.type === "run_task").map((a) => { const b = h("button", { class: "btn teal small", onclick: () => runTask(a.task, b, true) }, t("task.do_" + a.task)); return b; })) : null,
      acts.filter(Boolean).length ? h("div", { class: "acts" }, acts) : null,
        m.trace && m.trace.length ? h("details", {}, h("summary", {}, `${t("ask.steps")} (${m.trace.length})`), traceList(m.trace)) : null);
    };
    E.chat.forEach((m) => msgs.append(renderMsg(m)));
    const input = h("input", { class: "in", placeholder: t("ask.placeholder"), "aria-label": t("ask.title"), value: E.prefill || "" });
    E.prefill = "";
    const btn = h("button", { class: "btn", type: "submit" }, t("ask.send"));
    const send = async (q) => {
      if (!q.trim()) return;
      box.querySelector(".chat-empty")?.remove();
      msgs.append(renderMsg({ role: "user", text: q }));
      const wait = h("div", { class: "msg bot muted" }, h("span", { class: "spin dark" }), " ", t("ask.thinking"));
      msgs.append(wait); input.value = ""; btn.disabled = true;
      msgs.scrollTop = msgs.scrollHeight;
      try {
        const a = await api("POST", `/api/engagements/${E.id}/ask`, { question: q, lang: LANG });
        const m = { role: "assistant", ...a };
        wait.replaceWith(renderMsg(m));
        E.chat.push({ role: "user", text: q }, m);
        if (a.letter_id) E.letters = null;
      } catch (err) { wait.replaceWith(h("div", { class: "msg bot", dir: "auto" }, errText(err))); }
      btn.disabled = false; msgs.scrollTop = msgs.scrollHeight;
    };
    const form = h("form", { class: "askbox", onsubmit: (e) => { e.preventDefault(); send(input.value); } }, input, btn);
    // Suggestions that fit what was uploaded: a payments check gets payment questions, not VAT or receivables.
    const kinds = new Set((E.eng.documents || []).flatMap((d) => d.kinds || []));
    const top = E.run && E.run.findings && E.run.findings[0];
    const party = top && top.facts && top.facts.party;
    const qs = kinds.size && [...kinds].every((k) => k === "payments")
      ? [t("ask.pay1"), party ? t("ask.pay2", { party }) : null, t("ask.pay3"), t("ask.suggest1")].filter(Boolean)
      : [1, 2, 3, 4, 5, 6].map((i) => t(`ask.suggest${i}`));
    const sugs = h("div", { class: "sugs" }, qs.map((q) => h("button", { type: "button", onclick: () => send(q) }, q)));
    const box = h("div", { class: "chatbox" }, msgs.childElementCount ? null : h("div", { class: "chat-empty" }, icon("sparkle", "big"), h("p", {}, t("ask.empty"))), msgs, sugs, form);
    // Only the conversation scrolls; the page itself never moves on its own.
    setTimeout(() => { msgs.scrollTop = msgs.scrollHeight; if (E.autoAsk) { const q = E.autoAsk; E.autoAsk = ""; send(q); } }, 30);
    return h("div", { class: "ask-wrap" }, h("p", { class: "muted", style: "margin:0" }, t("ask.lead")),
      E.run ? null : h("div", { class: "panel tasks compact" }, h("p", { style: "margin:0" }, t("agent.no_run")), h("div", { class: "row", style: "margin-top:10px" }, TASKS.map(([k]) => taskButton(k, "small")))),
      box);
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
