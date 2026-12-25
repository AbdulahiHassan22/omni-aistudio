import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const modules = {
  projects: { label: "Projects", icon: "◫", description: "Organize your workspace into focused projects.", fields: [
    ["name", "Project name"], ["description", "Description", "textarea"], ["status", "Status", "choice", ["active", "archived"]],
  ] },
  datasets: { label: "Datasets", icon: "▤", description: "Upload fictional documents and simulate indexing.", fields: [
    ["name", "Dataset name"], ["description", "Description", "textarea"],
  ] },
  documents: { label: "Documents", icon: "▧", description: "Manage the source material behind retrieval.", fields: [
    ["dataset", "Dataset", "select", "datasets"], ["name", "Document name"], ["content", "Document text", "textarea"],
  ] },
  prompts: { label: "Prompt editor", icon: "✦", description: "Write reusable instructions for your assistants.", fields: [
    ["name", "Template name"], ["template", "Prompt template", "textarea"], ["status", "Status", "choice", ["draft", "active"]],
  ] },
  assistants: { label: "Assistants", icon: "◇", description: "Connect a prompt to an indexed knowledge source.", fields: [
    ["name", "Assistant name"], ["prompt", "Prompt", "select", "prompts"], ["dataset", "Dataset", "select", "datasets"],
    ["retrieval_limit", "Retrieval limit (1–10)", "number"],
  ] },
  workflows: { label: "Workflow canvas", icon: "⌘", description: "Connect a project and assistant, then test, review and publish.", fields: [
    ["name", "Workflow name"], ["project", "Project", "select", "projects"], ["assistant", "Assistant", "select", "assistants"],
  ] },
  runs: { label: "Runs", icon: "▷", description: "Inspect simulated executions and review their results.", fields: [] },
  reviews: { label: "Reviews", icon: "✓", description: "Record an independent approval or rejection.", fields: [
    ["run", "Run", "select", "runs"], ["decision", "Decision", "choice", ["approved", "rejected"]], ["comment", "Comment", "textarea"],
  ] },
  evaluations: { label: "Evaluation", icon: "◉", description: "Test a workflow against an expected phrase.", fields: [
    ["workflow", "Workflow", "select", "workflows"], ["question", "Test question", "textarea"], ["expected_text", "Expected text"],
  ] },
  memberships: { label: "Access", icon: "♙", description: "Manage workspace roles for existing accounts.", fields: [
    ["username", "Existing username"], ["role", "Role", "choice", ["admin", "builder", "reviewer", "user"]],
  ] },
  audit: { label: "Audit log", icon: "≡", description: "Review workspace activity without logging request content.", fields: [] },
};

const inputClass = "input";
const filters = {
  projects: ["status", ["active", "archived"]],
  datasets: ["status", ["draft", "indexed"]],
  documents: ["status", ["uploaded", "indexed"]],
  prompts: ["status", ["draft", "active"]],
  workflows: ["status", ["draft", "published"]],
  runs: ["status", ["completed"]],
  reviews: ["decision", ["approved", "rejected"]],
  evaluations: ["last_result", ["pending", "passed", "failed"]],
};
let csrfToken = "";
async function api(path, options = {}) {
  const headers = { ...options.headers };
  if (!(options.body instanceof FormData) && options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.method && options.method !== "GET") headers["X-CSRFToken"] = csrfToken;
  const response = await fetch(`/api/v1/${path}`, { credentials: "same-origin", ...options, headers });
  const data = response.status === 204 ? null : await response.json().catch(() => ({ detail: "The server returned an invalid response." }));
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data));
    error.status = response.status;
    throw error;
  }
  return data;
}

async function allRecords(path, workspace) {
  let url = `${path}/?workspace=${workspace}`, records = [];
  while (url) {
    const data = await api(url);
    records = records.concat(data.results || []);
    url = data.next ? data.next.split("/api/v1/")[1] : null;
  }
  return records;
}

