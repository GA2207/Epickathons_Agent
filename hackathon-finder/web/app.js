// Page des hackathons : lit data/hackathons.json (produit chaque lundi par l'agent).
// Toutes les données viennent du web : elles sont insérées avec textContent, jamais en HTML.
"use strict";

const ACCESS = {
  everyone: "Ouvert à tous",
  students: "Étudiants",
  advanced_only: "Master ou doctorat",
  companies_only: "Professionnels",
  unknown: "Accès non précisé",
};
const MODES = { local: "bus ou TER", train: "train", plane: "avion", online: "en ligne" };
const MAX_AGE_DAYS = 8;

const state = { events: [] };
const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function safeLink(url, text, className) {
  // Seuls les liens http(s) deviennent cliquables.
  let ok = false;
  try { ok = ["http:", "https:"].includes(new URL(url).protocol); } catch { ok = false; }
  if (!ok) return el("span", className, text);
  const a = el("a", className, text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function parseDay(value) {
  return value ? new Date(value + "T12:00:00") : null;
}

function short(value) {
  const d = parseDay(value);
  return d ? d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" }) : "?";
}

function dateRange(e) {
  if (e.end_date && e.end_date !== e.start_date) return `${short(e.start_date)} – ${short(e.end_date)}`;
  return short(e.start_date);
}

function place(e) {
  if (e.event_format === "online") return "En ligne";
  return e.city || "Lieu à confirmer";
}

function costText(c) {
  if (!c) return { main: "À estimer", detail: "lieu inconnu" };
  if (c.mode === "online") return { main: "0 €", detail: "en ligne" };
  if (c.mode === "local") return { main: `${c.total} €`, detail: "bus ou TER, sans hôtel" };
  let detail = `${MODES[c.mode]} ${c.transport} € + ${c.nights} nuit${c.nights > 1 ? "s" : ""}`;
  if (c.train_alternative !== null) detail += `\ntrain : ${c.train_alternative} €`;
  return { main: `${c.total} €`, detail };
}

function renderStatus(data) {
  const status = $("status");
  const run = data.last_run;
  const generated = new Date(data.generated_at);
  const ageDays = (Date.now() - generated.getTime()) / 86400000;
  const when = generated.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  if (run && run.status === "failed") {
    status.textContent = `La dernière mise à jour a échoué : liste du ${when}`;
    status.classList.add("status--warn");
  } else if (ageDays > MAX_AGE_DAYS) {
    status.textContent = `Liste non mise à jour depuis le ${when}`;
    status.classList.add("status--warn");
  } else {
    status.textContent = `Mise à jour le ${when}`;
  }
}

function renderBoard(events) {
  const board = $("board");
  board.replaceChildren();
  const today = new Date().toISOString().slice(0, 10);
  const next = events
    .filter((e) => e.start_date >= today && e.event_format !== "online")
    .slice(0, 5);
  if (!next.length) {
    board.append(el("li", "board__empty", "Aucun hackathon sur place annoncé pour le moment."));
    return;
  }
  for (const e of next) {
    const row = el("li", "board__row");
    row.append(el("span", "board__date", short(e.start_date)));
    row.append(el("span", "board__city", place(e)));
    const name = el("span", "board__name");
    name.append(safeLink(e.official_url || e.url, e.name));
    row.append(name);
    const cost = costText(e.cost_from_campus);
    const costNode = el("span", "board__cost", cost.main);
    costNode.append(el("small", null, cost.detail.split("\n")[0]));
    row.append(costNode);
    board.append(row);
  }
}

function matches(e, f) {
  if (f.q) {
    const hay = [e.name, e.city, e.theme, e.description].join(" ").toLowerCase();
    if (!hay.includes(f.q)) return false;
  }
  if (f.access === "open" && !["everyone", "students", "unknown"].includes(e.eligibility)) return false;
  if (f.access && f.access !== "open" && e.eligibility !== f.access) return false;
  if (f.format === "online" && e.event_format !== "online") return false;
  if (f.format === "onsite" && e.event_format === "online") return false;
  if (f.verified && e.verification !== "verified") return false;
  if (f.budget) {
    const c = e.cost_from_campus;
    if (!c || c.total > f.budget) return false;
  }
  return true;
}

function eventRow(e) {
  const row = el("article", "event");
  row.append(el("div", "event__date", dateRange(e)));
  row.append(el("div", "event__place", place(e) + (e.event_format === "hybrid" ? " (et en ligne)" : "")));

  const body = el("div", "event__body");
  body.append(safeLink(e.official_url || e.url, e.name, "event__name"));
  if (e.theme) body.append(el("p", "event__meta", e.theme));
  body.append(el("span", e.verification === "verified" ? "tag" : "tag tag--check",
    e.verification === "verified" ? "Vérifié" : "À vérifier"));
  row.append(body);

  const access = el("div", "event__access", ACCESS[e.eligibility] || "Accès non précisé");
  if (e.registration_deadline) {
    access.append(el("span", "event__deadline", `Inscription avant le ${short(e.registration_deadline)}`));
  }
  row.append(access);

  const cost = costText(e.cost_from_campus);
  const costNode = el("div", "event__cost");
  costNode.append(el("strong", null, cost.main));
  for (const line of cost.detail.split("\n")) costNode.append(el("small", null, line));
  row.append(costNode);
  return row;
}

function render() {
  const f = {
    q: $("q").value.trim().toLowerCase(),
    access: $("access").value,
    format: $("format").value,
    budget: Number($("budget").value) || 0,
    verified: $("verified").checked,
  };
  const shown = state.events.filter((e) => matches(e, f));
  $("count").textContent = shown.length === state.events.length
    ? `${shown.length} hackathons à venir`
    : `${shown.length} hackathons sur ${state.events.length} correspondent aux filtres`;

  const months = $("months");
  months.replaceChildren();
  if (!shown.length) {
    months.append(el("p", "empty", "Aucun hackathon ne correspond. Élargissez les filtres pour en voir davantage."));
    return;
  }
  let current = null;
  let section = null;
  for (const e of shown) {
    const d = parseDay(e.start_date);
    const key = d ? `${d.getFullYear()}-${d.getMonth()}` : "sans-date";
    if (key !== current) {
      current = key;
      section = el("section", "month");
      section.append(el("h3", null, d ? d.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }) : "Date à confirmer"));
      months.append(section);
    }
    section.append(eventRow(e));
  }
}

async function start() {
  try {
    const response = await fetch("data/hackathons.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state.events = data.events;
    renderStatus(data);
    renderBoard(data.events);
    if (data.cost_note) $("cost-note").textContent = `Coûts depuis ${data.campus} : ${data.cost_note.charAt(0).toLowerCase()}${data.cost_note.slice(1)}`;
    render();
  } catch (err) {
    $("status").textContent = "Liste indisponible : rechargez la page. Si le problème continue, la mise à jour de lundi a peut-être échoué.";
    $("status").classList.add("status--warn");
    console.error(err);
  }
}

$("filters").addEventListener("input", render);
$("filters").addEventListener("submit", (event) => event.preventDefault());
$("print").addEventListener("click", () => window.print());
start();
