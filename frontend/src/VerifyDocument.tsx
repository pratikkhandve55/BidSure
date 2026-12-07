import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { FileCheck2, Upload } from "lucide-react";
import { api, saved } from "./api";
import { Badge, Err, Head } from "./ui";

export type DocumentKind = "pan" | "gst";
export type VerifyResult = {
  document_type: string;
  status: string;
  ocr_used: boolean;
  extractor_version?: string;
  fields: Record<string, string | null>;
  message: string;
  checks: Record<string, string>;
  ocr_diagnostics?: Record<string, string | number | boolean>;
  attempt_id?: string;
};
const MAX_BYTES = 5 * 1024 * 1024;
const RESULT_LABELS: Record<string, string> = {
  verified: "Verified",
  mismatch: "Trusted record mismatch",
  manual_review: "Manual review",
  database_match: "Synthetic test match",
  database_mismatch: "Synthetic record mismatch",
  record_not_found: "No synthetic record",
  format_failed: "Format failed",
  needs_resubmission: "Needs resubmission",
  ocr_no_text: "OCR found no text",
};

export async function verifyDocumentPdf(kind: DocumentKind, file: File): Promise<VerifyResult> {
  if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
    throw new Error("Select a PDF file.");
  }
  if (file.size > MAX_BYTES) throw new Error("The PDF exceeds the 5 MB limit.");
  if (!saved()) throw new Error("Sign in to save and verify this document.");
  const body = new FormData();
  body.append("file", file);
  return api<VerifyResult>(`/documents/${kind}/extract`, "POST", body);
}

function maskedIdentifier(kind: DocumentKind, value: string | null | undefined) {
  if (!value) return "Not extracted";
  return kind === "pan"
    ? `${value.slice(0, 5)}••••${value.slice(-1)}`
    : `${value.slice(0, 2)}•••••••••••${value.slice(-2)}`;
}

export default function VerifyDocument() {
  const [kind, setKind] = useState<DocumentKind>("pan");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  async function verify(event: FormEvent) {
    event.preventDefault();
    setError("");
    setResult(null);
    if (!file) {
      setError("Choose a PDF document first.");
      return;
    }
    setWorking(true);
    try {
      setResult(await verifyDocumentPdf(kind, file));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Document verification failed.");
    } finally {
      setWorking(false);
    }
  }

  const identifierKey = kind === "pan" ? "pan_number" : "gstin";
  const signedIn = Boolean(saved());

  return (
    <main className="content verification-content">
      <Head
        section="Document verification"
        title="Verify PAN or GST certificate"
        sub="Sign in, then upload a PDF for local OCR, format checks and trusted-record comparison."
      >
        <Link className="btn" to={signedIn ? "/" : "/login"}>{signedIn ? "Back to workspace" : "Sign in"}</Link>
      </Head>

      <section className="panel inset">
        <form className="stack" onSubmit={(event) => void verify(event)}>
          {!signedIn && (
            <p className="muted">
              Sign in before uploading a document. <Link to="/login">Sign in</Link>
            </p>
          )}
          <div className="form-grid">
            <label className="field">
              <span>Document type</span>
              <select
                value={kind}
                onChange={(event) => {
                  setKind(event.target.value as DocumentKind);
                  setFile(null);
                  setResult(null);
                  setError("");
                }}
              >
                <option value="pan">PAN card</option>
                <option value="gst">GST registration certificate</option>
              </select>
            </label>
            <label className="field">
              <span>PDF document (maximum 5 MB)</span>
              <input
                type="file"
                accept="application/pdf,.pdf"
                onChange={(event) => {
                  setFile(event.target.files?.[0] || null);
                  setResult(null);
                  setError("");
                }}
              />
            </label>
          </div>
          <div className="actions">
            <button className="btn primary" type="submit" disabled={working || !signedIn}>
              <Upload size={15} />
              {working ? "Verifying…" : "Upload & verify"}
            </button>
            {file && <small>{file.name} · {(file.size / 1024).toFixed(0)} KB</small>}
          </div>
          <Err text={error} />
        </form>
      </section>

      {result && (
        <section className="panel inset">
          <div className="panel-heading">
            <div>
              <h2>{result.document_type} verification result</h2>
              <p>{result.message}</p>
            </div>
            <FileCheck2 size={20} />
          </div>
          <div className="detail-metrics">
            <div><small>Result</small><b><Badge value={RESULT_LABELS[result.status] || result.status} /></b></div>
            <div><small>OCR</small><b>{result.ocr_used ? "Local OCR used" : "PDF text layer used"}</b></div>
            <div><small>Extractor</small><b>{result.extractor_version || "—"}</b></div>
            <div><small>{kind === "pan" ? "PAN candidate" : "GSTIN"}</small><b>{maskedIdentifier(kind, result.fields[identifierKey])}</b></div>
          </div>
          <h3>Extracted fields</h3>
          <dl className="kv">
            {Object.entries(result.fields).map(([name, value]) => (
              <div key={name}>
                <dt>{name.replaceAll("_", " ")}</dt>
                <dd>{name === identifierKey ? maskedIdentifier(kind, value) : value || "Not extracted"}</dd>
              </div>
            ))}
          </dl>
          <h3>Checks</h3>
          <dl className="kv">
            {Object.entries(result.checks).map(([name, value]) => (
              <div key={name}>
                <dt>{name.replaceAll("_", " ")}</dt>
                <dd>{value.replaceAll("_", " ")}</dd>
              </div>
            ))}
          </dl>
          {result.ocr_diagnostics && (
            <>
              <h3>OCR diagnostics (no document text shown)</h3>
              <dl className="kv">
                {Object.entries(result.ocr_diagnostics).map(([name, value]) => (
                  <div key={name}>
                    <dt>{name.replaceAll("_", " ")}</dt>
                    <dd>{typeof value === "boolean" ? (value ? "Found" : "Not found") : value}</dd>
                  </div>
                ))}
              </dl>
            </>
          )}
          <div className="notice">
            Each attempt is stored with encrypted extracted fields. Unknown identifiers stay pending until an officer confirms them independently. Demo references are fictional; this does not check a live government portal.
          </div>
        </section>
      )}
    </main>
  );
}
