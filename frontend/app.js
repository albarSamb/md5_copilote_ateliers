const SERVICE_LABELS = { postgres: "Base SQL (Postgres)", neo4j: "Graphe (Neo4j)" };

const SOURCE_KINDS = {
  regle_tva: "Règle",
  catalogue: "Catalogue",
  accord: "Accord fournisseur",
  majoration: "Majoration",
};

const CONTEXT_FIELDS = { dwelling_over_2_years: "dwelling", usage: "usage" };

const EXAMPLES = [
  "Quelle TVA pour le volet roulant solaire Bubendorff ?",
  "Quels accords fournisseurs sont en vigueur aujourd'hui ?",
  "Chantier au 3e étage sans ascenseur pour la porte d'entrée chêne massif : combien d'heures de pose en plus ?",
  "Quelle mention obligatoire pour une porte d'entrée RGE ?",
];

const ERROR_MESSAGES = {
  422: "Question invalide (vide ou trop longue).",
  429: "Trop de questions d'affilée : réessayez dans une minute.",
  503: "Service momentanément indisponible (IA ou graphe). Réessayez dans un instant.",
};

// ---------- Navigation ----------

function showView() {
  const view = location.hash.replace("#", "") || "accueil";
  document.querySelectorAll(".view").forEach((section) => {
    section.hidden = section.id !== `view-${view}`;
  });
  document.querySelectorAll("nav a").forEach((link) => {
    link.classList.toggle("active", link.dataset.view === view);
  });
}

// ---------- Accueil ----------

async function showHealth() {
  const list = document.getElementById("health");
  try {
    // 503 still carries a JSON body describing each service.
    const response = await fetch("/api/health");
    const data = await response.json();
    list.innerHTML = "";
    for (const [key, label] of Object.entries(SERVICE_LABELS)) {
      const item = document.createElement("li");
      const up = data[key] === true;
      item.className = up ? "ok" : "ko";
      item.textContent = `${up ? "●" : "○"} ${label} : ${up ? "disponible" : "indisponible"}`;
      list.appendChild(item);
    }
  } catch (error) {
    list.innerHTML = '<li class="ko">API injoignable</li>';
    console.error(error);
  }
}

// ---------- Question au référentiel ----------

// Render **bold** only, by building DOM nodes: the LLM text is never injected as HTML.
function renderText(container, text) {
  container.replaceChildren();
  text.split(/(\*\*[^*]+\*\*)/g).forEach((part) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      const strong = document.createElement("strong");
      strong.textContent = part.slice(2, -2);
      container.appendChild(strong);
    } else if (part) {
      container.appendChild(document.createTextNode(part));
    }
  });
}

function listItems(list, items, build) {
  list.replaceChildren(...items.map(build));
}

function sourceItem(source) {
  const item = document.createElement("li");
  const head = document.createElement("span");
  head.className = "source-head";
  head.textContent = `${SOURCE_KINDS[source.kind] || source.kind} · ${source.ref}`;
  item.appendChild(head);
  item.appendChild(document.createTextNode(` — ${source.label}`));
  if (source.detail) {
    const quote = document.createElement("blockquote");
    quote.textContent = source.detail;
    item.appendChild(quote);
  }
  return item;
}

function contextPayload() {
  const dwelling = document.getElementById("dwelling").value;
  const usage = document.getElementById("usage").value;
  return {
    dwelling_over_2_years: dwelling === "" ? null : dwelling === "true",
    usage: usage || null,
  };
}

function highlightMissing(missing) {
  Object.entries(CONTEXT_FIELDS).forEach(([field, id]) => {
    document.getElementById(id).classList.toggle("missing", missing.includes(field));
  });
}

