import { Component, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { Provider, useApp } from "./context";
import { Shell } from "./Shell";
import Dashboard from "./Dashboard";
import Auth from "./Auth";
import { TenderDetail, TenderEditor, TenderList } from "./Tenders";
import { BidList, BidPage } from "./Bids";
import { DocumentPage, Documents } from "./Documents";
import VerifyDocument from "./VerifyDocument";
import {
  Audit,
  Help,
  Notifications,
  Reports,
  Rules,
  SettingsPage,
  Suppliers,
  Users,
  VerificationQueue,
} from "./Operations";
import { Err, Loading } from "./ui";
import "./style.css";
class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <div className="fatal">
        <h1>Workspace could not be displayed</h1>
        <button className="btn" onClick={() => location.reload()}>
          Reload workspace
        </button>
      </div>
    ) : (
      this.props.children
    );
  }
}
function App() {
  const { data, busy, error, refresh } = useApp(),
    loc = useLocation();
  if (loc.pathname === "/verify") return <VerifyDocument />;
  if (busy)
    return (
      <div className="fatal">
        <Loading />
      </div>
    );
  if (error && !data)
    return (
      <div className="fatal">
        <h1>Workspace unavailable</h1>
        <Err text={error} />
        <Link className="btn primary" to="/verify">
          Verify a PAN or GST PDF
        </Link>
        <button className="btn" onClick={refresh}>
          Retry connection
        </button>
      </div>
    );
  if (["/login", "/register", "/forgot", "/reset"].includes(loc.pathname))
    return <Auth key={loc.pathname} />;
  if (!data)
    return (
      <div className="fatal">
        <h1>Document verification</h1>
        <p>The workspace API is not connected. Start the backend, then retry.</p>
      </div>
    );
  const staff = data.user.role !== "vendor",
    admin = data.user.role === "admin";
  if (loc.pathname === "/verification-review" && !staff)
    return (
      <div className="fatal">
        <h1>Page unavailable</h1>
        <p>Document reference review is restricted to procurement staff.</p>
        <Link className="btn" to="/">Return to dashboard</Link>
      </div>
    );
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="tenders" element={<TenderList />} />
        {staff && <Route path="tenders/new" element={<TenderEditor />} />}
        <Route path="tenders/:id" element={<TenderDetail />} />
        {staff && <Route path="tenders/:id/edit" element={<TenderEditor />} />}
        <Route path="bids" element={<BidList />} />
        <Route path="bids/:id" element={<BidPage />} />
        <Route path="documents/:id" element={<DocumentPage />} />
        {["documents", "classification", "ocr"].map((k) => (
          <Route path={k} key={k} element={<Documents view={k} />} />
        ))}
        {["compliance", "risk", ...(staff ? ["decisions"] : [])].map((k) => (
          <Route path={k} key={k} element={<BidList view={k} />} />
        ))}
        {staff && (
          <>
            <Route path="suppliers" element={<Suppliers />} />
            <Route path="rules" element={<Rules />} />
            <Route path="sources" element={<Rules sources />} />
            <Route path="audit" element={<Audit />} />
            <Route path="verification-review" element={<VerificationQueue />} />
          </>
        )}
        {admin && <Route path="users" element={<Users />} />}
        <Route path="reports" element={<Reports />} />
        <Route path="notifications" element={<Notifications />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="help" element={<Help />} />
        <Route
          path="*"
          element={
            <div className="panel inset">
              <h1>Page unavailable</h1>
              <p>This page is unavailable for your account.</p>
              <Link className="btn" to="/">
                Return to dashboard
              </Link>
            </div>
          }
        />
      </Route>
    </Routes>
  );
}
createRoot(document.getElementById("root")!).render(
  <Boundary>
    <BrowserRouter>
      <Provider>
        <App />
      </Provider>
    </BrowserRouter>
  </Boundary>,
);
