/* Tombola Context-Aware — client */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const app = $("#app");
const store = {
  get: (k, d = null) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem(k, JSON.stringify(v)),
};

/* Piccolo helper per creare elementi senza innerHTML (i temi arrivano da fuori: niente XSS). */
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}

function toast(msg, ms = 4500) {
  const t = h("div", { class: "toast" }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), ms);
}

/* ------------------------------------------------------------ tema → CSS */
const COLOR_VARS = {
  background: "--bg", surface: "--surface", surfaceStrong: "--surface-strong", primary: "--primary",
  accent: "--accent", text: "--text", muted: "--muted", card: "--card", cardText: "--card-text",
  drawn: "--drawn", drawnText: "--drawn-text", marked: "--marked", ball: "--ball", ballText: "--ball-text",
};
const BALL_SHAPES = { circle: "50%", rounded: "28%", square: "6px" };
let appliedThemeKey = "";

function applyTheme(t) {
  const key = JSON.stringify(t || {});
  if (key === appliedThemeKey) return;
  appliedThemeKey = key;
  const root = document.documentElement;
  root.removeAttribute("style"); // torna ai default del CSS
  if (!t) {
    $("#title").textContent = "Tombola Context-Aware";
    $("#subtitle").textContent = "Una tombola che cambia faccia in ogni casa";
    $("#ornaments").textContent = "🎲";
    return;
  }
  const st = t.style || {};
  for (const [k, v] of Object.entries(st.colors || {})) if (COLOR_VARS[k]) root.style.setProperty(COLOR_VARS[k], v);
  if (st.colors?.background && !st.background) root.style.setProperty("--bg-full", st.colors.background);
  if (st.background) root.style.setProperty("--bg-full", st.background);
  if (st.backgroundImage) root.style.setProperty("--bg-image", `url("${encodeURI(st.backgroundImage)}")`);
  if (st.fonts?.heading) root.style.setProperty("--font-heading", st.fonts.heading);
  if (st.fonts?.body) root.style.setProperty("--font-body", st.fonts.body);
  if (st.radius) root.style.setProperty("--radius", st.radius);
  root.style.setProperty("--ball-radius", BALL_SHAPES[st.ballShape] || "50%");
  $("#theme-font").href = /^https:\/\//.test(st.fontUrl || "") ? st.fontUrl : "data:text/css,";
  $("#title").textContent = t.name;
  $("#subtitle").textContent = [t.house, t.subtitle].filter(Boolean).join(" — ");
  $("#ornaments").textContent = (st.ornaments || []).join("") || "🎲";
  document.title = t.name;
}

const labelOf = (t, n) => (t?.labels || {})[String(n)] || null;
const fmt = (tpl, vars) => tpl.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");

