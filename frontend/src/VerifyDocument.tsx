import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Check, Circle, FileCheck2, LoaderCircle, Upload, X } from "lucide-react";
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
  verification_record_status?: string;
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

type VerificationStep = {
  title: string;
  detail: string;
  state: "complete" | "attention" | "waiting";
};

function verificationSteps(result: VerifyResult | null, working: boolean): VerificationStep[] {
  if (working) {
    return [
      { title: "Extract document data", detail: "Reading PDF text and running local OCR…", state: "complete" },
      { title: "Check document patterns", detail: "Checking PAN/GST structure and document rules…", state: "waiting" },
      { title: "Compare with trusted database", detail: "Looking up an approved reference and comparing fields…", state: "waiting" },
    ];
  }
  if (!result) return [];

  const checks = result.checks || {};
  const trusted = checks.trusted_registry;
  const patternKeys = result.document_type.toLowerCase() === "pan"
    ? ["pan_shape", "holder_type_code", "serial_range"]
    : ["gstin_candidate", "gstin_structure", "gstin_checksum", "embedded_pan_structure"];
  const patternValues = patternKeys.map((key) => checks[key]).filter(Boolean);
  const patternFailed = patternValues.some((value) => ["fail", "mismatch", "multiple_candidates", "not_found"].includes(value));
  const patternComplete = patternValues.length === patternKeys.length && !patternValues.includes("not_checked");
  const patternState = patternFailed ? "attention" : patternComplete ? "complete" : "attention";

  let databaseDetail = "Database comparison did not run because a usable identifier or pattern check was unavailable.";
  let databaseState: VerificationStep["state"] = "attention";
  if (trusted === "approved_record_found") {
    const comparisonChecks = Object.entries(checks).filter(([key]) =>
      key === "identifier_match" || key.endsWith("_match") || key === "state_code_match" || key === "registration_status",
    );
    const mismatches = comparisonChecks.filter(([, value]) => ["mismatch", "inactive"].includes(value));
    const missing = comparisonChecks.filter(([, value]) => ["not_checked", "not_found"].includes(value));
    if (mismatches.length) {
      databaseDetail = "Approved record found; one or more compared fields differ.";
      databaseState = "attention";
    } else if (missing.length) {
      databaseDetail = "Approved record found, but a required extracted field is missing or unreadable.";
      databaseState = "attention";
    } else {
      databaseDetail = "Approved record found and all required extracted fields match.";
      databaseState = "complete";
    }
  } else if (trusted === "pending_review" || trusted === "not_found_pending_review") {
    databaseDetail = "No approved reference yet. Candidate and attempt were saved for officer review; repeating the upload will remain pending.";
  } else if (trusted === "rejected") {
    databaseDetail = "The trusted reference candidate was rejected during review.";
  }

  const extractionAttention = ["needs_resubmission", "ocr_no_text", "format_failed"].includes(result.status)
    || Boolean(result.document_type.toLowerCase() === "pan" && checks.name_initial === "not_checked" && checks.trusted_registry === "approved_record_found");
  const extractionDetail = extractionAttention
    ? result.message
    : `Fields extracted using ${result.ocr_used ? "local OCR" : "the PDF text layer"}.`;

  return [
    { title: "Extract document data", detail: extractionDetail, state: extractionAttention ? "attention" : "complete" },
    { title: "Check document patterns", detail: patternComplete ? "Required identifier structure checks completed." : "Some pattern checks failed or could not run; see checks below.", state: patternState },
    { title: "Compare with trusted database", detail: databaseDetail, state: databaseState },
  ];
}

function VerificationProgress({ result, working }: { result: VerifyResult | null; working: boolean }) {
  const steps = verificationSteps(result, working);
  if (!steps.length) return null;
  return (
    <section className="verification-progress" aria-live="polite" aria-label="Verification steps">
      <h3>{working ? "Verification in progress" : "Verification steps"}</h3>
      <ol>
        {steps.map((step, index) => (
          <li className={`verification-step ${step.state}`} key={step.title}>
            <span className="verification-step-icon" aria-hidden="true">
              {working && step.state === "waiting" && index === 2
                ? <LoaderCircle className="spin" size={18} />
                : step.state === "complete" ? <Check size={18} />
                  : step.state === "attention" ? <X size={18} /> : <Circle size={18} />}
            </span>
            <span className="verification-step-copy">
              <b>Step {index + 1}: {step.title}</b>
              <small>{step.detail}</small>
            </span>
            {working && step.state === "waiting" && index === 2 && <span className="verification-step-status">Checking…</span>}
          </li>
        ))}
      </ol>
    </section>
  );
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
          {working && <VerificationProgress result={null} working />}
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
