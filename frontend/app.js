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

// ---------- Connexion ----------

// Any 401 from the API (expired or missing session) brings back the login screen.
const nativeFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const response = await nativeFetch(...args);
  if (response.status === 401 && !String(args[0]).startsWith("/api/auth/login")) showLogin();
  return response;
};

function showLogin(message) {
  document.getElementById("login").hidden = false;
  document.getElementById("logout").hidden = true;
  const error = document.getElementById("login-error");
  error.hidden = !message;
  error.textContent = message || "";
  document.getElementById("login-user").focus();
}

async function login(event) {
  event.preventDefault();
  const button = document.getElementById("login-button");
  button.disabled = true;
  hidePassword();
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user: document.getElementById("login-user").value,
        password: document.getElementById("login-password").value,
      }),
    });
    if (response.ok) {
      location.reload();
      return;
    }
    const data = await response.json().catch(() => ({}));
    showLogin(typeof data.detail === "string" ? data.detail : "Connexion impossible, réessayez.");
  } catch (error) {
    showLogin("Serveur injoignable, réessayez dans un instant.");
    console.error(error);
  } finally {
    document.getElementById("login-password").value = "";
    button.disabled = false;
  }
}

async function logout() {
  await fetch("/api/auth/logout", { method: "POST" }).catch(() => null);
  location.reload();
}

function togglePassword() {
  const input = document.getElementById("login-password");
  const button = document.getElementById("toggle-password");
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  button.setAttribute("aria-pressed", String(show));
  button.setAttribute("aria-label", show ? "Masquer le mot de passe" : "Afficher le mot de passe");
  button.querySelector(".eye-open").toggleAttribute("hidden", show);
  button.querySelector(".eye-closed").toggleAttribute("hidden", !show);
  input.focus();
}

function hidePassword() {
  if (document.getElementById("login-password").type === "text") togglePassword();
}

function setupLogin() {
  document.getElementById("login-form").addEventListener("submit", login);
  document.getElementById("toggle-password").addEventListener("click", togglePassword);
  document.getElementById("logout").addEventListener("click", logout);
}

async function startSession() {
  const response = await fetch("/api/auth/me").catch(() => null);
  if (!response) {
    showLogin("Serveur injoignable, réessayez dans un instant.");
    return;
  }
  if (!response.ok) return; // 401: the login screen is already shown.
  document.getElementById("logout").hidden = false;
  onViewChange();
  showHealth();
}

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

function signedHours(value) {
  return `${value > 0 ? "+" : ""}${hours(value)}`;
}

function showInstallHours(h) {
  document.getElementById("hours-kpis").replaceChildren(
    kpiTile("Heures prévues", hours(h.planned_hours), `${h.installs} poses`,
      "Somme des heures prévues de toutes les poses du planning."),
    kpiTile("Réel / prévu", `${hours(h.actual_hours)} / ${hours(h.planned_hours_with_actual)}`,
      `sur ${h.with_actual} poses saisies`,
      "Heures réelles et heures prévues, sur les seules poses dont le réel est saisi."),
    kpiTile("Écart", signedHours(h.gap_hours), "réel − prévu",
      "Heures réelles moins heures prévues, sur les poses dont le réel est saisi."),
    kpiTile("Dépassements", `${h.overruns} poses`, `${signedHours(h.overrun_hours)} au total`,
      "Poses où le réel dépasse le prévu, et somme de ces dépassements."),
    kpiTile("Réel non saisi", `${h.missing_actual} poses`, "hors écart",
      "Poses sans heures réelles : non comptées dans l'écart ni les dépassements."),
  );
}

