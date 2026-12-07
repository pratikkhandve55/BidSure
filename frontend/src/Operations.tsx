import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Bell,
  CheckCheck,
  Download,
  FileText,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  UserRound,
  Settings2,
  Database,
  Unplug,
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
  formValues,
  useAction,
  useRecord,
} from "./ui";
import {
  day,
  when,
  roleName,
  type Bid,
  type Org,
  type User,
  type Report,
} from "./types";

export function Suppliers() {
  const { data } = useApp(),
    w = data!,
    [id, set] = useState(w.bids[0]?.tender_id || w.tenders[0]?.id || "");
  return (
    <>
      <Head
        section="Intelligence"
        title="Supplier comparison"
        sub="Compare bidders within a tender, with mandatory compliance evaluated first."
      />
      <section className="panel inset">
        <Field label="Select tender">
          <select value={id} onChange={(e) => set(e.target.value)}>
            {w.tenders.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </select>
        </Field>
      </section>
      {id && <Ranking id={id} key={id} />}
    </>
  );
}
function Ranking({ id }: { id: string }) {
  const { value, error } = useRecord<
    (Bid & {
      missing: number;
      verified: number;
      total: number;
      criteria: Record<string, string>;
    })[]
  >("/suppliers/" + id);
  return (
    <section className="panel">
      <div className="panel-heading">
        <h2>Supplier ranking</h2>
      </div>
      {error ? (
        <Err text={error} />
      ) : !value ? (
        <Loading />
      ) : (
        <Table
          rows={value}
          cols={[
            {
              label: "Supplier",
              value: (b) => b.vendor,
              render: (b) => (
                <Link className="cell-title" to={"/bids/" + b.id}>
                  <b>{b.vendor}</b>
                  <small>{b.id}</small>
                </Link>
              ),
            },
            {
              label: "Mandatory compliance",
              render: (b) => <Badge value={b.compliance} />,
            },
            {
              label: "Evidence checks",
              value: (b) => b.verified,
              render: (b) => (
                <details>
                  <summary>
                    {b.verified} / {b.total} satisfied
                  </summary>
                  {Object.entries(b.criteria).map(([k, v]) => (
                    <p key={k}>
                      {k} · {v}
                    </p>
                  ))}
                </details>
              ),
            },
            {
              label: "Missing",
              value: (b) => b.missing,
              render: (b) => b.missing,
            },
            {
              label: "Optional score",
              value: (b) => b.optional_score,
              render: (b) => b.optional_score,
            },
            {
              label: "Risk",
              value: (b) => b.risk_score,
              render: (b) => <Badge value={b.risk} />,
            },
          ]}
        />
      )}
    </section>
  );
}
export function Reports() {
  const { data } = useApp(),
    w = data!,
    a = useAction(),
    [create, set] = useState(false),
    [kind, k] = useState("Bid compliance");
  const kinds = [
    "Bid compliance",
    "Vendor verification",
    "Missing documents",
    "Risk assessment",
    ...(w.user.role !== "vendor"
      ? ["Tender evaluation", "Supplier comparison", "Audit log"]
      : []),
  ];
  const tender = ["Tender evaluation", "Supplier comparison"].includes(kind);
  return (
    <>
      <Head
        section="Intelligence"
        title="Reports"
        sub="Generate dated evidence reports and download your previous exports."
      >
        <button className="btn primary" onClick={() => set(true)}>
          <Plus size={16} />
          Generate report
        </button>
      </Head>
      <Err text={a.error} />
      <section className="panel">
        <div className="panel-heading">
          <h2>Report library</h2>
        </div>
        <Table
          rows={w.reports}
          cols={[
            {
              label: "Report",
              value: (r) => r.title,
              render: (r) => <b>{r.title}</b>,
            },
            { label: "Scope", render: (r) => r.scope_id || "Workspace" },
            { label: "Format", render: (r) => r.fmt.toUpperCase() },
            {
              label: "Generated",
              value: (r) => r.created_at,
              render: (r) => when(r.created_at),
            },
            {
              label: "Download",
              render: (r) => (
                <button
                  className="icon"
                  aria-label={"Download " + r.title}
                  onClick={() =>
                    a.run(
                      () =>
                        download(
                          "/reports/" + r.id + "/file",
                          r.title + "." + r.fmt,
                        ),
                      "",
                      false,
                    )
                  }
                >
                  <Download size={17} />
                </button>
              ),
            },
          ]}
        />
      </section>
      {create && (
        <Modal title="Generate report" close={() => set(false)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                const r = await api<Report>("/reports", "POST", {
                  ...f,
                  kind,
                  scope_id: f.scope_id || "",
                });
                await download(
                  "/reports/" + r.id + "/file",
                  r.title + "." + r.fmt,
                );
                set(false);
              }, "Report generated");
            }}
          >
            <Field label="Report type">
              <select value={kind} onChange={(e) => k(e.target.value)}>
                {kinds.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </Field>
            {kind !== "Audit log" && (
              <Field label={tender ? "Tender" : "Bid"}>
                <select required name="scope_id" key={String(tender)}>
                  {(tender
                    ? w.tenders.map((t) => [t.id, t.title])
                    : w.bids.map((b) => [b.id, b.vendor + " · " + b.id])
                  ).map(([id, n]) => (
                    <option key={id} value={id}>
                      {n}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field label="File format">
              <select name="fmt">
                <option value="pdf">PDF document</option>
                <option value="csv">CSV spreadsheet</option>
              </select>
            </Field>
            <Err text={a.error} />
            <Submit working={a.working}>Generate & download</Submit>
          </form>
        </Modal>
      )}
    </>
  );
}
export function Notifications() {
  const { data, refresh } = useApp(),
    w = data!,
    a = useAction(),
    nav = useNavigate(),
    [announce, show] = useState(false);
  return (
    <>
      <Head
        section="Workspace"
        title="Notifications"
        sub="Updates about tenders, evidence processing, decisions and reports."
      >
        <button
          className="btn"
          onClick={() =>
            a.run(async () => {
              await api("/notifications/all/read", "POST");
            }, "Notifications marked as read")
          }
        >
          <CheckCheck size={16} />
          Mark all read
        </button>
        {w.user.role === "admin" && (
          <button className="btn primary" onClick={() => show(true)}>
            <Plus size={16} />
            New notification
          </button>
        )}
      </Head>
      {announce && (
        <Modal title="Publish workspace notification" close={() => show(false)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api("/admin/announcements", "POST", f);
                show(false);
              }, "Notification published");
            }}
          >
            <Field label="Audience">
              <select name="audience">
                {["all", "vendor", "officer", "admin"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </Field>
            <Field label="Title">
              <input name="title" minLength={3} required />
            </Field>
            <Field label="Message">
              <textarea name="message" minLength={3} required />
            </Field>
            <Err text={a.error} />
            <Submit working={a.working}>Publish notification</Submit>
          </form>
        </Modal>
      )}
      <Err text={a.error} />
      <section className="panel">
        {w.notifications.map((n) => (
          <button
            className={"notification-row " + (!n.read ? "unread" : "")}
            key={n.id}
            onClick={() =>
              a.run(async () => {
                await api("/notifications/" + n.id + "/read", "POST");
                nav(n.route);
              }, "")
            }
          >
            <Bell size={17} />
            <span>
              <b>{n.title}</b>
              <small>{n.message}</small>
            </span>
            <time>{day(n.created_at)}</time>
          </button>
        ))}
        {!w.notifications.length && <Empty title="No notifications yet" />}
      </section>
    </>
  );
}
export function Audit() {
  const [page, setPage] = useState(0),
    [search, setSearch] = useState(""),
    [query, setQuery] = useState("");
  useEffect(() => {
    const t = setTimeout(() => {
      setQuery(search);
      setPage(0);
    }, 250);
    return () => clearTimeout(t);
  }, [search]);
  const { value, error } = useRecord<{
    items: import("./types").Activity[];
    total: number;
  }>(
    "/audit?sort=created_at&offset=" +
      page * 25 +
      "&limit=25&q=" +
      encodeURIComponent(query),
  );
  return (
    <>
      <Head
        section="Administration"
        title="Audit log"
        sub="Inspect the actor, entity, timestamp and recorded changes for procurement events."
      />
      <section className="panel">
        <div className="tools">
          <input
            aria-label="Search audit history"
            placeholder="Search action, actor or record ID"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <span>{value?.total ?? 0} events</span>
        </div>
        <Err text={error} />
        {value ? (
          <>
            <Table
              rows={value.items}
              pageSize={25}
              query={false}
              cols={[
                {
                  label: "Event",
                  render: (a) => (
                    <div className="cell-title">
                      <b>{a.action}</b>
                      <small>{a.id}</small>
                    </div>
                  ),
                },
                { label: "Entity", render: (a) => a.entity_id },
                { label: "Actor", render: (a) => a.actor_id || "System" },
                { label: "Timestamp", render: (a) => when(a.created_at) },
                {
                  label: "Details",
                  render: (a) => (
                    <details>
                      <summary>Inspect</summary>
                      <pre>{JSON.stringify(a.details, null, 2)}</pre>
                    </details>
                  ),
                },
              ]}
            />
            <div className="pages">
              <button
                className="btn small"
                disabled={!page}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <span>
                Page {page + 1} of {Math.max(1, Math.ceil(value.total / 25))}
              </span>
              <button
                className="btn small"
                disabled={(page + 1) * 25 >= value.total}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          </>
        ) : (
          <Loading />
        )}
      </section>
    </>
  );
}
export function Users() {
  const [ver, b] = useState(0),
    { value, error } = useRecord<User[]>("/users", ver),
    orgs = useRecord<Org[]>("/organizations", ver),
    [user, edit] = useState<User | null>(null),
    [org, eo] = useState<Org | null>(null),
    [tab, st] = useState("Users"),
    a = useAction();
  return (
    <>
      <Head
        section="Administration"
        title="Users & organizations"
        sub="Manage account access, roles and organization records."
      />
      <div className="tabs">
        {["Users", "Organizations"].map((v) => (
          <button
            key={v}
            className={v === tab ? "active" : ""}
            onClick={() => st(v)}
          >
            {v}
          </button>
        ))}
      </div>
      <Err text={error || orgs.error} />
      <section className="panel">
        {tab === "Users" ? (
          <Table
            rows={value || []}
            cols={[
              {
                label: "Name",
                value: (u) => u.name,
                render: (u) => (
                  <div className="cell-title">
                    <b>{u.name}</b>
                    <small>{u.email}</small>
                  </div>
                ),
              },
              { label: "Organization", render: (u) => u.organization },
              { label: "Role", render: (u) => roleName[u.role] },
              {
                label: "Status",
                render: (u) => (u.active ? "Active" : "Disabled"),
              },
              {
                label: "Access",
                render: (u) => (
                  <button className="btn small" onClick={() => edit(u)}>
                    Manage
                  </button>
                ),
              },
            ]}
          />
        ) : (
          <Table
            rows={orgs.value || []}
            cols={[
              { label: "Organization", render: (o) => <b>{o.name}</b> },
              { label: "PAN", render: (o) => o.pan || "—" },
              { label: "GSTIN", render: (o) => o.gstin || "—" },
              {
                label: "Profile",
                render: (o) => (
                  <button className="btn small" onClick={() => eo(o)}>
                    Edit
                  </button>
                ),
              },
            ]}
          />
        )}
      </section>
      {user && (
        <Modal title={"Manage " + user.name} close={() => edit(null)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api("/users/" + user.id, "PUT", {
                  role: f.role,
                  active: f.active === "on",
                });
                edit(null);
                b((v) => v + 1);
              }, "Access updated");
            }}
          >
            <Field label="Role">
              <select name="role" defaultValue={user.role}>
                {Object.entries(roleName).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </Field>
            <label>
              <input
                type="checkbox"
                defaultChecked={user.active}
                name="active"
              />{" "}
              Account enabled
            </label>
            <Err text={a.error} />
            <Submit working={a.working}>Save access</Submit>
          </form>
        </Modal>
      )}
      {org && (
        <Modal title="Organization profile" close={() => eo(null)}>
          <OrgForm
            org={org}
            done={() => {
              eo(null);
              b((v) => v + 1);
            }}
          />
        </Modal>
      )}
    </>
  );
}
function OrgForm({ org, done }: { org: Org; done?: () => void }) {
  const a = useAction();
  return (
    <form
      onSubmit={async (e) => {
        const f = formValues(e);
        await a.run(async () => {
          await api("/organizations/" + org.id, "PUT", f);
          done?.();
        }, "Organization saved");
      }}
    >
      <div className="form-grid">
        {["name", "pan", "gstin", "address"].map((k) => (
          <Field
            key={k}
            label={k === "name" ? "Organization name" : k.toUpperCase()}
          >
            <input
              name={k}
              required={k === "name"}
              defaultValue={org[k as keyof Org]}
            />
          </Field>
        ))}
      </div>
      <Err text={a.error} />
      <Submit working={a.working}>Save organization</Submit>
    </form>
  );
}
export function SettingsPage() {
  const { data, login } = useApp(),
    w = data!,
    a = useAction(),
    [reset, set] = useState(false),
    nav = useNavigate();
  return (
    <>
      <Head
        section="Workspace"
        title="Settings"
        sub="Manage your profile, organization and notification preferences."
      />
      <section className="panel inset">
        <h2>User profile</h2>
        <form
          className="stack"
          onSubmit={async (e) => {
            const f = formValues(e);
            await a.run(async () => {
              await api("/users/me/profile", "PUT", {
                name: f.name,
                notifications: f.notifications === "on",
              });
            }, "Profile saved");
          }}
        >
          <div className="form-grid">
            <Field label="Full name">
              <input
                name="name"
                defaultValue={w.user.name}
                required
                minLength={2}
              />
            </Field>
            <Field label="Email">
              <input value={w.user.email} readOnly />
            </Field>
          </div>
          <label>
            <input
              type="checkbox"
              name="notifications"
              defaultChecked={w.user.preferences.notifications !== false}
            />{" "}
            Receive workspace notifications
          </label>
          <div className="actions">
            <Submit working={a.working}>Save profile</Submit>
            <Link to="/forgot" className="btn">
              Reset password
            </Link>
          </div>
          <Err text={a.error} />
        </form>
      </section>
      <section className="panel inset">
        <h2>Organization profile</h2>
        <OrgForm org={w.organization} />
      </section>
      {w.user.role === "admin" && (
        <section className="panel inset">
          <h2>System configuration</h2>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api("/admin/policy", "PUT", {
                  upload_mb: +f.upload_mb,
                  reminder_days: +f.reminder_days,
                  audit_downloads: f.audit_downloads === "on",
                });
              }, "System policy saved");
            }}
          >
            <div className="form-grid">
              <Field label="Upload limit (MB)">
                <input
                  type="number"
                  min="1"
                  max="12"
                  name="upload_mb"
                  defaultValue={w.policy.upload_mb}
                  required
                />
              </Field>
              <Field label="Deadline reminder (days before close)">
                <input
                  type="number"
                  min="1"
                  max="30"
                  name="reminder_days"
                  defaultValue={w.policy.reminder_days}
                  required
                />
              </Field>
            </div>
            <label>
              <input
                type="checkbox"
                name="audit_downloads"
                defaultChecked={w.policy.audit_downloads}
              />{" "}
              Record authorized previews and downloads in the audit log
            </label>
            <div>
              <Submit working={a.working}>Save system policy</Submit>
            </div>
            <Err text={a.error} />
          </form>
          <p>
            Audit recording is always enabled. The API is operational. Active
            dataset: {w.mode}.
          </p>
          <div className="actions">
            <Link className="btn" to="/rules">
              Manage scoring & categories
            </Link>
            <Link className="btn" to="/sources">
              Verification sources
            </Link>
            {w.mode === "demo" && (
              <button className="btn" onClick={() => set(true)}>
                Reset demo data
              </button>
            )}
          </div>
        </section>
      )}
      {reset && (
        <Modal title="Reset demonstration workspace" close={() => set(false)}>
          <p>
            This removes all records in this demonstration database and rebuilds
            the fictional cases.
          </p>
          <form
            className="stack"
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api("/admin/reset-demo", "POST", f);
                await login(
                  await api("/auth/demo/admin", "POST", undefined, false),
                );
                set(false);
                nav("/");
              }, "Demo workspace reset");
            }}
          >
            <Field label="Type RESET DEMO to confirm">
              <input required name="confirmation" pattern="RESET DEMO" />
            </Field>
            <Err text={a.error} />
            <Submit working={a.working}>Reset demonstration data</Submit>
          </form>
        </Modal>
      )}
    </>
  );
}
export function Rules({ sources = false }: { sources?: boolean }) {
  const { data } = useApp(),
    w = data!,
    a = useAction(),
    admin = w.user.role === "admin";
  return (
    <>
      <Head
        section="Administration"
        title={sources ? "Verification sources" : "Compliance rules"}
        sub={
          sources
            ? "Inspect registry availability and maintain the source directory."
            : "Configure tender requirements, evidence categories and scoring weights."
        }
      />
      {sources ? (
        <section className="panel">
          <div className="panel-heading">
            <h2>External source directory</h2>
            <Unplug size={18} />
          </div>
          {Object.entries(w.sources).map(([k, v]) => (
            <div key={k} className="record-line">
              <Database size={17} />
              <div>
                <b>{v}</b>
                <small>
                  {w.connected_sources.includes(k)
                    ? "Authorized adapter installed"
                    : "No authorized registry adapter configured"}
                </small>
              </div>
              <Badge
                value={
                  w.connected_sources.includes(k)
                    ? "Configured"
                    : "Disconnected"
                }
              />
            </div>
          ))}
          {!Object.keys(w.sources).length && (
            <Empty title="No verification sources configured" />
          )}
        </section>
      ) : (
        <>
          <section className="panel">
            <div className="panel-heading">
              <h2>Tender rule sets</h2>
            </div>
            <Table
              rows={w.tenders}
              cols={[
                {
                  label: "Tender",
                  value: (t) => t.title,
                  render: (t) => <Link to={"/tenders/" + t.id}>{t.title}</Link>,
                },
                { label: "Category", render: (t) => t.category },
                { label: "State", render: (t) => <Badge value={t.status} /> },
                {
                  label: "Rules",
                  render: (t) => (
                    <Link
                      className="text-link"
                      to={
                        "/tenders/" +
                        t.id +
                        (t.status === "Draft" ? "/edit" : "")
                      }
                    >
                      {t.status === "Draft" ? "Edit draft" : "Inspect"}
                    </Link>
                  ),
                },
              ]}
            />
          </section>
          {["risk_weights", "supplier_weights"].map((key) => (
            <section className="panel inset" key={key}>
              <h2>
                {key === "risk_weights"
                  ? "Risk weights"
                  : "Optional supplier scoring weights"}
              </h2>
              <form
                onSubmit={async (e) => {
                  const f = formValues(e);
                  await a.run(async () => {
                    await api("/admin/settings/" + key, "PUT", {
                      values: Object.fromEntries(
                        Object.entries(f).map(([k, v]) => [k, +v]),
                      ),
                    });
                  }, "Weights saved");
                }}
              >
                <div className="form-grid">
                  {Object.entries(
                    key === "risk_weights"
                      ? w.risk_weights
                      : Object.fromEntries(
                          Object.keys(w.categories).map((k) => [
                            k,
                            w.supplier_weights[k] ?? 1,
                          ]),
                        ),
                  ).map(([k, v]) => (
                    <Field label={w.categories[k] || k} key={k}>
                      <input
                        type="number"
                        min="0"
                        max="100"
                        name={k}
                        defaultValue={v}
                        disabled={!admin}
                      />
                    </Field>
                  ))}
                </div>
                {admin && <Submit working={a.working}>Save weights</Submit>}
              </form>
            </section>
          ))}
        </>
      )}
      {admin && (
        <section className="panel inset">
          <h2>{sources ? "Maintain source label" : "Add document category"}</h2>
          <form
            onSubmit={async (e) => {
              const f = formValues(e);
              await a.run(async () => {
                await api(
                  "/admin/settings/" + (sources ? "sources" : "categories"),
                  "PUT",
                  { values: { [f.key]: f.name } },
                );
              }, "Directory updated");
            }}
          >
            <div className="form-grid">
              <Field label="Identifier">
                <input name="key" required pattern="[a-z][a-z0-9_]*" />
              </Field>
              <Field label="Display name">
                <input required name="name" />
              </Field>
            </div>
            <Submit working={a.working}>Save label</Submit>
          </form>
        </section>
      )}
      <Err text={a.error} />
    </>
  );
}
export function Help() {
  return (
    <>
      <Head
        section="Workspace"
        title="Help & support"
        sub="Operating guidance for the procurement workspace."
      />
      <section className="panel inset">
        {[
          [
            "How do I submit a bid?",
            "Open a published tender as a vendor. Start a submission, confirm your declaration, upload each mandatory document and submit. The bid ID and submission time are your acknowledgement.",
          ],
          [
            "How are documents checked?",
            "Readable PDFs use embedded text. Scans use Tesseract with English language data. Keyword classification and tender rules produce traceable findings. Inspect a document to see the source and extracted fields.",
          ],
          [
            "How do officers resolve findings?",
            "Open a bid, expand a requirement and inspect its evidence. Record a review with a reason, request clarification or enter a final decision under Decision.",
          ],
          [
            "What does a compliance result establish?",
            "A result describes the evidence checked against a configured tender rule. Government registry access requires an authorized adapter. Procurement officers retain decision authority.",
          ],
          [
            "How is the demo isolated?",
            "Demo mode uses a separate database and private storage directory. Switch demonstration roles through the account menu.",
          ],
          [
            "How do I troubleshoot a failed job?",
            "Inspect the document error and processing history. Retry processing after correcting the runtime, replace the file when permitted, or ask an officer to inspect it.",
          ],
        ].map(([q, v]) => (
          <details className="help-item" key={q}>
            <summary>{q}</summary>
            <p>{v}</p>
          </details>
        ))}
      </section>
    </>
  );
}

