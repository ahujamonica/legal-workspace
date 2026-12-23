import { useEffect, useRef, useState } from "react";
import AI from "./AI.jsx";

// Turns **bold** and *italic* marks into real formatting.
const format = (text) => text.split(/(\*\*\*.+?\*\*\*|\*\*.+?\*\*|\*.+?\*)/).map((part, i) => {
  const stars = part.length - part.replace(/^\*+/, "").length;
  const core = stars ? part.slice(stars, -stars) : part;
  return stars === 3 ? <b key={i}><i>{core}</i></b> : stars === 2 ? <b key={i}>{core}</b> : stars === 1 ? <i key={i}>{core}</i> : core;
});
const TYPES = { title: "Title", h1: "Heading 1", h2: "Heading 2", p: "Text", bullet: "Bullet", number: "Numbered" };

export default function Editor({ api, token, doc, branch, onStatus, docs, canEdit, onClose }) {
  const [blocks, setBlocks] = useState(null);
  const [version, setVersion] = useState(0);
  const [comments, setComments] = useState([]);
  const [status, setStatus] = useState("Saved");
  const [source, setSource] = useState(null);
  const [conflict, setConflict] = useState(null);
  const [asking, setAsking] = useState(null);
  const [choices, setChoices] = useState({});
  const [online, setOnline] = useState([]);
  const [offline, setOffline] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const latest = useRef(null);
  const ref = useRef("");        // where that copy is saved on the server
  const changeNote = useRef("");
  const base = useRef(null);     // last copy the server and this tab agreed on
  const pending = useRef(null);  // a save sent but not yet confirmed
  const state = useRef({});
  const selection = useRef({});
  latest.current = blocks;
  state.current = { ...state.current, status };
  const url = `/documents/${doc.id}`;
  const query = `?branch=${branch}`;
  const fetchDraft = async () => (await api(url + "/draft" + query)).json();
  useEffect(() => { onStatus(revoked ? "Saved" : status); }, [status, revoked]);
  const lose = () => { setRevoked(true); setStatus("Not saved"); setSource(null); setComments([]); };

  async function refresh() {
    const before = latest.current;
    const d = await fetchDraft();
    setComments(d.comments);
    if (state.current.status !== "Saved" || latest.current !== before) return;
    base.current = d.blocks;
    ref.current = "v:" + d.version;
    state.current.version = d.version;
    setBlocks(d.blocks);
    setVersion(d.version);
  }
  useEffect(() => { refresh().catch(() => {}); }, []);

  // Live connection. It reconnects by itself unless access was removed.
  useEffect(() => {
    if (offline || revoked) return;
    let socket, timer, stopped = false;
    const connect = () => {
      socket = new WebSocket(`ws://${location.host}/api/ws/${doc.id}${query}`);
      socket.onopen = () => socket.send(token);
      socket.onmessage = (e) => {
        const m = JSON.parse(e.data);
        setOnline(m.online);
        if (m.version !== state.current.version || m.notes !== state.current.notes) {
          state.current.notes = m.notes;
          refresh().catch(() => {});
        }
      };
      socket.onclose = (e) => {
        setOnline([]);
        if (e.code === 4003) lose();
        else if (!stopped) timer = setTimeout(connect, 1000);
      };
    };
    connect();
    return () => { stopped = true; clearTimeout(timer); socket.close(); };
  }, [offline, revoked]);

  // Autosave. Only one save runs at a time, and a failed one is retried with the same ID.
  useEffect(() => {
    if (offline || revoked || !["Unsaved", "Offline"].includes(status)) return;
    const timer = setTimeout(async () => {
      const p = (pending.current ||= { save_id: crypto.randomUUID(), base_ref: ref.current, note: changeNote.current, blocks: latest.current });
      setStatus("Saving");
      try {
        const res = await (await api(url + "/draft" + query, "PUT", p)).json();
        pending.current = null;
        const typed = latest.current !== p.blocks;
        if (res.conflicts.length) {
          if (typed) return setStatus("Unsaved");
          setChoices({});
          setConflict(res);
          return setStatus("Conflict");
        }
        base.current = typed ? p.blocks : res.blocks;
        ref.current = typed ? "s:" + p.save_id : "v:" + res.version;
        state.current.version = res.version;
        setVersion(res.version);
        if (!typed) setBlocks(res.blocks);
        setStatus(typed ? "Unsaved" : "Saved");
      } catch (error) {
        if ([401, 403, 404].includes(error.status)) lose();
        else setStatus("Offline");
      }
    }, status === "Offline" ? 3000 : 800);
    return () => clearTimeout(timer);
  }, [blocks, status, offline, revoked]);

  useEffect(() => {
    const warn = (e) => { if (status !== "Saved") e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [status]);

  function resolve() {
    let next = [...conflict.blocks];
    for (const c of conflict.conflicts) {
      const choice = choices[c.id];
      if (c.id === "order") {
        if (choice === "mine") {
          const place = new Map(latest.current.map((b, i) => [b.id, i]));
          next.sort((a, b) => (place.get(a.id) ?? 1e9) - (place.get(b.id) ?? 1e9));
        }
        continue;
      }
      const at = next.findIndex((b) => b.id === c.id);
      const chosen = choice === "mine" ? [c.mine] : choice === "theirs" ? [c.theirs]
        : [c.theirs, c.mine && { ...c.mine, id: crypto.randomUUID().slice(0, 8) }];
      next.splice(at, 1, ...chosen.filter(Boolean));
    }
    base.current = conflict.current;
    ref.current = "v:" + conflict.version;
    setBlocks(next);
    setConflict(null);
    setStatus("Unsaved");
  }

  if (revoked) {
    const unsent = (blocks || []).filter((b) => base.current?.find((x) => x.id === b.id)?.text !== b.text);
    return (
      <section>
        <p className="error"><b>Your access was removed. Unsent changes were NOT saved.</b></p>
        {unsent.map((b) => <pre key={b.id}>{b.text}</pre>)}
        <button onClick={onClose}>Close</button>
      </section>
    );
  }

  if (!blocks) return <p>Opening {doc.name}...</p>;

  const change = (next) => { setBlocks(next); setStatus((s) => (s !== "Saved" ? s : offline ? "Offline" : "Unsaved")); };
  const update = (id, patch) => change(blocks.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  const move = (i, step) => {
    const next = [...blocks];
    const [block] = next.splice(i, 1);
    next.splice(i + step, 0, block);
    change(next);
  };
  const add = (i) => change([...blocks.slice(0, i + 1), { id: crypto.randomUUID().slice(0, 8), type: "p", text: "" }, ...blocks.slice(i + 1)]);
  function mark(block, stars) {
    const { id, start, end } = selection.current;
    if (id !== block.id || start === end) return alert("Select some text first");
    const t = block.text;
    update(block.id, { text: t.slice(0, start) + stars + t.slice(start, end) + stars + t.slice(end) });
  }
  async function comment(block) {
    const { id, start, end } = selection.current;
    const quote = id === block.id ? block.text.slice(start, end) : "";
    const text = prompt(quote ? `Comment on "${quote}"` : "Comment on this paragraph");
    if (!text) return;
    await api(url + "/comments" + query, "POST", { block_id: block.id, quote, text });
    setComments((await fetchDraft()).comments);
  }
  async function toggle(c) {
    await api(`/comments/${c.id}/toggle`, "POST");
    setComments((await fetchDraft()).comments);
  }
  async function exportWord() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await (await api(url + "/export" + query)).blob());
    link.download = "draft-" + doc.name;
    link.click();
  }
  async function showSource(id) {
    const d = docs.find((x) => x.id === id);
    setSource(d ? { id, ...(await (await api(`/documents/${id}/preview`)).json()) } : null);
  }
  const note = (c) => (
    <blockquote key={c.id}>
      <b>{c.by}</b>: {c.text} {c.quote && <i>(on "{c.quote}")</i>}
      <br /><small>version {c.version}, {c.state}, {c.resolved ? "resolved" : "open"}</small>
      <button onClick={() => toggle(c)}>{c.resolved ? "Reopen" : "Resolve"}</button>
    </blockquote>
  );

  return (
    <section>
      <h2>{doc.name}</h2>
      <p className="editor-bar"><span className={"stamp " + status.split(" ")[0]}>{status}</span> Version {version}
        <button onClick={() => setOffline(!offline)}>{offline ? "Reconnect" : "Simulate offline"}</button>
        <span> Online: {offline ? "you are offline" : online.join(", ")} </span>
        <button disabled={status !== "Saved"} onClick={exportWord}>Export Word</button>
        <button disabled={status !== "Saved"} onClick={onClose}>Close</button>
      </p>
      {conflict && <div className="conflict">
        <h3>Someone else changed the same thing. Choose what to keep.</h3>
        {conflict.conflicts.map((c) => (
          <div key={c.id}>
            {c.id === "order" ? <p>Paragraphs were moved differently.</p>
              : <><p>Mine: {c.mine?.text ?? "(deleted)"}</p><p>Theirs: {c.theirs?.text ?? "(deleted)"}</p></>}
            {(c.id === "order" ? ["mine", "theirs"] : ["mine", "theirs", "both"]).map((v) => (
              <label key={v}><input type="radio" name={c.id} onChange={() => setChoices({ ...choices, [c.id]: v })} /> Keep {v} </label>
            ))}
          </div>
        ))}
        <button disabled={Object.keys(choices).length < conflict.conflicts.length} onClick={resolve}>Apply choices</button>
      </div>}
      {canEdit && <input placeholder="Change note (optional)" onChange={(e) => (changeNote.current = e.target.value)} />}
      <AI api={api} url={url} query={query} matterUrl={`/matters/${doc.matter_id}`} canEdit={canEdit} asking={asking} onSent={() => setAsking(null)} />
      <div className="columns editor">
        <aside>
          <h3>Original (read only)</h3>
          <select onChange={(e) => showSource(e.target.value)}>
            <option value="">Choose a source to show</option>
            {docs.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          {source && <pre>{source.text}</pre>}
        </aside>
        <div>
          {blocks.map((b, i) => (
            <div key={b.id} className="block para">
              {canEdit && !conflict && <div className="tools">
                <select value={b.type} onChange={(e) => update(b.id, { type: e.target.value })}>
                  {Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <button onClick={() => mark(b, "**")}>B</button>
                <button onClick={() => mark(b, "*")}>I</button>
                <button disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
                <button disabled={i === blocks.length - 1} onClick={() => move(i, 1)}>↓</button>
                <button onClick={() => add(i)}>+</button>
                <button onClick={() => change(blocks.filter((x) => x.id !== b.id))}>Delete</button>
              </div>}
              <textarea className={b.type} readOnly={!canEdit || !!conflict} value={b.text} rows={Math.ceil(b.text.length / 55) || 1}
                onChange={(e) => update(b.id, { text: e.target.value })}
                onSelect={(e) => (selection.current = { id: b.id, start: e.target.selectionStart, end: e.target.selectionEnd })} />
              {b.text.includes("*") && <div>{format(b.text)}</div>}
              <button disabled={status !== "Saved"} onClick={() => comment(b)}>Comment</button>
              {canEdit && <button disabled={status !== "Saved"} onClick={() => {
                const s = selection.current;
                if (s.id !== b.id || s.start === s.end) return alert("Select some text first");
                setAsking({ block_id: b.id, start: s.start, end: s.end, selected: b.text.slice(s.start, s.end) });
              }}>Ask AI</button>}
              {comments.filter((c) => c.block_id === b.id).map(note)}
            </div>
          ))}
          {comments.some((c) => !blocks.some((b) => b.id === c.block_id)) && <h3>Comments with unresolved location</h3>}
          {comments.filter((c) => !blocks.some((b) => b.id === c.block_id)).map(note)}
        </div>
      </div>
    </section>
  );
}
