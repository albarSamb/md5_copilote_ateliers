const SERVICE_LABELS = { postgres: "Base SQL (Postgres)", neo4j: "Graphe (Neo4j)" };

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

showHealth();
