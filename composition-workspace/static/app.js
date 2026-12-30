
const API = "";

const state = {
  currentUserId: null,
  documents: [],
  selectedDocId: null,
  tasks: [],
};

async function bootstrapUser() {
  let userId = localStorage.getItem("cwcc_user_id");
  if (userId) {
    state.currentUserId = parseInt(userId, 10);
    return;
  }
  const users = await fetchJSON("/users");
  if (users.length > 0) {
    state.currentUserId = users[0].id;
  } else {
    const created = await fetchJSON("/users", {
      method: "POST",
      body: JSON.stringify({ name: "You", email: `you-${Date.now()}@local.workspace`, role: "writer" }),
    });
    state.currentUserId = created.id;
  }
  localStorage.setItem("cwcc_user_id", state.currentUserId);
}

async function fetchJSON(path, options = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`${res.status}: ${errText}`);
  }
  if (res.status === 204) return null;
  return res.json();
}

function timeAgo(iso) {
  const diff = (Date.now() - new Date(iso + "Z").getTime()) / 1000;
  if (diff < 60) return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function switchMode(mode) {
  document.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode);
    b.setAttribute("aria-selected", b.dataset.mode === mode ? "true" : "false");
  });
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.getElementById(`view-${mode}`).classList.add("active");
  if (mode === "console") loadConsole();
  if (mode === "composer") loadRegistrySnapshots();
}

document.querySelectorAll(".mode-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchMode(btn.dataset.mode));
});

const capabilitySearch = document.getElementById("capabilitySearch");
const capabilityStatus = document.getElementById("capabilityStatus");
const capabilityResults = document.getElementById("capabilityResults");
const compositionSelection = document.getElementById("compositionSelection");
const selectionStatus = document.getElementById("selectionStatus");
const compositionObjective = document.getElementById("compositionObjective");
const draftObjective = document.getElementById("draftObjective");
const draftNextStep = document.getElementById("draftNextStep");
const snapshotPicker = document.getElementById("registrySnapshot");
const reloadSnapshots = document.getElementById("reloadSnapshots");
const validateDraft = document.getElementById("validateDraft");
const localDemoOptions = document.getElementById("localDemoOptions");
const demoDenyPermissions = document.getElementById("demoDenyPermissions");
const compositionReview = document.getElementById("compositionReview");
const compositionReviewStatus = document.getElementById("compositionReviewStatus");
const compositionReviewDetails = document.getElementById("compositionReviewDetails");
const saveCompositionForm = document.getElementById("saveCompositionForm");
const saveCompositionTarget = document.getElementById("saveCompositionTarget");
let validatedDraft;
const discoveryRequestId = document.getElementById("discoveryRequestId");
const discoveryOutcome = document.getElementById("discoveryOutcome");
const refreshComposerHealth = document.getElementById("refreshComposerHealth");
const selectedCapabilities = new Map();
let capabilityRequest;
let validationRequest;
let registrySnapshotId = "";
let localDemoSnapshotId = "";

function clearValidation() {
  validationRequest?.abort();
  validationRequest = undefined;
  compositionReview.hidden = true;
  compositionReviewDetails.replaceChildren();
  validatedDraft = undefined;
  saveCompositionForm.hidden = true;
  document.getElementById("saveCompositionStatus").textContent = "";
}

function updateDraftReview() {
  const objective = compositionObjective.value.trim();
  draftObjective.textContent = objective || "Write a goal above to start.";
  if (!objective) {
    draftNextStep.textContent = "Start by writing your goal.";
  } else if (selectedCapabilities.size === 0) {
    draftNextStep.textContent = "Search the registry and add a capability to your draft.";
  } else {
    draftNextStep.textContent = "Validate the draft to see the resolved versions and dependencies.";
  }
  validateDraft.disabled = !objective || !selectedCapabilities.size || !registrySnapshotId || Boolean(validationRequest);
  localDemoOptions.hidden = !localDemoSnapshotId || registrySnapshotId !== localDemoSnapshotId;
}

compositionObjective.addEventListener("input", () => {
  clearValidation();
  updateDraftReview();
});
demoDenyPermissions.addEventListener("change", () => {
  clearValidation();
  updateDraftReview();
});

