import {
  cloneElement,
  isValidElement,
  useId,
  useEffect,
  useRef,
  useState,
  type ReactElement,
  type ReactNode,
  type FormEvent,
} from "react";
import {
  Search,
  Inbox,
  ChevronLeft,
  ChevronRight,
  X,
  ChevronsUpDown,
  AlertCircle,
  LoaderCircle,
  ArrowUpRight,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useApp } from "./context";
import { api } from "./api";
export function Badge({ value }: { value: string }) {
  const tone =
    /^(approved|compliant|completed|published|verified|low|operational|read)$/i.test(
      value,
    )
      ? "green"
      : /reject|invalid|missing|expired|non-compliant|mismatch|critical|failed|high/i.test(
            value,
          )
        ? "rust"
        : /manual|clarification|pending|submitted|medium|insufficient|hold|queued|extracting|additional/i.test(
              value,
            )
          ? "gold"
          : "stone";
  return (
    <span className={"badge " + tone}>
      <i />
      {value}
    </span>
  );
}
export function Head({
  section,
  title,
  sub,
  children,
}: {
  section: string;
  title: string;
  sub: string;
  children?: ReactNode;
}) {
  return (
    <header className="page-head">
      <div>
        <div className="eyebrow">
          <span />
          {section}
        </div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      <div className="actions">{children}</div>
    </header>
  );
}
export function Empty({
  title = "No records found",
  children,
}: {
  title?: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Inbox size={23} />
      <strong>{title}</strong>
      <span>{children || "Records will appear here when available."}</span>
    </div>
  );
}
export function Err({ text }: { text: string }) {
  return text ? (
    <div role="alert" className="error">
      <AlertCircle size={16} />
      {text}
    </div>
  ) : null;
}
export function Loading() {
  return (
    <div className="skeleton" aria-label="Loading workspace">
      <i />
      <i />
      <i />
    </div>
  );
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "wide" : ""}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
      aria-label={title}
    >
      <div className="modal-head">
        <h2>{title}</h2>
        <button className="icon" onClick={close} aria-label="Close dialog">
          <X size={19} />
        </button>
      </div>
      <div className="modal-body">{children}</div>
    </dialog>
  );
}
export function useAction() {
  const [working, set] = useState(false),
    [error, err] = useState("");
  const { refresh, toast } = useApp();
  async function run(fn: () => Promise<void>, message = "", reload = true) {
    if (working) return;
    set(true);
    err("");
    try {
      await fn();
      if (reload) await refresh();
      if (message) toast(message);
      return true;
    } catch (e) {
      err((e as Error).message);
      return false;
    } finally {
      set(false);
    }
  }
  return { working, error, run, clear: () => err("") };
}
export function Submit({
  working,
  children,
}: {
  working: boolean;
  children: ReactNode;
}) {
  return (
    <button className="btn primary" disabled={working} type="submit">
      {working && <LoaderCircle size={16} className="spin" />}
      {children}
    </button>
  );
}
export function Field({
  label,
  children,
  full = false,
}: {
  label: string;
  children: ReactNode;
  full?: boolean;
}) {
  const id = useId();
  return (
    <label className={"field " + (full ? "full" : "")}>
      <span id={id}>{label}</span>
      {isValidElement(children)
        ? cloneElement(
            children as ReactElement<{ "aria-labelledby": string }>,
            { "aria-labelledby": id },
          )
        : children}
    </label>
  );
}
export function More({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link className="text-link" to={to}>
      {children}
      <ArrowUpRight size={14} />
    </Link>
  );
}
export interface Col<T> {
  label: string;
  render: (row: T) => ReactNode;
  value?: (row: T) => string | number;
  className?: string;
}
export function Table<T extends { id: string }>({
  rows,
  cols,
  pageSize = 10,
  query = true,
  filters,
  empty = "No matching records",
}: {
  rows: T[];
  cols: Col<T>[];
  pageSize?: number;
  query?: boolean;
  filters?: ReactNode;
  empty?: string;
}) {
  const [q, setQ] = useState(""),
    [page, p] = useState(0),
    [sort, s] = useState({ ix: -1, dir: 1 });
  const filtered = rows.filter(
    (r) =>
      !q ||
      Object.values(r)
        .filter((v) => typeof v === "string" || typeof v === "number")
        .join(" ")
        .toLowerCase()
        .includes(q.toLowerCase()),
  );
  if (sort.ix >= 0) {
    const fn = cols[sort.ix]?.value;
    if (fn)
      filtered.sort((a, b) => {
        const v = fn(a),
          w = fn(b);
        return (
          (typeof v === "number" && typeof w === "number"
            ? v - w
            : String(v).localeCompare(String(w))) * sort.dir
        );
      });
  }
  const pg = Math.min(
    page,
    Math.max(0, Math.ceil(filtered.length / pageSize) - 1),
  );
  return (
    <>
      {(query || filters) && (
        <div className="tools">
          {query && (
            <label className="searchbox">
              <Search size={16} />
              <input
                aria-label="Search records"
                placeholder="Search records…"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  p(0);
                }}
              />
            </label>
          )}
          {filters}
        </div>
      )}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {cols.map((c, i) => (
                <th key={c.label} className={c.className}>
                  {c.value ? (
                    <button
                      onClick={() =>
                        s({ ix: i, dir: sort.ix === i ? -sort.dir : 1 })
                      }
                    >
                      {c.label}
                      <ChevronsUpDown size={11} />
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.slice(pg * pageSize, (pg + 1) * pageSize).map((r) => (
              <tr key={r.id}>
                {cols.map((c) => (
                  <td key={c.label} className={c.className}>
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!filtered.length && (
        <Empty title={empty}>Try a different filter or add a record.</Empty>
      )}
      {filtered.length > pageSize && (
        <div className="pages">
          <span>
            {pg * pageSize + 1}–{Math.min(filtered.length, (pg + 1) * pageSize)}{" "}
            of {filtered.length}
          </span>
          <button
            className="icon"
            aria-label="Previous page"
            disabled={!pg}
            onClick={() => p(pg - 1)}
          >
            <ChevronLeft />
          </button>
          <button
            className="icon"
            aria-label="Next page"
            disabled={(pg + 1) * pageSize >= filtered.length}
            onClick={() => p(pg + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      )}
    </>
  );
}
export const formValues = (e: FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget).entries()) as Record<
    string,
    string
  >;
};
export function useRecord<T>(path: string, version = 0) {
  const [value, set] = useState<T | null>(null),
    [error, err] = useState("");
  useEffect(() => {
    let active = true;
    err("");
    api<T>(path)
      .then((v) => {
        if (active) set(v);
      })
      .catch((e) => {
        if (active) err(e.message);
      });
    return () => {
      active = false;
    };
  }, [path, version]);
  return { value, error };
}
