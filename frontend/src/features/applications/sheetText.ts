/** How a form field is named and its value written on the application sheet. */
import type { ApplicationField } from "@/features/applications/api";

type T = (k: string, o?: Record<string, unknown>) => string;

/** The label of a form field: the form's own name, else the profile field's name. */
export function fieldLabel(t: T, f: ApplicationField) {
  return t(`formKeys.${f.form_key ?? ""}`, { defaultValue: t(`fields.${f.field}`, { defaultValue: f.field }) });
}

/** The value as the student should type it (yes/no and choices translated). */
export function valueText(t: T, f: ApplicationField): string {
  if (f.value === null || f.value === undefined || f.value === "") return "";
  if (typeof f.value === "boolean") return t(f.value ? "common.yes" : "common.no");
  return t(`values.${f.field}.${String(f.value)}`, { defaultValue: String(f.value) });
}
