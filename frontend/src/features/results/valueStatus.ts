/**
 * What each value means (journey v2, section 3). One mapping from how a value was obtained
 * (the backend's `SourceMethod`) to the four words a student sees, so no screen can call a
 * value "verified":
 *   candidate      heard or read, not confirmed yet   -> "To confirm"
 *   typed          the student told us                -> "You told us"
 *   from_document  read from a document they confirmed -> "From your document"
 *   issuer_signed  a Secure QR / DigiLocker signature   -> "Signature checked"
 * Plus two that are not a student's value: "derived" (age from date of birth) and
 * "simulated" (a what-if value).
 */
import type { SchemeResult, TraceNode } from "./api";

export type ValueStatus = "candidate" | "typed" | "from_document" | "issuer_signed" | "derived" | "simulated";

/** Every SourceMethod the backend sends (app/rules/profile.py). */
export const SOURCE_METHODS = ["digilocker", "qr", "pdf_text", "ocr", "typed", "derived", "simulated"] as const;

export function valueStatus(method: string): ValueStatus {
  switch (method) {
    case "digilocker":
    case "qr":
      return "issuer_signed";
    case "pdf_text":
    case "ocr":
      return "from_document";
    case "typed":
      return "typed";
    case "derived":
      return "derived";
    case "simulated":
      return "simulated";
    default:
      // Unknown means we cannot say it was confirmed: never show it as more than that.
      return "candidate";
  }
}

function leaves(node: TraceNode): TraceNode[] {
  return node.kind === "condition" ? [node] : node.children.flatMap(leaves);
}

/** "Based on" line of a result: did any confirmed document feed the rules, or only answers? */
export function basedOn(result: Pick<SchemeResult, "trace">): "documents" | "typed" | "none" {
  const kinds = leaves(result.trace)
    .map((n) => n.value_source)
    .filter((s): s is NonNullable<TraceNode["value_source"]> => s !== null)
    .map((s) => valueStatus(s.method));
  if (kinds.some((k) => k === "from_document" || k === "issuer_signed")) return "documents";
  if (kinds.some((k) => k === "typed" || k === "derived")) return "typed";
  return "none";
}