function renderCompositionSelection(message) {
  compositionSelection.replaceChildren();
  for (const [key, capability] of selectedCapabilities) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    const remove = document.createElement("button");
    title.textContent = capability.name;
    remove.className = "btn-ghost";
    remove.type = "button";
    remove.textContent = "Remove";
    remove.setAttribute("aria-label", `Remove ${capability.name}`);
    remove.addEventListener("click", () => {
      selectedCapabilities.delete(key);
      clearValidation();
      renderCompositionSelection();
    });
    item.append(title, document.createElement("br"), remove);
    compositionSelection.append(item);
  }

  const count = selectedCapabilities.size;
  selectionStatus.textContent = message || (count
    ? `${count} ${count === 1 ? "capability" : "capabilities"} selected.`
    : "Add capabilities from your search results.");
  updateDraftReview();
  for (const button of capabilityResults.querySelectorAll("[data-capability-key]")) {
    const selected = selectedCapabilities.has(button.dataset.capabilityKey);
    button.disabled = selected;
    button.textContent = selected ? "Selected" : "Add to draft";
  }
}

function renderCapabilityDetails(capability) {
  const panel = document.createElement("details");
  panel.className = "capability-details";
  const summary = document.createElement("summary");
  summary.textContent = "View capability details";
  panel.append(summary);

  const fields = [
    ["Capability ID", capability.capability_id],
    ["Version", capability.version],
    ["Status", capability.status],
    ["Interfaces", capability.interfaces.map(item => `${item.name} · ${item.kind} · ${item.version}`)],
    ["Dependencies", capability.dependencies.map(item => `${item.capability_id} ${item.version_constraint}${item.optional ? " (optional)" : ""}`)],
    ["Allowed actions", capability.authority_limits.owned_actions],
    ["Prohibited actions", capability.authority_limits.prohibited_actions],
    ["Required permissions", capability.authority_limits.required_permissions],
  ];
  const list = document.createElement("dl");
  for (const [label, value] of fields) {
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = label;
    definition.textContent = Array.isArray(value)
      ? value.join("\n") || "None declared"
      : value ?? "Unavailable from the registry";
    list.append(term, definition);
  }
  panel.append(list);
  return panel;
}

async function loadRegistrySnapshots() {
  if (reloadSnapshots.disabled) return;
  reloadSnapshots.disabled = true;
  try {
    const [snapshots, demo] = await Promise.all([
      fetchJSON("/composer/snapshots", { cache: "no-store" }),
      fetchJSON("/composer/local-demo", { cache: "no-store" }).catch(() => null),
    ]);
    localDemoSnapshotId = demo?.snapshot_id || "";
    const last = snapshots[0];
    document.getElementById("latestSnapshotTime").textContent = last
      ? `${last.snapshot_id} · ${last.created_at}`
      : "No snapshots recorded";
    document.getElementById("workspaceAccess").textContent = localDemoSnapshotId
      ? "Local demo enabled · BIQOS identity unavailable"
      : "BIQOS identity is not connected";
    snapshotPicker.replaceChildren();
    for (const snapshot of snapshots) {
      const option = document.createElement("option");
      option.value = snapshot.snapshot_id;
      option.textContent = `${snapshot.snapshot_id} · ${snapshot.source}`;
      snapshotPicker.append(option);
    }
    if (snapshots.some(snapshot => snapshot.snapshot_id === registrySnapshotId)) {
      snapshotPicker.value = registrySnapshotId;
    }
    snapshotPicker.disabled = snapshots.length === 0;
    selectRegistrySnapshot();
  } catch {
    capabilityStatus.dataset.state = "warning";
    capabilityStatus.textContent = "Could not load registry snapshots. Check the Composer service and refresh.";
  } finally {
    reloadSnapshots.disabled = false;
  }
}

function selectRegistrySnapshot() {
  if (registrySnapshotId !== snapshotPicker.value) {
    registrySnapshotId = snapshotPicker.value;
    const cleared = selectedCapabilities.size > 0;
    selectedCapabilities.clear();
    clearValidation();
    renderCompositionSelection(cleared ? "Snapshot changed. Add capabilities from the new snapshot." : undefined);
  }
  updateDraftReview();
  loadCapabilities();
}

snapshotPicker.addEventListener("change", selectRegistrySnapshot);
reloadSnapshots.addEventListener("click", loadRegistrySnapshots);

function appendReviewGroup(title, items) {
  if (!items.length) return;
  const group = document.createElement("details");
  group.className = "composition-result-group";
  const label = document.createElement("summary");
  label.textContent = title;
  const list = document.createElement("ol");
  for (const text of items) {
    const item = document.createElement("li");
    item.textContent = text;
    list.append(item);
  }
  group.append(label, list);
  compositionReviewDetails.append(group);
}

