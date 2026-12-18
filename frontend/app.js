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

window.addEventListener("hashchange", showView);
showView();
showHealth();
setupQuestion();
