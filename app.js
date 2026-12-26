const select = (selector) => document.querySelector(selector);
const notice = select("#notice");
const modal = select("#incident-modal");
const report = select("#report");
const transitions = { Open: "Investigating", Investigating: "Resolved" };
const localTime = (value) => new Date(value).toLocaleString();

function element(name, text, classes) {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (classes) node.className = classes;
  return node;
}

async function api(path, method = "GET", data) {
  const response = await fetch(path, {
    method,
    ...(data && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Request failed.");
  return body;
}

function message(text, error = false) {
  notice.textContent = text;
  notice.classList.toggle("error", error);
}

function drawChart(history) {
  const svgNS = "http://www.w3.org/2000/svg";
  const chart = document.createElementNS(svgNS, "svg");
  chart.setAttribute("class", "chart");
  chart.setAttribute("viewBox", "0 0 220 72");
  chart.setAttribute("preserveAspectRatio", "none");
  chart.setAttribute("role", "img");
  chart.setAttribute("aria-label", "Simulated latency samples in milliseconds: " +
    history.map(({ latency }) => latency).join(", "));
  const line = document.createElementNS(svgNS, "polyline");
  const points = history.map(({ latency }, index) =>
    [2 + 216 * index / Math.max(1, history.length - 1), 68 - Math.min(700, latency) / 700 * 64].join(",")
  );
  line.setAttribute("points", points.join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2.5");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  chart.append(line);
  return chart;
}

function serviceCard(service) {
  const card = element("article", undefined, "card");
  const metrics = element("dl", undefined, "metrics");
  for (const [label, value] of [["Latency", service.latency + " ms"], ["Errors", service.errors + "%"]]) {
    const metric = element("div");
    metric.append(element("dt", label), element("dd", value));
    metrics.append(metric);
  }
  card.append(
    element("span", service.status, "tag " + service.status.toLowerCase()),
    element("h3", service.name),
    element("p", service.category, "category"),
    metrics,
    drawChart(service.history),
    element("p", "Latency · 0–700 ms", "chart-label"),
  );
  return card;
}

function incidentCard(incident) {
  const card = element("article", undefined, "incident");
  const row = element("div", undefined, "incident-row");
  const title = element("div");
  title.append(
    element("h3", "#" + incident.id + " · " + incident.title),
    element("small", [incident.service_name, incident.severity, localTime(incident.created_at)].join(" · ")),
    element("span", incident.state, "tag " + incident.state.toLowerCase()),
  );
  row.append(title);
  const next = transitions[incident.state];
  if (next) {
    const button = element("button", next === "Resolved" ? "Resolve incident" : "Start investigation");
    button.addEventListener("click", () => run(button, async () => {
      await api("/api/incidents/" + incident.id, "PATCH", { state: next });
      await refresh();
      select("#incident-" + incident.id + " summary")?.focus();
      message("Incident #" + incident.id + " marked " + next.toLowerCase() + ".");
    }));
    row.append(button);
  }
  const details = element("details");
  const events = element("ul");
  for (const event of incident.events) {
    events.append(element("li", event.state + " · " + localTime(event.recorded_at)));
  }
  details.append(element("summary", "View timeline"), events);
  card.id = "incident-" + incident.id;
  card.append(row, details);
  return card;
}

async function refresh() {
  const { services, incidents } = await api("/api/dashboard");
  const summary = [
    ["Services monitored", services.length],
    ["Services needing attention", services.filter((service) => service.status !== "Healthy").length],
    ["Active incidents", incidents.filter((incident) => incident.state !== "Resolved").length],
  ].map(([label, count]) => {
    const card = element("div", undefined, "card");
    card.append(element("span", label), element("strong", count));
    return card;
  });
  select("#summary").replaceChildren(...summary);
  select("#service-list").replaceChildren(...services.map(serviceCard));
  const servicePicker = select("#service-select");
  const previousService = servicePicker.value;
  servicePicker.replaceChildren(...services.map((service) => new Option(service.name, service.id)));
  if (services.some((service) => service.id === previousService)) servicePicker.value = previousService;
  select("#incident-list").replaceChildren(...incidents.map(incidentCard));
}

async function run(button, action, fail = (error) => message(error.message, true)) {
  button.disabled = true;
  try {
    await action();
  } catch (error) {
    fail(error);
  } finally {
    button.disabled = false;
  }
}

select("#open-form").disabled = true;
select("#open-form").addEventListener("click", () => {
  select("#form-error").textContent = "";
  modal.showModal();
});
select("#close-form").addEventListener("click", () => modal.close());
report.addEventListener("submit", (event) => {
  event.preventDefault();
  select("#form-error").textContent = "";
  run(event.submitter, async () => {
    const incident = await api("/api/incidents", "POST", Object.fromEntries(new FormData(report)));
    modal.close();
    report.reset();
    await refresh();
    message("Incident #" + incident.id + " created.");
    select("#incident-" + incident.id).scrollIntoView({ block: "nearest" });
  }, (error) => {
    if (modal.open) select("#form-error").textContent = error.message;
    else message(error.message, true);
  });
});
select("#simulate").addEventListener("submit", (event) => {
  event.preventDefault();
  run(event.submitter, async () => {
    await api("/api/simulate", "POST", Object.fromEntries(new FormData(event.target)));
    await refresh();
    select("#open-form").disabled = false;
    message("Simulated telemetry updated.");
  });
});
refresh().then(() => { select("#open-form").disabled = false; })
  .catch((error) => message(error.message, true));
