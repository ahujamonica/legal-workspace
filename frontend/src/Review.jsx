import { useState } from "react";

export default function Review({ api, caseId, canEdit, onOpen }) {
  const [rows, setRows] = useState(null);
  const url = `/matters/${caseId}`;
  const load = async () => setRows(await (await api(url + "/review")).json());
  async function correct(field) {
    const value = prompt(`Your correction for ${field}`);
    if (!value) return;
    await api(url + "/corrections", "POST", { field, value });
    load();
  }
  return (
    <section>
      <h2>Review table <button onClick={load}>{rows ? "Refresh" : "Show"}</button></h2>
      {rows && <table>
        <tbody>{rows.map((r) => (
          <tr key={r.field}>
            <th>{r.field}<br /><small>{r.status}</small></th>
            <td>
              {r.values.map((v, i) => (
                <div key={i}>
                  <button onClick={() => onOpen(v)}>{v.value}</button> {v.doc}
                  {v.proposed && " (proposed)"}{v.older && " (Older version)"}
                </div>
              ))}
              {r.corrections.map((c, i) => <div key={i}><b>Lawyer correction:</b> {c.value}, by {c.name}. Not partner approval.</div>)}
              {canEdit && <button onClick={() => correct(r.field)}>Add correction</button>}
            </td>
          </tr>
        ))}</tbody>
      </table>}
    </section>
  );
}