function showAnswer(data) {
  renderText(document.getElementById("answer-text"), data.answer);
  listItems(document.getElementById("answer-warnings"), data.warnings, (warning) => {
    const item = document.createElement("li");
    item.textContent = `⚠ ${warning}`;
    return item;
  });
  const sources = document.getElementById("answer-sources");
  if (data.sources.length) {
    listItems(sources, data.sources, sourceItem);
  } else {
    const notice = data.missing_context.length
      ? "Précisez le chantier dans les champs en rouge, puis reposez la question."
      : "Aucune source : réponse non appuyée sur le référentiel.";
    listItems(sources, [notice], (text) => {
      const item = document.createElement("li");
      item.className = "ko";
      item.textContent = text;
      return item;
    });
  }
  const tools = data.tool_calls.map((call) => call.name).join(", ") || "aucun";
  document.getElementById("answer-meta").textContent =
    `Modèle ${data.model} · ${(data.latency_ms / 1000).toFixed(1)} s · ${data.tokens} tokens · outils : ${tools}`;
  highlightMissing(data.missing_context);
}

function showError(message) {
  renderText(document.getElementById("answer-text"), message);
  document.getElementById("answer-warnings").replaceChildren();
  document.getElementById("answer-sources").replaceChildren();
  document.getElementById("answer-meta").textContent = "";
}

async function ask(event) {
  event.preventDefault();
  const button = document.getElementById("ask-button");
  const panel = document.getElementById("answer");
  button.disabled = true;
  button.textContent = "Recherche en cours…";
  panel.hidden = false;
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: document.getElementById("question").value, context: contextPayload() }),
    });
    if (response.ok) {
      showAnswer(await response.json());
    } else {
      showError(ERROR_MESSAGES[response.status] || `Erreur ${response.status}.`);
    }
  } catch (error) {
    showError("API injoignable.");
    console.error(error);
  } finally {
    button.disabled = false;
    button.textContent = "Demander";
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function setupQuestion() {
  const examples = document.getElementById("examples");
  EXAMPLES.forEach((text) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.textContent = text;
    chip.addEventListener("click", () => {
      document.getElementById("question").value = text;
    });
    examples.appendChild(chip);
  });
  document.getElementById("ask-form").addEventListener("submit", ask);
}

// ---------- Tableau de bord ----------

const STATUS_LABELS = {
  signe: "Signé",
  envoye: "Envoyé",
  relance: "Relancé",
  en_attente: "En attente",
  a_refaire: "À refaire",
  perdu: "Perdu",
};

const ANOMALY_LABELS = {
  date_sans_annee: "date sans année",
  date_absente: "date absente",
  montant_absent: "montant absent",
  tva_inconnue: "TVA inconnue",
  statut_absent: "sans statut",
  statut_interprete: "statut interprété",
  article_inconnu: "article hors tarifs",
  doublon_suspect: "doublon suspect",
};

const SERIES_COLOR = "#16805f"; // validated: lightness band, chroma floor, 3:1 on white
const SVG_NS = "http://www.w3.org/2000/svg";
const euros = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const percent = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 1 });
const compact = new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 0 });
const monthName = new Intl.DateTimeFormat("fr-FR", { month: "long", year: "numeric" });
const shortMonth = new Intl.DateTimeFormat("fr-FR", { month: "short" });
const dayFormat = new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "numeric", month: "numeric" });
const dateFormat = new Intl.DateTimeFormat("fr-FR");

const dashboard = { loaded: false, start: null };

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function svg(tag, attributes) {
  const node = document.createElementNS(SVG_NS, tag);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  return node;
}

// "2026-03-01" is read as a local date (new Date("2026-03-01") would be UTC midnight).
function localDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(response.status === 503 ? "Base de données indisponible." : `Erreur ${response.status}.`);
  }
  return response.json();
}

function showDashboardError(message) {
  const notice = document.getElementById("dashboard-error");
  notice.textContent = message;
  notice.hidden = !message;
}

function rateText(rate) {
  return rate.rate === null ? "—" : percent.format(rate.rate);
}

function kpiTile(label, value, detail, definition) {
  const tile = el("div", null, "kpi");
  tile.title = definition;
  tile.append(el("div", label, "kpi-label"), el("div", value, "kpi-value"), el("div", detail, "kpi-detail"));
  return tile;
}

