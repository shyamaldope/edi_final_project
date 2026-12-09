/**
 * The application sheet on screen (journey v2, Step 7): every field of the scheme's
 * form with the student's confirmed value, where it came from, and a copy button.
 *
 * - "Fields named on the scheme's official page": form-map fields with a source.
 * - "You enter this on the portal": fields whose place on the live form is unknown.
 *   They are never auto-filled; the student copies the value and types it.
 * - "Only you enter these": the full Aadhaar number, bank account, OTP... which the
 *   app never stores, plus details it does not collect (mobile, IFSC).
 * The same content is downloadable as a PDF (English or Marathi) and as a ZIP pack.
 */
import { Check, Copy, Download, FileArchive } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import type { ApplicationField, Workspace } from "@/features/applications/api";
import { fieldLabel, valueText } from "@/features/applications/sheetText";
import { download } from "@/features/results/api";

function CopyButton({ text, label }: { text: string; label: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <Button
      type="button"
      variant="outline"
      className="h-8 px-2 text-xs"
      aria-label={label}
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
    >
      {copied ? <Check aria-hidden="true" className="h-3.5 w-3.5" /> : <Copy aria-hidden="true" className="h-3.5 w-3.5" />}
      {copied ? t("apply.sheet.copied") : t("apply.sheet.copy")}
    </Button>
  );
}

function Row({ f, showBasis }: { f: ApplicationField; showBasis: boolean }) {
  const { t } = useTranslation();
  const label = fieldLabel(t, f);
  const text = valueText(t, f);
  const where = f.value_status
    ? t(`valueStatus.${f.value_status}`) +
      (f.document_type ? ` (${t(`docTypes.${f.document_type}`, { defaultValue: f.document_type })})` : "")
    : "";
  return (
    <li
      data-testid={`sheet-${f.form_key ?? f.field}`}
      className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 last:border-0"
    >
      <div className="min-w-0">
        <p className="text-sm font-medium">{label}</p>
        {text ? (
          <p className="font-semibold">{text}</p>
        ) : (
          <p className="text-sm italic text-warn">{t("apply.sheet.missing")}</p>
        )}
        {where && <p className="text-xs text-muted-foreground">{where}</p>}
        {showBasis && f.basis && (
          <p className="text-xs text-muted-foreground">
            {t("apply.sheet.basis")}: {f.basis}
          </p>
        )}
      </div>
      {text && <CopyButton text={text} label={t("apply.sheet.copyLabel", { field: label })} />}
    </li>
  );
}

export function ApplicationSheet({ w }: { w: Workspace }) {
  const { t } = useTranslation();
  const sections = w.sections ?? [];
  const all = sections.flatMap((s) => s.fields);
  const official = all.filter((f) => f.on_portal === false);
  const base = `/api/applications/${encodeURIComponent(w.scheme_id)}`;
  return (
    <div className="space-y-5" data-testid="application-sheet">
      <p className="text-sm text-muted-foreground">{t("apply.sheet.intro")}</p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={() => void download(`${base}/sheet.pdf?lang=en`, `application-sheet-${w.scheme_id}-en.pdf`)}>
          <Download aria-hidden="true" className="h-4 w-4" />
          {t("apply.sheet.downloadPdf")}
        </Button>
        <Button type="button" variant="outline" onClick={() => void download(`${base}/sheet.pdf?lang=mr`, `application-sheet-${w.scheme_id}-mr.pdf`)}>
          <Download aria-hidden="true" className="h-4 w-4" />
          {t("apply.sheet.downloadPdfMr")}
        </Button>
        <Button type="button" variant="outline" onClick={() => void download(`${base}/pack.zip`, `application-pack-${w.scheme_id}.zip`)}>
          <FileArchive aria-hidden="true" className="h-4 w-4" />
          {t("apply.sheet.downloadPack")}
        </Button>
      </div>
      {(w.form_maps ?? []).length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t("apply.sheet.maps")}:{" "}
          {(w.form_maps ?? [])
            .map((m) => t(`apply.sheet.mapNames.${m}`, { defaultValue: t("apply.sheet.mapNames.researched") }))
            .join(", ")}
        </p>
      )}

      {official.length > 0 && (
        <section data-testid="sheet-official">
          <h3 className="font-semibold">{t("apply.sheet.official")}</h3>
          <p className="mb-1 text-xs text-muted-foreground">{t("apply.sheet.officialHint")}</p>
          <ul>
            {official.map((f) => (
              <Row key={f.form_key ?? f.field} f={f} showBasis />
            ))}
          </ul>
        </section>
      )}

      <section data-testid="sheet-on-portal">
        <h3 className="font-semibold">{t("apply.sheet.onPortal")}</h3>
        <p className="mb-1 text-xs text-muted-foreground">{t("apply.sheet.onPortalHint")}</p>
        {sections.map((s) => {
          const rows = s.fields.filter((f) => f.on_portal !== false);
          if (rows.length === 0) return null;
          return (
            <div key={s.key} className="mt-2">
              <h4 className="text-sm font-semibold text-muted-foreground">
                {t(`apply.sections.${s.key}`, { defaultValue: s.key })}
              </h4>
              <ul>
                {rows.map((f) => (
                  <Row key={f.form_key ?? f.field} f={f} showBasis={false} />
                ))}
              </ul>
            </div>
          );
        })}
      </section>

      {(w.portal_only ?? []).length > 0 && (
        <section data-testid="sheet-only-you">
          <h3 className="font-semibold">{t("apply.sheet.onlyYou")}</h3>
          <p className="mb-1 text-xs text-muted-foreground">{t("apply.sheet.onlyYouHint")}</p>
          <ul className="list-disc pl-5 text-sm">
            {(w.portal_only ?? []).map((p) => (
              <li key={p.form_key}>
                {t(`formKeys.${p.form_key}`, { defaultValue: p.form_key })}
                {!p.sensitive && (
                  <span className="text-xs text-muted-foreground"> ({t("apply.sheet.notCollected")})</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