type PendingVerificationRecord = {
  id: string;
  document_type: "pan" | "gst";
  status: string;
  source: string;
  fields: Record<string, string | null>;
  provenance: string;
  created_at: string;
  attempts: {
    id: string;
    status: string;
    message: string;
    checks: Record<string, string>;
    extractor_version: string;
    ocr_used: boolean;
    created_at: string;
    fields: Record<string, string | null>;
  }[];
};

export function VerificationQueue() {
  const { data } = useApp();
  const [version, refresh] = useState(0);
  const { value, error } = useRecord<PendingVerificationRecord[]>(
    "/verification/records?status=pending_review",
    version,
  );
  return (
    <>
      <Head
        section="Administration"
        title="PAN/GST reference review"
        sub="Confirm a candidate against an independent trusted source before adding it to the approved registry."
      />
      {data?.mode === "demo" && (
        <section className="panel inset">
          <p>
            Demo reference data is fictional. Approve a candidate only after checking an independent trusted source; approval changes future comparison results.
          </p>
        </section>
      )}
      {error ? (
        <Err text={error} />
      ) : !value ? (
        <Loading />
      ) : value.length === 0 ? (
        <section className="panel inset">
          <Empty title="No pending document references" />
        </section>
      ) : (
        <div className="stack">
          {value.map((record) => (
            <VerificationCandidate
              key={record.id}
              record={record}
              onResolved={() => refresh((n) => n + 1)}
            />
          ))}
        </div>
      )}
    </>
  );
}