function showKpis(k) {
  document.getElementById("kpis").replaceChildren(
    kpiTile("CA signé", euros.format(k.signed.amount_ht), `${k.signed.count} devis signés`,
      "Somme HT des devis signés (les « ok » comptent comme signés)."),
    kpiTile("CA en cours", euros.format(k.open.amount_ht), `${k.open.count} devis en cours`,
      "Somme HT des devis envoyés, relancés, en attente ou à refaire. Non pondérée."),
    kpiTile("Taux de signature", rateText(k.signature_rate_decided),
      `${k.signature_rate_decided.signed} signés / ${k.signature_rate_decided.base} tranchés`,
      "Signés / (signés + perdus). Ignore les devis encore en cours."),
    kpiTile("Taux sur devis avec statut", rateText(k.signature_rate_with_status),
      `${k.signature_rate_with_status.signed} / ${k.signature_rate_with_status.base} devis`,
      "Signés / tous les devis qui ont un statut. Plus prudent : les devis en cours peuvent être perdus."),
    kpiTile("À qualifier", `${k.to_qualify.count} devis`, `${euros.format(k.to_qualify.amount_ht)} sans statut`,
      "Devis sans statut : exclus des taux et du CA en cours."),
  );
  const notes = [`${k.quotes} devis au total`, `${k.lost.count} perdus (${euros.format(k.lost.amount_ht)})`,
    `${k.suspected_duplicates} doublons suspects comptés`];
  if (k.quotes_without_amount) notes.push(`${k.quotes_without_amount} devis sans montant, hors sommes`);
  document.getElementById("kpi-notes").textContent = notes.join(" · ");
}

// Clean axis: a step of 1, 2 or 5 × 10^n giving at most 4 intervals, and a maximum that is a multiple of it.
function niceAxis(value) {
  if (value <= 0) return { max: 1, step: 1 };
  const rough = value / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].find((factor) => factor * power >= rough) * power;
  return { max: Math.ceil(value / step) * step, step };
}

function monthTooltip(month) {
  const label = monthName.format(new Date(Number(month.label.slice(0, 4)), month.month - 1, 1));
  return `${label} : ${euros.format(month.signed_amount_ht)} HT · ${month.signed} signé(s) sur ${month.quotes} devis émis`;
}

