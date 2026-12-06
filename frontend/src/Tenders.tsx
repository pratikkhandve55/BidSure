import { useState, type FormEvent } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  Plus,
  Filter,
  FolderOpen,
  Download,
  Check,
  Trash2,
  FileText,
  CalendarDays,
  MapPin,
  Building2,
} from "lucide-react";
import { api, download } from "./api";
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
  useAction,
  useRecord,
} from "./ui";
import {
  amount,
  day,
  dateValue,
  when,
  type Tender,
  type Req,
  type Bid,
  type Conditions,
} from "./types";

export function TenderList() {
  const { data } = useApp(),
    w = data!,
    [params] = useSearchParams(),
    [state, set] = useState(params.get("filter") || (params.get("soon") ? "Published" : "")),
    [advanced, show] = useState(!!params.get("soon")),
    [filters, filter] = useState<Record<string, string>>({
      deadline: params.get("soon")
        ? new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10)
        : "",
    });
  const rows = w.tenders.filter(
    (t) =>
      (!state || t.status === state) &&
      (!params.get("soon") || dateValue(t.deadline) > new Date()) &&
      (!filters.category || filters.category === t.category) &&
      (!filters.department || filters.department === t.department) &&
      (!filters.location ||
        t.location.toLowerCase().includes(filters.location.toLowerCase())) &&
      (!filters.value || t.value <= +filters.value) &&
      (!filters.deadline || t.deadline.slice(0, 10) <= filters.deadline) &&
      (!filters.criteria ||
        JSON.stringify([t.details, t.requirements])
          .toLowerCase()
          .includes(filters.criteria.toLowerCase())),
  );
  return (
    <>
      <Head
        section="Procurement"
        title={
          w.user.role === "vendor" ? "Discover tenders" : "Tender register"
        }
        sub="Explore procurement opportunities, eligibility requirements and submission windows."
      >
        {w.user.role !== "vendor" && (
          <Link className="btn primary" to="/tenders/new">
            <Plus size={16} />
            Create tender
          </Link>
        )}
      </Head>
      <section className="panel">
        <div className="panel-heading">
          <h2>
            All tenders <em>{w.tenders.length}</em>
          </h2>
          <button className="btn small" onClick={() => show(!advanced)}>
            <Filter size={14} />
            Filters
          </button>
        </div>
        {advanced && (
          <div className="form-grid inset">
            {[
              "category",
              "department",
              "location",
              "value",
              "deadline",
              "criteria",
            ].map((k) => (
              <Field
                key={k}
                label={
                  {
                    value: "Maximum value (₹)",
                    deadline: "Closing on or before",
                    criteria: "Eligibility contains",
                  }[k] || k
                }
              >
                {["category", "department"].includes(k) ? (
                  <select
                    value={filters[k] || ""}
                    onChange={(e) =>
                      filter({ ...filters, [k]: e.target.value })
                    }
                  >
                    <option value="">All</option>
                    {Array.from(
                      new Set(
                        w.tenders.map((t) => t[k as "category" | "department"]),
                      ),
                    ).map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    type={
                      k === "deadline"
                        ? "date"
                        : k === "value"
                          ? "number"
                          : "text"
                    }
                    value={filters[k] || ""}
                    onChange={(e) =>
                      filter({ ...filters, [k]: e.target.value })
                    }
                  />
                )}
              </Field>
            ))}
          </div>
        )}
        <Table
          rows={rows}
          filters={
            <select
              aria-label="Tender status"
              value={state}
              onChange={(e) => set(e.target.value)}
            >
              <option value="">All statuses</option>
              {["Draft", "Published", "Closed", "Archived"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          }
          cols={[
            {
              label: "Tender",
              value: (t) => t.title,
              render: (t) => (
                <Link className="cell-title" to={"/tenders/" + t.id}>
                  <b>{t.title}</b>
                  <small>{t.id}</small>
                </Link>
              ),
            },
            {
              label: "Department",
              value: (t) => t.department,
              render: (t) => t.department,
            },
            {
              label: "Estimated value",
              value: (t) => t.value,
              render: (t) => amount(t.value),
            },
            {
              label: "Deadline",
              value: (t) => t.deadline,
              render: (t) => day(t.deadline, true),
            },
            {
              label: "Status",
              value: (t) => t.status,
              render: (t) => <Badge value={t.status} />,
            },
          ]}
        />
      </section>
    </>
  );
}
export function TenderDetail() {
  const { id } = useParams(),
    { data } = useApp(),
    w = data!,
    [ver, bump] = useState(0),
    { value: t, error } = useRecord<Tender>("/tenders/" + id, ver),
    a = useAction(),
    nav = useNavigate(),
    [confirm, set] = useState("");
  if (error) return <Err text={error} />;
  if (!t) return <Loading />;
  const vendor = w.user.role === "vendor",
    existing = w.bids.find(
      (b) => b.tender_id === id && b.org_id === w.user.org_id,
    );
  async function action() {
    await a.run(async () => {
      if (confirm === "delete") {
        await api("/tenders/" + id, "DELETE");
        nav("/tenders");
      } else await api("/tenders/" + id + "/status/" + confirm, "POST");
      set("");
      bump((x) => x + 1);
    }, "Tender updated");
  }
  return (
    <>
      <Head
        section={"Tender · " + t.id}
        title={t.title}
        sub={t.organization + " · " + t.department}
      >
        <Badge value={t.status} />
        {vendor &&
          (existing ? (
            <Link className="btn primary" to={"/bids/" + existing.id}>
              Open your bid
            </Link>
          ) : (
            t.status === "Published" &&
            dateValue(t.deadline) > new Date() &&
            dateValue(t.opens) <= new Date() && (
              <button
                className="btn primary"
                onClick={() =>
                  a.run(async () => {
                    const b = await api<Bid>("/bids", "POST", {
                      tender_id: id,
                    });
                    nav("/bids/" + b.id);
                  }, "Draft created")
                }
              >
                Start submission
              </button>
            )
          ))}
        {!vendor && (
          <>
            {t.status === "Draft" && (
              <Link className="btn" to={"/tenders/" + id + "/edit"}>
                Edit draft
              </Link>
            )}
            {(t.status === "Draft"
              ? ["publish", "delete"]
              : t.status === "Published"
                ? ["close"]
                : t.status === "Closed"
                  ? ["archive"]
                  : []
            ).map((v) => (
              <button
                className={"btn " + (v === "publish" ? "primary" : "")}
                key={v}
                onClick={() => set(v)}
              >
                {v[0].toUpperCase() + v.slice(1)}
              </button>
            ))}
          </>
        )}
      </Head>
      <Err text={a.error} />
      <div className="detail-metrics">
        {[
          ["Estimated value", amount(t.value)],
          ["Opens", when(t.opens)],
          ["Deadline", when(t.deadline)],
          ["Location", t.location || "Unspecified"],
        ].map(([k, v]) => (
          <div key={k}>
            <small>{k}</small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      <section className="panel inset">
        <h2>Procurement details</h2>
        <p>{t.description || "No additional description provided."}</p>
        <dl className="kv">
          {Object.entries(t.details)
            .filter(([, v]) => v)
            .map(([k, v]) => (
              <div key={k}>
                <dt>{k.replace("_", " ")}</dt>
                <dd>{v}</dd>
              </div>
            ))}
        </dl>
      </section>
      <section className="panel">
        <div className="panel-heading">
          <h2>Eligibility requirements</h2>
        </div>
        {t.requirements?.map((r) => (
          <div className="record-line" key={r.id}>
            <FileText size={18} />
            <div>
              <b>{r.name}</b>
              <small>
                {[
                  r.description,
                  r.conditions.evidence,
                  r.conditions.method,
                  r.conditions.expiry ? "Valid through deadline" : "",
                  r.conditions.threshold != null
                    ? "Minimum " + r.conditions.threshold
                    : "",
                  r.conditions.manual ? "Officer review" : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </small>
            </div>
            <em>{r.mandatory ? "Mandatory" : "Optional"}</em>
          </div>
        ))}
      </section>
      <section className="panel inset">
        <h2>Tender documents</h2>
        {t.attachments?.map((d) => (
          <button
            key={d.id}
            className="btn"
            onClick={() =>
              a.run(
                () => download("/documents/" + d.id + "/file", d.name),
                "",
                false,
              )
            }
          >
            <Download size={14} />
            {d.name}
          </button>
        ))}
        {!t.attachments?.length && <p>No tender attachments.</p>}
        {!vendor && t.status === "Draft" && (
          <label className="field">
            Attach tender specification
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f)
                  void a.run(async () => {
                    const fd = new FormData();
                    fd.set("file", f);
                    fd.set("tender_id", id!);
                    fd.set("category", "specification");
                    await api("/documents", "POST", fd);
                    bump((x) => x + 1);
                  }, "Specification attached");
              }}
            />
          </label>
        )}
      </section>
      {confirm && (
        <Modal
          title={confirm[0].toUpperCase() + confirm.slice(1) + " tender?"}
          close={() => set("")}
        >
          <p>
            {confirm === "publish"
              ? "Publishing locks tender requirements and opens the record to vendors."
              : confirm === "delete"
                ? "This permanently removes the draft and its attachments."
                : "The tender will move to its next lifecycle state."}
          </p>
          <Err text={a.error} />
          <button className="btn primary" onClick={action} disabled={a.working}>
            Confirm {confirm}
          </button>
        </Modal>
      )}
    </>
  );
}
const localInput = (d: Date) =>
  new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
export function TenderEditor() {
  const { id } = useParams();
  return id ? <ExistingEditor id={id} /> : <Wizard />;
}
function ExistingEditor({ id }: { id: string }) {
  const { value, error } = useRecord<Tender>("/tenders/" + id);
  return error ? (
    <Err text={error} />
  ) : value ? (
    <Wizard initial={value} />
  ) : (
    <Loading />
  );
}
function Wizard({ initial }: { initial?: Tender }) {
  const { data } = useApp(),
    w = data!,
    a = useAction(),
    nav = useNavigate();
  const [step, set] = useState(0),
    [d, update] = useState<Record<string, string>>({
      title: initial?.title || "",
      organization: initial?.organization || w.organization.name,
      description: initial?.description || "",
      category: initial?.category || "",
      department: initial?.department || "",
      location: initial?.location || "",
      value: String(initial?.value || 0),
      opens: localInput(initial ? dateValue(initial.opens) : new Date()),
      deadline: localInput(
        initial
          ? dateValue(initial.deadline)
          : new Date(Date.now() + 14 * 864e5),
      ),
    }),
    [details, dt] = useState(initial?.details || {}),
    [rs, rr] = useState<Req[]>(initial?.requirements || []);
  const [validation, ve] = useState("");
  const setReq = (i: number, change: Partial<Req>) =>
    rr((v) => v.map((r, j) => (i === j ? { ...r, ...change } : r)));
  function condition(i: number, k: string, v: unknown) {
    setReq(i, { conditions: { ...rs[i].conditions, [k]: v } });
  }
  async function next(e: FormEvent) {
    e.preventDefault();
    ve("");
    if (new Date(d.deadline) <= new Date(d.opens)) {
      ve("The deadline must follow the opening date.");
      return;
    }
    if (step < 2) {
      set(step + 1);
      return;
    }
    await a.run(async () => {
      const t = await api<Tender>(
        initial ? "/tenders/" + initial.id : "/tenders",
        initial ? "PUT" : "POST",
        {
          ...d,
          value: Number(d.value),
          opens: new Date(d.opens).toISOString(),
          deadline: new Date(d.deadline).toISOString(),
          details,
          requirements: rs,
        },
      );
      nav("/tenders/" + t.id);
    }, "Tender draft saved");
  }
  return (
    <>
      <Head
        section="Tender management"
        title={initial ? "Edit tender" : "Create tender"}
        sub="Define the opportunity and evidence requirements before publication."
      />
      <div className="steps">
        {["Tender details", "Eligibility rules", "Review draft"].map((s, i) => (
          <span
            className={step === i ? "active" : step > i ? "done" : ""}
            key={s}
          >
            <b>{step > i ? <Check size={13} /> : i + 1}</b>
            {s}
          </span>
        ))}
      </div>
      <form className="panel inset" onSubmit={next}>
        <h2>
          {
            [
              "Tender details",
              "Eligibility requirements",
              "Review your tender",
            ][step]
          }
        </h2>
        {step === 0 && (
          <div className="form-grid">
            {Object.entries(d).map(([k, v]) => (
              <Field
                key={k}
                full={k === "title" || k === "description"}
                label={
                  {
                    title: "Tender title",
                    value: "Estimated value (₹)",
                    opens: "Submission opens",
                    deadline: "Submission deadline",
                    organization: "Procuring organization",
                  }[k] || k
                }
              >
                {k === "description" ? (
                  <textarea
                    value={v}
                    onChange={(e) => update({ ...d, [k]: e.target.value })}
                  />
                ) : (
                  <input
                    required={!["location", "description"].includes(k)}
                    type={
                      k === "value"
                        ? "number"
                        : ["opens", "deadline"].includes(k)
                          ? "datetime-local"
                          : "text"
                    }
                    min={k === "value" ? 0 : undefined}
                    value={v}
                    onChange={(e) => update({ ...d, [k]: e.target.value })}
                  />
                )}
              </Field>
            ))}
            {[
              "technical",
              "financial",
              "eligibility",
              "local_content",
              "special",
              "instructions",
            ].map((k) => (
              <Field key={k} label={k.replace("_", " ") + " details"}>
                <textarea
                  value={details[k] || ""}
                  onChange={(e) => dt({ ...details, [k]: e.target.value })}
                />
              </Field>
            ))}
          </div>
        )}
        {step === 1 && (
          <>
            <p>
              Configure each document separately. Optional requirements
              contribute to supplier scoring.
            </p>
            {rs.map((r, i) => (
              <div className="rule-edit" key={i}>
                <div className="section-title">
                  <h3>Requirement {i + 1}</h3>
                  <button
                    className="icon"
                    type="button"
                    aria-label="Remove requirement"
                    onClick={() => rr(rs.filter((_, j) => j !== i))}
                  >
                    <Trash2 size={16} />
                  </button>
                </div>
                <div className="form-grid">
                  <Field label="Document category">
                    <select
                      value={r.category}
                      onChange={(e) =>
                        setReq(i, {
                          category: e.target.value,
                          name: w.categories[e.target.value],
                        })
                      }
                    >
                      {Object.entries(w.categories).map(([k, n]) => (
                        <option key={k} value={k}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Requirement name">
                    <input
                      required
                      minLength={2}
                      value={r.name}
                      onChange={(e) => setReq(i, { name: e.target.value })}
                    />
                  </Field>
                  <Field label="Description">
                    <input
                      value={r.description}
                      onChange={(e) =>
                        setReq(i, { description: e.target.value })
                      }
                    />
                  </Field>
                  <Field label="Verification method">
                    <select
                      value={r.conditions.method || "Document evidence"}
                      onChange={(e) => condition(i, "method", e.target.value)}
                    >
                      <option>Document evidence</option>
                      <option>External registry</option>
                    </select>
                  </Field>
                  {[
                    "field",
                    "threshold",
                    "expected",
                    "effective",
                    "sector",
                    "evidence",
                  ].map((k) => (
                    <Field
                      label={
                        {
                          field: "Extracted field key",
                          threshold: "Minimum value",
                          expected: "Expected field value",
                          effective: "Effective date",
                          sector: "Applicable sector",
                          evidence: "Evidence instructions",
                        }[k]!
                      }
                      key={k}
                    >
                      <input
                        type={
                          k === "threshold"
                            ? "number"
                            : k === "effective"
                              ? "date"
                              : "text"
                        }
                        min={k === "threshold" ? 0 : undefined}
                        value={String(
                          r.conditions[k as keyof Conditions] ?? "",
                        )}
                        onChange={(e) =>
                          condition(
                            i,
                            k,
                            k === "threshold"
                              ? e.target.value === ""
                                ? null
                                : +e.target.value
                              : k === "effective"
                                ? e.target.value || null
                                : e.target.value,
                          )
                        }
                      />
                    </Field>
                  ))}
                </div>
                <div className="checks">
                  <label>
                    <input
                      type="checkbox"
                      checked={r.mandatory}
                      onChange={(e) =>
                        setReq(i, { mandatory: e.target.checked })
                      }
                    />
                    Mandatory
                  </label>
                  {["expiry", "manual"].map((k) => (
                    <label key={k}>
                      <input
                        type="checkbox"
                        checked={!!r.conditions[k as "expiry" | "manual"]}
                        onChange={(e) => condition(i, k, e.target.checked)}
                      />
                      {k === "expiry"
                        ? "Check expiry"
                        : "Require officer review"}
                    </label>
                  ))}
                </div>
              </div>
            ))}
            <button
              type="button"
              className="btn"
              onClick={() =>
                rr([
                  ...rs,
                  {
                    name: "GST registration",
                    category: "gst",
                    mandatory: true,
                    description: "",
                    conditions: {},
                  },
                ])
              }
            >
              <Plus size={15} />
              Add requirement
            </button>
          </>
        )}
        {step === 2 && (
          <dl className="kv">
            {Object.entries(d).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v || "—"}</dd>
              </div>
            ))}
            <div>
              <dt>Requirements</dt>
              <dd>
                {rs
                  .map(
                    (r) =>
                      r.name +
                      " (" +
                      (r.mandatory ? "mandatory" : "optional") +
                      ")",
                  )
                  .join(", ") || "None configured"}
              </dd>
            </div>
          </dl>
        )}
        <Err text={validation || a.error} />
        <div className="form-actions">
          {step > 0 && (
            <button type="button" className="btn" onClick={() => set(step - 1)}>
              Back
            </button>
          )}
          <Submit working={a.working}>
            {step === 2 ? "Save draft" : "Continue"}
          </Submit>
        </div>
      </form>
    </>
  );
}
