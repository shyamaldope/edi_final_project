/**
 * Review one extracted draft (SPEC F15 reviewer UI): the GR page with the quoted
 * sentences highlighted on the left, the extracted rules with their validation
 * flags on the right. Approve / edit / reject each rule, then publish.
 */
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { apiBlobUrl } from "@/api/client";
import { FormError } from "@/components/FormError";
import { StatusBadge, type Status } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import {
  type Decision,
  type DecisionBody,
  type Flag,
  type FlatRule,
  type TaskDetail,
  flattenRules,
  useTask,
  useTaskAction,
} from "@/features/review/api";
import { formatValue, parseEdit } from "@/features/review/format";

function flagStatus(flags: Flag[]): Status {
  if (flags.some((f) => f.severity === "error")) return "fail";
  return flags.length ? "warn" : "ok";
}

function PagePreview({ task }: { task: TaskDetail }) {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const isPdf = task.source_mime === "application/pdf";

  useEffect(() => {
    if (!isPdf) return;
    let current: string | null = null;
    setFailed(false);
    apiBlobUrl(`/api/review/tasks/${task.id}/pages/${page}`)
      .then((u) => {
        current = u;
        setUrl(u);
      })
      .catch(() => setFailed(true));
    return () => {
      if (current) URL.revokeObjectURL(current);
    };
  }, [isPdf, page, task.id]);

  if (!isPdf) return <p>{t("review.noPdf")}</p>;
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <Button
          variant="outline"
          disabled={page <= 1}
          onClick={() => setPage(page - 1)}
        >
          {t("review.prevPage")}
        </Button>
        <span>{t("review.pageOf", { page, total: task.source_pages })}</span>
        <Button
          variant="outline"
          disabled={page >= task.source_pages}
          onClick={() => setPage(page + 1)}
        >
          {t("review.nextPage")}
        </Button>
      </div>
      {failed && <p role="alert">{t("errors.generic")}</p>}
      {url && (
        <img
          src={url}
          alt={t("review.pageAlt", { page })}
          className="w-full rounded border border-border"
        />
      )}
    </div>
  );
}

function RuleCard({
  item,
  flags,
  confidence,
  decision,
  edit,
  readOnly,
  onDecision,
  onEdit,
}: {
  item: FlatRule;
  flags: Flag[];
  confidence: number | undefined;
  decision: Decision | undefined;
  edit: string | undefined;
  readOnly: boolean;
  onDecision: (d: Decision) => void;
  onEdit: (value: string) => void;
}) {
  const { t } = useTranslation();
  const { rule } = item;
  const name = `decision-${rule.id}`;
  return (
    <li
      className="space-y-2 rounded-md border border-border p-3"
      data-rule={rule.id}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-mono text-sm">
          {item.negated && <strong>{t("review.notPrefix")} </strong>}
          {rule.field} {rule.op} {formatValue(rule.value)}
          {item.group === "any" && (
            <span className="ml-2 text-muted-foreground">
              ({t("review.anyGroup")})
            </span>
          )}
        </p>
        <StatusBadge
          status={flagStatus(flags)}
          label={t("review.confidence", {
            value: Math.round((confidence ?? 0) * 100),
          })}
        />
      </div>
      {rule.source && (
        <blockquote className="border-l-4 border-border pl-3 text-sm">
          “{rule.source.quote}”{" "}
          <span className="text-muted-foreground">
            ({t("review.page", { page: rule.source.page })})
          </span>
        </blockquote>
      )}
      {flags.length > 0 && (
        <ul className="space-y-1 text-sm">
          {flags.map((f, i) => (
            <li
              key={i}
              className={f.severity === "error" ? "text-fail" : "text-warn"}
            >
              {t(`review.severity.${f.severity}`)} ·{" "}
              {t(`review.layer.${f.layer}`)}: {f.message}
            </li>
          ))}
        </ul>
      )}
      {!readOnly && (
        <fieldset className="flex flex-wrap items-center gap-4">
          <legend className="sr-only">
            {t("review.decisionFor", { rule: rule.id })}
          </legend>
          {(["approve", "reject"] as const).map((d) => (
            <label key={d} className="flex items-center gap-2">
              <input
                type="radio"
                name={name}
                value={d}
                checked={decision === d}
                onChange={() => onDecision(d)}
                className="h-5 w-5"
              />
              {t(`review.${d}`)}
            </label>
          ))}
          {decision === "approve" && (
            <span className="flex items-center gap-2">
              <Label htmlFor={`edit-${rule.id}`} className="text-sm">
                {t("review.editValue")}
              </Label>
              <Input
                id={`edit-${rule.id}`}
                className="w-48"
                value={edit ?? formatValue(rule.value)}
                onChange={(e) => onEdit(e.target.value)}
              />
            </span>
          )}
        </fieldset>
      )}
    </li>
  );
}

