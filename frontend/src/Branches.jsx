import { useEffect, useState } from "react";
import Editor from "./Editor.jsx";
import Review from "./Merge.jsx";

export default function Branches(props) {
  const { api, doc, canEdit } = props;
  const [branch, setBranch] = useState("");  // "" is main
  const [info, setInfo] = useState(null);
  const [status, setStatus] = useState("Saved");
  const [reload, setReload] = useState(0);
  const [old, setOld] = useState(null);
  const url = `/documents/${doc.id}`;
  const load = async () => setInfo(await (await api(`${url}/branches?branch=${branch}`)).json());
  useEffect(() => { load().catch(() => {}); }, [branch, status, reload]);

  const name = (id) => (id ? info.branches.find((b) => b.id === id)?.name : "main");
  const post = async (path, body) => { await api(url + path, "POST", body); await load(); };
  async function view(version) {
    setOld({ version, blocks: await (await api(`${url}/versions/${version}?branch=${branch}`)).json() });
  }

  return (
    <>
      {info && <section>
        <p>Branch:{" "}
          <select disabled={status !== "Saved"} value={branch} onChange={(e) => { setBranch(e.target.value); setOld(null); }}>
            <option value="">main</option>
            {info.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          {canEdit && branch && <button onClick={() => post("/reviews", { source: branch })}>Request review into main</button>}
        </p>
        <details>
          <summary>History</summary>
          {info.history.map((h) => (
            <div key={h.version}>
              v{h.version}: {h.note}, {h.name || "system"}, {h.at}
              <button onClick={() => view(h.version)}>View</button>
              {canEdit && <>
                <button disabled={status !== "Saved"} onClick={async () => { await post("/restore", { branch, version: h.version }); setReload(reload + 1); }}>Restore</button>
                <button onClick={() => { const n = prompt("Branch name"); if (n) post("/branches", { branch, version: h.version, name: n }); }}>Branch from here</button>
              </>}
            </div>
          ))}
          {old && <pre>Version {old.version}{"\n"}{old.blocks.map((b) => b.text).join("\n")}</pre>}
        </details>
        {info.reviews.map((r) => <Review key={r.id} api={api} review={r} label={`${name(r.source)} into ${name(r.target)}`} onDone={() => setReload(reload + 1)} />)}
      </section>}
      <Editor key={branch + reload} {...props} branch={branch} onStatus={setStatus} />
    </>
  );
}