async function loadDashboard() {
  if (dashboard.loaded) return;
  dashboard.loaded = true;
  showDashboardError("");
  const results = await Promise.allSettled([
    getJson("/api/dashboard/kpis").then(showKpis),
    getJson("/api/dashboard/ca-mensuel").then(showMonthly),
    getJson("/api/dashboard/heures").then(showInstallHours),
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

// ---------- Comptabilité ----------

const JOURNAL_LABELS = { VE: "Ventes", AC: "Achats", BQ: "Banque" };

const ENTRY_ANOMALY_LABELS = {
  avoir_au_debit: "Avoir fournisseur passé au débit (attendu au crédit)",
  debit_et_credit: "Débit et crédit remplis sur la même ligne",
  libelle_incertain: "Libellé incertain (« ? »)",
  montant_absent: "Ni débit ni crédit",
  sens_douteux: "Sens douteux (vente au débit, sortie de banque au débit, virement client au crédit)",
  client_inconnu: "Vente sans client lisible",
};

const cents = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const accounting = { loaded: false };

function showAccountingError(message) {
  const notice = document.getElementById("compta-error");
  notice.textContent = message;
  notice.hidden = !message;
}

function signedEuros(value) {
  return `${value > 0 ? "+" : ""}${cents.format(value)}`;
}

function showReconciliation(r) {
  document.getElementById("compta-kpis").replaceChildren(
    kpiTile("Signé (devis)", cents.format(r.signed_ht), "suivi des devis, HT",
      "Somme HT des devis signés du suivi (les « ok » comptent comme signés)."),
    kpiTile("Facturé", cents.format(r.invoiced), `${r.invoices} factures`,
      "Somme des crédits du journal des ventes (compte 706), écritures sans anomalie."),
    kpiTile("Encaissé identifié", cents.format(r.collected), `${r.collected_entries} virements clients`,
      "Virements « VIR CLIENT » au débit de la banque, sans anomalie. Les autres virements sont à vérifier."),
  );
  document.querySelector("#clients-table tbody").replaceChildren(...r.clients.map((client) => {
    const row = el("tr");
    row.append(el("td", client.client), el("td", cents.format(client.signed_ht), "num"),
      el("td", cents.format(client.invoiced), "num"), el("td", client.invoices, "num"),
      el("td", signedEuros(client.gap), "num"));
    return row;
  }));
}

function entryRow(entry) {
  const row = el("tr");
  row.append(el("td", entry.line, "num"), el("td", JOURNAL_LABELS[entry.journal] || entry.journal),
    el("td", entry.piece_ref || "—", "nowrap"), el("td", entry.label),
    el("td", entry.debit === null ? "—" : cents.format(entry.debit), "num"),
    el("td", entry.credit === null ? "—" : cents.format(entry.credit), "num"));
  return row;
}

function anomalyGroup(anomaly) {
  const group = el("details");
  group.append(el("summary", `${ENTRY_ANOMALY_LABELS[anomaly.code] || anomaly.code} : ${anomaly.count}`));
  const table = el("table", null, "data");
  const head = el("thead");
  const headRow = el("tr");
  ["Ligne", "Journal", "Pièce", "Libellé", "Débit", "Crédit"].forEach((title, index) => {
    headRow.append(el("th", title, [0, 4, 5].includes(index) ? "num" : undefined));
  });
  head.append(headRow);
  const body = el("tbody");
  body.append(...anomaly.entries.map(entryRow));
  table.append(head, body);
  group.append(table);
  return group;
}

function showAccountingQuality(q) {
  document.getElementById("quality-summary").textContent =
    `${q.entries_with_anomaly} écritures sur ${q.entries} à vérifier (une écriture peut avoir plusieurs motifs)`
    + (q.rejected.length ? ` · ${q.rejected.length} lignes illisibles non chargées` : "")
    + ". Numéro de ligne = ligne du fichier du cabinet.";
  const groups = q.anomalies.map(anomalyGroup);
  if (q.rejected.length) {
    const rejected = el("details");
    rejected.append(el("summary", `Lignes illisibles : ${q.rejected.length}`));
    const list = el("ul");
    list.append(...q.rejected.map((line) => el("li", `Ligne ${line.line} : ${line.reason}`)));
    rejected.append(list);
    groups.push(rejected);
  }
  document.getElementById("quality-groups").replaceChildren(...groups);
}

async function loadAccounting() {
  if (accounting.loaded) return;
  accounting.loaded = true;
  showAccountingError("");
  const results = await Promise.allSettled([
    getJson("/api/dashboard/rapprochement").then(showReconciliation),
    getJson("/api/compta/qualite").then(showAccountingQuality),
  ]);
  const failure = results.find((result) => result.status === "rejected");
  if (failure) {
    accounting.loaded = false;
    showAccountingError(`${failure.reason.message} Rechargez la page dans un instant.`);
  }
}

// ---------- Alertes ----------

const SOURCE_LABELS = { graphe: "le graphe (accords fournisseurs)" };
const OPEN_GROUP_MAX = 10; // longer lists start folded
const alertsView = { loaded: false };

function alertGroup(group) {
  const card = el("details", null, "card wide alert-group");
  card.open = group.count > 0 && group.count <= OPEN_GROUP_MAX;
  const summary = el("summary", group.label);
  summary.append(el("span", group.count, group.count ? "count" : "count zero"));
  card.append(summary);
  if (group.count) {
    const list = el("ul");
    list.append(...group.alerts.map((alert) => {
      const item = el("li", alert.message);
      item.append(" ", el("span", `(${alert.ref})`, "ref"));
      return item;
    }));
    card.append(list);
  } else {
    card.append(el("p", "Rien à signaler.", "meta"));
  }
  return card;
}

async function loadAlerts() {
  if (alertsView.loaded) return;
  alertsView.loaded = true;
  const error = document.getElementById("alerts-error");
  error.hidden = true;
  try {
    const data = await getJson("/api/alertes");
    const missing = data.unavailable_sources.map((source) => SOURCE_LABELS[source] || source);
    document.getElementById("alerts-summary").textContent =
      `${data.total} alertes au ${dateFormat.format(localDate(data.date))}.`
      + (missing.length ? ` Source injoignable : ${missing.join(", ")} ; ses alertes manquent.` : "");
    document.getElementById("alert-groups").replaceChildren(...data.groups.map(alertGroup));
  } catch (failure) {
    alertsView.loaded = false;
    error.textContent = `${failure.message} Rechargez la page dans un instant.`;
    error.hidden = false;
  }
}

// ---------- Factures fournisseurs ----------

const READER_LABELS = { vlm: "VLM (modèle de vision)", ocr: "OCR classique" };
const INVOICE_ANOMALY_LABELS = {
  prix_au_dessus_tarif: "prix au-dessus du tarif",
  reference_inconnue: "référence inconnue",
  mention_avoir: "avoir mentionné",
  mention_paiement: "paiement mentionné",
  date_paiement_incoherente: "date de paiement incohérente",
  total_ht_incoherent: "total HT incohérent",
  tva_incoherente: "TVA incohérente",
  ttc_incoherent: "total TTC incohérent",
  champ_absent: "champ illisible",
  ligne_incomplete: "ligne incomplète",
  aucune_ligne: "aucune ligne lue",
};
const PRICE_ALERT_PCT = 5;
const invoicesView = { loaded: false };

function money(value) {
  return value === null || value === undefined ? "—" : cents.format(value);
}

function showReaders(comparison) {
  const table = document.getElementById("readers-table");
  const families = comparison.length ? comparison[0].families.map((f) => f.family) : [];
  const headRow = el("tr");
  headRow.append(el("th", "Lecteur"), el("th", "Total", "num"),
    ...families.map((name) => el("th", name, "num")), el("th", "Temps moyen", "num"));
  table.tHead.replaceChildren(headRow);
  table.tBodies[0].replaceChildren(...comparison.map((reader) => {
    const row = el("tr");
    row.append(el("td", READER_LABELS[reader.reader] || reader.reader),
      el("td", `${reader.correct}/${reader.fields}`, "num"),
      ...reader.families.map((f) => el("td", `${f.correct}/${f.fields}`, f.correct < f.fields ? "num ko" : "num")),
      el("td", reader.mean_seconds === null ? "—" : `${reader.mean_seconds.toFixed(1).replace(".", ",")} s`,
        "num"));
    return row;
  }));
}

function invoiceLineRow(line) {
  const row = el("tr");
  const gap = line.gap_pct === null ? "—" : `${line.gap_pct > 0 ? "+" : ""}${line.gap_pct.toFixed(1).replace(".", ",")} %`;
  row.append(
    el("td", line.ref, "nowrap"), el("td", line.designation || ""),
    el("td", line.quantity === null ? "—" : line.quantity, "num"),
    el("td", money(line.unit_price_ht), "num"), el("td", money(line.line_total), "num"),
    el("td", line.tariff_price === null ? "hors tarif" : money(line.tariff_price), "num"),
    el("td", gap, line.gap_pct !== null && line.gap_pct > PRICE_ALERT_PCT ? "num ko" : "num"),
  );
  return row;
}

function invoiceCard(invoice) {
  const card = el("details", null, "card wide alert-group");
  card.open = invoice.anomalies.length > 0;
  const when = invoice.date ? dateFormat.format(localDate(invoice.date)) : "date illisible";
  const summary = el("summary",
    `${invoice.number || invoice.file_id} · ${invoice.supplier || "fournisseur illisible"} · ${when} · `
    + `${money(invoice.total_ttc)} TTC`);
  summary.append(el("span", invoice.anomalies.length, invoice.anomalies.length ? "count" : "count zero"));
  card.append(summary);

  const table = el("table", null, "data");
  const head = el("thead");
  const headRow = el("tr");
  ["Réf.", "Désignation", "Qté", "PU HT", "Total HT", "Tarif Bruno", "Écart"].forEach((title, index) => {
    headRow.append(el("th", title, index >= 2 ? "num" : undefined));
  });
  head.append(headRow);
  const body = el("tbody");
  body.append(...invoice.lines.map(invoiceLineRow));
  const wrap = el("div", null, "table-scroll");
  table.append(head, body);
  wrap.append(table);
  card.append(wrap);
  card.append(el("p",
    `Total HT lu ${money(invoice.total_ht)}, recalculé ${money(invoice.computed_total_ht)} · `
    + `TVA ${invoice.vat_rate === null ? "—" : `${invoice.vat_rate} %`} ${money(invoice.vat)} · `
    + `fichier scan_…${invoice.file_id}`, "meta"));
  if (invoice.anomalies.length) {
    const list = el("ul");
    list.append(...invoice.anomalies.map((a) => el("li",
      `${INVOICE_ANOMALY_LABELS[a.code] || a.code} : ${a.detail}`)));
    card.append(list);
  } else {
    card.append(el("p", "Rien à signaler.", "meta"));
  }
  return card;
}

async function loadInvoices() {
  if (invoicesView.loaded) return;
  invoicesView.loaded = true;
  const error = document.getElementById("invoices-error");
  error.hidden = true;
  try {
    const data = await getJson("/api/factures");
    showReaders(data.comparison);
    const flagged = data.invoices.filter((invoice) => invoice.anomalies.length).length;
    const reader = data.invoices.length ? READER_LABELS[data.invoices[0].reader] || data.invoices[0].reader : "";
    document.getElementById("invoices-summary").textContent = data.invoices.length
      ? `${data.invoices.length} factures lues par ${reader}, ${flagged} à vérifier.`
      : "Aucune facture chargée.";
    document.getElementById("invoice-cards").replaceChildren(...data.invoices.map(invoiceCard));
  } catch (failure) {
    invoicesView.loaded = false;
    error.textContent = `${failure.message} Rechargez la page dans un instant.`;
    error.hidden = false;
  }
}

// ---------- Pré-devis ----------

const preQuote = { products: [], current: null, listed: false };
const USAGE_LABELS = { residential: "habitation", professional: "local professionnel" };

async function sendJson(url, method, body) {
  const response = await fetch(url, {
    method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "Saisie invalide.";
    throw new Error(response.status === 503 && !data.detail ? "Service indisponible." : detail);
  }
  return data;
}

function showPreQuoteError(id, message) {
  const node = document.getElementById(id);
  node.textContent = message;
  node.hidden = !message;
}

async function loadProducts() {
  if (preQuote.products.length) return;
  preQuote.products = await getJson("/api/referentiel/produits?limit=50");
  preQuote.products.sort((a, b) => a.ref.localeCompare(b.ref));
}

function productSelect(ref, disabled) {
  const select = el("select");
  select.append(new Option("— aucun produit —", ""));
  preQuote.products.forEach((p) => select.append(new Option(`${p.ref} · ${p.designation || p.category}`, p.ref)));
  if (ref && !preQuote.products.some((p) => p.ref === ref)) select.append(new Option(`${ref} (inconnu)`, ref));
  select.value = ref || "";
  select.disabled = disabled;
  return select;
}

function lineRow(input, priced, locked) {
  const row = el("tr");
  const desc = el("input", null, "desc");
  desc.value = input.description;
  desc.maxLength = 300;
  desc.disabled = locked;
  const qty = el("input", null, "qty");
  qty.type = "number";
  qty.min = "0";
  qty.step = "any";
  qty.value = input.quantity ?? "";
  qty.disabled = locked;
  const remove = el("button", "✕", "secondary");
  remove.type = "button";
  remove.title = "Retirer la ligne";
  remove.hidden = locked;
  remove.addEventListener("click", () => row.remove());
  const vat = priced && priced.vat_rate !== null ? `${String(priced.vat_rate).replace(".", ",")} %` : "—";
  const cells = [el("td"), el("td"), el("td", null, "num"),
    el("td", money(priced?.sale_price_ht), "num"), el("td", money(priced?.install_ht), "num"),
    el("td", money(priced?.total_ht), "num"), el("td", vat, "num"), el("td")];
  cells[0].append(desc);
  cells[1].append(productSelect(input.ref, locked));
  cells[2].append(qty);
  cells[7].append(remove);
  row.append(...cells);
  return row;
}

function messageList(title, items, className) {
  if (!items.length) return [];
  const block = el("div");
  block.append(el("h4", title));
  const list = el("ul", null, className);
  list.append(...items.map((item) => el("li", item)));
  block.append(list);
  return [block];
}

function showSheet(quote) {
  preQuote.current = quote;
  const locked = quote.status === "valide";
  const p = quote.pricing;
  document.getElementById("pq-sheet").hidden = false;
  const banner = document.getElementById("pq-status");
  banner.className = `pq-status ${locked ? "validated" : "draft"}`;
  banner.textContent = locked
    ? `Fiche n° ${quote.id} validée par Bruno le ${new Date(quote.validated_at).toLocaleString("fr-FR")} : prix figés.`
    : `Fiche n° ${quote.id} : brouillon, non validé. Aucun prix ne doit partir chez le client avant validation.`;
  const client = document.getElementById("pq-client");
  client.value = quote.input.client || "";
  client.disabled = locked;
  const c = quote.input.context;
  const dwelling = document.getElementById("pq-dwelling");
  dwelling.value = c.dwelling_over_2_years === null ? "" : String(c.dwelling_over_2_years);
  const usage = document.getElementById("pq-usage");
  usage.value = c.usage || "";
  [["pq-lift", c.floor_without_lift], ["pq-removal", c.full_removal], ["pq-centre", c.city_centre]]
    .forEach(([id, on]) => { document.getElementById(id).checked = on; });
  [dwelling, usage, ...["pq-lift", "pq-removal", "pq-centre"].map((id) => document.getElementById(id))]
    .forEach((node) => { node.disabled = locked; });
  document.querySelector("#pq-lines tbody").replaceChildren(
    ...quote.input.lines.map((line, index) => lineRow(line, p.lines[index], locked)));

  const totals = document.getElementById("pq-totals");
  const parts = [el("span", `Total HT `), el("span", `TVA ${money(p.total_vat)}`), el("span", "Total TTC ")];
  parts[0].append(el("strong", money(p.total_ht)));
  parts[2].append(el("strong", money(p.total_ttc)));
  if (p.surcharges.length) parts.push(el("span", `Majoration du temps de pose : +${p.surcharge_pct} %`));
  totals.replaceChildren(...parts);
  document.getElementById("pq-messages").replaceChildren(
    ...messageList("À confirmer avec le client", quote.input.questions),
    ...messageList("Points bloquants ou à vérifier", p.warnings, "ko"),
    ...messageList("Pour information", p.infos));

  document.getElementById("pq-add").hidden = locked;
  document.getElementById("pq-recompute").hidden = locked;
  const validate = document.getElementById("pq-validate");
  validate.hidden = locked;
  validate.title = p.complete ? "" : "Complétez produits, quantités et contexte, puis recalculez.";
  document.getElementById("pq-print").hidden = !locked;
  const seconds = quote.duration_ms === null ? "" : ` en ${(quote.duration_ms / 1000).toFixed(1).replace(".", ",")} s`;
  document.getElementById("pq-meta").textContent =
    `Lu par ${quote.model || "le modèle"}${seconds} · prix, TVA et majorations calculés par le code (référentiel).`;
  showPreQuoteError("pq-error", "");
}

function collectInput() {
  const flag = (id) => document.getElementById(id).checked;
  const dwelling = document.getElementById("pq-dwelling").value;
  const lines = [...document.querySelectorAll("#pq-lines tbody tr")].map((row) => {
    const qty = row.querySelector("input.qty").value;
    return {
      description: row.querySelector("input.desc").value.trim() || "ouvrage",
      ref: row.querySelector("select").value || null,
      quantity: qty === "" ? null : Number(qty),
    };
  });
  return {
    client: document.getElementById("pq-client").value.trim() || null,
    context: {
      dwelling_over_2_years: dwelling === "" ? null : dwelling === "true",
      usage: document.getElementById("pq-usage").value || null,
      floor_without_lift: flag("pq-lift"), full_removal: flag("pq-removal"), city_centre: flag("pq-centre"),
    },
    lines,
    questions: preQuote.current.input.questions,
  };
}

async function saveSheet() {
  const quote = await sendJson(`/api/pre-devis/${preQuote.current.id}`, "PUT", collectInput());
  showSheet(quote);
  return quote;
}

async function listPreQuotes() {
  const quotes = await getJson("/api/pre-devis");
  const list = document.getElementById("pq-list");
  if (!quotes.length) {
    list.replaceChildren(el("li", "Aucune fiche pour l'instant.", "meta"));
    return;
  }
  list.replaceChildren(...quotes.map((q) => {
    const item = el("li");
    const link = el("a", `Fiche n° ${q.id} · ${q.client || "client non précisé"}`);
    link.href = "#pre-devis";
    link.addEventListener("click", async (event) => {
      event.preventDefault();
      try {
        await loadProducts();
        showSheet(await getJson(`/api/pre-devis/${q.id}`));
      } catch (failure) {
        showPreQuoteError("pq-error", failure.message);
      }
    });
    item.append(link, ` · ${new Date(q.created_at).toLocaleDateString("fr-FR")} · ${money(q.total_ht)} HT · `
      + (q.status === "valide" ? "validée" : q.complete ? "brouillon complet" : "brouillon à compléter"));
    return item;
  }));
}

function setupDictation() {
  const button = document.getElementById("dictate");
  const statusNode = document.getElementById("dictate-status");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) {
    button.disabled = true;
    statusNode.textContent = "Dictée non disponible dans ce navigateur (Chrome ou Edge requis).";
    return;
  }
  const recognition = new Recognition();
  recognition.lang = "fr-FR";
  recognition.continuous = true;
  recognition.interimResults = false;
  let listening = false;
  recognition.addEventListener("result", (event) => {
    const note = document.getElementById("note");
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      if (event.results[i].isFinal) note.value = `${note.value}${note.value ? " " : ""}${event.results[i][0].transcript.trim()}`;
    }
  });
  recognition.addEventListener("end", () => {
    listening = false;
    button.textContent = "🎤 Dicter";
    statusNode.textContent = "";
  });
  recognition.addEventListener("error", (event) => {
    statusNode.textContent = `Dictée interrompue (${event.error}).`;
  });
  button.addEventListener("click", () => {
    if (listening) {
      recognition.stop();
      return;
    }
    listening = true;
    button.textContent = "⏹ Arrêter";
    statusNode.textContent = "Parlez : la transcription s'ajoute à la note.";
    recognition.start();
  });
}

function setupPreQuote() {
  setupDictation();
  document.getElementById("note-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.target.querySelector("button[type=submit]");
    button.disabled = true;
    button.textContent = "Lecture de la note…";
    showPreQuoteError("note-error", "");
    try {
      await loadProducts();
      showSheet(await sendJson("/api/pre-devis", "POST", { note: document.getElementById("note").value }));
      listPreQuotes();
    } catch (failure) {
      showPreQuoteError("note-error", failure.message);
    } finally {
      button.disabled = false;
      button.textContent = "Préparer la fiche";
    }
  });
  document.getElementById("pq-add").addEventListener("click", () => {
    document.querySelector("#pq-lines tbody").append(lineRow({ description: "", ref: null, quantity: 1 }, null, false));
  });
  document.getElementById("pq-recompute").addEventListener("click", async () => {
    try {
      await saveSheet();
      listPreQuotes();
    } catch (failure) {
      showPreQuoteError("pq-error", failure.message);
    }
  });
  document.getElementById("pq-validate").addEventListener("click", async () => {
    try {
      const saved = await saveSheet();
      if (!saved.pricing.complete) {
        showPreQuoteError("pq-error", "Fiche incomplète : corrigez les points bloquants, puis validez.");
        return;
      }
      if (!window.confirm(`Valider la fiche n° ${saved.id} pour ${money(saved.pricing.total_ttc)} TTC ? Les prix seront figés.`)) return;
      showSheet(await sendJson(`/api/pre-devis/${saved.id}/valider`, "POST"));
      listPreQuotes();
    } catch (failure) {
      showPreQuoteError("pq-error", failure.message);
    }
  });
  document.getElementById("pq-print").addEventListener("click", () => window.print());
}

async function loadPreQuotes() {
  if (preQuote.listed) return;
  preQuote.listed = true;
  try {
    await listPreQuotes();
  } catch (failure) {
    preQuote.listed = false;
    document.getElementById("pq-list").replaceChildren(el("li", failure.message, "ko"));
  }
}

function onViewChange() {
  showView();
  if (location.hash === "#tableau-de-bord") loadDashboard();
  if (location.hash === "#comptabilite") loadAccounting();
  if (location.hash === "#alertes") loadAlerts();
  if (location.hash === "#factures") loadInvoices();
  if (location.hash === "#pre-devis") loadPreQuotes();
}

window.addEventListener("hashchange", onViewChange);
showView();
setupLogin();
setupQuestion();
setupDashboard();
setupPreQuote();
startSession();