function showMonthly(report) {
  const width = 640, height = 240, left = 48, right = 8, top = 16, bottom = 28;
  const plotWidth = width - left - right, plotHeight = height - top - bottom;
  const { max, step } = niceAxis(Math.max(...report.months.map((m) => m.signed_amount_ht)));
  const band = plotWidth / report.months.length;
  const barWidth = Math.min(24, band * 0.6);
  const y = (value) => top + plotHeight - (value / max) * plotHeight;

  // "group", not "img": the focusable month targets inside must stay exposed to assistive technology.
  const chart = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "group",
    "aria-label": `CA signé HT par mois en ${report.year}` });
  for (let value = 0; value <= max; value += step) {
    chart.append(
      svg("line", { x1: left, x2: width - right, y1: y(value), y2: y(value), class: "grid" }),
      Object.assign(svg("text", { x: left - 6, y: y(value) + 4, class: "axis", "text-anchor": "end" }),
        { textContent: compact.format(value) }),
    );
  }

  const best = report.months.reduce((a, b) => (b.signed_amount_ht > a.signed_amount_ht ? b : a));
  const tooltip = document.getElementById("monthly-tooltip");
  report.months.forEach((month, index) => {
    const x = left + band * index + (band - barWidth) / 2;
    const barTop = y(month.signed_amount_ht);
    const barHeight = top + plotHeight - barTop;
    if (barHeight > 0) {
      // Rounded data end, square at the baseline.
      const r = Math.min(4, barHeight, barWidth / 2);
      chart.append(svg("path", {
        d: `M${x},${top + plotHeight} V${barTop + r} Q${x},${barTop} ${x + r},${barTop} H${x + barWidth - r} `
          + `Q${x + barWidth},${barTop} ${x + barWidth},${barTop + r} V${top + plotHeight} Z`,
        fill: SERIES_COLOR,
      }));
    }
    const monthDate = new Date(report.year, month.month - 1, 1);
    chart.append(Object.assign(svg("text", { x: x + barWidth / 2, y: height - 8, class: "axis", "text-anchor": "middle" }),
      { textContent: shortMonth.format(monthDate).replace(".", "") }));
    if (month === best && best.signed_amount_ht > 0) {
      chart.append(Object.assign(svg("text", { x: x + barWidth / 2, y: barTop - 4, class: "value", "text-anchor": "middle" }),
        { textContent: compact.format(month.signed_amount_ht) }));
    }
    // Hit target: the whole band, larger than the bar.
    const hit = svg("rect", { x: left + band * index, y: top, width: band, height: plotHeight, class: "hit", tabindex: 0,
      role: "img", "aria-label": monthTooltip(month) });
    const show = () => {
      tooltip.textContent = monthTooltip(month);
      tooltip.hidden = false;
      // Kept away from the edges so the centered tooltip is never cut off.
      const centre = ((left + band * index + band / 2) / width) * 100;
      tooltip.style.left = `${Math.min(80, Math.max(20, centre))}%`;
    };
    hit.addEventListener("mouseenter", show);
    hit.addEventListener("focus", show);
    hit.addEventListener("mouseleave", () => { tooltip.hidden = true; });
    hit.addEventListener("blur", () => { tooltip.hidden = true; });
    chart.append(hit);
  });

  const container = document.getElementById("monthly-chart");
  container.querySelector("svg")?.remove();
  container.prepend(chart);
  document.getElementById("monthly-caption").textContent =
    `Année ${report.year}, par mois de la date du devis (le fichier n'a pas de date de signature).`
    + (report.quotes_without_date ? ` ${report.quotes_without_date} devis sans date non placés.` : "");

  document.querySelector("#monthly-table tbody").replaceChildren(...report.months.map((month) => {
    const row = el("tr");
    row.append(el("td", monthName.format(new Date(report.year, month.month - 1, 1))), el("td", month.quotes, "num"),
      el("td", month.signed, "num"), el("td", euros.format(month.signed_amount_ht), "num"));
    return row;
  }));
}

function hours(value) {
  return value === null ? "—" : `${value.toLocaleString("fr-FR")} h`;
}

async function loadWeek(year, week) {
  const query = year && week ? `?year=${year}&week=${week}` : "";
  const report = await getJson(`/api/dashboard/chantiers${query}`);
  dashboard.start = report.start;
  document.getElementById("week-label").textContent =
    `Semaine ${report.week} · ${dateFormat.format(localDate(report.start))} → ${dateFormat.format(localDate(report.end))}`
    + ` · ${hours(report.planned_hours)} prévues`;
  document.querySelector("#installs-table tbody").replaceChildren(...report.installs.map((install) => {
    const row = el("tr");
    row.append(el("td", dayFormat.format(localDate(install.date))), el("td", install.team.join(" + ")),
      el("td", install.client), el("td", install.city), el("td", install.work),
      el("td", hours(install.planned_hours), "num"), el("td", hours(install.actual_hours), "num"), el("td", install.note));
    return row;
  }));
  document.getElementById("installs-table").hidden = report.installs.length === 0;
  document.getElementById("installs-empty").hidden = report.installs.length > 0;
}

// ISO year and week of a date: those of the Thursday of its week (handles 52- and 53-week years).
function isoWeek(day) {
  const thursday = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 3 - ((day.getDay() + 6) % 7));
  const january4 = new Date(thursday.getFullYear(), 0, 4);
  const mondayOfWeek1 = new Date(thursday.getFullYear(), 0, 4 - ((january4.getDay() + 6) % 7));
  const days = Math.round((thursday - mondayOfWeek1) / (24 * 3600 * 1000));
  return { year: thursday.getFullYear(), week: 1 + Math.floor(days / 7) };
}

