/** A scheme's published rules in plain words, each with its GR quote (click -> GR page). */
import { BookOpenText } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { formatFieldValue } from "@/features/documents/format";
import { SourcePageDialog } from "@/features/results/SourcePage";

import type { CriteriaNode } from "./api";

function valueText(field: string, op: string, value: unknown, t: ReturnType<typeof useTranslation>["t"]): string {
  if (value === "TODO_VERIFY_FROM_GR") return t("schemes.notVerified");
  if (Array.isArray(value)) {
    if (op === "between") return `${formatFieldValue(field, value[0], t)} – ${formatFieldValue(field, value[1], t)}`;
    return value.map((v) => formatFieldValue(field, v, t)).join(", ");
  }
  return formatFieldValue(field, value, t);
}

function Rule({ node }: { node: Extract<CriteriaNode, { field: string }> }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-1">
      <p>
        <span className="font-medium">{t(`fields.${node.field}`, node.field)}</span>{" "}
        <span className="text-muted-foreground">{t(`trace.ops.${node.op}`, node.op)}</span>{" "}
        <span className="font-medium">{valueText(node.field, node.op, node.value, t)}</span>
      </p>
      {node.source && (
        <blockquote className="border-l-4 border-accent/60 bg-accent-soft/60 px-3 py-1 text-sm">
          “{node.source.quote}”
          {node.source.page !== null && (
            <button type="button" className="ml-2 inline-flex items-center gap-1 text-primary underline" onClick={() => setOpen(true)}>
              <BookOpenText aria-hidden="true" className="h-4 w-4" />
              {t("trace.openGr", { page: node.source.page })}
            </button>
          )}
        </blockquote>
      )}
      {open && node.source && node.source.page !== null && (
        <SourcePageDialog docId={node.source.doc_id} page={node.source.page} quote={node.source.quote} onClose={() => setOpen(false)} />
      )}
    </div>
  );
}

export function RuleTree({ node }: { node: CriteriaNode }) {
  const { t } = useTranslation();
  if ("field" in node) return <Rule node={node} />;
  const kind = "all" in node ? "all" : "any" in node ? "any" : "not";
  const children = "all" in node ? node.all : "any" in node ? node.any : [node.not];
  return (
    <div>
      <p className="eyebrow mb-2">{t(`trace.groups.${kind}`)}</p>
      <ul className="space-y-3 border-l-2 border-border pl-4">
        {children.map((child, i) => (
          <li key={("id" in child && child.id) || i}>
            <RuleTree node={child} />
          </li>
        ))}
      </ul>
    </div>
  );
}
