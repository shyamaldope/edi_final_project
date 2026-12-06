import type { TFunction } from "i18next";

import type { RoadmapItem } from "./api";

/** Put the document / field name into a guide text ("Get your {document}"). */
export function fill(text: string, item: RoadmapItem, t: TFunction): string {
  return text
    .replaceAll("{document}", item.document_type ? t(`docTypes.${item.document_type}`) : "")
    .replaceAll("{field}", item.field ? t(`fields.${item.field}`, item.field) : "");
}
