import { useEffect, useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  ArrowUpRight,
  Check,
  ChevronDown,
  Download,
  FileText,
  FolderOpen,
  Plus,
  Upload,
  ShieldCheck,
  ClipboardCheck,
  AlertCircle,
} from "lucide-react";
import { api, download } from "./api";
import { verifyDocumentPdf, type DocumentKind, type VerifyResult } from "./VerifyDocument";
import { useApp } from "./context";
import { VendorCell } from "./Dashboard";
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
import {
  day,
  when,
  type Bid,
  type BidDetail,
  type Finding,
  type Req,
} from "./types";

export function BidList({ view = "bids" }: { view?: string }) {
  const { data } = useApp(),
    w = data!,
    [sp] = useSearchParams(),
    [status, set] = useState(sp.get("filter") || ""),
    [tender, st] = useState("");
  const opts = {
    bids: [
      "Bid submissions",
      "Track bidder declarations, submitted evidence and evaluation progress.",
    ],
    decisions: [
      "Review & decisions",
      "Inspect evidence and record a reasoned procurement decision.",
    ],
    compliance: [
      "Compliance verification",
      "Inspect tender-specific checks, evidence quality and mandatory findings.",
    ],
    risk: [
      "Risk assessment",
      "Trace risk levels to individual findings and their configured weights.",
    ],
  }[view]!;
  const prop =
    view === "compliance" ? "compliance" : view === "risk" ? "risk" : "status";
  const all = w.bids.filter(
    (b) =>
      view !== "decisions" ||
      !["Approved", "Rejected", "Draft"].includes(b.status),
  );
  const rows = all.filter(
    (b) =>
      (!status || b[prop] === status) && (!tender || b.tender_id === tender),
  );
  return (
    <>
      <Head
        section={view === "risk" ? "Intelligence" : "Procurement"}
        title={opts[0]}
        sub={opts[1]}
      >
        {w.user.role === "vendor" && view === "bids" && (
          <Link className="btn primary" to="/tenders">
            <Plus size={16} />
            Start a bid
          </Link>
        )}
      </Head>
      <section className="panel">
        <div className="panel-heading">
          <h2>
            {view === "decisions" ? "Officer review queue" : "Bid register"}{" "}
            <em>{all.length}</em>
          </h2>
        </div>
        <Table
          rows={rows}
          filters={
            <>
              <select
                aria-label="Filter by tender"
                value={tender}
                onChange={(e) => st(e.target.value)}
              >
                <option value="">All tenders</option>
                {w.tenders.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by status"
                value={status}
                onChange={(e) => set(e.target.value)}
              >
                <option value="">
                  All {view === "risk" ? "risk levels" : "statuses"}
                </option>
                {[...new Set(all.map((b) => b[prop]))].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </>
          }
          cols={[
            {
              label: "Supplier / Bid ID",
              value: (b) => b.vendor,
              render: (b) => <VendorCell bid={b} />,
            },
            {
              label: "Tender",
              value: (b) => b.tender,
              render: (b) => (
                <Link to={"/tenders/" + b.tender_id}>{b.tender}</Link>
              ),
            },
            {
              label: "Compliance",
              value: (b) => b.compliance,
              render: (b) => <Badge value={b.compliance} />,
            },
            view === "risk"
              ? {
                  label: "Risk level",
                  value: (b) => b.risk_score,
                  render: (b) => (
                    <>
                      <Badge value={b.risk} />
                      <small className="block">{b.risk_score} points</small>
                    </>
                  ),
                }
              : {
                  label: "Workflow",
                  value: (b) => b.status,
                  render: (b) => <Badge value={b.status} />,
                },
            {
              label: "Submitted",
              value: (b) => b.submitted_at || "",
              render: (b) => day(b.submitted_at),
            },
            {
              label: "",
              render: (b) => (
                <Link
                  aria-label={"Open " + b.id}
                  to={
                    "/bids/" +
                    b.id +
                    (view === "risk"
                      ? "?tab=Risk"
                      : view === "decisions"
                        ? "?tab=Decision"
                        : "")
                  }
                  className="icon"
                >
                  <ArrowUpRight size={16} />
                </Link>
              ),
            },
          ]}
        />
      </section>
    </>
  );
}
export function BidPage() {
  const { id } = useParams(),
    { data } = useApp(),
    w = data!,
    [v, bump] = useState(0),
    [sp] = useSearchParams(),
    [tab, select] = useState(sp.get("tab") || "Compliance"),
    { value: b, error } = useRecord<BidDetail>("/bids/" + id, v);
  const [review, pick] = useState<Finding | null>(null),
    [decision, stage] = useState<Record<string, string> | null>(null),
    a = useAction();
  const processing = b?.documents.some(
    (d) => d.current && ["Queued", "Extracting"].includes(d.status),
  );
  useEffect(() => {
    if (processing) {
      const t = setInterval(() => bump((v) => v + 1), 1500);
      return () => clearInterval(t);
    }
  }, [processing]);
  if (error) return <Err text={error} />;
  if (!b) return <Loading />;
  const vendor = w.user.role === "vendor",
    locked = ["Approved", "Rejected"].includes(b.status);
  const canEdit =
    vendor &&
    [
      "Draft",
      "Clarification requested",
      "Additional documents requested",
    ].includes(b.status);
  const refresh = () => bump((v) => v + 1);
  async function saveDecision(f: Record<string, string>) {
    await a.run(async () => {
      await api("/bids/" + id + "/decisions", "POST", f);
      stage(null);
      refresh();
    }, "Decision recorded");
  }
  return (
    <>
      <Head
        section={"Bid workspace · " + b.id}
        title={b.vendor}
        sub={b.tender.title}
      >
        <Badge value={b.status} />
        <Link className="btn" to={"/tenders/" + b.tender_id}>
          Tender details
        </Link>
      </Head>
      <div className="detail-metrics">
        {[
          ["Mandatory compliance", b.compliance],
          ["Risk level", b.risk + " · " + b.risk_score + " points"],
          ["Optional score", b.optional_score + " / 100"],
          ["Submitted", b.submitted_at ? when(b.submitted_at) : "Draft"],
        ].map(([k, val]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{val}</b>
          </div>
        ))}
      </div>
      {canEdit && <Submission bid={b} refresh={refresh} />}
      <div className="tabs">
        {["Compliance", "Evidence", "Risk", "Decision"].map((k) => (
          <button
            key={k}
            className={tab === k ? "active" : ""}
            onClick={() => select(k)}
          >
            {k}
          </button>
        ))}
      </div>
      <Err text={a.error} />
      {tab === "Compliance" && (
        <section className="panel">
          <div className="panel-heading">
            <h2>Requirement checklist</h2>
            <ShieldCheck size={18} />
          </div>
          {b.results.map((r) => (
            <details className="finding" key={r.id}>
              <summary>
                <FileText size={17} />
                <div>
                  <b>{r.name}</b>
                  <small>
                    {r.mandatory ? "Mandatory" : "Optional"} · {r.source}
                  </small>
                </div>
                <Badge value={r.status} />
                <ChevronDown size={15} />
              </summary>
              <div className="finding-body">
                <p>{r.explanation}</p>
                <dl className="kv">
                  <div>
                    <dt>Rule executed</dt>
                    <dd>{r.evidence.rule}</dd>
                  </div>
                  <div>
                    <dt>Expected values</dt>
                    <dd>
                      {Object.entries(r.evidence.expected)
                        .filter(
                          ([, v]) => v !== null && v !== "" && v !== false,
                        )
                        .map(([k, v]) => k + " = " + v)
                        .join(" · ") || "Document presence"}
                    </dd>
                  </div>
                  {Object.entries(r.evidence.values || {}).map(([k, f]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>
                        {f.value} · {f.source}
                        {f.page ? " · p. " + f.page : ""}
                      </dd>
                    </div>
                  ))}
                  <div>
                    <dt>Evaluated</dt>
                    <dd>{when(r.created_at)}</dd>
                  </div>
                </dl>
                <div className="actions">
                  {r.document_id && (
                    <Link
                      className="btn small"
                      to={"/documents/" + r.document_id}
                    >
                      Inspect evidence
                    </Link>
                  )}
                  {!vendor && !locked && (
                    <button className="btn small" onClick={() => pick(r)}>
                      Record review
                    </button>
                  )}
                </div>
              </div>
            </details>
          ))}
          {!b.results.length && <Empty title="No applicable requirements" />}
        </section>
      )}
      {tab === "Evidence" && (
        <section className="panel">
          <div className="panel-heading">
            <h2>Submitted documents</h2>
          </div>
          {b.documents.map((d) => (
            <Link className="record-line" key={d.id} to={"/documents/" + d.id}>
              <FileText size={18} />
              <div>
                <b>{d.name}</b>
                <small>
                  {w.categories[d.category]} ·{" "}
                  {d.current ? "Current version" : "Replaced"} ·{" "}
                  {day(d.created_at)}
                </small>
              </div>
              <Badge value={d.status} />
            </Link>
          ))}
          {!b.documents.length && <Empty title="No uploaded documents" />}
        </section>
      )}
      {tab === "Risk" && (
        <section className="panel">
          <div className="panel-heading">
            <h2>Risk indicators</h2>
            <Badge value={b.risk} />
          </div>
          {b.indicators.map((i, n) => (
            <div className="record-line" key={n}>
              <AlertCircle size={17} />
              <div>
                <b>
                  {i.requirement} · {i.status}
                </b>
                <small>
                  {i.reason}{" "}
                  {i.document_id && (
                    <Link to={"/documents/" + i.document_id}>
                      Inspect evidence
                    </Link>
                  )}
                </small>
              </div>
              <em>{i.points} points</em>
            </div>
          ))}
          {!b.indicators.length && (
            <Empty title="No outstanding risk indicators">
              All applicable checks are satisfied.
            </Empty>
          )}
        </section>
      )}
      {tab === "Decision" && (
        <>
          <section className="panel inset">
            <h2>Decision history</h2>
            {b.decisions.map((d) => (
              <div className="decision" key={d.id}>
                <Badge value={d.status} />
                <p>{d.remarks}</p>
                <small>
                  {d.officer} · {when(d.created_at)}
                </small>
              </div>
            ))}
            {!b.decisions.length && (
              <p>No officer decision has been recorded.</p>
            )}
          </section>
          {!vendor && !locked && (
            <form
              className="panel inset"
              onSubmit={async (e) => {
                const f = formValues(e);
                if (["Approved", "Rejected"].includes(f.status)) stage(f);
                else await saveDecision(f);
              }}
            >
              <h2>Record officer decision</h2>
              <div className="form-grid">
                <Field label="Action">
                  <select name="status">
                    {[
                      "Manual review",
                      "On hold",
                      "Clarification requested",
                      "Additional documents requested",
                      "Approved",
                      "Rejected",
                    ].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Supporting evidence reference">
                  <input
                    name="evidence"
                    placeholder="Document ID or requirement"
                  />
                </Field>
                <Field label="Decision remarks" full>
                  <textarea name="remarks" required minLength={4} />
                </Field>
              </div>
              <p>
                Approval and rejection lock the bid and its supporting evidence.
              </p>
              <Submit working={a.working}>Record decision</Submit>
            </form>
          )}
        </>
      )}
      {decision && (
        <Modal title="Confirm final decision" close={() => stage(null)}>
          <p>
            {decision.status} · {decision.remarks}
          </p>
          <p>Confirming locks this bid and its evidence.</p>
          <Err text={a.error} />
          <button
            className="btn primary"
            disabled={a.working}
            onClick={() => saveDecision(decision)}
          >
            Confirm decision
          </button>
        </Modal>
      )}
      {review && (
        <Modal title={"Review " + review.name} close={() => pick(null)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api("/compliance/" + review.id + "/review", "POST", f);
                pick(null);
                refresh();
              }, "Requirement reviewed");
            }}
          >
            <Field label="Review finding">
              <select name="status">
                <option>Manual review required</option>
                <option>Compliant</option>
                <option>Non-compliant</option>
              </select>
            </Field>
            <Field label="Evidence and reason">
              <textarea required minLength={4} name="remarks" />
            </Field>
            <Err text={a.error} />
            <Submit working={a.working}>Save officer review</Submit>
          </form>
        </Modal>
      )}
    </>
  );
}

