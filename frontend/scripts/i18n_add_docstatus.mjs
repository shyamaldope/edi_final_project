// Adds apply.docStatus labels (engine document check statuses) in en/mr/hi.
import fs from "node:fs";
const add = {
  en: { ok: "Ready", warning: "Check the note", missing: "Not uploaded", invalid: "Problem found", not_provided: "Not uploaded" },
  mr: { ok: "तयार", warning: "टीप तपासा", missing: "अपलोड केलेले नाही", invalid: "अडचण आढळली", not_provided: "अपलोड केलेले नाही" },
  hi: { ok: "तैयार", warning: "टिप्पणी देखें", missing: "अपलोड नहीं", invalid: "समस्या मिली", not_provided: "अपलोड नहीं" },
};
for (const lang of ["en", "mr", "hi"]) {
  const path = new URL(`../src/i18n/${lang}.json`, import.meta.url);
  const data = JSON.parse(fs.readFileSync(path, "utf8"));
  data.apply.docStatus = { ...add[lang], ...(data.apply.docStatus ?? {}) };
  fs.writeFileSync(path, JSON.stringify(data, null, 2) + "\n", "utf8");
}