validateDraft.addEventListener("click", async () => {
  if (validateDraft.disabled) return;
  clearValidation();
  const controller = new AbortController();
  validationRequest = controller;
  updateDraftReview();
  compositionReview.hidden = false;
  compositionReviewStatus.dataset.state = "loading";
  compositionReviewStatus.textContent = "Validating your draft…";
  const objective = compositionObjective.value.trim();
  const requiredCapabilities = [...selectedCapabilities.keys()].sort();
  const isLocalDemo = localDemoSnapshotId === registrySnapshotId;
  const draft = {
    snapshot_id: registrySnapshotId,
    objective: { title: objective, description: objective, required_capabilities: requiredCapabilities },
  };
  try {
    const config = await fetchJSON(isLocalDemo ? "/composer/local-demo/validate" : "/composer/compose", {
      method: "POST",
      signal: controller.signal,
      body: JSON.stringify(isLocalDemo ? {
        title: objective,
        required_capabilities: requiredCapabilities,
        deny_permissions: demoDenyPermissions.checked,
      } : { ...draft, save: false }),
    });
    if (controller.signal.aborted) return;
    compositionReviewStatus.dataset.state = config.is_valid ? "ready" : "warning";
    compositionReviewStatus.textContent = config.is_valid
      ? "Draft passed validation."
      : "Draft needs changes. Review the issues below.";
    const graph = config.graph;
    appendReviewGroup("Validation issues", config.diagnostics.map(issue => issue.message));
    const visual = renderDependencyGraph(graph);
    if (visual) compositionReviewDetails.append(visual);
    appendReviewGroup("Resolved capabilities", graph.nodes.map(node => `${node.name} · ${node.version} · ${node.selection_role === "primary" ? "Primary" : "Dependency"}`));
    appendReviewGroup("Dependency links", graph.edges.map(edge => `${edge.source} requires ${edge.target} ${edge.version_constraint}${edge.optional ? " (optional)" : ""}`));
    appendReviewGroup("Dependency order", graph.execution_order);
    appendReviewGroup("Selection decisions", config.decisions.map(decision => `${decision.capability_id} ${decision.version} · ${decision.explanation}`));
    compositionReviewDetails.querySelector("details")?.setAttribute("open", "");
    if (config.is_valid && !isLocalDemo) {
      validatedDraft = draft;
      saveCompositionForm.hidden = false;
      loadSavedCompositions();
    }
  } catch {
    if (controller.signal.aborted) return;
    compositionReviewStatus.dataset.state = "warning";
    compositionReviewStatus.textContent = "Could not validate this draft. Check the selected snapshot and try again.";
  } finally {
    if (validationRequest === controller) {
      validationRequest = undefined;
      updateDraftReview();
    }
  }
});

const savedCompositions = document.getElementById("savedCompositions");
const savedPicker = document.getElementById("savedCompositionPicker");
const revisionPicker = document.getElementById("savedRevisionPicker");
const comparePicker = document.getElementById("compareRevisionPicker");
const savedStatus = document.getElementById("savedCompositionStatus");
const savedDetails = document.getElementById("savedRevisionDetails");
const savedActions = document.getElementById("savedRevisionActions");
const savedResult = document.getElementById("savedRevisionResult");
let savedRecords = [];
let savedListRequest = 0;
let savedRevisionRequest = 0;
let revisionActionRequest = 0;

function setOptions(select, entries, selected) {
  select.replaceChildren();
  for (const [value, label] of entries) select.append(new Option(label, value));
  if (entries.some(([value]) => String(value) === String(selected))) select.value = selected;
}

async function loadSavedCompositions(preferredId = savedPicker.value) {
  const request = ++savedListRequest;
  try {
    const records = await fetchJSON("/composer/compositions?tenant_id=default", { cache: "no-store" });
    if (request !== savedListRequest) return;
    savedRecords = records;
    const entries = savedRecords.map(item => [item.composition_id, item.title]);
    setOptions(saveCompositionTarget, [["", "New composition"], ...entries], saveCompositionTarget.value);
    setOptions(savedPicker, entries, preferredId);
    savedPicker.disabled = !entries.length;
    loadRevisionOptions();
  } catch {
    if (request === savedListRequest) savedStatus.textContent = "Could not load saved compositions.";
  }
}