/* ------------------------------------------------------------ voce */
let voiceOn = store.get("voice", true);
const voiceBtn = $("#btn-voice");
const paintVoice = () => (voiceBtn.textContent = voiceOn ? "🔊" : "🔇");
paintVoice();
voiceBtn.onclick = () => { voiceOn = !voiceOn; store.set("voice", voiceOn); paintVoice(); };
function say(text, lang) {
  if (!voiceOn || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  u.lang = lang || "it-IT";
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

/* ------------------------------------------------------------ routing */
let es = null; // EventSource corrente
function route() {
  if (es) { es.close(); es = null; }
  const m = location.hash.match(/^#\/g\/([\w-]+)/);
  if (m) gameView(m[1]); else homeView();
}
window.addEventListener("hashchange", route);

/* ------------------------------------------------------------ home */
async function homeView() {
  applyTheme(null);
  app.replaceChildren(h("p", { class: "muted" }, "Caricamento…"));
  const [themes, games] = await Promise.all([api("/api/themes"), api("/api/games")]);
  const themeName = Object.fromEntries(themes.map((t) => [t.id, t]));

  const sel = h("select", { id: "new-theme" }, themes.map((t) =>
    h("option", { value: t.id }, `${(t.ornaments || []).slice(0, 2).join("")} ${t.name}${t.house ? " · " + t.house : ""}`)));
  const nameIn = h("input", { placeholder: "Nome partita (opzionale)" });

  const create = async () => {
    try {
      const g = await api("/api/games", { theme_id: sel.value, name: nameIn.value });
      store.set(`host:${g.id}`, g.host_token);
      location.hash = `#/g/${g.id}`;
    } catch (e) { toast(e.message); }
  };

  app.replaceChildren(h("div", { class: "grid2" },
    h("section", { class: "panel" },
      h("h2", {}, "Nuova partita"),
      h("p", { class: "muted" }, "Scegli la casa (il tema). Chi crea la partita fa il banditore; gli altri entrano dal link."),
      h("div", { class: "row wrap" }, sel, nameIn, h("button", { class: "primary", onclick: create }, "Crea 🎲")),
    ),
    h("section", { class: "panel" },
      h("h2", {}, "Partite in corso"),
      games.length ? h("ul", { class: "list" }, games.map((g) => h("li", {},
        h("span", {}, h("b", {}, g.name || themeName[g.theme_id]?.name || "Partita"), h("br"),
          h("small", { class: "muted" }, `${themeName[g.theme_id]?.name || g.theme_id} · ${g.draws} estratti`,
            store.get(`host:${g.id}`) ? " · sei il banditore" : "")),
        h("a", { href: `#/g/${g.id}`, class: "btnlink" }, "Entra →"))))
        : h("p", { class: "muted" }, "Nessuna partita. Creane una!"),
    ),
    h("section", { class: "panel" },
      h("h2", {}, "Temi disponibili"),
      h("ul", { class: "list" }, themes.map((t) => h("li", {},
        h("span", {}, h("span", { class: "theme-chip" }, (t.ornaments || []).join("")), " ", h("b", {}, t.name), h("br"),
          h("small", { class: "muted" }, [t.house, t.subtitle].filter(Boolean).join(" — "))),
        h("code", {}, t.id)))),
      h("p", {}, h("button", { onclick: () => openThemes() }, "🎨 Aggiungi / modifica tema")),
    ),
  ));
}

/* ------------------------------------------------------------ partita */
async function gameView(gid) {
  app.replaceChildren(h("p", { class: "muted" }, "Collegamento alla partita…"));
  let state = null, me = null, lastSeq = -1, lastWins = -1;
  const hostToken = store.get(`host:${gid}`);
  const pidKey = `player:${gid}`;
  let themes = [];
  if (hostToken) themes = await api("/api/themes").catch(() => []);

  async function loadMe() {
    const pid = store.get(pidKey);
    if (!pid) { me = null; return; }
    try { me = await api(`/api/players/${pid}`); } catch { me = null; store.set(pidKey, null); }
  }
  await loadMe();

  es = new EventSource(`/api/games/${gid}/events`);
  es.onmessage = async (ev) => {
    const prev = state;
    state = JSON.parse(ev.data);
    applyTheme(state.theme);
    // cartelle rigenerate (cambio tema/azzeramento) → ricarica le mie
    if (me && prev && (prev.theme.id !== state.theme.id || state.draws.length < prev.draws.length)) await loadMe();
    const isNewDraw = prev && state.draws.length > prev.draws.length;
    render(isNewDraw);
    if (isNewDraw) announce();
    if (prev && state.wins.length > lastWins && lastWins >= 0) {
      for (const w of state.wins.slice(lastWins)) {
        const prize = state.theme.prizes.find((p) => p.id === w.prize)?.name || w.prize;
        const msg = fmt(state.theme.messages.win, { player: w.player, prize });
        toast(`🏆 ${msg}`, 7000);
      }
    }
    lastWins = state.wins.length;
    if (!prev && state.theme.messages.welcome) toast(state.theme.messages.welcome);
  };
  es.onerror = () => { /* EventSource si riconnette da solo */ };

  function announce() {
    const n = state.draws.at(-1);
    const lb = labelOf(state.theme, n);
    const text = fmt(state.theme.messages.draw, { n, label: lb?.text || "", emoji: lb?.emoji || "" });
    if (state.theme.speech) say(text, state.theme.locale);
  }

  const hostAction = async (action, extra = {}) => {
    try { return await api(`/api/games/${gid}/${action}`, { host_token: hostToken, ...extra }); }
    catch (e) { toast(e.message); }
  };

  let autoTimer = null;
  function render(pop) {
    const t = state.theme, drawn = new Set(state.draws), last = state.draws.at(-1);
    const lb = last != null ? labelOf(t, last) : null;

    // --- numero corrente
    const ball = h("div", { class: "ball" + (pop ? " pop" : "") }, last ?? "?");
    const current = h("section", { class: "panel current" },
      h("h3", {}, `${state.name || "Estrazione"} · ${state.draws.length}/${t.numbers.max - t.numbers.min + 1}`),
      ball,
      h("div", { class: "label" }, lb ? [h("span", { class: "emoji" }, lb.emoji), lb.text] : (last ? "" : "In attesa della prima estrazione")),
      h("div", { class: "recent" }, state.draws.slice(-7, -1).reverse().map((n) => h("span", { title: labelOf(t, n)?.text || "" }, n))),
    );

    // --- banditore
    let host = null;
    if (hostToken) {
      const tsel = h("select", {}, themes.map((x) => h("option", { value: x.id, selected: x.id === t.id ? "" : null }, x.name)));
      const auto = h("button", { onclick: () => {
        if (autoTimer) { clearInterval(autoTimer); autoTimer = null; auto.textContent = "▶ Automatico"; }
        else { autoTimer = setInterval(() => hostAction("draw"), (store.get("autoSec", 8)) * 1000); auto.textContent = "⏸ Stop"; }
      } }, autoTimer ? "⏸ Stop" : "▶ Automatico");
      host = h("section", { class: "panel host" },
        h("h3", {}, "🎙️ Banditore"),
        h("div", { class: "row wrap" },
          h("button", { class: "primary big", onclick: () => hostAction("draw"), disabled: drawn.size >= t.numbers.max - t.numbers.min + 1 ? "" : null }, "Estrai!"),
          auto,
          h("button", { onclick: () => hostAction("undo") }, "↶ Annulla"),
        ),
        h("p", { class: "muted" }, "Cambia casa/tema al volo:"),
        h("div", { class: "row wrap" }, tsel,
          h("button", { onclick: async () => {
            const r = await hostAction("theme", { theme_id: tsel.value });
            if (r?.cards_regenerated) toast("Cartelle rigenerate per il nuovo formato numeri");
          } }, "Applica")),
        h("div", { class: "row wrap", style: "margin-top:10px" },
          h("button", { onclick: () => confirm("Azzerare le estrazioni?") && hostAction("reset") }, "Azzera"),
          h("button", { onclick: () => confirm("Azzerare e dare cartelle nuove a tutti?") && hostAction("reset", { new_cards: true }) }, "Azzera + nuove cartelle"),
        ),
        h("p", { class: "muted" }, "Link da condividere:"),
        h("div", { class: "share" }, location.href),
      );
    }

    // --- premi
    const byPrize = {};
    for (const w of state.wins) (byPrize[w.prize] ||= []).push(w.player);
    const prizes = h("section", { class: "panel" }, h("h3", {}, "Premi"),
      h("ul", { class: "list prizes" }, t.prizes.map((p) => h("li", { class: byPrize[p.id] ? "won" : "" },
        h("b", {}, p.name), h("span", {}, byPrize[p.id] ? "🏆 " + [...new Set(byPrize[p.id])].join(", ") : "—")))));

    const players = h("section", { class: "panel" }, h("h3", {}, `Giocatori (${state.players.length})`),
      h("ul", { class: "list" }, state.players.map((p) => h("li", {}, h("span", {}, p.name), h("small", { class: "muted" }, `${p.cards} cartell${p.cards > 1 ? "e" : "a"}`)))));

    // --- tabellone
    const cols = 10;
    const board = h("div", { class: "board", style: `grid-template-columns:repeat(${cols},1fr)` });
    for (let n = t.numbers.min; n <= t.numbers.max; n++) {
      const l = labelOf(t, n);
      board.append(h("div", { class: "cell" + (drawn.has(n) ? " on" : "") + (n === last ? " last" : ""), title: l ? `${l.emoji} ${l.text}` : "" },
        n, l?.emoji && drawn.has(n) ? h("span", { class: "e" }, l.emoji) : null));
    }

    // --- le mie cartelle / iscrizione
    let mine;
    if (me) {
      const wonBy = {};
      for (const w of state.wins) (wonBy[w.card] ||= []).push(t.prizes.find((p) => p.id === w.prize)?.name || w.prize);
      mine = h("section", { class: "panel" },
        h("div", { class: "row" }, h("h2", { style: "flex:1;margin:0" }, `Le cartelle di ${me.name}`),
          h("button", { class: "ghost", onclick: () => { store.set(pidKey, null); me = null; render(); } }, "Esci")),
        h("div", { class: "cards", style: "margin-top:12px" }, me.cards.map((c, i) => h("div", { class: "tcard" },
          h("header", {}, h("span", {}, `Cartella ${i + 1}`), h("span", {}, t.name)),
          h("div", { class: "tgrid", style: `grid-template-columns:repeat(${t.card.cols},1fr)` },
            c.grid.flat().map((n) => n == null ? h("div", { class: "empty" })
              : h("div", { class: drawn.has(n) ? "hit" : "", title: labelOf(t, n)?.text || "" }, n))),
          h("div", { class: "badges" }, (wonBy[c.id] || []).map((p) => h("span", { class: "badge" }, "🏆 " + p)))))));
    } else {
      const nm = h("input", { placeholder: "Il tuo nome", value: store.get("lastName", "") });
      const nc = h("select", {}, [1, 2, 3, 4, 5, 6].map((n) => h("option", { value: n }, `${n} cartell${n > 1 ? "e" : "a"}`)));
      mine = h("section", { class: "panel" }, h("h2", {}, "Unisciti alla partita"),
        h("div", { class: "row wrap" }, nm, nc, h("button", { class: "primary", onclick: async () => {
          try {
            store.set("lastName", nm.value);
            const r = await api(`/api/games/${gid}/players`, { name: nm.value, cards: +nc.value });
            store.set(pidKey, r.player_id); await loadMe(); render();
          } catch (e) { toast(e.message); }
        } }, "Prendi le cartelle")),
        h("p", { class: "muted" }, "I numeri estratti si segnano da soli; i premi vengono assegnati automaticamente."));
    }

    app.replaceChildren(h("div", { class: "game" },
      h("div", { class: "side" }, current, host, prizes, players),
      h("div", { class: "side" }, mine, h("section", { class: "panel" }, h("h3", {}, "Tabellone"), board)),
    ));
  }
}

/* ------------------------------------------------------------ editor temi */
const dlg = $("#theme-dialog"), ta = $("#theme-json"), msg = $("#theme-msg");
$("#btn-themes").onclick = () => openThemes();

async function openThemes() {
  msg.textContent = ""; msg.className = "msg";
  const themes = await api("/api/themes");
  $("#theme-pick").replaceChildren(...themes.map((t) => h("option", { value: t.id }, t.name)));
  dlg.showModal();
}
$("#theme-load").onclick = async () => {
  const t = await api(`/api/themes/${$("#theme-pick").value}`);
  ta.value = JSON.stringify(t, null, 2);
};
$("#theme-file").onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  ta.value = await f.text(); e.target.value = "";
};
$("#theme-prompt").onclick = async () => {
  const txt = await (await fetch("/api/prompt")).text();
  try { await navigator.clipboard.writeText(txt); msg.className = "msg ok"; msg.textContent = "Prompt copiato! Incollalo nel tuo LLM, descrivi la casa e incolla qui il JSON che ti restituisce."; }
  catch { ta.value = txt; msg.className = "msg"; msg.textContent = "Copia il prompt dall'editor qui sotto."; }
};
$("#theme-save").onclick = async () => {
  let obj;
  const raw = ta.value.trim().replace(/^```(?:json)?\s*|\s*```$/g, ""); // tollera i blocchi ``` degli LLM
  try { obj = JSON.parse(raw); } catch (e) { msg.className = "msg err"; msg.textContent = "JSON non valido: " + e.message; return; }
  try {
    const r = await api("/api/themes", obj);
    msg.className = "msg ok"; msg.textContent = `✔ Tema "${r.theme.name}" salvato (id: ${r.id}).`;
    ta.value = JSON.stringify(r.theme, null, 2);
    if (!location.hash.startsWith("#/g/")) homeView();
  } catch (e) { msg.className = "msg err"; msg.textContent = "Errore: " + e.message; }
};

route();
