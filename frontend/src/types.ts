export type Role = "officer" | "vendor" | "admin";
export type Values = Record<string, string>;
export interface User {
  id: string;
  name: string;
  role: Role;
  email: string;
  org_id: string;
  active: boolean;
  preferences: { notifications?: boolean };
  organization?: string;
}
export interface Org {
  id: string;
  name: string;
  pan: string;
  gstin: string;
  address: string;
}
export interface Conditions {
  expiry?: boolean;
  threshold?: number | null;
  field?: string;
  expected?: string;
  manual?: boolean;
  method?: string;
  effective?: string | null;
  sector?: string;
  evidence?: string;
}
export interface Req {
  id?: string;
  name: string;
  category: string;
  mandatory: boolean;
  description: string;
  conditions: Conditions;
}
export interface Tender {
  id: string;
  title: string;
  description: string;
  organization: string;
  department: string;
  category: string;
  location: string;
  value: number;
  opens: string;
  deadline: string;
  created_at: string;
  status: string;
  details: Values;
  requirements?: Req[];
  attachments?: Doc[];
}
export interface Field {
  value: string;
  page: number | null;
  confidence: number | null;
  source: string;
  quote: string;
  validation: string;
}
export interface Doc {
  id: string;
  tender_id: string;
  bid_id: string | null;
  category: string;
  name: string;
  mime: string;
  size: number;
  created_at: string;
  status: string;
  source: string;
  current: boolean;
  error: string;
  vendor?: string;
  tender?: string;
  fields: Record<string, Field>;
  classification: { category?: string; method?: string; certainty?: string };
  pages?: {
    page: number;
    text: string;
    source: string;
    confidence: number | null;
  }[];
  jobs?: { id: string; state: string; created_at: string; error: string }[];
}
export interface Finding {
  id: string;
  name: string;
  mandatory: boolean;
  status: string;
  source: string;
  explanation: string;
  document_id: string | null;
  created_at: string;
  evidence: {
    rule: string;
    expected: Conditions;
    values?: Record<string, Field>;
  };
}
export interface Risk {
  requirement: string;
  status: string;
  reason: string;
  document_id: string | null;
  points: number;
}
export interface Bid {
  id: string;
  org_id: string;
  tender_id: string;
  vendor: string;
  tender: string;
  submitted_at: string | null;
  created_at: string;
  status: string;
  compliance: string;
  risk: string;
  risk_score: number;
  optional_score: number;
  indicators: Risk[];
}
export interface BidDetail extends Omit<Bid, "tender"> {
  tender: Tender;
  declaration: Org;
  results: Finding[];
  documents: Doc[];
  decisions: {
    id: string;
    status: string;
    remarks: string;
    officer: string;
    created_at: string;
  }[];
}
export interface Notice {
  id: string;
  title: string;
  message: string;
  route: string;
  read: boolean;
  created_at: string;
}
export interface Activity {
  id: string;
  action: string;
  entity: string;
  entity_id: string;
  actor_id: string | null;
  created_at: string;
  details: Record<string, unknown>;
}
export interface Report {
  id: string;
  title: string;
  scope_id: string;
  fmt: string;
  created_at: string;
}
export interface Workspace {
  policy: {
    upload_mb: number;
    reminder_days: number;
    audit_downloads: boolean;
  };
  mode: string;
  user: User;
  organization: Org;
  tenders: Tender[];
  bids: Bid[];
  documents: Doc[];
  notifications: Notice[];
  reports: Report[];
  activity: Activity[];
  metrics: Record<string, number>;
  series: { date: string; received: number; evaluated: number }[];
  distribution: Record<string, number>;
  statuses: Record<string, number>;
  categories: Values;
  sources: Values;
  connected_sources: string[];
  risk_weights: Record<string, number>;
  supplier_weights: Record<string, number>;
}
export interface Session {
  access_token: string;
  refresh_token: string;
  user: User;
}
export const roleName = {
  vendor: "Vendor representative",
  officer: "Procurement officer",
  admin: "Administrator",
};
export const dateValue = (s: string) =>
  new Date(
    s.length === 10
      ? s + "T00:00:00Z"
      : /[Z+]|-\d\d:\d\d$/.test(s.slice(10))
        ? s
        : s + "Z",
  );
export const day = (s: string | undefined | null, year = false) =>
  s
    ? dateValue(s).toLocaleDateString("en-GB", {
        day: "2-digit",
        month: "short",
        ...(year ? { year: "numeric" } : {}),
      })
    : "—";
export const when = (s: string) =>
  dateValue(s).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const amount = (n: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(n);
export const initials = (s: string) =>
  s
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join("");
