/**
 * The GR page a rule came from, with the cited quote highlighted by the backend.
 * Shown in a dialog over the results page (Escape or the button closes it).
 */
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiBlobUrl } from "@/api/client";
import { Button } from "@/components/ui/button";

export function SourcePageDialog({
  docId,
  page,
  quote,
  onClose,
}: {
  docId: string;
  page: number;
  quote: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let current: string | null = null;
    apiBlobUrl(`/api/sources/${encodeURIComponent(docId)}/pages/${page}`)
      .then((u) => {
        current = u;
        setUrl(u);
      })
      .catch(() => setFailed(true));
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      if (current) URL.revokeObjectURL(current);
    };
  }, [docId, page, onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("trace.grPage", { doc: docId, page })}
      className="fixed inset-0 z-50 flex items-start justify-center overflow-auto bg-black/60 p-4"
    >
      <div className="w-full max-w-3xl space-y-3 rounded-lg bg-background p-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-semibold">{t("trace.grPage", { doc: docId, page })}</h2>
          <Button ref={closeRef} variant="outline" onClick={onClose}>
            {t("common.close")}
          </Button>
        </div>
        <blockquote className="border-l-4 border-border pl-2 italic">“{quote}”</blockquote>
        {failed && <p>{t("trace.grNotAvailable")}</p>}
        {!failed && !url && <p aria-busy="true">{t("common.loading")}</p>}
        {url && <img src={url} alt={t("trace.grPage", { doc: docId, page })} className="w-full rounded border border-border" />}
      </div>
    </div>
  );
}