export function ReviewTaskPage() {
  const { t } = useTranslation();
  const id = Number(useParams().taskId);
  const { data: task, isLoading, error } = useTask(id);
  const action = useTaskAction(id);
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [amount, setAmount] = useState<string | null>(null);
  const [verified, setVerified] = useState(false);
  const [comment, setComment] = useState("");

  const rules = useMemo(
    () => (task ? flattenRules(task.dsl.criteria) : []),
    [task],
  );

  if (isLoading) return <p aria-busy="true">{t("common.loading")}</p>;
  if (error || !task) return <FormError error={error} />;

  const readOnly = task.status !== "open";
  const allDecided = rules.every((r) => decisions[r.rule.id]);
  const amountText =
    amount ??
    (typeof task.dsl.benefit.amount === "number"
      ? String(task.dsl.benefit.amount)
      : "");

  function submit() {
    if (!task) return;
    const body: DecisionBody = {
      decisions,
      // Only send an edit when the reviewer actually changed the text of an approved rule.
      edits: Object.fromEntries(
        rules
          .filter((r) => {
            const text = edits[r.rule.id];
            return (
              decisions[r.rule.id] === "approve" &&
              text !== undefined &&
              text !== formatValue(r.rule.value)
            );
          })
          .map((r) => [
            r.rule.id,
            { value: parseEdit(edits[r.rule.id] ?? "", r.rule.value) },
          ]),
      ),
      benefit_amount: amountText.trim() === "" ? null : Number(amountText),
      benefit_verified: verified,
      comment: comment || null,
    };
    action.mutate({ action: "decide", body });
  }

  const serverFlags =
    action.error && "detail" in action.error
      ? ((action.error as { detail?: { flags?: Flag[] } }).detail?.flags ?? [])
      : [];

  return (
    <div className="space-y-6">
      <Link to="/admin/review" className="underline">
        {t("review.back")}
      </Link>
      <CardTitle pageTitle>{task.scheme_name}</CardTitle>
      <p className="flex flex-wrap gap-2">
        <StatusBadge
          status={
            task.status === "published" ? "ok" : task.errors ? "fail" : "warn"
          }
          label={t(`review.status.${task.status}`)}
        />
        <span>
          {t("review.versionLine", {
            id: task.scheme_id,
            version: task.version,
            confidence: Math.round(task.confidence * 100),
          })}
        </span>
        {task.synthetic && <span>{t("review.syntheticTag")}</span>}
      </p>

      {!task.diff.first_version && (
        <Card>
          <h2 className="mb-2 text-xl font-semibold">
            {t("review.diffTitle")}
          </h2>
          <ul className="list-disc pl-6 text-sm">
            {task.diff.changed.map((c) => (
              <li key={c.field}>
                {t("review.diffChanged", {
                  field: c.field,
                  old: `${c.old.op} ${formatValue(c.old.value)}`,
                  new: `${c.new.op} ${formatValue(c.new.value)}`,
                })}
              </li>
            ))}
            {task.diff.added.map((r) => (
              <li key={`a-${r.rule_id}`}>
                {t("review.diffAdded", {
                  rule: `${r.field} ${r.op} ${formatValue(r.value)}`,
                })}
              </li>
            ))}
            {task.diff.removed.map((r) => (
              <li key={`r-${r.rule_id}`}>
                {t("review.diffRemoved", {
                  rule: `${r.field} ${r.op} ${formatValue(r.value)}`,
                })}
              </li>
            ))}
            {task.diff.changed.length +
              task.diff.added.length +
              task.diff.removed.length ===
              0 && <li>{t("review.diffNone")}</li>}
          </ul>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-4 text-xl font-semibold">
            {t("review.sourceTitle")}
          </h2>
          <PagePreview task={task} />
        </Card>
        <Card>
          <h2 className="mb-4 text-xl font-semibold">
            {t("review.rulesTitle")}
          </h2>
          <ul className="space-y-3">
            {rules.map((item) => (
              <RuleCard
                key={item.rule.id}
                item={item}
                flags={task.validation.flags.filter(
                  (f) => f.rule_id === item.rule.id,
                )}
                confidence={task.validation.rule_confidence[item.rule.id]}
                decision={decisions[item.rule.id]}
                edit={edits[item.rule.id]}
                readOnly={readOnly}
                onDecision={(d) =>
                  setDecisions({ ...decisions, [item.rule.id]: d })
                }
                onEdit={(v) => setEdits({ ...edits, [item.rule.id]: v })}
              />
            ))}
          </ul>
          {task.validation.flags
            .filter((f) => f.rule_id === "scheme")
            .map((f, i) => (
              <p key={i} className="mt-3 text-sm text-warn">
                {t(`review.severity.${f.severity}`)} ·{" "}
                {t(`review.layer.${f.layer}`)}: {f.message}
              </p>
            ))}
          {task.dsl.unmapped_conditions.length > 0 && (
            <div className="mt-4">
              <h3 className="font-semibold">{t("review.unmappedTitle")}</h3>
              <ul className="list-disc pl-6 text-sm">
                {task.dsl.unmapped_conditions.map((u, i) => (
                  <li key={i}>{u.text}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="mt-4 text-sm">
            <h3 className="font-semibold">{t("review.documentsTitle")}</h3>
            <p>
              {task.dsl.required_documents.map((d) => d.type).join(", ") || "-"}
            </p>
          </div>
        </Card>
      </div>

      {!readOnly && (
        <Card className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="benefit">{t("review.benefitAmount")}</Label>
              <Input
                id="benefit"
                inputMode="numeric"
                value={amountText}
                onChange={(e) => setAmount(e.target.value)}
              />
              <p className="text-sm text-muted-foreground">
                {t("review.benefitHint")}
              </p>
            </div>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={verified}
                onChange={(e) => setVerified(e.target.checked)}
                className="h-5 w-5"
              />
              {t("review.benefitVerified")}
            </label>
            <div className="sm:col-span-2">
              <Label htmlFor="comment">{t("review.comment")}</Label>
              <Input
                id="comment"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
            </div>
          </div>
          <div className="flex flex-wrap gap-3">
            <Button onClick={submit} disabled={!allDecided || action.isPending}>
              {t("review.saveDecisions")}
            </Button>
            <Button
              variant="outline"
              onClick={() =>
                action.mutate({
                  action: "reject",
                  body: { comment: comment || null },
                })
              }
            >
              {t("review.rejectTask")}
            </Button>
          </div>
          {!allDecided && <p className="text-sm">{t("review.decideAll")}</p>}
        </Card>
      )}

      {task.status === "approved" && (
        <Card className="space-y-3">
          <p>{t("review.readyToPublish")}</p>
          <Button
            onClick={() => action.mutate({ action: "publish" })}
            disabled={action.isPending}
          >
            {t("review.publish")}
          </Button>
        </Card>
      )}
      <FormError error={action.error} />
      {serverFlags.length > 0 && (
        <ul className="text-sm text-fail">
          {serverFlags.map((f, i) => (
            <li key={i}>
              {f.rule_id}: {t(`review.layer.${f.layer}`)} · {f.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
