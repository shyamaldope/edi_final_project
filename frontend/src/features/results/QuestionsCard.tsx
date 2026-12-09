/**
 * Values some scheme needs that none of the documents shows. The student may type
 * them; typed values have LOW trust (SPEC F4) and are labelled so. The server
 * checks every value against the field registry.
 */
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/FormError";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

import { type Question, useSaveAnswers } from "./api";

function toValue(q: Question, raw: string): unknown {
  if (raw === "") return null;
  if (q.type === "integer") return Number.parseInt(raw, 10);
  if (q.type === "number") return Number(raw);
  if (q.type === "boolean") return raw === "true";
  return raw;
}

export function QuestionsCard({ questions, answers }: { questions: Question[]; answers: Record<string, unknown> }) {
  const { t } = useTranslation();
  const save = useSaveAnswers();
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(answers).map(([k, v]) => [k, v === null || v === undefined ? "" : String(v)])),
  );
  const fields = [...new Set([...questions.map((q) => q.field), ...Object.keys(answers)])];
  if (fields.length === 0) return null;
  const byField = Object.fromEntries(questions.map((q) => [q.field, q]));

  return (
    <Card className="space-y-3">
      <CardTitle>{t("questions.title")}</CardTitle>
      <p className="text-muted-foreground">{t("questions.intro")}</p>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          const body: Record<string, unknown> = {};
          for (const field of fields) {
            const q = byField[field] ?? { field, type: "string", values: null, unit: null };
            body[field] = toValue(q, draft[field] ?? "");
          }
          save.mutate({ answers: body });
        }}
      >
        {fields.map((field) => {
          const q = byField[field];
          const id = `q-${field}`;
          return (
            <div key={field} className="max-w-sm">
              <label htmlFor={id} className="text-sm">
                {t(`fields.${field}`, field)}
              </label>
              {q?.type === "enum" || q?.type === "boolean" ? (
                <select
                  id={id}
                  className="mt-1 block min-h-11 w-full rounded-md border border-border bg-background px-3"
                  value={draft[field] ?? ""}
                  onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                >
                  <option value="">{t("questions.notAnswered")}</option>
                  {(q.type === "boolean" ? ["true", "false"] : (q.values ?? [])).map((v) => (
                    <option key={v} value={v}>
                      {q.type === "boolean" ? t(v === "true" ? "common.yes" : "common.no") : t(`values.${field}.${v}`, v)}
                    </option>
                  ))}
                </select>
              ) : (
                <Input
                  id={id}
                  type={q?.type === "integer" || q?.type === "number" ? "number" : "text"}
                  value={draft[field] ?? ""}
                  onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                />
              )}
            </div>
          );
        })}
        <p className="text-sm text-muted-foreground">{t("questions.lowTrust")}</p>
        <FormError error={save.error} />
        <Button type="submit" disabled={save.isPending}>
          {t("questions.save")}
        </Button>
      </form>
    </Card>
  );
}
