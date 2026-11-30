import { useState } from "react";
import { api } from "../api";
import { go, useMe } from "../App";
import { Banner, Button, Confirm, Field, Loading, Modal, useAction, useLoad, useToast } from "../ui";

const TYPE: Record<string, string> = { practice: "Sentences", conversation: "Conversation", video_review: "Video review" };
const SRC: Record<string, string> = { tts: "George voice", mp3: "Teacher MP3", none: "Text only" };

export function LessonList() {
  const [arch, setArch] = useState(false);
  const s = useLoad(() => api.get<any[]>("/api/staff/lessons", { include_archived: arch }), [arch]);
  const cats = useLoad(() => api.get<any[]>("/api/staff/categories"));
  const [imp, setImp] = useState(false);
  const [cat, setCat] = useState<any | "new" | null>(null);
  const a = useAction();
  const toast = useToast();
  const { me } = useMe();
  const admin = me?.kind === "staff" && me.role === "admin";
  const [del, setDel] = useState<{ url: string; what: string; name: string } | null>(null);
  const remove = (d: { url: string; what: string }) => {
    setDel(null);
    a.run(async () => {
      await api.del(d.url);
      toast(`${d.what} deleted`);
      s.reload();
      cats.reload();
    });
  };
  const act =(url: string, msg: string) =>
    a.run(async () => {
      const r = await api.post(url);
      toast(msg);
      s.reload();
      return r;
    });
  return (
    <>
      <div className="page-head">
        <h1 className="grow">Lessons</h1>
        <Button icon="layers" onClick={() => setCat("new")}>
          Add a category
        </Button>
        <Button icon="upload" onClick={() => setImp(true)}>
          Import lessons
        </Button>
        <Button kind="primary" icon="plus" onClick={() => go("lessons/new")}>
          New lesson
        </Button>
      </div>
      <label className="checkbox" style={{ marginBottom: 10 }}>
        <input type="checkbox" checked={arch} onChange={(e) => setArch(e.target.checked)} /> Show archived lessons
      </label>
      {a.error && <Banner kind="error">{a.error}</Banner>}
      <Loading s={s}>
        {(rows) => {
          const groups: Record<string, any[]> = {};
          rows.forEach((r) => (groups[r.category] = groups[r.category] || []).push(r));
          const allCats = cats.data || [];
          return rows.length || allCats.length ? (
            <div className="stack">
              {allCats.map((c: any) => (
                <div className="panel" key={c.id}>
                  <div className="row" style={{ marginBottom: 8 }}>
                    <h2 className="grow" style={{ margin: 0 }}>
                      {c.name}
                    </h2>
                    <Button size="small" kind="ghost" icon="edit" onClick={() => setCat(c)}>
                      Rename
                    </Button>
                    {admin && !(groups[c.name] || []).length && (
                      <Button size="small" kind="danger" icon="trash" onClick={() => setDel({ url: `/api/admin/categories/${c.id}`, what: "Category", name: c.name })}>
                        Delete
                      </Button>
                    )}
                  </div>
                  {(groups[c.name] || []).length ? (
                    <table className="t">
                      <tbody>
                        {groups[c.name].map((l) => (
                          <tr key={l.id}>
                            <td className="click" style={{ cursor: "pointer" }} onClick={() => go(`lessons/${l.id}`)}>
                              <strong>{l.title}</strong>
                              <div className="small muted">
                                Lesson {l.id}, version {l.version_no}, {TYPE[l.type]}, {SRC[l.audio_source]}, {l.difficulty}
                              </div>
                            </td>
                            <td style={{ width: 230 }}>
                              {l.status === "published" && <span className="tag">published</span>}
                              {l.status === "unpublished" && <span className="tag amber">not published</span>}
                              {l.status === "archived" && <span className="tag grey">archived</span>}{" "}
                              {!!l.has_unpublished_changes && <span className="tag blue">changes not published</span>}
                            </td>
                            <td style={{ width: admin ? 390 : 330 }}>
                              <div className="row" style={{ justifyContent: "flex-end" }}>
                                <Button size="small" icon="edit" onClick={() => go(`lessons/${l.id}`)}>
                                  Edit
                                </Button>
                                <Button size="small" icon="eye" onClick={() => go(`lessons/${l.id}/preview`)}>
                                  Preview
                                </Button>
                                <Button size="small" icon="copy" aria-label="Duplicate" title="Duplicate" onClick={() => act(`/api/staff/lessons/${l.id}/duplicate`, "Lesson duplicated")} />
                                {l.status === "archived" ? (
                                  <Button size="small" icon="restore" aria-label="Unarchive" title="Bring back" onClick={() => act(`/api/staff/lessons/${l.id}/unarchive`, "Lesson brought back")} />
                                ) : (
                                  <Button size="small" icon="archive" aria-label="Archive" title="Archive" onClick={() => act(`/api/staff/lessons/${l.id}/archive`, "Lesson archived")} />
                                )}
                                {admin && (
                                  <Button size="small" kind="danger" icon="trash" aria-label="Delete" title="Delete" onClick={() => setDel({ url: `/api/admin/lessons/${l.id}`, what: "Lesson", name: l.title })} />
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p className="muted small">No lessons in this category.</p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="empty">No lessons yet. Make a new lesson, or import a workbook.</div>
          );
        }}
      </Loading>
      {del && (
        <Confirm
          title={`Delete ${del.what.toLowerCase()}`}
          message={<>Delete <strong>{del.name}</strong> permanently? This cannot be undone.</>}
          yes="Delete"
          danger
          onYes={() => remove(del)}
          onNo={() => setDel(null)}
        />
      )}
      {imp && <ImportLessons onClose={() => { setImp(false); s.reload(); cats.reload(); }} />}
      {cat && <CategoryForm c={cat === "new" ? null : cat} onClose={() => setCat(null)} onSaved={() => { setCat(null); cats.reload(); s.reload(); }} />}
    </>
  );
}

function CategoryForm({ c, onClose, onSaved }: { c: any | null; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(c?.name || "");
  const [ord, setOrd] = useState<number>(c?.ord || 0);
  const a = useAction();
  return (
    <Modal title={c ? "Rename category" : "Add a category"} onClose={onClose}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          a.run(async () => {
            if (c) await api.put(`/api/staff/categories/${c.id}`, { name, ord });
            else await api.post("/api/staff/categories", { name });
            onSaved();
          });
        }}
      >
        <Field label="Name">
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} required />
        </Field>
        {c && (
          <Field label="Position" hint="Smaller numbers come first.">
            <input type="number" value={ord} onChange={(e) => setOrd(Number(e.target.value))} />
          </Field>
        )}
        {a.error && <Banner kind="error">{a.error}</Banner>}
        <div className="row end">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button kind="primary" type="submit" disabled={a.busy}>Save</Button>
        </div>
      </form>
    </Modal>
  );
}

function ImportLessons({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [rep, setRep] = useState<any>(null);
  const [dup, setDup] = useState("skip");
  const [done, setDone] = useState<any>(null);
  const a = useAction();
  const check = (f: File) => {
    setFile(f);
    setRep(null);
    const fd = new FormData();
    fd.append("file", f);
    a.run(async () => setRep(await api.post("/api/staff/lessons/import/check", fd)));
  };
  const commit = () => {
    const fd = new FormData();
    fd.append("file", file!);
    fd.append("duplicates", dup);
    a.run(async () => setDone(await api.post("/api/staff/lessons/import/commit", fd)));
  };
  return (
    <Modal title="Import lessons" onClose={onClose} wide>
      {done ? (
        <div className="stack">
          <Banner kind="ok">
            {done.imported.length} lessons imported{done.skipped ? `, ${done.skipped} skipped` : ""}. They are not published yet: open each one, check it in Preview, then press Publish.
          </Banner>
          <div className="row end">
            <Button kind="primary" onClick={onClose}>Close</Button>
          </div>
        </div>
      ) : (
        <div className="stack">
          <p className="muted">Choose lessons.xlsx, or a zip with lessons.xlsx and an audio folder for MP3 lessons. See import-templates/IMPORT_GUIDE.md.</p>
          <input type="file" accept=".xlsx,.zip" onChange={(e) => e.target.files?.[0] && check(e.target.files[0])} />
          {a.error && <Banner kind="error">{a.error}</Banner>}
          {rep && (
            <>
              {rep.errors.length ? (
                <Banner kind="error">
                  Nothing can be imported until these are fixed:
                  <ul>
                    {rep.errors.slice(0, 40).map((e: string, i: number) => (
                      <li key={i}>{e}</li>
                    ))}
                  </ul>
                </Banner>
              ) : (
                <Banner kind="ok">{rep.lessons.length} lessons are ready to import.</Banner>
              )}
              <table className="t">
                <thead>
                  <tr>
                    <th>Key</th>
                    <th>Title</th>
                    <th>Category</th>
                    <th>Type</th>
                    <th>Audio</th>
                    <th className="num">Sentences</th>
                    <th className="num">Words</th>
                  </tr>
                </thead>
                <tbody>
                  {rep.lessons.map((l: any) => (
                    <tr key={l.key}>
                      <td>{l.key}</td>
                      <td>{l.title}</td>
                      <td>{l.category}</td>
                      <td>{TYPE[l.type] || l.type}</td>
                      <td>{SRC[l.audio_source] || l.audio_source}</td>
                      <td className="num">{l.sentences}</td>
                      <td className="num">{l.vocabulary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {rep.duplicates.length > 0 && (
                <Banner kind="warn">
                  {rep.duplicates.length} lesson(s) have the same title as an existing lesson in the same category: {rep.duplicates.map((d: any) => d.title).join(", ")}.
                  <div className="row" style={{ marginTop: 8 }}>
                    <label className="checkbox">
                      <input type="radio" name="dup" checked={dup === "skip"} onChange={() => setDup("skip")} /> Skip them
                    </label>
                    <label className="checkbox">
                      <input type="radio" name="dup" checked={dup === "separate"} onChange={() => setDup("separate")} /> Import as separate lessons
                    </label>
                  </div>
                </Banner>
              )}
              <div className="row end">
                <Button onClick={onClose}>Cancel</Button>
                <Button kind="primary" icon="upload" disabled={!!rep.errors.length || a.busy} onClick={commit}>
                  Import
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
