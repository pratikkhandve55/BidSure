import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowUpRight,
  Download,
  FileText,
  ScanText,
  Eye,
  RotateCcw,
  Upload,
} from "lucide-react";
import { api, blobFile, download } from "./api";
import { useApp } from "./context";
import {
  Badge,
  Empty,
  Err,
  Field,
  Head,
  Loading,
  Modal,
  Submit,
  Table,
  formValues,
  useAction,
  useRecord,
} from "./ui";
import { day, when, type Doc } from "./types";
export function Documents({ view = "documents" }: { view?: string }) {
  const { data, refresh } = useApp(),
    w = data!,
    [sp] = useSearchParams(),
    [status, set] = useState(sp.get("filter") || ""),
    [cat, sc] = useState(""),
    [bidder, sb] = useState(""),
    [tender, st] = useState(""),
    [upload, up] = useState(false);
  const active = w.documents.some((d) =>
    ["Queued", "Extracting"].includes(d.status),
  );
  useEffect(() => {
    if (active) {
      const t = setInterval(() => void refresh().catch(() => {}), 1800);
      return () => clearInterval(t);
    }
  }, [active, refresh]);
  const rows = w.documents.filter(
    (d) =>
      (!status ||
        d.status === status ||
        (status === "Processing" &&
          ["Queued", "Extracting"].includes(d.status))) &&
      (!cat || d.category === cat) &&
      (!bidder || d.vendor === bidder) &&
      (!tender || d.tender_id === tender) &&
      (view === "documents" || d.bid_id),
  );
  return (
    <>
      <Head
        section={view === "documents" ? "Procurement" : "Document intelligence"}
        title={
          {
            documents: "Document register",
            ocr: "OCR extraction",
            classification: "Document classification",
          }[view]!
        }
        sub={
          {
            documents:
              "Inspect submitted evidence, processing history and document versions.",
            ocr: "Inspect embedded text and Tesseract results with page-level evidence.",
            classification:
              "Inspect keyword-based classifications, uncertainty and officer corrections.",
          }[view]!
        }
      >
        <Link className="btn" to="/verify">
          <Upload size={15} />
          Verify PAN/GST PDF
        </Link>
        {w.user.role === "vendor" && (
          <button className="btn primary" onClick={() => up(true)}>
            <Upload size={15} />
            Upload evidence
          </button>
        )}
      </Head>
      <section className="panel">
        <div className="panel-heading">
          <h2>
            {view === "documents"
              ? "All documents"
              : view === "ocr"
                ? "Extraction results"
                : "Classification results"}{" "}
            <em>{rows.length}</em>
          </h2>
        </div>
        <Table
          rows={rows}
          filters={
            <>
              {[
                [cat, sc, "Categories", Object.entries(w.categories)],
                [
                  status,
                  set,
                  "Statuses",
                  [
                    ...new Set([
                      "Processing",
                      ...w.documents.map((d) => d.status),
                    ]),
                  ].map((v) => [v, v]),
                ],
                [
                  bidder,
                  sb,
                  "Suppliers",
                  [
                    ...new Set(
                      w.documents.map((d) => d.vendor || "").filter(Boolean),
                    ),
                  ].map((v) => [v, v]),
                ],
                [tender, st, "Tenders", w.tenders.map((t) => [t.id, t.title])],
              ].map((item, i) => {
                const [value, fn, label, opts] = item as [
                  string,
                  (s: string) => void,
                  string,
                  string[][],
                ];
                return (
                  <select
                    key={i}
                    aria-label={label}
                    value={value}
                    onChange={(e) => fn(e.target.value)}
                  >
                    <option value="">All {label.toLowerCase()}</option>
                    {opts.map(([v, n]) => (
                      <option value={v} key={v}>
                        {n}
                      </option>
                    ))}
                  </select>
                );
              })}
            </>
          }
          cols={[
            {
              label: "Document",
              value: (d) => d.name,
              render: (d) => (
                <Link className="cell-title" to={"/documents/" + d.id}>
                  <b>{d.name}</b>
                  <small>
                    {d.id}
                    {!d.current ? " · Previous version" : ""}
                  </small>
                </Link>
              ),
            },
            {
              label: "Category",
              value: (d) => d.category,
              render: (d) => w.categories[d.category] || d.category,
            },
            {
              label:
                view === "classification"
                  ? "Classification method"
                  : view === "ocr"
                    ? "Extraction method"
                    : "Supplier",
              render: (d) =>
                view === "classification"
                  ? d.classification.method || "Pending"
                  : view === "ocr"
                    ? d.source || "Pending"
                    : d.vendor || "Procurement office",
            },
            {
              label: "Processing status",
              value: (d) => d.status,
              render: (d) => <Badge value={d.status} />,
            },
            {
              label: "Uploaded",
              value: (d) => d.created_at,
              render: (d) => day(d.created_at),
            },
          ]}
        />
      </section>
      {upload && (
        <Modal title="Choose a bid for evidence upload" close={() => up(false)}>
          <div className="result-list">
            {w.bids
              .filter((b) =>
                [
                  "Draft",
                  "Clarification requested",
                  "Additional documents requested",
                ].includes(b.status),
              )
              .map((b) => (
                <Link to={"/bids/" + b.id} key={b.id}>
                  {b.tender}
                  <small>{b.id}</small>
                </Link>
              ))}
          </div>
          <Link className="btn" to="/tenders">
            Browse open tenders
          </Link>
        </Modal>
      )}
    </>
  );
}
export function DocumentPage() {
  const { id } = useParams(),
    { data } = useApp(),
    w = data!,
    [version, bump] = useState(0),
    { value: d, error } = useRecord<Doc>("/documents/" + id, version),
    a = useAction(),
    [preview, setPreview] = useState(""),
    [edit, setEdit] = useState(false);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  useEffect(() => {
    if (d && ["Queued", "Extracting"].includes(d.status)) {
      const t = setInterval(() => bump((v) => v + 1), 1500);
      return () => clearInterval(t);
    }
  }, [d?.status]);
  if (error) return <Err text={error} />;
  if (!d) return <Loading />;
  const base = "/documents/" + id,
    bid = w.bids.find((b) => b.id === d.bid_id),
    unlocked =
      d.current &&
      bid &&
      !["Approved", "Rejected"].includes(bid.status) &&
      (w.user.role !== "vendor" ||
        [
          "Draft",
          "Clarification requested",
          "Additional documents requested",
        ].includes(bid.status));
  return (
    <>
      <Head
        section={"Document · " + id}
        title={w.categories[d.category] || d.category}
        sub={d.name}
      >
        <button
          className="btn"
          onClick={() =>
            a.run(
              async () =>
                setPreview(
                  URL.createObjectURL(
                    await blobFile(base + "/file?inline=true"),
                  ),
                ),
              "",
              false,
            )
          }
        >
          <Eye size={16} />
          Preview
        </button>
        <button
          className="btn primary"
          onClick={() =>
            a.run(() => download(base + "/file", d.name), "", false)
          }
        >
          <Download size={16} />
          Download
        </button>
      </Head>
      <Err text={a.error} />
      <div className="detail-metrics">
        {[
          ["Processing", d.status],
          [
            "Classification",
            w.categories[d.classification.category || ""] || "Unclassified",
          ],
          ["Evidence source", d.source || "Awaiting extraction"],
          ["Uploaded", when(d.created_at)],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      {d.error && <div className="notice">{d.error}</div>}
      <div className="actions bottom">
        {d.bid_id && (
          <Link className="btn" to={"/bids/" + d.bid_id}>
            Open bid workspace
          </Link>
        )}
        {unlocked && w.user.role !== "vendor" && (
          <button className="btn" onClick={() => setEdit(true)}>
            Correct extraction
          </button>
        )}
        {unlocked &&
          ["Failed", "Manual review required", "Cancelled", "Queued"].includes(
            d.status,
          ) && (
            <button
              className="btn"
              disabled={a.working}
              onClick={() =>
                a.run(async () => {
                  await api(
                    base + "/" + (d.status === "Queued" ? "cancel" : "retry"),
                    "POST",
                  );
                  bump((v) => v + 1);
                }, "Processing state updated")
              }
            >
              <RotateCcw size={15} />
              {d.status === "Queued" ? "Cancel job" : "Retry processing"}
            </button>
          )}
      </div>
      <section className="panel">
        <div className="panel-heading">
          <h2>Extracted fields</h2>
          <ScanText size={18} />
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {[
                  "Field",
                  "Extracted value",
                  "Check status",
                  "Evidence",
                  "Confidence",
                ].map(
                  (v) => (
                    <th key={v}>{v}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {Object.entries(d.fields).map(([k, f]) => (
                <tr key={k}>
                  <td>{k.replace("_", " ")}</td>
                  <td>
                    <b>{f.value}</b>
                  </td>
                  <td>{f.validation || "Not checked"}</td>
                  <td>
                    {f.quote}
                    <small className="block">
                      {f.source}
                      {f.page ? " · Page " + f.page : ""}
                    </small>
                  </td>
                  <td>
                    {f.confidence == null
                      ? "Unscored"
                      : Math.round(f.confidence * 100) + "%"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!Object.keys(d.fields).length && (
          <Empty title="No structured fields" />
        )}
      </section>
      <section className="panel inset">
        <h2>Classification & provenance</h2>
        <p>
          {d.classification.method || "No classification executed"} ·{" "}
          {d.classification.certainty || "Unclassified"}
        </p>
        <p>
          {Math.ceil(d.size / 1024)} KB · {d.mime} ·{" "}
          {d.current ? "Current version" : "Historical version"}
        </p>
        {d.pages?.map((p) => (
          <details key={p.page}>
            <summary>
              Page {p.page} · {p.source}
            </summary>
            <pre>{p.text || "No readable text."}</pre>
          </details>
        ))}
      </section>
      <section className="panel inset">
        <h2>Processing history</h2>
        {d.jobs?.map((j) => (
          <div className="record-line" key={j.id}>
            <div>
              <b>{j.id}</b>
              <small>
                {when(j.created_at)} {j.error}
              </small>
            </div>
            <Badge value={j.state} />
          </div>
        ))}
      </section>
      {preview && (
        <Modal title={d.name} wide close={() => setPreview("")}>
          {d.mime === "application/pdf" ? (
            <iframe title="PDF evidence preview" src={preview} />
          ) : (
            <img className="doc-image" src={preview} alt={d.name} />
          )}
        </Modal>
      )}
      {edit && (
        <Modal title="Correct document evidence" close={() => setEdit(false)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              const values = Object.fromEntries(
                Object.entries(f)
                  .filter(
                    ([k, v]) =>
                      k.startsWith("f_") &&
                      v !== "" &&
                      v !== d.fields[k.slice(2)]?.value,
                  )
                  .map(([k, v]) => [k.slice(2), v]),
              );
              await a.run(async () => {
                await api(base + "/correction", "PUT", {
                  category: f.category,
                  remarks: f.remarks,
                  values,
                });
                setEdit(false);
                bump((v) => v + 1);
              }, "Evidence correction recorded");
            }}
          >
            <Field label="Reviewed category">
              <select
                name="category"
                defaultValue={d.classification.category || d.category}
              >
                {Object.entries(w.categories).map(([k, n]) => (
                  <option key={k} value={k}>
                    {n}
                  </option>
                ))}
              </select>
            </Field>
            {[
              ...new Set([
                ...Object.keys(d.fields),
                "organization",
                "pan",
                "gstin",
                "registration",
                "certificate",
                "expiry_date",
                "turnover",
                "financial_year",
                "local_content",
                "experience",
                "declaration",
              ]),
            ].map((k) => (
              <Field label={k.replace("_", " ")} key={k}>
                <input
                  name={"f_" + k}
                  defaultValue={d.fields[k]?.value || ""}
                />
              </Field>
            ))}
            <Field label="Evidence and correction reason">
              <textarea name="remarks" minLength={4} required />
            </Field>
            <Err text={a.error} />
            <Submit working={a.working}>Save corrections</Submit>
          </form>
        </Modal>
      )}
    </>
  );
}
