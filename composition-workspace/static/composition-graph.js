function renderDependencyGraph(graph) {
  if (!graph.nodes.length) return null;

  const section = document.createElement("section");
  section.className = "dependency-graph";
  const title = document.createElement("h3");
  title.textContent = "Dependency graph";
  section.setAttribute("aria-label", title.textContent);
  const viewport = document.createElement("div");
  viewport.className = "dependency-graph-viewport";
  const stage = document.createElement("div");
  stage.className = "dependency-graph-stage";
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  const detail = document.createElement("p");
  detail.className = "dependency-graph-detail";
  detail.setAttribute("role", "status");
  detail.textContent = "Select a capability to inspect its connections.";

  const nodes = new Map(graph.nodes.map(node => [node.capability_id, node]));
  const levels = new Map();
  const dependencies = new Map();
  for (const edge of graph.edges) {
    if (nodes.has(edge.source) && nodes.has(edge.target)) {
      if (!dependencies.has(edge.source)) dependencies.set(edge.source, []);
      dependencies.get(edge.source).push(edge.target);
    }
  }
  for (const id of graph.execution_order) {
    const required = dependencies.get(id) ?? [];
    levels.set(id, required.reduce((level, target) => Math.max(level, (levels.get(target) ?? 0) + 1), 0));
  }
  const rows = new Map();
  const positions = new Map();
  const buttons = new Map();
  const width = 150;
  const height = 62;
  stage.append(canvas);

  for (const [id, node] of nodes) {
    const level = levels.get(id) ?? 0;
    const row = rows.get(level) ?? 0;
    rows.set(level, row + 1);
    const point = { x: 12 + level * 198, y: 12 + row * 82 };
    positions.set(id, point);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "dependency-graph-node";
    button.style.left = `${point.x}px`;
    button.style.top = `${point.y}px`;
    button.style.width = `${width}px`;
    button.style.height = `${height}px`;
    button.setAttribute("aria-pressed", "false");
    const name = document.createElement("strong");
    name.textContent = node.name;
    const version = document.createElement("span");
    version.textContent = `${node.version} · ${node.selection_role === "primary" ? "Primary" : "Dependency"}`;
    button.append(name, version);
    stage.append(button);
    buttons.set(id, button);
    button.addEventListener("click", () => selectNode(id));
  }

  canvas.width = Math.max(...Array.from(positions.values(), point => point.x)) + width + 12;
  canvas.height = Math.max(...Array.from(positions.values(), point => point.y)) + height + 12;
  stage.style.width = `${canvas.width}px`;
  stage.style.height = `${canvas.height}px`;

  function drawConnections(activeId) {
    const context = canvas.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    for (const edge of graph.edges) {
      const dependent = positions.get(edge.source);
      const required = positions.get(edge.target);
      if (!dependent || !required) continue;
      const highlighted = activeId === edge.source || activeId === edge.target;
      const forward = dependent.x > required.x;
      const start = { x: required.x + width, y: required.y + height / 2 };
      const end = { x: forward ? dependent.x - 2 : dependent.x + width + 2, y: dependent.y + height / 2 };
      const bend = forward ? (start.x + end.x) / 2 : Math.max(start.x, end.x) + 10;
      context.strokeStyle = highlighted ? "#1d4d79" : "#97acc4";
      context.lineWidth = highlighted ? 3 : 2;
      context.setLineDash(edge.optional ? [4, 4] : []);
      context.beginPath();
      context.moveTo(start.x, start.y);
      context.bezierCurveTo(bend, start.y, bend, end.y, end.x, end.y);
      context.stroke();
      context.setLineDash([]);
      const arrow = forward ? -5 : 5;
      context.beginPath();
      context.moveTo(end.x + arrow, end.y - 4);
      context.lineTo(end.x, end.y);
      context.lineTo(end.x + arrow, end.y + 4);
      context.stroke();
    }
  }

  function selectNode(id) {
    for (const [key, button] of buttons) button.setAttribute("aria-pressed", String(key === id));
    const links = graph.edges.filter(edge => edge.source === id || edge.target === id);
    const nameOf = key => nodes.get(key)?.name ?? key;
    detail.textContent = links.length
      ? links.map(edge => `${nameOf(edge.source)} requires ${nameOf(edge.target)} ${edge.version_constraint}${edge.optional ? " (optional)" : ""}.`).join(" ")
      : `${nameOf(id)} has no dependency links in this graph.`;
    drawConnections(id);
  }

  drawConnections();
  viewport.append(stage);
  section.append(title, viewport, detail);
  return section;
}