function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [credentials, setCredentials] = useState({ username: "", password: "" });
  const [workspaces, setWorkspaces] = useState([]);
  const [workspace, setWorkspace] = useState("");
  const [page, setPage] = useState("overview");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [stats, setStats] = useState(null);
  const [records, setRecords] = useState([]);
  const [count, setCount] = useState(0);
  const [pageNumber, setPageNumber] = useState(1);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [form, setForm] = useState({});
  const [editing, setEditing] = useState(null);
  const [selected, setSelected] = useState(null);
  const [references, setReferences] = useState({});
  const [workspaceForm, setWorkspaceForm] = useState({ name: "", description: "" });
  const [workspaceEditing, setWorkspaceEditing] = useState(null);
  const [upload, setUpload] = useState({ dataset: "", file: null });
  const [searchResult, setSearchResult] = useState(null);
  const requestGeneration = useRef(0);
  const role = workspaces.find((item) => String(item.id) === String(workspace))?.role;
  const canBuild = role === "admin" || role === "builder";
  const config = modules[page];

  const refreshWorkspaces = useCallback(async () => {
    const list = await allRecords("workspaces", "");
    setWorkspaces(list);
    setWorkspace((previous) => list.some((item) => String(item.id) === String(previous)) ? previous : String(list[0]?.id || ""));
  }, []);

  useEffect(() => {
    (async () => {
      try {
        csrfToken = (await api("csrf/")).csrfToken;
        const current = await api("me/");
        setUser(current);
        await refreshWorkspaces();
      } catch (e) {
        setUser(null);
        if (e.status !== 401 && e.status !== 403) setError(e.message);
      } finally {
        setLoading(false);
      }
    })();
  }, [refreshWorkspaces]);

  const refresh = useCallback(async () => {
    if (!user) return;
    const generation = ++requestGeneration.current;
    try {
      const dashboard = await api("dashboard/");
      if (generation !== requestGeneration.current) return;
      setStats(dashboard);
      if (!config || !workspace) {
        setRecords([]);
        return;
      }
      const query = new URLSearchParams({ workspace, page: String(pageNumber) });
      if (search.trim()) query.set("search", search.trim());
      if (filter && filters[page]) query.set(filters[page][0], filter);
      const data = await api(`${page}/?${query}`);
      if (generation !== requestGeneration.current) return;
      setRecords(data.results);
      setCount(data.count);
      const sources = role === "user" ? [] : [...new Set(config.fields.filter((field) => field[2] === "select").map((field) => field[3]))];
      if (page === "datasets") sources.push("datasets");
      const pairs = await Promise.all([...new Set(sources)].map(async (source) => [source, await allRecords(source, workspace)]));
      if (generation !== requestGeneration.current) return;
      setReferences(Object.fromEntries(pairs));
    } catch (e) {
      if (generation !== requestGeneration.current) return;
      setRecords([]);
      setError(e.message);
    }
  }, [user, workspace, config, page, pageNumber, search, filter, role]);

  useEffect(() => {
    refresh();
    return () => { requestGeneration.current += 1; };
  }, [refresh]);

  function navigate(next) {
    setRecords([]); setCount(0); setReferences({}); setPage(next); setSearch(""); setFilter(""); setPageNumber(1); setForm({}); setEditing(null); setSelected(null); setSearchResult(null); setError(""); setNotice("");
  }
  function notify(message) { setError(""); setNotice(message); }
  async function login(event) {
    event.preventDefault(); setError("");
    try {
      await api("login/", { method: "POST", body: JSON.stringify(credentials) });
      csrfToken = (await api("csrf/")).csrfToken;
      setUser(await api("me/")); setCredentials({ username: "", password: "" });
      await refreshWorkspaces();
    } catch (e) { setError(e.message); }
  }
  async function signout() {
    try {
      await api("logout/", { method: "POST" });
      setUser(null); setWorkspace(""); setWorkspaces([]); setStats(null); setError("");
      csrfToken = (await api("csrf/")).csrfToken;
    } catch (e) { setError(e.message); }
  }
  async function createWorkspace(event) {
    event.preventDefault();
    try {
      const result = await api(`workspaces/${workspaceEditing ? `${workspaceEditing}/` : ""}`, {
        method: workspaceEditing ? "PATCH" : "POST", body: JSON.stringify(workspaceForm),
      });
      await refreshWorkspaces(); setWorkspace(String(result.id)); setWorkspaceForm({ name: "", description: "" });
      notify(workspaceEditing ? "Workspace updated." : "Workspace created."); setWorkspaceEditing(null);
    } catch (e) { setError(e.message); }
  }
  async function save(event) {
    event.preventDefault();
    try {
      const payload = { ...form, workspace: Number(workspace) };
      await api(`${page}/${editing ? `${editing}/` : ""}`, { method: editing ? "PATCH" : "POST", body: JSON.stringify(payload) });
      setForm({}); setEditing(null); setSelected(null); notify(editing ? "Changes saved." : "Record created."); await refresh();
    } catch (e) { setError(e.message); }
  }
  async function perform(path, payload = {}, message = "Action completed.") {
    try {
      const result = await api(path, { method: "POST", body: JSON.stringify(payload) });
      notify(message); await refresh(); setSelected(result); return result;
    } catch (e) { setError(e.message); return null; }
  }
  async function uploadFile(event) {
    event.preventDefault();
    if (!upload.file || !upload.dataset) { setError("Choose a dataset and a UTF-8 text file."); return; }
    const data = new FormData();
    data.append("workspace", workspace); data.append("dataset", upload.dataset); data.append("file", upload.file);
    try {
      await api("documents/upload/", { method: "POST", body: data });
      event.target.reset(); setUpload({ dataset: "", file: null }); notify("Document uploaded. Re-index the dataset to use it."); await refresh();
    } catch (e) { setError(e.message); }
  }
  async function removeMember(item) {
    if (!window.confirm(`Remove ${item.username} from this workspace?`)) return;
    try {
      await api(`memberships/${item.id}/`, { method: "DELETE" });
      notify("Member removed."); setSelected(null); await refresh();
    } catch (e) { setError(e.message); }
  }
  async function findChunks(datasetId) {
    const query = window.prompt("Search indexed documents:");
    if (!query) return;
    try {
      const result = await api(`datasets/${datasetId}/search/?q=${encodeURIComponent(query)}`);
      setSearchResult(result); notify(`${result.length} matching chunks.`);
    } catch (e) { setError(e.message); }
  }

  if (loading) return <div className="loading">Loading OmniAI Studio…</div>;
  if (!user) return <div className="login-page"><div className="login-aside"><div className="brand light"><span>✦</span> OmniAI <strong>Studio</strong></div><div><div className="eyebrow">YOUR AI WORKSPACE</div><h1>Build with intention.<br />Ship with confidence.</h1><p>A governed space for knowledge, workflows, and human oversight.</p></div><small>SIMULATED AI · REAL OVERSIGHT</small></div><div className="login-main"><form className="login-card" onSubmit={login}><div className="eyebrow">WELCOME BACK</div><h2>Sign in to Studio</h2><p>Use your workspace credentials to continue.</p>{error && <div className="alert error">{error}</div>}<label>Username<input className={inputClass} required value={credentials.username} onChange={(e) => setCredentials({ ...credentials, username: e.target.value })} /></label><label>Password<input className={inputClass} type="password" required value={credentials.password} onChange={(e) => setCredentials({ ...credentials, password: e.target.value })} /></label><button className="button primary wide">Sign in <span>→</span></button><div className="login-note">Prototype environment · Fictional data only</div></form></div></div>;

  return <div className="app">
    <aside className="sidebar">
      <div className="brand"><span>✦</span> OmniAI <strong>Studio</strong></div>
      <div className="side-label">WORKSPACE</div>
      <select className="workspace-select" value={workspace} onChange={(e) => { setRecords([]); setCount(0); setReferences({}); setWorkspace(e.target.value); setPageNumber(1); setSelected(null); setForm({}); setEditing(null); setError(""); }}>
        {!workspaces.length && <option value="">No workspace yet</option>}
        {workspaces.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
      <div className="side-label">BUILD &amp; MANAGE</div>
      <nav><button className={page === "overview" ? "nav active" : "nav"} onClick={() => navigate("overview")}><span>◈</span> Overview</button>
        <button className={page === "workspace" ? "nav active" : "nav"} onClick={() => navigate("workspace")}><span>▦</span> Workspace</button>
        {Object.entries(modules).filter(([key]) => role !== "user" ? (role === "admin" || !["memberships", "audit"].includes(key)) : ["workflows", "runs"].includes(key)).map(([key, item]) =>
          <button key={key} className={page === key ? "nav active" : "nav"} onClick={() => navigate(key)}><span>{item.icon}</span>{item.label}</button>)}
      </nav>
      <div className="side-footer"><div className="avatar">{user.username[0]?.toUpperCase()}</div><div><b>{user.username}</b><small>{role || "No workspace"}</small></div><button title="Sign out" onClick={signout}>↗</button></div>
    </aside>
    <main className="main">
      <header className="topbar"><div>Workspace <span>/</span> <b>{config?.label || (page === "overview" ? "Overview" : "Settings")}</b></div><div className="top-right"><span className="environment"><i /> DEMO ENVIRONMENT</span><div className="avatar">{user.username[0]?.toUpperCase()}</div></div></header>
      <div className="content">
        {error && <div className="alert error" role="alert">{error}<button onClick={() => setError("")}>×</button></div>}
        {notice && <div className="alert success" role="status">{notice}<button onClick={() => setNotice("")}>×</button></div>}
        {page === "overview" && <><div className="page-heading"><div><div className="eyebrow">YOUR WORKSPACE AT A GLANCE</div><h1>Good to see you, {user.username} <span>✦</span></h1><p>Everything you need to build trustworthy AI experiences.</p></div><button className="button primary" onClick={() => navigate("workflows")}>Explore workflows <span>→</span></button></div><div className="hero"><div><div className="hero-tag">✦ &nbsp; OMNIAI STUDIO</div><h2>From knowledge to<br />confident decisions.</h2><p>Connect your documents, design a workflow, and keep a human in the loop.</p><button className="button white" onClick={() => navigate("datasets")}>Get started <span>→</span></button></div><div className="hero-art"><div className="orbit one" /><div className="orbit two" /><div className="orbit three" /><div className="art-center">✦</div></div></div>
          <div className="section-title"><div><h2>Your studio, in numbers</h2><p>Live activity across your workspaces</p></div><span className="live"><i /> LIVE DATA</span></div>
          <div className="stats">{[["▤", "Datasets", stats?.datasets], ["⌘", "Workflows", stats?.workflows], ["▷", "Total runs", stats?.runs], ["✓", "Published", stats?.published]].map(([icon, label, value]) => <div className="stat" key={label}><div className="stat-icon">{icon}</div><div className="stat-label">{label}</div><strong>{value ?? "—"}</strong><small>Across workspaces</small></div>)}</div>
          <div className="bottom-grid"><div className="panel"><div className="panel-heading"><div><h3>How it works</h3><p>Your path to a governed workflow</p></div><span>↗</span></div>{[["01", "Bring your knowledge", "Create a workspace and index demo documents."], ["02", "Configure your assistant", "Connect a prompt and retrieval source."], ["03", "Review & publish", "Run, approve and publish a workflow."]].map(([n, title, text]) => <div className="step" key={n}><b>{n}</b><div><strong>{title}</strong><p>{text}</p></div><span>→</span></div>)}</div><div className="panel usage"><div className="panel-heading"><div><h3>Usage overview</h3><p>Simulated usage only</p></div><span>↗</span></div><div className="usage-total">{stats?.estimated_tokens ?? 0}<small> estimated tokens</small></div><div className="progress"><div /></div><div className="usage-row"><span>Provider cost</span><b>${stats?.cost ?? "0.00"}</b></div><div className="info-box">✦ &nbsp; {stats?.note || "No provider is connected."}</div></div></div></>}
        {page === "workspace" && <><div className="page-heading"><div><div className="eyebrow">SETTINGS</div><h1>Workspace</h1><p>Create a dedicated space for your team's work.</p></div></div><div className="panel form-panel"><h3>{workspaceEditing ? "Edit workspace" : "Create workspace"}</h3><p>Only workspace creators can create new workspaces.</p><form onSubmit={createWorkspace}><label>Workspace name<input className={inputClass} required value={workspaceForm.name} onChange={(e) => setWorkspaceForm({ ...workspaceForm, name: e.target.value })} /></label><label>Description<textarea className={inputClass} value={workspaceForm.description} onChange={(e) => setWorkspaceForm({ ...workspaceForm, description: e.target.value })} /></label><button className="button primary" disabled={!workspaceEditing && !user.can_create_workspace}>{workspaceEditing ? "Save workspace" : "Create workspace"} →</button>{workspaceEditing && <button className="button" type="button" onClick={() => { setWorkspaceEditing(null); setWorkspaceForm({ name: "", description: "" }); }}>Cancel</button>}</form></div><div className="panel"><h3>Your workspaces</h3>{workspaces.map((item) => <div className="record" key={item.id}><div><strong>{item.name}</strong><p>{item.description || "No description"}</p></div><span className="badge">{item.role}</span>{item.role === "admin" && <button className="button small" onClick={() => { setWorkspaceEditing(item.id); setWorkspaceForm({ name: item.name, description: item.description }); }}>Edit</button>}</div>)}</div></>}
        {config && <><div className="page-heading"><div><div className="eyebrow">BUILD &amp; MANAGE</div><h1>{config.label}</h1><p>{config.description}</p></div><span className="pill">● &nbsp; {role || "No workspace"}</span></div>
          {!workspace ? <div className="empty">Create or select a workspace to continue.</div> : <div className="module-grid"><div><div className="panel"><div className="panel-heading"><div><h3>{config.label}</h3><p>{count} saved records</p></div><input className="search" placeholder="Search records…" value={search} onChange={(e) => { setSearch(e.target.value); setPageNumber(1); }} /></div>{filters[page] && <select className="search filter" aria-label="Filter by status" value={filter} onChange={(e) => { setFilter(e.target.value); setPageNumber(1); }}><option value="">All statuses</option>{filters[page][1].map((value) => <option key={value} value={value}>{value}</option>)}</select>}{records.length === 0 ? <div className="empty">No records found. {config.fields.length ? "Create one to get started." : ""}</div> : records.map((item) => <div className="record" key={item.id}><button className="record-main" onClick={() => setSelected(item)}><strong>{item.name || item.username || item.question?.slice(0, 60) || `${item.resource || "Record"} #${item.id}`}</strong><p>#{item.id} · {new Date(item.created_at).toLocaleString()}</p></button><span className="badge">{item.status || item.decision || item.last_result || item.role || item.action || "saved"}</span>{config.fields.length > 0 && page !== "reviews" && (page === "memberships" ? role === "admin" : canBuild) && <button className="icon-btn" title="Edit" onClick={() => { setForm(item); setEditing(item.id); }}>✎</button>}
            {page === "datasets" && canBuild && <button className="button small" onClick={() => perform(`datasets/${item.id}/index/`, {}, "Dataset indexed.")}>Index</button>}
            {page === "memberships" && role === "admin" && <button className="button small" onClick={() => removeMember(item)}>Remove</button>}
            {page === "datasets" && <button className="button small" onClick={() => findChunks(item.id)}>Search</button>}
            {page === "workflows" && role !== "reviewer" && <button className="button small" onClick={() => { const question = window.prompt("Enter a question to run:"); if (question) perform(`workflows/${item.id}/run/`, { question }, "Simulated run completed. See Runs for details."); }}>Run</button>}
            {page === "workflows" && role === "admin" && <button className="button small" onClick={() => perform(`workflows/${item.id}/publish/`, {}, "Workflow published.")}>Publish</button>}
            {page === "evaluations" && <button className="button small" onClick={() => perform(`evaluations/${item.id}/evaluate/`, {}, "Evaluation completed.")}>Evaluate</button>}
          </div>)}<div className="pagination"><button disabled={pageNumber <= 1} onClick={() => setPageNumber(pageNumber - 1)}>← Previous</button><span>Page {pageNumber}</span><button disabled={pageNumber * 20 >= count} onClick={() => setPageNumber(pageNumber + 1)}>Next →</button></div></div>
          {selected && <div className="panel details"><div className="panel-heading"><h3>Record details</h3><button className="icon-btn" onClick={() => setSelected(null)}>×</button></div>{Object.entries(selected).map(([key, value]) => <div className="detail" key={key}><span>{key.replaceAll("_", " ")}</span><div>{String(value ?? "—")}</div></div>)}</div>}
          {searchResult && <div className="panel"><div className="panel-heading"><h3>Retrieval results</h3><button className="icon-btn" onClick={() => setSearchResult(null)}>×</button></div>{searchResult.length ? searchResult.map((chunk) => <div className="chunk" key={chunk.id}><small>DOCUMENT #{chunk.document} · CHUNK {chunk.position + 1}</small><p>{chunk.content}</p></div>) : <div className="empty">No matching chunks found.</div>}</div>}</div>
          <div>{config.fields.length > 0 && ((page === "reviews" && ["admin", "reviewer"].includes(role)) || (page === "memberships" && role === "admin") || (canBuild && !["reviews", "memberships"].includes(page))) && <div className="panel form-panel"><div className="panel-heading"><div><h3>{editing ? "Edit record" : "Create record"}</h3><p>Fields are saved to this workspace.</p></div><span>✦</span></div><form onSubmit={save}>{config.fields.map(([name, label, type, options]) => <label key={name}>{label}{type === "textarea" ? <textarea className={inputClass} value={form[name] ?? ""} onChange={(e) => setForm({ ...form, [name]: e.target.value })} required={!["description", "comment"].includes(name)} /> : type === "select" || type === "choice" ? <select className={inputClass} value={form[name] ?? ""} onChange={(e) => setForm({ ...form, [name]: e.target.value })} required><option value="">Select…</option>{type === "choice" ? options.map((option) => <option key={option} value={option}>{option}</option>) : (references[options] || []).map((option) => <option key={option.id} value={option.id}>{option.name || `#${option.id} ${option.question?.slice(0, 50) || ""}`}</option>)}</select> : <input className={inputClass} type={type || "text"} value={form[name] ?? ""} onChange={(e) => setForm({ ...form, [name]: e.target.value })} required />}</label>)}<button className="button primary wide">{editing ? "Save changes" : "Create record"} <span>→</span></button>{editing && <button type="button" className="button wide" onClick={() => { setEditing(null); setForm({}); }}>Cancel</button>}</form></div>}
          {page === "datasets" && canBuild && <div className="panel form-panel"><h3>Upload a document</h3><p>UTF-8 .txt or .md, up to 100 KB.</p><form onSubmit={uploadFile}><label>Dataset<select className={inputClass} required value={upload.dataset} onChange={(e) => setUpload({ ...upload, dataset: e.target.value })}><option value="">Select…</option>{(references.datasets || []).map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name}</option>)}</select></label><label>File<input className={inputClass} type="file" accept=".txt,.md" required onChange={(e) => setUpload({ ...upload, file: e.target.files[0] })} /></label><button className="button wide">Upload document ↑</button></form></div>}
          <div className="help-card"><b>✦ &nbsp; Built for oversight</b><p>AI responses are simulated. Workflow changes require a fresh approval before publishing.</p></div></div></div>}</>}
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById("root")).render(<App />);
