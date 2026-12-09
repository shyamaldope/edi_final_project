/**
 * Interactive decision trace (SPEC F6): the scheme's rule tree, every node with
 * pass / fail / unknown, expected vs found, WHICH document the value came from
 * (click -> the document with that value's box highlighted) and the GR quote +
 * page the rule came from (click -> the GR page with the quote highlighted).
 */
import { CheckCircle2, ChevronDown, ChevronRight, HelpCircle, XCircle } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { formatFieldValue } from "@/features/documents/format";
import { cn } from "@/lib/utils";

import type { Outcome, TraceNode } from "./api";
import { valueStatus } from "./valueStatus";
import { SourcePageDialog } from "./SourcePage";

const ICONS: Record<Outcome, { icon: typeof CheckCircle2; className: string }> = {
  pass: { icon: CheckCircle2, className: "text-ok" },
  fail: { icon: XCircle, className: "text-fail" },
  unknown: { icon: HelpCircle, className: "text-warn" },
};

function expectedText(node: TraceNode, t: ReturnType<typeof useTranslation>["t"]): string {
  const field = node.field ?? "";
  const value = node.expected;
  if (Array.isArray(value)) {
    if (node.op === "between") return `${formatFieldValue(field, value[0], t)} – ${formatFieldValue(field, value[1], t)}`;
    return value.map((v) => formatFieldValue(field, v, t)).join(", ");
  }
  return formatFieldValue(field, value, t);
}

function Condition({ node }: { node: TraceNode }) {
  const { t } = useTranslation();
  const [showSource, setShowSource] = useState(false);
  const field = node.field ?? "";
  const source = node.value_source;
  return (
    <div className="space-y-1" data-testid={`rule-${node.id ?? ""}`}>
      <p>
        <span className="font-medium">{t(`fields.${field}`, field)}</span>{" "}
        <span className="text-muted-foreground">{t(`trace.ops.${node.op ?? ""}`, node.op ?? "")}</span>{" "}
        <span className="font-medium">{expectedText(node, t)}</span>
      </p>
      <p className="text-sm">
        {t("trace.found")}:{" "}
        <span className="font-medium">
          {node.found === null || node.found === undefined
            ? t(`trace.reasons.${node.reason ?? "missing_value"}`, t("trace.reasons.missing_value"))
            : formatFieldValue(field, node.found, t)}
        </span>
        {source?.document_type && (
          <>
            {" · "}
            {source.document_id && source.document_id !== "simulated" ? (
              <Link
                className="underline"
                to={`/student?doc=${source.document_id}${source.field_id ? `&field=${source.field_id}` : ""}`}
              >
                {t("trace.fromDocument", { document: t(`docTypes.${source.document_type}`) })}
              </Link>
            ) : (
              t("trace.fromDocument", { document: t(`docTypes.${source.document_type}`) })
            )}{" "}
            <span className="text-muted-foreground">({t(`valueStatus.${valueStatus(source.method)}`)})</span>
          </>
        )}
        {source && !source.document_type && (
          <span className="text-muted-foreground"> · {t(`valueStatus.${valueStatus(source.method)}`)}</span>
        )}
      </p>
      {node.rule_source && (
        <div className="text-sm">
          <blockquote className="border-l-4 border-border pl-2 italic text-muted-foreground">
            “{node.rule_source.quote}”
          </blockquote>
          {node.rule_source.page ? (
            <button type="button" className="underline" onClick={() => setShowSource(true)}>
              {t("trace.openGr", { page: node.rule_source.page })}
            </button>
          ) : null}
          {showSource && node.rule_source.page ? (
            <SourcePageDialog
              docId={node.rule_source.doc_id}
              page={node.rule_source.page}
              quote={node.rule_source.quote}
              onClose={() => setShowSource(false)}
            />
          ) : null}
        </div>
      )}
    </div>
  );
}

export function TraceTree({ node, depth = 0 }: { node: TraceNode; depth?: number }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(depth < 2);
  const { icon: Icon, className } = ICONS[node.result];
  const label = t(`trace.results.${node.result}`);
  const isGroup = node.kind !== "condition";
  return (
    <li className={cn("list-none", depth > 0 && "ml-4 border-l border-border pl-3")}>
      <div className="flex items-start gap-2 py-1">
        <Icon aria-label={label} role="img" className={cn("mt-0.5 h-5 w-5 shrink-0", className)} />
        {isGroup ? (
          <button
            type="button"
            className="flex items-center gap-1 text-left font-medium"
            aria-expanded={open}
            onClick={() => setOpen((o) => !o)}
          >
            {open ? <ChevronDown aria-hidden="true" className="h-4 w-4" /> : <ChevronRight aria-hidden="true" className="h-4 w-4" />}
            {t(`trace.groups.${node.kind}`)}
          </button>
        ) : (
          <Condition node={node} />
        )}
      </div>
      {isGroup && open && (
        <ul>
          {node.children.map((child, i) => (
            <TraceTree key={child.id ?? i} node={child} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  );
}
