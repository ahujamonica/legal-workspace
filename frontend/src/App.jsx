import { useState } from "react";

export default function App() {
  // The token stays in memory, so each browser tab can be a different user.
  const [token, setToken] = useState("");
  const [matters, setMatters] = useState([]);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");

  async function api(path, options = {}, auth = token) {
    const res = await fetch("/api" + path, {
      ...options,
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + auth },
    });
    if (!res.ok) {
      const message = (await res.json().catch(() => ({}))).detail || "Server unavailable";
      setError(message);
      setOpen(null); // never keep showing a case after a refused request
      throw new Error(message);
    }
    setError("");
    return res;
  }

  async function login(e) {
    e.preventDefault();
    const body = JSON.stringify(Object.fromEntries(new FormData(e.target)));
    const data = await (await api("/login", { method: "POST", body })).json();
    setToken(data.token);
    setMatters(await (await api("/matters", {}, data.token)).json());
  }

  const show = async (id) => setOpen({ id, ...(await (await api("/matters/" + id)).json()) });

  async function download(doc) {
    const blob = await (await api(`/documents/${doc.id}/download`)).blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = doc.name;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  async function remove(userId) {
    await api(`/matters/${open.id}/members/${userId}`, { method: "DELETE" });
    show(open.id);
  }

  return (
    <main>
      <h1>Legal Workspace</h1>
      {error && <p className="error">{error}</p>}
      {!token ? (
        <form onSubmit={login}>
          <input name="email" placeholder="Email" required />
          <input name="password" type="password" placeholder="Password" required />
          <button>Log in</button>
        </form>
      ) : (
        <>
          {matters.map((m) => <button key={m.id} onClick={() => show(m.id)}>{m.name}</button>)}
          <button onClick={() => location.reload()}>Log out</button>
        </>
      )}
      {open && (
        <>
          <h2>Documents</h2>
          <ul>{open.documents.map((d) => <li key={d.id}>{d.name} <button onClick={() => download(d)}>Download</button></li>)}</ul>
          <h2>Team</h2>
          <ul>{open.team.map((u) => (
            <li key={u.id}>{u.name}, {u.role.replace("_", " ")}
              {open.role === "partner" && u.role !== "partner" && <button onClick={() => remove(u.id)}>Remove</button>}
            </li>))}
          </ul>
        </>
      )}
    </main>
  );
}
