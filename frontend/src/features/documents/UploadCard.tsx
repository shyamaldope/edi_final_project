/**
 * Add a document: choose a file, or take a photo with the phone camera
 * (`capture="environment"` opens the back camera on mobile browsers).
 * A quick blur/darkness check runs in the browser first; the server decides.
 */
import { Camera, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { useUploadDocument } from "./api";
import { documentErrorCode, qualityIssues } from "./format";
import { type ClientQuality, checkImageFile } from "./imageCheck";

const MAX_MB = 5;

export function UploadCard() {
  const { t } = useTranslation();
  const upload = useUploadDocument();
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState<{ file: File; source: "upload" | "camera" } | null>(null);
  const [warning, setWarning] = useState<ClientQuality | null>(null);
  const [tooLarge, setTooLarge] = useState(false);

  function send(file: File, source: "upload" | "camera") {
    setPending(null);
    setWarning(null);
    upload.mutate({ file, source });
  }

  async function onPick(file: File | undefined, source: "upload" | "camera") {
    upload.reset();
    setTooLarge(false);
    if (!file) return;
    if (file.size > MAX_MB * 1024 * 1024) {
      setTooLarge(true);
      return;
    }
    const check = await checkImageFile(file);
    if (check && check.issues.length > 0) {
      // Ask before sending a photo that will probably be refused.
      setPending({ file, source });
      setWarning(check);
      return;
    }
    send(file, source);
  }

  const errorCode = upload.error ? documentErrorCode(upload.error) : null;
  const issues = qualityIssues(upload.error);

  return (
    <Card>
      <h2 className="mb-2 text-xl font-semibold">{t("documents.add")}</h2>
      <p className="mb-4 text-muted-foreground">{t("documents.addHelp")}</p>
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => fileInput.current?.click()} disabled={upload.isPending}>
          <Upload aria-hidden="true" className="h-5 w-5" />
          {t("documents.chooseFile")}
        </Button>
        <Button variant="outline" onClick={() => cameraInput.current?.click()} disabled={upload.isPending}>
          <Camera aria-hidden="true" className="h-5 w-5" />
          {t("documents.takePhoto")}
        </Button>
        <input
          ref={fileInput}
          type="file"
          accept="image/jpeg,image/png,application/pdf"
          className="sr-only"
          aria-label={t("documents.chooseFile")}
          data-testid="file-input"
          onChange={(e) => {
            void onPick(e.target.files?.[0], "upload");
            e.target.value = "";
          }}
        />
        <input
          ref={cameraInput}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          aria-label={t("documents.takePhoto")}
          onChange={(e) => {
            void onPick(e.target.files?.[0], "camera");
            e.target.value = "";
          }}
        />
      </div>

      {upload.isPending && (
        <p aria-busy="true" className="mt-4">
          {t("documents.reading")}
        </p>
      )}
      {tooLarge && (
        <div className="mt-4" role="alert">
          <StatusBadge status="fail" label={t("documents.errors.too_large")} />
        </div>
      )}
      {warning && pending && (
        <div className="mt-4 space-y-2 rounded-md border border-warn bg-warn-soft p-3" role="alert">
          {warning.issues.map((code) => (
            <p key={code}>{t(`quality.${code}`)}</p>
          ))}
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => send(pending.file, pending.source)}>
              {t("documents.sendAnyway")}
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setPending(null);
                setWarning(null);
              }}
            >
              {t("documents.retake")}
            </Button>
          </div>
        </div>
      )}
      {errorCode && (
        <div className="mt-4 space-y-1 rounded-md bg-fail-soft p-3 text-fail" role="alert">
          <p className="font-medium">{t(`documents.errors.${errorCode}`, t("errors.generic"))}</p>
          {issues
            .filter((i) => i.severity === "fail")
            .map((i) => (
              <p key={i.code}>{t(`quality.${i.code}`)}</p>
            ))}
        </div>
      )}
    </Card>
  );
}