function loadRevisionOptions() {
  const current = savedRecords.find(item => item.composition_id === savedPicker.value);
  const revisions = Array.from({ length: current?.current_version ?? 0 }, (_, index) => {
    const version = index + 1;
    return [version, `Revision ${version}`];
  });
  setOptions(revisionPicker, revisions, current?.current_version);
  setOptions(comparePicker, revisions, Math.max(1, (current?.current_version ?? 1) - 1));
  revisionPicker.disabled = !revisions.length;
  showSavedRevision();
}

function savedRevisionPath() {
  return `/composer/compositions/${encodeURIComponent(savedPicker.value)}`;
}

async function showSavedRevision() {
  const request = ++savedRevisionRequest;
  savedDetails.replaceChildren();
  savedActions.hidden = true;
  savedResult.hidden = true;
  if (!savedPicker.value || !revisionPicker.value) {
    savedStatus.textContent = "No saved compositions yet.";
    return;
  }
  savedStatus.textContent = "Loading revision…";
  const path = savedRevisionPath();
  const version = revisionPicker.value;
  try {
    const config = await fetchJSON(`${path}?version=${version}`);
    if (request !== savedRevisionRequest) return;
    savedStatus.textContent = `Revision ${config.version} · ${config.is_valid ? "Valid" : "Needs changes"}`;
    const objective = document.createElement("p");
    objective.textContent = config.objective.description || config.objective.title;
    const capabilities = document.createElement("ul");
    for (const node of config.graph.nodes) {
      const item = document.createElement("li");
      item.textContent = `${node.name} · ${node.version}`;
      capabilities.append(item);
    }
    savedDetails.append(objective, capabilities);
    const graph = renderDependencyGraph(config.graph);
    if (graph) savedDetails.append(graph);
    document.getElementById("exportSavedJson").href = `${path}/export?version=${version}&format=json`;
    document.getElementById("exportSavedSummary").href = `${path}/export?version=${version}&format=summary`;
    savedActions.hidden = false;
  } catch {
    if (request === savedRevisionRequest) savedStatus.textContent = "Could not open this revision.";
  }
}

async function runRevisionAction(action) {
  const request = savedRevisionRequest;
  const actionRequest = ++revisionActionRequest;
  const isCurrent = () => request === savedRevisionRequest && actionRequest === revisionActionRequest;
  const path = savedRevisionPath();
  const version = revisionPicker.value;
  savedResult.hidden = false;
  savedResult.textContent = action === "compare" ? "Comparing revisions…" : "Reproducing revision…";
  try {
    if (action === "compare") {
      const baseline = comparePicker.value;
      if (baseline === version) {
        savedResult.textContent = "Choose a different revision to compare.";
        return;
      }
      const diff = await fetchJSON(`${path}/compare?v1=${baseline}&v2=${version}`);
      if (!isCurrent()) return;
      const versions = Object.entries(diff.version_changes).map(([id, change]) => `${id} (${change.from} → ${change.to})`);
      savedResult.textContent = [
        `Revision ${baseline} → ${version}`,
        `Added: ${diff.added_capabilities.join(", ") || "None"}`,
        `Removed: ${diff.removed_capabilities.join(", ") || "None"}`,
        `Version changes: ${versions.join(", ") || "None"}`,
        `Dependency graph: ${diff.graph_hash_changed ? "Changed" : "Same"}`,
      ].join("\n");
    } else {
      const result = await fetchJSON(`${path}/reproduce?version=${version}`, { method: "POST" });
      if (isCurrent()) savedResult.textContent = result.deterministic_match
        ? "Reproduced successfully. The configuration and dependency graph hashes match."
        : "The reproduced hashes differ from the saved revision.";
    }
  } catch {
    if (isCurrent()) savedResult.textContent = "Could not complete the revision action.";
  }
}

savedCompositions.addEventListener("toggle", () => {
  if (savedCompositions.open && !savedRecords.length) loadSavedCompositions();
});
savedPicker.addEventListener("change", loadRevisionOptions);
revisionPicker.addEventListener("change", showSavedRevision);
document.getElementById("compareSavedRevision").addEventListener("click", () => runRevisionAction("compare"));
document.getElementById("reproduceSavedRevision").addEventListener("click", () => runRevisionAction("reproduce"));