function VerificationCandidate({
  record,
  onResolved,
}: {
  record: PendingVerificationRecord;
  onResolved: () => void;
}) {
  const [fields, setFields] = useState<Record<string, string>>(
    Object.fromEntries(
      Object.entries(record.fields).map(([key, value]) => [key, value || ""]),
    ),
  );
  useEffect(() => {
    if (record.document_type !== "gst") return;
    setFields((current) => ({
      state_code: current.state_code || String(current.gstin || "").slice(0, 2),
      registration_status: current.registration_status || "",
      ...current,
    }));
  }, [record.document_type, record.id]);
  const [provenance, setProvenance] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  async function decide(action: "approve" | "reject") {
    setError("");
    setWorking(true);
    try {
      await api(
        `/verification/records/${record.id}/${action}`,
        "POST",
        action === "approve" ? { fields, provenance } : { reason },
      );
      onResolved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Review action failed.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <section className="panel inset">
      <div className="panel-heading">
        <div>
          <h2>{record.document_type.toUpperCase()} candidate</h2>
          <p>Candidate {record.id} · {new Date(record.created_at).toLocaleString()}</p>
        </div>
        <Badge value="Pending review" />
      </div>
      {record.attempts?.map((attempt) => (
        <details className="help-item" key={attempt.id}>
          <summary>
            Attempt {attempt.id} · {new Date(attempt.created_at).toLocaleString()}
          </summary>
          <p>{attempt.message}</p>
          <dl className="kv">
            {Object.entries(attempt.fields).map(([key, value]) => (
              <div key={key}>
                <dt>{key.replaceAll("_", " ")}</dt>
                <dd>{value || "Not extracted"}</dd>
              </div>
            ))}
            {Object.entries(attempt.checks).map(([key, value]) => (
              <div key={key}>
                <dt>{key.replaceAll("_", " ")}</dt>
                <dd>{value.replaceAll("_", " ")}</dd>
              </div>
            ))}
          </dl>
        </details>
      ))}
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          void decide("approve");
        }}
      >
        <div className="form-grid">
          {Object.entries(fields).map(([key, value]) => (
            <label className="field" key={key}>
              <span>{key.replaceAll("_", " ")}</span>
              {key === "registration_status" ? (
                <select
                  required
                  value={value}
                  onChange={(event) =>
                    setFields((current) => ({ ...current, [key]: event.target.value }))
                  }
                >
                  <option value="">Select confirmed status</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              ) : (
                <input
                  value={value}
                  onChange={(event) =>
                    setFields((current) => ({ ...current, [key]: event.target.value }))
                  }
                />
              )}
            </label>
          ))}
          <label className="field">
            <span>Independent source checked and reference</span>
            <input
              required
              minLength={8}
              maxLength={500}
              value={provenance}
              onChange={(event) => setProvenance(event.target.value)}
              placeholder="Describe the authorized source and reference checked"
            />
          </label>
          <label className="field">
            <span>Rejection reason, if rejecting</span>
            <input
              minLength={5}
              maxLength={500}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="Explain why the candidate should not be trusted"
            />
          </label>
        </div>
        <Err text={error} />
        <div className="actions">
          <button className="btn primary" type="submit" disabled={working || !provenance.trim()}>
            {working ? "Saving…" : "Approve trusted reference"}
          </button>
          <button
            className="btn"
            type="button"
            disabled={working || reason.trim().length < 5}
            onClick={() => void decide("reject")}
          >
            Reject candidate
          </button>
        </div>
      </form>
    </section>
  );
}
