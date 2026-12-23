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
  const [joining, setJoining] = useState(false); // registering a new firm
  const invite = new URLSearchParams(location.hash.slice(1)).get("invite");

  async function api(path, method = "GET", body, auth = token) {
    const isFile = body instanceof FormData;
    const res = await fetch("/api" + path, {
      method,
      headers: {
        Authorization: "Bearer " + auth,
        ...(!isFile && { "Content-Type": "application/json" }),
      },
      body: isFile || !body ? body : JSON.stringify(body),
    });
    if (!res.ok) {
      const detail = (await res.json().catch(() => ({}))).detail;
      setMessage(typeof detail === "string" ? detail : "Request failed");
      if (res.status === 401 || res.status === 404) {
        setData(null);
        setPreview(null);
      }
      throw Object.assign(new Error("refused"), { status: res.status });
    }
    return res;
  }
  const get = async (path, auth) =>
    (await api(path, "GET", undefined, auth)).json();
  const load = async () =>
    setData(await get(`/matters/${caseId}?q=${encodeURIComponent(query)}`));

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
    if (joining) {
      await api("/firms", "POST", form);
      setJoining(false);
      return setMessage("Firm created. Sign in to open your first case.");
    }
    const user = await (await api("/login", "POST", form)).json();
    setMessage("");
    setMatters(await get("/matters", user.token));
    setToken(user.token);
  }

  function pick(id) {
    setCaseId(id);
    setData(null);
    setPreview(null);
    setEditing(null);
    setQuery("");
    setMessage("");
  }
  async function newCase(e) {
    e.preventDefault();
    const formElement = e.target;
    const { id } = await (
      await api(
        "/matters",
        "POST",
        Object.fromEntries(new FormData(formElement)),
      )
    ).json();
    formElement.reset();
    setMatters(await get("/matters"));
    pick(id);
  }
  async function open(doc) {
    const isPdf = doc.name.toLowerCase().endsWith(".pdf");
    if (!isPdf)
      return setPreview({
        name: doc.name,
        ...(await get(`/documents/${doc.id}/preview`)),
      });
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
    const res = await act(
      `/matters/${caseId}/invitations`,
      "POST",
      Object.fromEntries(new FormData(e.target)),
    );
    setMessage(
      `Invitation link (works once, 48 hours): ${location.origin}/#invite=${(await res.json()).token}`,
    );
  }

  const canEdit = data && data.role !== "invited_reviewer";
  const isPartner = data?.role === "partner";
  const picker = (value, onPick) => (
    <select value={value || ""} onChange={(e) => onPick(e.target.value)}>
      <option value="">Top level</option>
      {data.folders.map((f) => (
        <option key={f.id} value={f.id}>
          {f.name}
        </option>
      ))}
    </select>
  );

  // Draws one folder level, then calls itself for the folders inside it.
  const tree = (parent) => (
    <ul>
      {data.folders
        .filter((f) => f.parent_id === parent)
        .map((f) => (
          <li key={f.id}>
            <b>{f.name}/</b>
            {canEdit && (
              <>
                <button onClick={() => rename("folders", f)}>Rename</button>
                Move to{" "}
                {picker(f.parent_id, (v) =>
                  act(`/folders/${f.id}`, "PATCH", { parent_id: v }),
                )}
              </>
            )}
            {tree(f.id)}
          </li>
        ))}
      {data.documents
        .filter((d) => (query ? parent === null : d.folder_id === parent))
        .map((d) => {
          const word = d.name.toLowerCase().endsWith(".docx");
          return (
            <li key={d.id} className="file">
              <span className="kind">{word ? "DOC" : "PDF"}</span>
              <span className="name">{d.name}</span>
              {word && (
                <button className="primary" onClick={() => setEditing(d)}>
                  {canEdit ? "Edit draft" : "Review"}
                </button>
              )}
              <button onClick={() => open(d)}>View original</button>
              <details>
                <summary>More</summary>
                <button onClick={() => download(d)}>Download original</button>
                {canEdit && (
                  <>
                    <button onClick={() => rename("documents", d)}>
                      Rename
                    </button>
                    <label>
                      Move to{" "}
                      {picker(d.folder_id, (v) =>
                        act(`/documents/${d.id}`, "PATCH", { parent_id: v }),
                      )}
                    </label>
                    <label>
                      Upload newer version{" "}
                      <input
                        type="file"
                        accept=".pdf,.docx"
                        onChange={(e) => {
                          const form = new FormData();
                          form.append("file", e.target.files[0]);
                          e.target.value = "";
                          act(
                            `/matters/${caseId}/upload?replaces=${d.id}`,
                            "POST",
                            form,
                          );
                        }}
                      />
                    </label>
                  </>
                )}
              </details>
            </li>
          );
        })}
    </ul>
  );

  const current = matters.find((m) => m.id === caseId);

  if (!token)
    return (
      <div className="door">
        <section className="cover">
          <h1>Vakalat</h1>
          <p>
            Every draft kept. Every source traceable. Nothing merged without a
            partner’s approval.
          </p>
        </section>
        <form onSubmit={submit}>
          <h2>
            {invite
              ? "Join your case team"
              : joining
                ? "Register your firm"
                : "Sign in"}
          </h2>
          {message && <p className="error">{message}</p>}
          {joining && (
            <label>
              Firm name <input name="firm" required />
            </label>
          )}
          {(invite || joining) && (
            <label>
              Your name <input name="name" required />
            </label>
          )}
          {!invite && (
            <label>
              Work email <input name="email" type="email" required />
            </label>
          )}
          <label>
            Password <input name="password" type="password" required />
          </label>
          <button className="primary">
            {invite ? "Accept invitation" : joining ? "Create firm" : "Sign in"}
          </button>
          {!invite && (
            <button
              type="button"
              className="link"
              onClick={() => setJoining(!joining)}
            >
              {joining ? "I already have an account" : "Register a new firm"}
            </button>
          )}
        </form>
      </div>
    );

  return (
    <div className="shell">
      <nav>
        <h1>Vakalat</h1>
        <p className="label">Your cases</p>
        {matters.map((m) => (
          <button
            key={m.id}
            className={m.id === caseId ? "case on" : "case"}
            disabled={!!editing}
            onClick={() => pick(m.id)}
          >
            {m.name}
            <small>{m.client}</small>
          </button>
        ))}
        {(!matters.length || matters.some((m) => m.role === "partner")) && (
          <details>
            <summary>Open a new case</summary>
            <form onSubmit={newCase}>
              <input name="client" placeholder="Client name" required />
              <input name="name" placeholder="Case name" required />
              <button>Create case</button>
            </form>
          </details>
        )}
        <button className="link" onClick={() => location.reload()}>
          Sign out
        </button>
      </nav>
      <main>
        {message && <p className="error">{message}</p>}
        {!data && !editing && (
          <p className="empty">Choose a case to see its documents.</p>
        )}
        {current && data && (
          <header>
            <h2>{current.name}</h2>
            <p>
              {current.client} · You are{" "}
              {data.role === "editor"
                ? "an editor"
                : data.role === "partner"
                  ? "a partner"
                  : "an invited reviewer"}
            </p>
          </header>
        )}
        {editing && (
          <Branches
            key={editing.id}
            api={api}
            token={token}
            doc={editing}
            docs={data?.documents || []}
            canEdit={!!canEdit}
            onClose={() => setEditing(null)}
          />
        )}
        {data && !editing && (
          <div className="case-page">
            <div>
              <div className="bar">
                <input
                  placeholder="Search file names and text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                {canEdit && (
                  <>
                    <label className="upload">
                      Add document
                      <input
                        type="file"
                        accept=".pdf,.docx"
                        onChange={(e) => {
                          const form = new FormData();
                          form.append("file", e.target.files[0]);
                          e.target.value = "";
                          act(`/matters/${caseId}/upload`, "POST", form);
                        }}
                      />
                    </label>
                    <button
                      onClick={() => {
                        const name = prompt("Folder name");
                        if (name)
                          act(`/matters/${caseId}/folders`, "POST", { name });
                      }}
                    >
                      New folder
                    </button>
                  </>
                )}
              </div>
              {tree(null)}
              {preview && (
                <section className="sheet">
                  <h3>
                    {preview.name}{" "}
                    <button onClick={() => setPreview(null)}>Close</button>
                  </h3>
                  {preview.quote && (
                    <p>
                      <mark>{preview.quote}</mark>
                    </p>
                  )}
                  {preview.url ? (
                    <iframe
                      title="preview"
                      src={preview.url}
                      width="100%"
                      height="500"
                    />
                  ) : (
                    <pre>{preview.text}</pre>
                  )}
                </section>
              )}
              <Review
                key={caseId}
                api={api}
                caseId={caseId}
                canEdit={canEdit}
                onOpen={openSource}
              />
            </div>
            <aside>
              <h3>Team</h3>
              {data.team.map((u) => (
                <div key={u.id} className="member">
                  {u.name}
                  <small>{u.role.replace("_", " ")}</small>
                  {isPartner && u.role !== "partner" && (
                    <p>
                      <select
                        value={u.role}
                        onChange={(e) =>
                          act(`/matters/${caseId}/members/${u.id}`, "PATCH", {
                            role: e.target.value,
                          })
                        }
                      >
                        <option value="editor">editor</option>
                        <option value="invited_reviewer">
                          invited reviewer
                        </option>
                      </select>
                      <button
                        onClick={() =>
                          act(`/matters/${caseId}/members/${u.id}`, "DELETE")
                        }
                      >
                        Remove
                      </button>
                    </p>
                  )}
                </div>
              ))}
              {isPartner && (
                <form onSubmit={sendInvite}>
                  <input
                    name="email"
                    type="email"
                    placeholder="Invite by email"
                    required
                  />
                  <select name="role">
                    <option value="invited_reviewer">invited reviewer</option>
                    <option value="editor">editor</option>
                  </select>
                  <button>Create invite link</button>
                </form>
              )}
              <h3>Drafts and reviews</h3>
              {!data.branches.length && (
                <p>
                  <small>No separate drafts yet.</small>
                </p>
              )}
              {data.branches.map((b, i) => (
                <div key={i}>
                  {b.name}
                  <small>{b.document}</small>
                </div>
              ))}
              {data.reviews.map((r) => (
                <div key={r.id}>
                  Review {r.id}: {r.state}
                  <small>{r.document}</small>
                </div>
              ))}
              <h3>Recent activity</h3>
              {data.activity.map((a, i) => (
                <div key={i}>
                  {a.name} {a.action}
                  <small>{a.at} UTC</small>
                </div>
              ))}
            </aside>
          </div>
        )}
      </main>
    </div>
  );
}