saveCompositionForm.addEventListener("submit", async event => {
  event.preventDefault();
  const button = saveCompositionForm.querySelector("button");
  if (!validatedDraft || button.disabled) return;
  const draft = validatedDraft;
  const message = document.getElementById("saveCompositionStatus");
  const compositionId = saveCompositionTarget.value || `comp-${crypto.randomUUID()}`;
  button.disabled = true;
  message.textContent = "Saving…";
  try {
    const config = await fetchJSON("/composer/compose", {
      method: "POST",
      body: JSON.stringify({ ...draft, composition_id: compositionId, save: true }),
    });
    if (validatedDraft === draft) {
      message.textContent = `Revision ${config.version} saved.`;
      await loadSavedCompositions(config.composition_id);
      saveCompositionTarget.value = config.composition_id;
      savedCompositions.open = true;
    }
  } catch {
    if (validatedDraft === draft) message.textContent = "Could not save the revision.";
  } finally {
    button.disabled = false;
  }
});

capabilitySearch.addEventListener("submit", (event) => {
  event.preventDefault();
  loadCapabilities();
});

refreshComposerHealth.addEventListener("click", async () => {
  refreshComposerHealth.disabled = true;
  try {
    await Promise.all([
      checkComposerHealth("/healthz", "workspaceHealth", "Running"),
      checkComposerHealth("/readyz", "workspaceReadiness", "Ready"),
      loadIntegrationHealth(),
      loadComposerIdentity(),
    ]);
  } finally {
    refreshComposerHealth.disabled = false;
  }
});