function Submission({
  bid: b,
  refresh,
}: {
  bid: BidDetail;
  refresh: () => void;
}) {
  const [step, s] = useState(0),
    a = useAction(),
    { data } = useApp(),
    cat = data!.categories,
    docs = b.documents.filter((d) => d.current);
  const [confirm, c] = useState(false),
    reqs = b.tender.requirements || [],
    [verification, setVerification] = useState<{ kind: DocumentKind; result: VerifyResult } | null>(null);
  async function upload(f: File | undefined, category: string) {
    if (!f) return;
    const lowerCategory = category.toLowerCase();
    const verificationKind: DocumentKind | null = lowerCategory.includes("pan")
      ? "pan"
      : lowerCategory.includes("gst")
        ? "gst"
        : null;
    if (verificationKind) {
      setVerification(null);
      await a.run(async () => {
        const result = await verifyDocumentPdf(verificationKind, f);
        setVerification({ kind: verificationKind, result });
      }, "Local document verification completed", false);
      return;
    }
    await a.run(async () => {
      const fd = new FormData();
      fd.set("bid_id", b.id);
      fd.set("category", category);
      fd.set("file", f);
      await api("/documents", "POST", fd);
      refresh();
    }, "Document received");
  }
  return (
    <section className="panel inset">
      <h2>
        {b.status === "Draft"
          ? "Prepare submission"
          : "Respond to clarification"}
      </h2>
      {b.decisions[0] && <p>{b.decisions[0].remarks}</p>}
      <div className="steps compact">
        {["Eligibility", "Declaration", "Documents", "Submit"].map((v, i) => (
          <button
            key={v}
            className={i === step ? "active" : ""}
            onClick={() => s(i)}
          >
            <b>{i + 1}</b>
            {v}
          </button>
        ))}
      </div>
      <Err text={a.error} />
      {step === 0 && (
        <>
          <p>
            {b.tender.details.eligibility ||
              "Review the evidence required for this tender."}
          </p>
          {reqs.map((r) => (
            <div className="record-line slim" key={r.id}>
              <FileText size={15} />
              <b>{r.name}</b>
              <em>{r.mandatory ? "Mandatory" : "Optional"}</em>
            </div>
          ))}
          <button className="btn primary" onClick={() => s(1)}>
            Continue to declaration
          </button>
        </>
      )}
      {step === 1 && (
        <form
          onSubmit={async (e) => {
            const f = formValues(e);
            await a.run(async () => {
              await api("/bids/" + b.id, "PUT", { declaration: f });
              refresh();
              s(2);
            }, "Declaration saved");
          }}
        >
          <div className="form-grid">
            {["name", "pan", "gstin", "address"].map((k) => (
              <Field
                label={k === "name" ? "Organization name" : k.toUpperCase()}
                key={k}
              >
                <input
                  name={k}
                  defaultValue={b.declaration[k as "name"]}
                  required={k === "name"}
                />
              </Field>
            ))}
          </div>
          <Submit working={a.working}>Save & continue</Submit>
        </form>
      )}
      {step === 2 && (
        <>
          <p>
            PAN and GST PDFs are sent directly to the local verification service (maximum 5 MB). Other evidence uploads use the procurement workspace service.
          </p>
          {[...new Set(reqs.map((r) => r.category))].map((k) => {
            const d = docs.find((x) => x.category === k);
            return (
              <div className="upload-row" key={k}>
                <div>
                  <b>{cat[k] || k}</b>
                  <small>
                    {d ? (
                      <Link to={"/documents/" + d.id}>
                        {d.name} · {d.status}
                      </Link>
                    ) : (
                      "Awaiting upload"
                    )}
                  </small>
                </div>
                <label className="file-button">
                  <Upload size={14} />
                  {k === "pan" || k === "gst"
                    ? "Upload & verify"
                    : d
                      ? "Replace"
                      : "Upload"}
                  <input
                    type="file"
                    accept={k === "pan" || k === "gst" ? "application/pdf,.pdf" : ".pdf,.png,.jpg,.jpeg"}
                    disabled={
                      a.working ||
                      ((k !== "pan" && k !== "gst") &&
                        (d?.status === "Queued" || d?.status === "Extracting"))
                    }
                    aria-label={(k === "pan" || k === "gst" ? "Upload and verify " : "Upload ") + k}
                    onChange={(e) => void upload(e.target.files?.[0], k)}
                  />
                </label>
              </div>
            );
          })}
          {verification && (
            <section className="panel inset" aria-live="polite">
              <div className="panel-heading">
                <h3>{verification.kind === "pan" ? "PAN" : "GST"} verification result</h3>
                <Badge value={
                  ({
                    database_match: "Synthetic test match",
                    database_mismatch: "Synthetic record mismatch",
                    record_not_found: "No synthetic record",
                    format_failed: "Format failed",
                    needs_resubmission: "Needs resubmission",
                    ocr_no_text: "OCR found no text",
                  } as Record<string, string>)[verification.result.status] || verification.result.status
                } />
              </div>
              <p>{verification.result.message}</p>
              <div className="record-line slim">
                <b>OCR</b>
                <span>{verification.result.ocr_used ? "Local OCR used" : "PDF text layer used"}</span>
                {verification.result.extractor_version && <small>{verification.result.extractor_version}</small>}
              </div>
              <dl className="kv">
                {Object.entries(verification.result.fields).map(([name, value]) => {
                  const identifier = verification.kind === "pan" ? name === "pan_number" : name === "gstin";
                  const display = value
                    ? identifier
                      ? verification.kind === "pan"
                        ? `${value.slice(0, 5)}••••${value.slice(-1)}`
                        : `${value.slice(0, 2)}•••••••••••${value.slice(-2)}`
                      : value
                    : "Not extracted";
                  return <div key={name}><dt>{name.replaceAll("_", " ")}</dt><dd>{display}</dd></div>;
                })}
                {Object.entries(verification.result.checks).map(([name, value]) => (
                  <div key={name}><dt>{name.replaceAll("_", " ")}</dt><dd>{value.replaceAll("_", " ")}</dd></div>
                ))}
              </dl>
              <div className="notice">
                This verification result is shown for this session only. The PDF and result were not saved as a bid attachment. A synthetic-record match is not a government portal verification.
              </div>
            </section>
          )}
          <button className="btn primary" onClick={() => s(3)}>
            Review submission
          </button>
        </>
      )}
      {step === 3 && (
        <>
          <p>
            {b.declaration.name} · {docs.length} current documents ·{" "}
            {
              b.results.filter(
                (r) => r.mandatory && r.status === "Missing document",
              ).length
            }{" "}
            missing mandatory documents.
          </p>
          <button className="btn primary" onClick={() => c(true)}>
            Submit bid
          </button>
        </>
      )}
      {confirm && (
        <Modal title="Confirm bid submission" close={() => c(false)}>
          <p>
            Your declaration and evidence will be submitted to{" "}
            {b.tender.organization} for evaluation.
          </p>
          <Err text={a.error} />
          <button
            className="btn primary"
            disabled={a.working}
            onClick={() =>
              a.run(async () => {
                await api("/bids/" + b.id + "/submit", "POST");
                c(false);
                refresh();
              }, "Submission acknowledged · " + b.id)
            }
          >
            Confirm submission
          </button>
        </Modal>
      )}
    </section>
  );
}
