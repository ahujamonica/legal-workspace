import { useState } from "react";

export default function Merge({ api, review, label, onDone }) {
  const [data, setData] = useState(null);
  const url = `/reviews/${review.id}`;
  const load = async () => setData(await (await api(url)).json());
  async function send(action, more = {}) {
    try {
      await api(url, "POST", { action, hash: data.preview?.hash, ...more });
      if (action === "merge") onDone();
    } finally {
      await load(); // after a refusal, show the fresh preview
    }
  }
  function resolve(id, pick) {
    const text = pick === "custom" ? prompt("New wording") : "";
    const note = prompt("Reason for this choice");
    if (note && text !== null) send("resolve", { conflict: id, pick, text, note });
  }
  async function exportApproved() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await (await api(url + "/export")).blob());
    link.download = "approved.docx";
    link.click();
  }
  const p = data?.preview;
  return (
    <div className="block">
      <b>Review {review.id}: {label}</b> <span className="stamp">{data?.state || review.state}</span> <button onClick={load}>Open / refresh</button>
      {data && <>
        {p && <>
          <p><small>Shared starting version: v{p.start.split(":")[1]}. Source v{p.source_rev.split(":")[1]}, target v{p.target_rev.split(":")[1]}.</small></p>
          <table><tbody>
            <tr><th>Start</th><th>Source branch</th><th>Target</th></tr>
            {p.changes.map((c) => <tr key={c.id}><td>{c.start ?? "(none)"}</td><td>{c.source ?? "(none)"}</td><td>{c.target ?? "(none)"}</td></tr>)}
          </tbody></table>
          {p.conflicts.map((c) => (
            <div key={c.id} className="conflict">
              <p>{c.id === "order" ? "Paragraphs were moved differently." : <>Source: {c.mine?.text ?? "(deleted)"}<br />Target: {c.theirs?.text ?? "(deleted)"}</>}</p>
              {(c.id !== "order" && c.mine && c.theirs ? ["source", "target", "custom"] : ["source", "target"]).map((v) => <button key={v} onClick={() => resolve(c.id, v)}>Use {v}</button>)}
              {p.choices[c.id] && <p>Chosen: {p.choices[c.id].pick}. Reason: {p.choices[c.id].reason}</p>}
            </div>
          ))}
          {p.comments.length > 0 && <p>Open comments: {p.comments.join(" | ")}</p>}
          <details><summary>Combined text to approve</summary><pre>{p.blocks.map((b) => b.text).join("\n")}</pre></details>
          <button onClick={() => send("submit")}>Submit for review</button>
          <button onClick={() => { const note = prompt("Comment"); if (note) send("comment", { note }); }}>Comment</button>
          <button onClick={() => { const note = prompt("What should change?"); if (note) send("changes", { note }); }}>Request changes</button>
          <button disabled={p.unresolved > 0} onClick={() => send("approve")}>Approve (partner)</button>
          <button disabled={data.state !== "Approved"} onClick={() => send("merge")}>Merge (partner)</button>
        </>}
        {data.state === "Merged" && <button onClick={exportApproved}>Export approved version</button>}
        {data.notes.map((n, i) => <p key={i}>{n}</p>)}
        {data.approvals.map((a, i) => <p key={i}><small>Approval by {a.name}, {a.at}, source v{a.source_rev.split(":")[1]}, target v{a.target_rev.split(":")[1]}</small></p>)}
      </>}
    </div>
  );
}
