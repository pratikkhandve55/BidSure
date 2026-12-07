import { useEffect, useRef, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  LayoutDashboard,
  Files,
  FolderClosed,
  FileCheck2,
  ClipboardCheck,
  ScanLine,
  ScanText,
  ShieldAlert,
  ShieldCheck,
  Columns3,
  ChartNoAxesColumn,
  Users,
  Workflow,
  Unplug,
  History,
  Bell,
  Settings,
  LifeBuoy,
  ChevronDown,
  ChevronsUpDown,
  Search,
  Command,
  Menu,
  X,
  Landmark,
  ChevronRight,
  LogOut,
  PanelLeft,
  FileStack,
  FlaskConical,
  Check,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import { useApp } from "./context";
import { initials, roleName, type Role, type Session } from "./types";
import { api } from "./api";
import { Err, Modal, useAction } from "./ui";
export const navGroups: {
  title: string;
  items: [string, string, LucideIcon, string?][];
}[] = [
  { title: "Workspace", items: [["/", "Dashboard", LayoutDashboard]] },
  {
    title: "Procurement",
    items: [
      ["/tenders", "Tenders", FolderClosed],
      ["/bids", "Bid submissions", FileStack],
      ["/documents", "Documents", Files],
      ["/verify", "Verify PAN/GST", ShieldCheck],
      ["/verification-review", "Document registry review", ShieldCheck, "staff"],
      ["/compliance", "Compliance", FileCheck2],
      ["/decisions", "Review & decisions", ClipboardCheck, "staff"],
    ],
  },
  {
    title: "Intelligence",
    items: [
      ["/risk", "Risk assessment", ShieldAlert],
      ["/suppliers", "Supplier comparison", Columns3, "staff"],
      ["/reports", "Reports", ChartNoAxesColumn],
      ["/classification", "Classification", ScanLine],
      ["/ocr", "OCR extraction", ScanText],
    ],
  },
  {
    title: "Administration",
    items: [
      ["/users", "Users & organizations", Users, "admin"],
      ["/rules", "Compliance rules", Workflow, "staff"],
      ["/sources", "Verification sources", Unplug, "staff"],
      ["/audit", "Audit log", History, "staff"],
      ["/notifications", "Notifications", Bell],
      ["/settings", "Settings", Settings],
      ["/help", "Help & support", LifeBuoy],
    ],
  },
];
export const permitted = (role: Role, access?: string) =>
  !access || (access === "staff" && role !== "vendor") || access === role;
export function Brand() {
  return (
    <div className="brand">
      <img src="/brand.svg" alt="" />
      <span>
        BidSure <b>AI</b>
      </span>
    </div>
  );
}
export function Shell() {
  const { data, mode, login, logout } = useApp(),
    w = data!,
    role = w.user.role,
    navigate = useNavigate(),
    loc = useLocation();
  const [mobile, open] = useState(false),
    [search, searchOpen] = useState(false),
    [q, query] = useState(""),
    [profile, profileOpen] = useState(false),
    [org, orgOpen] = useState(false);
  const { run, error, working } = useAction();
  const [collapsed, collapse] = useState<string[]>(["Administration"]);
  const close = () => {
    profileOpen(false);
    orgOpen(false);
    open(false);
    searchOpen(false);
  };
  useEffect(() => {
    close();
  }, [loc.pathname]);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const current =
    navGroups
      .flatMap((g) => g.items)
      .find((i) => i[0] === "/" + (loc.pathname.split("/")[1] || ""))?.[1] ||
    "Workspace";
  const unread = w.notifications.filter((n) => !n.read).length;
  const results = [
    ...w.tenders.map((t) => ({
      id: t.id,
      name: t.title,
      to: "/tenders/" + t.id,
      kind: "Tender",
    })),
    ...w.bids.map((b) => ({
      id: b.id,
      name: b.vendor,
      to: "/bids/" + b.id,
      kind: "Bid",
    })),
    ...w.documents.map((d) => ({
      id: d.id,
      name: d.name,
      to: "/documents/" + d.id,
      kind: "Document",
    })),
  ]
    .filter((x) => (x.name + x.id).toLowerCase().includes(q.toLowerCase()))
    .slice(0, 9);
  return (
    <div className="app-shell">
      {mobile && (
        <button
          aria-label="Dismiss navigation"
          className="backdrop"
          onClick={() => open(false)}
        />
      )}
      <aside className={mobile ? "sidebar open" : "sidebar"}>
        <div className="brand-block">
          <Brand />
          <button
            className="mobile-only icon"
            onClick={() => open(false)}
            aria-label="Close navigation"
          >
            <X />
          </button>
        </div>
        <button className="org-switch" onClick={() => orgOpen(true)}>
          <span className="org-icon">
            <Landmark size={18} />
          </span>
          <span>
            <small>WORKSPACE</small>
            <strong>
              {mode === "demo" ? "Demo workspace" : "Procurement office"}
            </strong>
          </span>
          <ChevronsUpDown size={14} />
        </button>
        <nav aria-label="Main navigation">
          {navGroups.map((g) => (
            <section key={g.title}>
              <button
                className="nav-section"
                onClick={() =>
                  collapse((v) =>
                    v.includes(g.title)
                      ? v.filter((x) => x !== g.title)
                      : [...v, g.title],
                  )
                }
                aria-expanded={!collapsed.includes(g.title)}
              >
                {g.title}
                <ChevronDown
                  size={12}
                  className={collapsed.includes(g.title) ? "rotate" : ""}
                />
              </button>
              {!collapsed.includes(g.title) &&
                g.items
                  .filter((i) => permitted(role, i[3]))
                  .map(([path, label, Icon]) => (
                    <NavLink end={path === "/"} to={path} key={path}>
                      <Icon size={17} strokeWidth={1.65} />
                      <span>{label}</span>
                      {path === "/decisions" && w.metrics.pending > 0 && (
                        <small>{w.metrics.pending}</small>
                      )}
                    </NavLink>
                  ))}
            </section>
          ))}
        </nav>
        <button className="sidebar-profile" onClick={() => profileOpen(true)}>
          <span className="avatar">{initials(w.user.name)}</span>
          <span>
            <b>{w.user.name}</b>
            <small>{roleName[role]}</small>
          </span>
          <ChevronsUpDown size={15} />
        </button>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="crumb">
            <button
              aria-label="Open navigation"
              className="icon mobile-only"
              onClick={() => open(true)}
            >
              <Menu />
            </button>
            <PanelLeft size={16} className="desktop-only" />
            <span className="vline desktop-only" />
            <Link to="/">
              {mode === "demo" ? "Demo workspace" : "Workspace"}
            </Link>
            <ChevronRight size={13} />
            <strong>{current}</strong>
          </div>
          <div className="top-actions">
            <button
              className="global-search"
              onClick={() => {
                query("");
                searchOpen(true);
              }}
            >
              <Search size={15} />
              <span>Search workspace…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <Link
              className="icon notification-icon"
              to="/notifications"
              aria-label={"Notifications, " + unread + " unread"}
            >
              <Bell size={18} />
              {unread > 0 && <i />}
            </Link>
            <span className="vline" />
            <button
              className="avatar top-avatar"
              aria-label="Open account menu"
              onClick={() => profileOpen(true)}
            >
              {initials(w.user.name)}
            </button>
          </div>
        </header>
        <main className="content" key={loc.pathname}>
          <Outlet />
        </main>
      </div>
      {search && (
        <Modal title="Search workspace" close={() => searchOpen(false)}>
          <label className="searchbox wide-search">
            <Search size={18} />
            <input
              autoFocus
              placeholder="Search tenders, bids or documents"
              value={q}
              onChange={(e) => query(e.target.value)}
            />
          </label>
          <div className="result-list">
            {results.map((r) => (
              <Link key={r.id} to={r.to} onClick={close}>
                <span>
                  <b>{r.name}</b>
                  <small>{r.id}</small>
                </span>
                <em>{r.kind}</em>
              </Link>
            ))}
            {!results.length && <p>No matching records.</p>}
          </div>
        </Modal>
      )}
      {(profile || org) && (
        <Modal
          title={org ? "Procurement workspace" : "Your account"}
          close={close}
        >
          <div className="person">
            <span className="avatar">{initials(w.user.name)}</span>
            <div>
              <b>{w.user.name}</b>
              <small>
                {roleName[role]} · {w.user.email}
              </small>
            </div>
          </div>
          <p>{w.organization.name}</p>
          <div className="stack">
            <Link className="btn" to="/settings" onClick={close}>
              <Settings size={16} /> Profile & organization
            </Link>
            {mode === "demo" && (
              <>
                <h3>Demonstration accounts</h3>
                {(["officer", "vendor", "admin"] as Role[]).map((r) => (
                  <button
                    key={r}
                    className="account-row"
                    disabled={working}
                    onClick={() =>
                      run(
                        async () => {
                          await login(
                            await api<Session>(
                              "/auth/demo/" + r,
                              "POST",
                              undefined,
                              false,
                            ),
                          );
                          close();
                          navigate("/");
                        },
                        "",
                        false,
                      )
                    }
                  >
                    <UserRound size={16} />
                    {roleName[r]}
                    {role === r && <Check size={16} />}
                  </button>
                ))}
              </>
            )}
            <button
              className="btn"
              onClick={() =>
                run(
                  async () => {
                    await logout();
                    close();
                    navigate("/login");
                  },
                  "",
                  false,
                )
              }
            >
              <LogOut size={16} />
              Sign out
            </button>
            <Err text={error} />
          </div>
        </Modal>
      )}
    </div>
  );
}
