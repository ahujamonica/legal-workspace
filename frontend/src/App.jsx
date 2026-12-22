import { useEffect, useState } from "react";
import Branches from "./Branches.jsx";
import Review from "./Review.jsx";

export default function App() {
  // The token stays in memory, so each browser tab can be a different user.
  const [token, setToken] = useState("");
  const [matters, setMatters] = useState([]);
  const [caseId, setCaseId] = useState("");
  const [data, setData] = useState(null);
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState(null);
  const [message, setMessage] = useState("");
  const [editing, setEditing] = useState(null);
  const invite = new URLSearchParams(location.hash.slice(1)).get("invite");

  async function api(path, method = "GET", body, auth = token) {
    const isFile = body instanceof FormData;
    const res = await fetch("/api" + path, {
      method,
      headers: { Authorization: "Bearer " + auth, ...(!isFile && { "Content-Type": "application/json" }) },
      body: isFile || !body ? body : JSON.stringify(body),
    });
    if (!res.ok) {
      const detail = (await res.json().catch(() => ({}))).detail;
      setMessage(typeof detail === "string" ? detail : "Request failed");
      if (res.status === 401 || res.status === 404) { setData(null); setPreview(null); }
      throw Object.assign(new Error("refused"), { status: res.status });
    }
    return res;
  }
  const get = async (path, auth) => (await api(path, "GET", undefined, auth)).json();
  const load = async () => setData(await get(`/matters/${caseId}?q=${encodeURIComponent(query)}`));

  // Re-check every 3 seconds, so removal and role changes reach open tabs.
  useEffect(() => {
    if (!token || !caseId) return;
    load().catch(() => {});
    const timer = setInterval(() => load().catch(() => {}), 3000);
    return () => clearInterval(timer);
  }, [token, caseId, query]);

  async function act(path, method, body) {
    setMessage("");
    const res = await api(path, method, body);
    await load();
    return res;
  }

  async function submit(e) {
    e.preventDefault();
    const form = Object.fromEntries(new FormData(e.target));
    if (invite) {
      await api("/invitations/accept", "POST", { ...form, token: invite });
      location.hash = "";
      return setMessage("Invitation accepted. Now log in.");
    }
    const user = await (await api("/login", "POST", form)).json();
    setMessage("");
    setMatters(await get("/matters", user.token));
    setToken(user.token);
  }

  async function open(doc) {
    const isPdf = doc.name.toLowerCase().endsWith(".pdf");
    if (!isPdf) return setPreview({ name: doc.name, ...(await get(`/documents/${doc.id}/preview`)) });
    const blob = await (await api(`/documents/${doc.id}/download`)).blob();
    setPreview({ name: doc.name, url: URL.createObjectURL(blob) });
  }
  async function openSource(v) {
    await open({ id: v.doc_id, name: v.doc });
    setPreview((p) => p && { ...p, quote: v.sentence });
  }
  async function download(doc) {
    const blob = await (await api(`/documents/${doc.id}/download`)).blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = doc.name;
    link.click();
  }
  function rename(kind, item) {
    const name = prompt("New name", item.name);
    if (name) act(`/${kind}/${item.id}`, "PATCH", { name });
  }
  async function sendInvite(e) {
    e.preventDefault();
    const res = await act(`/matters/${caseId}/invitations`, "POST", Object.fromEntries(new FormData(e.target)));
    setMessage(`Invitation link (works once, 48 hours): ${location.origin}/#invite=${(await res.json()).token}`);
  }

  const canEdit = data && data.role !== "invited_reviewer";
  const isPartner = data?.role === "partner";
  const picker = (value, onPick) => (
    <select value={value || ""} onChange={(e) => onPick(e.target.value)}>
      <option value="">Top level</option>
      {data.folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
    </select>
  );

  // Draws one folder level, then calls itself for the folders inside it.
  const tree = (parent) => (
    <ul>
      {data.folders.filter((f) => f.parent_id === parent).map((f) => (
        <li key={f.id}>
          <b>{f.name}/</b>
          {canEdit && <>
            <button onClick={() => rename("folders", f)}>Rename</button>
            Move to {picker(f.parent_id, (v) => act(`/folders/${f.id}`, "PATCH", { parent_id: v }))}
          </>}
          {tree(f.id)}
        </li>
      ))}
      {data.documents.filter((d) => (query ? parent === null : d.folder_id === parent)).map((d) => (
        <li key={d.id}>
          {d.name}
          <button onClick={() => open(d)}>Preview</button>
          <button onClick={() => download(d)}>Download</button>
          {d.name.toLowerCase().endsWith(".docx") && <button disabled={!!editing} onClick={() => setEditing(d)}>{canEdit ? "Edit" : "Review"}</button>}
          {canEdit && <label> Newer version <input type="file" accept=".pdf,.docx" onChange={(e) => {
            const form = new FormData();
            form.append("file", e.target.files[0]);
            e.target.value = "";
            act(`/matters/${caseId}/upload?replaces=${d.id}`, "POST", form);
          }} /></label>}
          {canEdit && <>
            <button onClick={() => rename("documents", d)}>Rename</button>
            {picker(d.folder_id, (v) => act(`/documents/${d.id}`, "PATCH", { parent_id: v }))}
          </>}
        </li>
      ))}
    </ul>
  );

  return (
    <main>
      <h1>Legal Workspace</h1>
      {message && <p className="error">{message}</p>}
      {!token ? (
        <form onSubmit={submit}>
          {invite ? <input name="name" placeholder="Your name" required /> : <input name="email" placeholder="Email" required />}
          <input name="password" type="password" placeholder="Password" required />
          <button>{invite ? "Accept invitation" : "Log in"}</button>
        </form>
      ) : (
        <>
          {matters.map((m) => <button key={m.id} onClick={() => { setCaseId(m.id); setData(null); setPreview(null); setEditing(null); setQuery(""); setMessage(""); }}>{m.name}</button>)}
          <button onClick={() => location.reload()}>Log out</button>
        </>
      )}
      {editing && <Branches key={editing.id} api={api} token={token} doc={editing} docs={data?.documents || []} canEdit={!!canEdit} onClose={() => setEditing(null)} />}
      {data && <>
        <h2>Documents</h2>
        <input placeholder="Search names and text" value={query} onChange={(e) => setQuery(e.target.value)} />
        {canEdit && <p>
          <label>Upload PDF or DOCX <input type="file" accept=".pdf,.docx" onChange={(e) => {
            const form = new FormData();
            form.append("file", e.target.files[0]);
            e.target.value = "";
            act(`/matters/${caseId}/upload`, "POST", form);
          }} /></label>
          <button onClick={() => { const name = prompt("Folder name"); if (name) act(`/matters/${caseId}/folders`, "POST", { name }); }}>New folder</button>
        </p>}
        {tree(null)}
        {preview && <section>
          <h2>{preview.name} <button onClick={() => setPreview(null)}>Close</button></h2>
          {preview.quote && <p><mark>{preview.quote}</mark></p>}
          {preview.url ? <iframe title="preview" src={preview.url} width="100%" height="500" /> : <pre>{preview.text}</pre>}
        </section>}
        <Review key={caseId} api={api} caseId={caseId} canEdit={canEdit} onOpen={openSource} />
        <h2>Team</h2>
        <ul>{data.team.map((u) => (
          <li key={u.id}>{u.name}, {u.role.replace("_", " ")}
            {isPartner && u.role !== "partner" && <>
              <select value={u.role} onChange={(e) => act(`/matters/${caseId}/members/${u.id}`, "PATCH", { role: e.target.value })}>
                <option value="editor">editor</option><option value="invited_reviewer">invited reviewer</option>
              </select>
              <button onClick={() => act(`/matters/${caseId}/members/${u.id}`, "DELETE")}>Remove</button>
            </>}
          </li>))}
        </ul>
        {isPartner && <form onSubmit={sendInvite}>
          <input name="email" type="email" placeholder="Invite by email" required />
          <select name="role"><option value="invited_reviewer">invited reviewer</option><option value="editor">editor</option></select>
          <button>Create link</button>
        </form>}
        <h2>Recent activity</h2>
        <ul>{data.activity.map((a, i) => <li key={i}>{a.at} UTC, {a.name} {a.action}</li>)}</ul>
      </>}
    </main>
  );
}
