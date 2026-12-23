import { useEffect, useState } from "react";

export default function AI({ api, url, query, matterUrl, canEdit, asking, onSent }) {
  const [requests, setRequests] = useState([]);
  const [context, setContext] = useState({ items: [], services: {} });
  const [note, setNote] = useState("");
  const get = async (path) => (await api(path)).json();
  async function load() {
    setRequests(await get(`${url}/ai${query}`));
    setContext(await get(`${matterUrl}/context`));
  }
  useEffect(() => {
    load().catch(() => {});
    const timer = setInterval(() => load().catch(() => {}), 1000);
    return () => clearInterval(timer);
  }, []);

  async function send(e) {
    e.preventDefault();
    const { selected, ...where } = asking;
    await api(`${url}/ai${query}`, "POST", { ...where, ...Object.fromEntries(new FormData(e.target)) });
    onSent();
  }
  async function act(r, action, more = {}) {
    const result = await (await api(`/ai/${r.id}`, "POST", { action, ...more })).json();
    if (action === "deliver") setNote(result.message);
    load();
  }
  async function editContext(item) {
    const text = prompt(item ? "Correct the instruction (leave empty to delete)" : "New case instruction", item?.text || "");
    if (text === null) return;
    const source = text && prompt("Source (file name or who said it)", item?.source || "");
    await api(`${matterUrl}/context?item=${item?.id || 0}`, "POST", { text, source: source || "" });
    load();
  }

  return (
    <details open={!!asking || requests.length > 0}>
      <summary>AI assistant (demo mode, prepared replies)</summary>
      <p><b>Case instructions</b> {canEdit && <button onClick={() => editContext()}>Add</button>}</p>
      {context.items.map((c) => <p key={c.id}>{c.text} <small>({c.source})</small> {canEdit && <button onClick={() => editContext(c)}>Correct / delete</button>}</p>)}
      {asking && <form onSubmit={send}>
        <p>Selected: "{asking.selected}"</p>
        <input name="instruction" size="50" defaultValue="Make this clearer without changing any amount." />
        <select name="behaviour"><option value="normal">Demo: normal reply</option><option value="hold">Demo: delay reply</option><option value="fail">Demo: error</option></select>
        <button>Send</button>
      </form>}
      {note && <p><b>{note}</b></p>}
      {requests.map((r) => {
        const waiting = r.status === "waiting for review";
        const busy = r.status === "queued" || r.status === "running";
        return (
          <div key={r.id} className="block">
            <b>Request {r.id}</b>, attempt {r.attempt}, input version {r.version}: <span className="stamp">{r.status}</span> {r.outcome && `(${r.outcome})`} {busy && <progress />}
            <p>Old: {r.selection}</p>
            {r.proposal && <p>Proposed: {r.proposal}</p>}
            <small>Sources: selected paragraph{r.sources.map((s) => `; ${s.text} (${s.source})`)}</small>
            {(r.error || r.stale) && <p className="error">{r.error || r.stale}</p>}
            {canEdit && <p>
              {waiting && <><button disabled={!!r.stale} onClick={() => act(r, "accept")}>Accept</button><button onClick={() => act(r, "reject")}>Reject</button></>}
              {(busy || waiting) && <button onClick={() => act(r, "cancel")}>Cancel</button>}
              {(waiting || r.status === "failed" || r.status === "cancelled") && <button onClick={() => act(r, "retry")}>Retry</button>}
              {r.outcome === "accepted" && <button onClick={() => act(r, "undo")}>Undo</button>}
              <button onClick={() => act(r, "deliver", { attempt: r.attempt })}>Demo: deliver reply</button>
              {r.attempt > 1 && <button onClick={() => act(r, "deliver", { attempt: r.attempt - 1 })}>Demo: deliver old reply</button>}
              <button onClick={() => { const text = prompt("Feedback", r.feedback || ""); if (text) act(r, "feedback", { text }); }}>Feedback</button>
            </p>}
          </div>
        );
      })}
    </details>
  );
}