async function loadComposerIdentity() {
  const field = document.getElementById("composerIdentity");
  try {
    const identity = await fetchJSON("/composer/identity", {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    field.textContent = `Owner: ${identity.owner} · Version: ${identity.version}`;
  } catch {
    field.textContent = "Capability identity unavailable.";
  }
}

async function loadIntegrationHealth() {
  const status = document.getElementById("integrationHealthStatus");
  const list = document.getElementById("integrationHealth");
  list.replaceChildren();
  status.textContent = "Checking reported integration status…";
  try {
    const health = await fetchJSON("/composer/health", {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    const labels = {
      blocked_external_owner: "Waiting for external access",
      blocked_live_endpoint_unconfigured: "Live endpoint is not configured",
      snapshot_ingestion_only_live_endpoint_unconfigured: "Snapshot ingestion only",
      live_configured: "Configured. Connectivity has yet to be verified here.",
    };
    for (const [service, value] of Object.entries(health.ecosystem_integrations)) {
      const name = document.createElement("dt");
      const state = document.createElement("dd");
      name.textContent = service;
      state.textContent = labels[value] ?? value;
      list.append(name, state);
    }
    status.textContent = `Reported by Composer · Correlation ID: ${health.correlation_id}`;
  } catch {
    status.textContent = "Could not load integration status.";
  }
}

async function checkComposerHealth(path, fieldId, healthyStatus) {
  const field = document.getElementById(fieldId);
  field.textContent = "Checking…";
  try {
    const response = await fetch(API + path, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    field.textContent = response.ok ? healthyStatus : "Unavailable";
  } catch {
    field.textContent = "Could not reach workspace";
  }
}

async function loadCapabilities() {
  capabilityRequest?.abort();
  const request = new AbortController();
  capabilityRequest = request;
  const params = new URLSearchParams(new FormData(capabilitySearch));
  for (const [key, value] of [...params]) {
    if (!value.trim()) params.delete(key);
  }
  capabilityResults.replaceChildren();
  if (!registrySnapshotId) {
    capabilityStatus.dataset.state = "warning";
    capabilityStatus.textContent = "No registry snapshot is available. Ask your registry operator to load an approved snapshot, then select Refresh.";
    return;
  }
  params.set("snapshot_id", registrySnapshotId);
  params.set("tenant_id", "default");
  params.set("jurisdiction", "global");
  capabilityStatus.dataset.state = "loading";
  capabilityStatus.textContent = "Loading capabilities…";
  discoveryRequestId.textContent = "Request in progress";
  discoveryOutcome.textContent = "Checking…";
  const started = performance.now();
  let outcome = "Connection failed";

  try {
    const response = await fetch(`${API}/composer/capabilities?${params}`, {
      signal: request.signal,
    });
    if (request.signal.aborted) return;
    discoveryRequestId.textContent = response.headers.get("x-request-id") || "Unavailable";
    outcome = `HTTP ${response.status}`;
    if (response.status === 503) {
      capabilityStatus.dataset.state = "warning";
      capabilityStatus.textContent = "The capability registry is unavailable. You can still write your objective and retry the search when access is restored.";
      return;
    }
    if (response.status === 401 || response.status === 403) {
      capabilityStatus.dataset.state = "warning";
      capabilityStatus.textContent = "Ask your BIQOS administrator for capability registry access, then try again.";
      return;
    }
    if (!response.ok) throw new Error("Capability search failed");

    const capabilities = await response.json();
    if (request.signal.aborted) return;
    for (const capability of capabilities) {
      const item = document.createElement("li");
      const name = document.createElement("strong");
      const metadata = document.createElement("p");
      const purpose = document.createElement("p");
      const select = document.createElement("button");
      name.textContent = `${capability.name} (${capability.version})`;
      metadata.textContent = `${capability.owner} · ${capability.layer} · ${capability.status}`;
      purpose.textContent = capability.purpose;
      select.className = "btn-ghost";
      select.type = "button";
      select.dataset.capabilityKey = capability.capability_id;
      select.addEventListener("click", () => {
        selectedCapabilities.set(select.dataset.capabilityKey, capability);
        clearValidation();
        renderCompositionSelection();
      });
      item.append(name, metadata, purpose, select);
      item.append(renderCapabilityDetails(capability));
      capabilityResults.append(item);
    }
    capabilityStatus.dataset.state = "ready";
    const count = capabilities.length;
    capabilityStatus.textContent = count
      ? `${count} ${count === 1 ? "version" : "versions"} found. Validation resolves the version for each requested capability.`
      : "No capabilities match. Try a shorter search or clear a filter.";
    renderCompositionSelection();
  } catch {
    if (request.signal.aborted) return;
    capabilityResults.replaceChildren();
    discoveryRequestId.textContent = "Unavailable";
    capabilityStatus.dataset.state = "warning";
    capabilityStatus.textContent = "Could not load capabilities. Try again.";
  } finally {
    if (!request.signal.aborted) {
      discoveryOutcome.textContent = `${outcome} · ${Math.round(performance.now() - started)} ms`;
    }
  }
}

async function loadDocuments() {
  const statusFilter = document.getElementById("statusFilter").value;
  const qs = statusFilter ? `?status=${statusFilter}` : "";
  state.documents = await fetchJSON(`/documents${qs}`);
  renderDocList();
}

function renderDocList() {
  const list = document.getElementById("docList");
  list.innerHTML = "";
  if (state.documents.length === 0) {
    list.innerHTML = `<li style="color:var(--text-dim); font-size:13px; padding:8px 0;">No manuscripts yet.</li>`;
    return;
  }
  for (const doc of state.documents) {
    const li = document.createElement("li");
    li.className = "doc-list-item" + (doc.id === state.selectedDocId ? " selected" : "");
    li.innerHTML = `
      <span class="title">${escapeHtml(doc.title || "Untitled")}</span>
      <span class="meta">
        <span class="status-badge status-${doc.status}">${doc.status.replace("_", " ")}</span>
        <span>v${doc.version}</span>
      </span>`;
    li.addEventListener("click", () => selectDocument(doc.id));
    list.appendChild(li);
  }
}

document.getElementById("statusFilter").addEventListener("change", loadDocuments);

document.getElementById("newDocFromEmpty").addEventListener("click", createDocument);
document.getElementById("newDocBtn").addEventListener("click", createDocument);

async function createDocument() {
  const buttons = [document.getElementById("newDocBtn"), document.getElementById("newDocFromEmpty")];
  const status = document.getElementById("documentActionStatus");
  if (buttons[0].disabled) return;
  buttons.forEach((button) => { button.disabled = true; });
  status.hidden = true;
  let created = false;
  try {
    const doc = await fetchJSON("/documents", {
      method: "POST",
      body: JSON.stringify({ title: "Untitled composition", content: "", owner_id: await workspaceUser }),
    });
    created = true;
    document.getElementById("statusFilter").value = "";
    await loadDocuments();
    await selectDocument(doc.id);
    document.getElementById("docTitle").focus();
  } catch {
    status.textContent = created
      ? "Document created. Refresh the list to open it."
      : "Could not create a document. Try again.";
    status.hidden = false;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

const STATUS_OPTIONS = ["draft", "in_review", "approved", "published"];

async function selectDocument(id) {
  state.selectedDocId = id;
  renderDocList();
  const doc = await fetchJSON(`/documents/${id}`);
  document.getElementById("editorEmpty").hidden = true;
  document.getElementById("editorFull").hidden = false;

  document.getElementById("docTitle").value = doc.title;
  document.getElementById("docContent").value = doc.content;
  document.getElementById("versionTag").textContent = `v${doc.version} · updated ${timeAgo(doc.updated_at)}`;

  const statusSelect = document.getElementById("docStatus");
  statusSelect.innerHTML = STATUS_OPTIONS.map(
    (s) => `<option value="${s}" ${s === doc.status ? "selected" : ""}>${s.replace("_", " ")}</option>`
  ).join("");

  await loadVersions(id);
  await loadComments(id);
}

document.getElementById("saveDocBtn").addEventListener("click", async () => {
  const id = state.selectedDocId;
  if (!id) return;
  const payload = {
    title: document.getElementById("docTitle").value,
    content: document.getElementById("docContent").value,
    status: document.getElementById("docStatus").value,
    editor_id: state.currentUserId,
  };
  await fetchJSON(`/documents/${id}`, { method: "PUT", body: JSON.stringify(payload) });
  await loadDocuments();
  await selectDocument(id);
});

document.getElementById("deleteDocBtn").addEventListener("click", async () => {
  const id = state.selectedDocId;
  if (!id) return;
  if (!confirm("Delete this manuscript permanently?")) return;
  await fetchJSON(`/documents/${id}`, { method: "DELETE" });
  state.selectedDocId = null;
  document.getElementById("editorEmpty").hidden = false;
  document.getElementById("editorFull").hidden = true;
  await loadDocuments();
});

async function loadVersions(docId) {
  const versions = await fetchJSON(`/documents/${docId}/versions`);
  const list = document.getElementById("versionList");
  list.innerHTML = versions
    .map(
      (v) =>
        `<li><span class="v-num">v${v.version_number}</span>${timeAgo(v.created_at)}
         — <a href="#" data-restore="${v.version_number}" style="color:var(--brass-dim);">restore</a></li>`
    )
    .join("") || `<li style="color:var(--paper-dim);">No versions yet.</li>`;

  list.querySelectorAll("[data-restore]").forEach((a) => {
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      const versionNum = a.dataset.restore;
      await fetchJSON(`/documents/${docId}/versions/${versionNum}/restore`, { method: "POST" });
      await selectDocument(docId);
    });
  });
}

async function loadComments(docId) {
  const comments = await fetchJSON(`/documents/${docId}/comments`);
  const list = document.getElementById("commentList");
  list.innerHTML = comments
    .map(
      (c) =>
        `<li class="${c.resolved ? "resolved" : ""}" data-id="${c.id}">
          ${escapeHtml(c.text)}
          <div style="font-size:11px; color:var(--paper-dim); margin-top:2px;">
            ${timeAgo(c.created_at)} ${!c.resolved ? '· <a href="#" data-resolve="' + c.id + '" style="color:var(--brass-dim);">resolve</a>' : ""}
          </div>
        </li>`
    )
    .join("") || `<li style="color:var(--paper-dim);">No comments yet.</li>`;

  list.querySelectorAll("[data-resolve]").forEach((a) => {
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      await fetchJSON(`/documents/comments/${a.dataset.resolve}/resolve`, { method: "PATCH" });
      await loadComments(docId);
    });
  });
}

document.getElementById("commentForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("commentInput");
  if (!input.value.trim()) return;
  await fetchJSON(`/documents/${state.selectedDocId}/comments`, {
    method: "POST",
    body: JSON.stringify({ author_id: state.currentUserId, text: input.value }),
  });
  input.value = "";
  await loadComments(state.selectedDocId);
});

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

async function loadConsole() {
  await Promise.all([loadDashboardSummary(), loadTasks(), populateTaskDocumentSelect()]);
}

async function loadDashboardSummary() {
  const summary = await fetchJSON("/dashboard/summary");
  const stats = document.getElementById("consoleStats");
  stats.innerHTML = `
    <div class="stat-card">
      <div class="num">${summary.total_documents}</div>
      <div class="label">Documents</div>
    </div>
    <div class="stat-card">
      <div class="num">${summary.total_tasks}</div>
      <div class="label">Tasks</div>
    </div>
    <div class="stat-card ${summary.overdue_tasks > 0 ? "warn" : ""}">
      <div class="num">${summary.overdue_tasks}</div>
      <div class="label">Overdue</div>
    </div>
    <div class="stat-card">
      <div class="num">${summary.total_users}</div>
      <div class="label">Collaborators</div>
    </div>`;

  const feed = document.getElementById("activityFeed");
  feed.innerHTML = summary.recent_activity
    .map(
      (a) =>
        `<li><span class="action">${a.action.replace(/_/g, " ")}</span> — ${escapeHtml(a.details)} <time>${timeAgo(a.timestamp)}</time></li>`
    )
    .join("") || `<li>No activity yet.</li>`;
}

async function loadTasks() {
  state.tasks = await fetchJSON("/tasks");
  renderBoard();
}

function renderBoard() {
  const cols = { todo: [], in_progress: [], done: [] };
  for (const t of state.tasks) cols[t.status].push(t);

  for (const status of Object.keys(cols)) {
    const col = document.getElementById(`col-${status}`);
    col.innerHTML = cols[status]
      .map((t) => {
        const overdue =
          t.due_date && new Date(t.due_date + "Z") < new Date() && t.status !== "done";
        return `
        <li class="task-card ${overdue ? "overdue" : ""}" data-id="${t.id}">
          <span class="task-title">${escapeHtml(t.title)}</span>
          <div class="task-meta">
            <select data-task-status="${t.id}">
              <option value="todo" ${t.status === "todo" ? "selected" : ""}>To do</option>
              <option value="in_progress" ${t.status === "in_progress" ? "selected" : ""}>In progress</option>
              <option value="done" ${t.status === "done" ? "selected" : ""}>Done</option>
            </select>
            <span>${t.due_date ? t.due_date.split("T")[0] : "no due date"}</span>
            <a href="#" data-task-delete="${t.id}" class="task-delete" title="Delete task">✕</a>
          </div>
        </li>`;
      })
      .join("");
  }

  document.querySelectorAll("[data-task-status]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      await fetchJSON(`/tasks/${sel.dataset.taskStatus}`, {
        method: "PATCH",
        body: JSON.stringify({ status: sel.value }),
      });
      await loadTasks();
      await loadDashboardSummary();
    });
  });

  document.querySelectorAll("[data-task-delete]").forEach((a) => {
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      if (!confirm("Delete this task?")) return;
      await fetchJSON(`/tasks/${a.dataset.taskDelete}`, { method: "DELETE" });
      await loadTasks();
      await loadDashboardSummary();
    });
  });
}