function shiftWeek(delta) {
  const start = localDate(dashboard.start);
  const monday = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 7 * delta);
  // Moved now, not when the answer arrives, so that quick clicks add up.
  dashboard.start = [monday.getFullYear(), monday.getMonth() + 1, monday.getDate()]
    .map((part) => String(part).padStart(2, "0")).join("-");
  const { year, week } = isoWeek(monday);
  loadWeek(year, week).catch((error) => showDashboardError(error.message));
}

function quoteFilters() {
  const params = new URLSearchParams({ limit: "200" });
  const values = {
    status: document.getElementById("filter-status").value,
    client: document.getElementById("filter-client").value.trim(),
    date_from: document.getElementById("filter-from").value,
    date_to: document.getElementById("filter-to").value,
  };
  Object.entries(values).forEach(([key, value]) => { if (value) params.set(key, value); });
  return params;
}

async function loadQuotes() {
  const params = quoteFilters();
  const from = params.get("date_from"), to = params.get("date_to");
  if (from && to && from > to) {
    document.getElementById("quotes-count").textContent = "La date de début doit précéder la date de fin.";
    return;
  }
  const data = await getJson(`/api/devis?${params}`);
  document.getElementById("quotes-count").textContent =
    `${data.total} devis` + (data.total > data.items.length ? ` (${data.items.length} affichés)` : "");
  document.querySelector("#quotes-table tbody").replaceChildren(...data.items.map((quote) => {
    const row = el("tr");
    const status = quote.status ? STATUS_LABELS[quote.status] || quote.status : "—";
    const statusText = quote.status_source && quote.anomalies.includes("statut_interprete")
      ? `${status} (« ${quote.status_source} »)` : status;
    const vat = quote.vat_rate === null ? (quote.vat_source || "—")
      : `${quote.vat_rate.toLocaleString("fr-FR")} %${quote.rge_mentioned ? " RGE" : ""}`;
    row.append(
      el("td", quote.number, "nowrap"),
      el("td", quote.date ? dateFormat.format(localDate(quote.date)) : "—", "nowrap"),
      el("td", quote.client), el("td", quote.city),
      el("td", quote.amount_ht === null ? "—" : euros.format(quote.amount_ht), "num"),
      el("td", vat), el("td", statusText),
      el("td", quote.anomalies.map((code) => ANOMALY_LABELS[code] || code).join(", ")),
    );
    row.title = `Ligne ${quote.excel_row} du fichier`;
    return row;
  }));
}

async function loadDashboard() {
  if (dashboard.loaded) return;
  dashboard.loaded = true;
  showDashboardError("");
  const results = await Promise.allSettled([
    getJson("/api/dashboard/kpis").then(showKpis),
    getJson("/api/dashboard/ca-mensuel").then(showMonthly),
    loadWeek(),
    loadQuotes(),
  ]);
  const failure = results.find((result) => result.status === "rejected");
  if (failure) {
    dashboard.loaded = false;
    showDashboardError(`${failure.reason.message} Rechargez la page dans un instant.`);
  }
}

function setupDashboard() {
  document.getElementById("week-prev").addEventListener("click", () => shiftWeek(-1));
  document.getElementById("week-next").addEventListener("click", () => shiftWeek(1));
  let timer;
  const reload = () => {
    clearTimeout(timer);
    timer = setTimeout(() => loadQuotes().catch((error) => showDashboardError(error.message)), 300);
  };
  const form = document.getElementById("quote-filters");
  form.addEventListener("input", reload);
  form.addEventListener("submit", (event) => event.preventDefault());
}

function onViewChange() {
  showView();
  if (location.hash === "#tableau-de-bord") loadDashboard();
}

window.addEventListener("hashchange", onViewChange);
onViewChange();
showHealth();
setupQuestion();
setupDashboard();
