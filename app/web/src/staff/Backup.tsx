import { useEffect, useState } from "react";
import { api, when } from "../api";
import { Banner, Button, Confirm, Field, Loading, Spinner, useAction, useLoad, useToast } from "../ui";

export function Backup() {
  const s = useLoad(() => api.get("/api/staff/backup"));
  const [dest, setDest] = useState("");
  const [ask, setAsk] = useState<string | null>(null);
  const a = useAction();
  const toast = useToast();
  const running = s.data?.state?.running;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(s.reload, 1500);
    return () => clearInterval(t);
  }, [running]);
  const start = (confirm = false) =>
    a.run(async () => {
      try {
        await api.post("/api/staff/backup", { destination: dest, confirm_overwrite: confirm });
        toast("Backup started");
        s.reload();
      } catch (e: any) {
        if (e.status === 409 && !confirm && e.message.includes("already exists")) setAsk(e.message);
        else throw e;
      }
    });
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Backup</h1>
      </div>
      <Loading s={s}>
        {(d) => (
          <>
            <div className="panel stack" style={{ maxWidth: 760 }}>
              <h2>Back up now</h2>
              <p className="muted">
                Copies the database, all lesson audio and all student recordings to a USB drive or folder. After the first time, only new and changed files are copied. Nothing is ever deleted.
              </p>
              <Field label="Where to" hint="Choose a USB drive, or type a folder such as D:\Backups.">
                <select value={d.drives.some((x: any) => x.path === dest) ? dest : ""} onChange={(e) => setDest(e.target.value)}>
                  <option value="">Choose a drive…</option>
                  {d.drives.map((x: any) => (
                    <option key={x.path} value={x.path}>
                      {x.path} {x.removable ? "(USB drive)" : ""}, {x.free_gb} GB free of {x.total_gb} GB
                    </option>
                  ))}
                </select>
              </Field>
              <input type="text" value={dest} onChange={(e) => setDest(e.target.value)} placeholder="or type a folder, e.g. E:\" />
              {a.error && <Banner kind="error">{a.error}</Banner>}
              {d.state.error && <Banner kind="error">The last backup failed: {d.state.error}</Banner>}
              <div className="row">
                <Button kind="primary" size="big" icon="save" disabled={!dest || running || a.busy} onClick={() => start(false)}>
                  Back up now
                </Button>
                {running && <Spinner label={d.state.progress} />}
              </div>
            </div>
            <div className="panel">
              <h2>Backup log</h2>
              {d.log.length ? (
                <table className="t">
                  <thead>
                    <tr>
                      <th>Started</th>
                      <th>By</th>
                      <th>Where</th>
                      <th>Result</th>
                      <th className="num">Copied</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.log.map((b: any) => (
                      <tr key={b.id}>
                        <td>{when(b.started_at)}</td>
                        <td>{b.display_name}</td>
                        <td className="small">{b.destination}</td>
                        <td>{b.outcome === "ok" ? <span className="tag">done</span> : b.outcome === "failed" ? <span className="tag red">failed</span> : <span className="tag grey">running</span>}</td>
                        <td className="num">{b.bytes ? `${(b.bytes / 1e6).toFixed(1)} MB` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="muted">No backups yet.</p>
              )}
            </div>
          </>
        )}
      </Loading>
      {ask && (
        <Confirm
          title="Update the existing backup?"
          message={<p>{ask}</p>}
          yes="Yes, update it"
          onNo={() => setAsk(null)}
          onYes={() => {
            setAsk(null);
            start(true);
          }}
        />
      )}
    </>
  );
}