async function populateTaskDocumentSelect() {
  const sel = document.getElementById("taskDocument");
  sel.innerHTML = `<option value="">— none —</option>` + state.documents
    .map((d) => `<option value="${d.id}">${escapeHtml(d.title)}</option>`)
    .join("");
}

async function openTaskModal() {
  await populateTaskDocumentSelect();
  document.getElementById("taskFileStatus").textContent = "";
  document.getElementById("taskFileInput").value = "";
  document.getElementById("taskModal").hidden = false;
}

document.getElementById("newTaskBtn").addEventListener("click", openTaskModal);
document.getElementById("newTaskBtnDashboard").addEventListener("click", openTaskModal);
document.getElementById("taskCancelBtn").addEventListener("click", () => {
  document.getElementById("taskModal").hidden = true;
});


document.getElementById("taskFileInput").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  const statusEl = document.getElementById("taskFileStatus");
  if (!file) return;
  statusEl.textContent = "Uploading...";
  try {
    const form = new FormData();
    form.append("file", file);
    form.append("owner_id", state.currentUserId);
    const res = await fetch("/documents/upload", { method: "POST", body: form });
    if (!res.ok) throw new Error(await res.text());
    const doc = await res.json();
    await loadDocuments();
    await populateTaskDocumentSelect();
    document.getElementById("taskDocument").value = String(doc.id);
    statusEl.textContent = `Attached "${doc.title}" as a new document.`;
  } catch (err) {
    statusEl.textContent = "Upload failed — only plain text files are supported.";
  }
});

document.getElementById("taskForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    title: document.getElementById("taskTitle").value,
    description: document.getElementById("taskDescription").value,
    document_id: document.getElementById("taskDocument").value || null,
    due_date: document.getElementById("taskDueDate").value
      ? document.getElementById("taskDueDate").value + "T00:00:00"
      : null,
    assignee_id: state.currentUserId,
  };
  try {
    await fetchJSON("/tasks", { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("taskModal").hidden = true;
    document.getElementById("taskForm").reset();
    document.getElementById("taskFileStatus").textContent = "";
    await loadTasks();
    await loadDashboardSummary();
    switchMode("console");
  } catch (err) {
    alert("Couldn't create the task: " + err.message);
  }
});

// ================= INIT =================
const workspaceUser = bootstrapUser().then(() => state.currentUserId);
workspaceUser.then(loadDocuments).catch(() => {
  const status = document.getElementById("documentActionStatus");
  status.textContent = "Could not load documents. Refresh to retry.";
  status.hidden = false;
});
loadRegistrySnapshots();
