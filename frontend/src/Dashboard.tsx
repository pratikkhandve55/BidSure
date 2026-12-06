import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import {
  ArrowUpRight,
  CalendarDays,
  CheckCheck,
  ChevronRight,
  ClipboardList,
  FileCheck2,
  Files,
  FolderOpen,
  Plus,
  Clock3,
  Activity,
  Users,
  AlertTriangle,
  ShieldCheck,
  ScanText,
  SlidersHorizontal,
} from "lucide-react";
import { useApp } from "./context";
import { Badge, Empty, Head, More } from "./ui";
import { day, initials, type Bid } from "./types";
export function VendorCell({ bid }: { bid: Bid }) {
  return (
    <Link className="vendor-cell" to={"/bids/" + bid.id}>
      <span className={"initials tone" + (bid.vendor.charCodeAt(0) % 5)}>
        {initials(bid.vendor)}
      </span>
      <span>
        <b>{bid.vendor}</b>
        <small>{bid.id}</small>
      </span>
    </Link>
  );
}
export default function Dashboard() {
  const { data } = useApp(),
    w = data!,
    m = w.metrics,
    role = w.user.role;
  const [range, setRange] = useState(56);
  const labels =
    role === "officer"
      ? [
          "Active tenders",
          "Bids received",
          "Pending evaluations",
          "Compliant bids",
        ]
      : role === "vendor"
        ? [
            "Open tenders",
            "Submitted bids",
            "Draft submissions",
            "Clarifications",
          ]
        : [
            "Registered users",
            "Organizations",
            "Processing jobs",
            "Failed jobs",
          ];
  const keys =
    role === "officer"
      ? ["active", "bids", "pending", "compliant"]
      : role === "vendor"
        ? ["active", "bids", "drafts", "clarifications"]
        : ["users", "organizations", "jobs", "failed"];
  const icons =
    role === "admin"
      ? [Users, FolderOpen, ScanText, AlertTriangle]
      : [FolderOpen, Files, Clock3, ShieldCheck];
  const notes =
    role === "admin"
      ? [
          "Across all roles",
          "Registered accounts",
          m.completed + " completed",
          "Require attention",
        ]
      : role === "vendor"
        ? [
            "Accepting submissions",
            "Across your tenders",
            "Ready to continue",
            "Awaiting your response",
          ]
        : [
            "Open for submissions",
            "Across all tenders",
            "Awaiting a decision",
            "Local checks satisfied",
          ];
  const dist = [
    {
      name: "Compliant",
      value: w.distribution["Compliant"] || 0,
      color: "#42674f",
    },
    {
      name: "Manual review",
      value: w.distribution["Manual review"] || 0,
      color: "#c6a465",
    },
    {
      name: "Non-compliant",
      value: w.distribution["Non-compliant"] || 0,
      color: "#bf8069",
    },
  ];
  const total = dist.reduce((s, d) => s + d.value, 0),
    series = w.series.slice(-range),
    step = range === 14 ? 2 : 7;
  const buckets = series.reduce<
    { label: string; received: number; evaluated: number }[]
  >((a, p, i) => {
    if (i % step === 0)
      a.push({ label: day(p.date), received: 0, evaluated: 0 });
    a[a.length - 1].received += p.received;
    a[a.length - 1].evaluated += p.evaluated;
    return a;
  }, []);
  const activeTenders = w.tenders
    .filter(
      (t) =>
        t.status === "Published" && new Date(t.deadline + "Z") > new Date(),
    )
    .sort((a, b) => a.deadline.localeCompare(b.deadline));
  const queue = [
    {
      label:
        role === "vendor" ? "Clarification requests" : "Bids awaiting review",
      sub:
        role === "vendor"
          ? "Review officer requests"
          : "Submitted bids in evaluation",
      value: role === "vendor" ? m.clarifications : m.pending,
      icon: ClipboardList,
      to:
        role === "vendor"
          ? "/bids?filter=Clarification requested"
          : "/decisions",
      tone: "amber",
    },
    {
      label: "Compliance exceptions",
      sub: "Mandatory rule findings",
      value: m.noncompliant,
      icon: AlertTriangle,
      to: "/compliance?filter=Non-compliant",
      tone: "rose",
    },
    {
      label: "Approaching deadlines",
      sub: "Tenders closing in 7 days",
      value: activeTenders.filter(
        (t) => +new Date(t.deadline + "Z") - Date.now() < 7 * 864e5,
      ).length,
      icon: CalendarDays,
      to: "/tenders?soon=1",
      tone: "sage",
    },
    {
      label: "Documents processing",
      sub: "Queued or extracting",
      value: m.processing,
      icon: ScanText,
      to: "/documents?filter=Processing",
      tone: "sage",
    },
  ];
  return (
    <>
      <Head
        section="Workspace overview"
        title={
          role === "officer"
            ? "Procurement overview"
            : role === "vendor"
              ? "Vendor overview"
              : "Administration overview"
        }
        sub={
          role === "officer"
            ? "Monitor tender activity, compliance outcomes and your evaluation queue."
            : role === "vendor"
              ? "Track your submissions, supporting documents and upcoming deadlines."
              : "Monitor accounts, processing health and procurement activity."
        }
      >
        <span className="date-chip">
          <CalendarDays size={15} />
          {new Date().toLocaleDateString("en-GB", {
            day: "numeric",
            month: "short",
            year: "numeric",
          })}
        </span>
        <Link
          className="btn primary"
          to={role === "vendor" ? "/tenders" : "/tenders/new"}
        >
          {role === "vendor" ? <FolderOpen size={16} /> : <Plus size={17} />}{" "}
          {role === "vendor" ? "Browse tenders" : "Create tender"}
        </Link>
      </Head>
      <div className="kpi-grid">
        {labels.map((l, i) => {
          const Icon = icons[i];
          return (
            <Link
              className={"kpi kpi-" + i}
              key={l}
              to={
                (role === "admin"
                  ? [
                      "/users",
                      "/users",
                      "/documents",
                      "/documents?filter=Failed",
                    ]
                  : role === "vendor"
                    ? [
                        "/tenders",
                        "/bids",
                        "/bids?filter=Draft",
                        "/bids?filter=Clarification requested",
                      ]
                    : [
                        "/tenders?filter=Published",
                        "/bids",
                        "/decisions",
                        "/compliance?filter=Compliant",
                      ])[i]
              }
            >
              <div className="kpi-top">
                <span>{l}</span>
                <i>
                  <Icon size={18} strokeWidth={1.7} />
                </i>
              </div>
              <strong>{m[keys[i]] ?? 0}</strong>
              <small>
                <span className="mini-line" />
                {notes[i]}
              </small>
            </Link>
          );
        })}
      </div>
      <div className="chart-grid">
        <section className="panel activity-panel">
          <div className="panel-heading">
            <div>
              <div className="section-kicker">
                <i />
                Activity
              </div>
              <h2>Bid activity</h2>
            </div>
            <select
              aria-label="Activity period"
              value={range}
              onChange={(e) => setRange(+e.target.value)}
            >
              <option value={14}>Last 2 weeks</option>
              <option value={28}>Last 4 weeks</option>
              <option value={56}>Last 8 weeks</option>
              <option value={84}>Last 12 weeks</option>
            </select>
          </div>
          <div className="legend">
            <span>
              <i className="line-key" />
              Bids received
            </span>
            <span>
              <i className="line-key dashed" />
              Evaluations completed
            </span>
          </div>
          <div
            className="area-chart"
            role="img"
            aria-label={
              "Bid activity, " +
              buckets.reduce((a, b) => a + b.received, 0) +
              " bids received during selected period"
            }
          >
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={buckets}
                margin={{ left: -24, right: 12, top: 10, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#6a9274" stopOpacity={0.31} />
                    <stop
                      offset="100%"
                      stopColor="#8aaa87"
                      stopOpacity={0.025}
                    />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  vertical={false}
                  stroke="#e5e5db"
                  strokeDasharray="3 4"
                />
                <XAxis
                  dataKey="label"
                  tickLine={false}
                  axisLine={false}
                  tickMargin={10}
                  minTickGap={20}
                  tick={{ fontSize: 11, fill: "#70766c" }}
                />
                <YAxis
                  allowDecimals={false}
                  tickLine={false}
                  axisLine={false}
                  tick={{ fontSize: 11, fill: "#70766c" }}
                />
                <Tooltip
                  contentStyle={{
                    border: "1px solid #d8dacf",
                    borderRadius: 5,
                    fontSize: 12,
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="received"
                  name="Bids received"
                  stroke="#446d53"
                  strokeWidth={2.6}
                  fill="url(#area)"
                  isAnimationActive={false}
                />
                <Area
                  type="monotone"
                  dataKey="evaluated"
                  name="Evaluations completed"
                  stroke="#b79659"
                  strokeWidth={2.1}
                  strokeDasharray="5 4"
                  fill="none"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
        <section className="panel compliance-panel">
          <div className="panel-heading">
            <div>
              <div className="section-kicker">
                <i />
                Verification
              </div>
              <h2>Compliance mix</h2>
            </div>
            <Link
              to="/compliance"
              className="icon border-icon"
              aria-label="View compliance"
            >
              <ArrowUpRight size={15} />
            </Link>
          </div>
          <div className="donut">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={
                    total
                      ? dist
                      : [{ value: 1, name: "Empty", color: "#e4e4db" }]
                  }
                  dataKey="value"
                  startAngle={90}
                  endAngle={-270}
                  innerRadius="70%"
                  outerRadius="94%"
                  paddingAngle={total ? 2 : 0}
                  stroke="none"
                  isAnimationActive={false}
                >
                  {(total ? dist : [{ color: "#e4e4db" }]).map((d) => (
                    <Cell key={d.color} fill={d.color} />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            <div>
              <strong>{total}</strong>
              <small>Total bids</small>
            </div>
          </div>
          <div className="distribution">
            {dist.map((d) => (
              <div key={d.name}>
                <label>
                  <i style={{ background: d.color }} />
                  {d.name}
                </label>
                <b>{d.value}</b>
                <small>
                  {total ? Math.round((d.value / total) * 100) : 0}%
                </small>
              </div>
            ))}
          </div>
        </section>
      </div>
      <div className="lower-grid">
        <section className="panel">
          <div className="panel-heading">
            <div>
              <div className="section-kicker">
                <i />
                Submissions
              </div>
              <h2>Recent bids</h2>
            </div>
            <More to="/bids">View all</More>
          </div>
          <div className="table-wrap">
            <table className="recent">
              <thead>
                <tr>
                  <th>Supplier / Bid ID</th>
                  <th>Submitted</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {w.bids
                  .filter((b) => b.submitted_at)
                  .slice(0, 5)
                  .map((b) => (
                    <tr key={b.id}>
                      <td>
                        <VendorCell bid={b} />
                      </td>
                      <td>{day(b.submitted_at)}</td>
                      <td>
                        <Badge value={b.status} />
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {!w.bids.length && <Empty title="No bids yet" />}
          </div>
        </section>
        <section className="panel priorities">
          <div className="panel-heading">
            <div>
              <div className="section-kicker">
                <i />
                Action centre
              </div>
              <h2>Priority queue</h2>
            </div>
          </div>
          {queue.map((x) => (
            <Link key={x.label} to={x.to}>
              <i className={"priority-icon " + x.tone}>
                <x.icon size={18} />
              </i>
              <div>
                <b>{x.label}</b>
                <small>{x.sub}</small>
              </div>
              <strong>{x.value}</strong>
              <ChevronRight size={14} />
            </Link>
          ))}
        </section>
      </div>
      <div className="lower-grid">
        <section className="panel">
          <div className="panel-heading">
            <h2>Evaluation status</h2>
            <More to="/bids">All bids</More>
          </div>
          <div className="status-chart">
            {Object.entries(w.statuses).map(([k, v]) => (
              <div key={k}>
                <span>{k}</span>
                <div>
                  <i
                    style={{
                      width:
                        (100 * v) / Math.max(1, ...Object.values(w.statuses)) +
                        "%",
                    }}
                  />
                </div>
                <b>{v}</b>
              </div>
            ))}
          </div>
        </section>
        <section className="panel">
          <div className="panel-heading">
            <h2>Upcoming deadlines</h2>
            <CalendarDays size={17} />
          </div>
          {activeTenders.slice(0, 3).map((t) => (
            <Link className="deadline" key={t.id} to={"/tenders/" + t.id}>
              <time>{day(t.deadline)}</time>
              <span>{t.title}</span>
            </Link>
          ))}
        </section>
      </div>
      <section className="panel">
        <div className="panel-heading">
          <h2>Recent activity</h2>
          <Activity size={17} />
        </div>
        {w.activity.slice(0, 4).map((a) => (
          <div className="event" key={a.id}>
            <span className="event-dot" />
            <strong>{a.action}</strong>
            <span>{a.entity_id}</span>
            <small>{day(a.created_at)}</small>
          </div>
        ))}
      </section>
    </>
  );
}
