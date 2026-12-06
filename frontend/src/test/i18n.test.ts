/** Every English key must exist (and be non-empty) in Marathi and Hindi. */
import { describe, expect, it } from "vitest";

import en from "@/i18n/en.json";
import hi from "@/i18n/hi.json";
import mr from "@/i18n/mr.json";

type Tree = { [key: string]: string | Tree };

function flatten(tree: Tree, prefix = ""): Record<string, string> {
  return Object.entries(tree).reduce<Record<string, string>>((acc, [key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return typeof value === "string" ? { ...acc, [path]: value } : { ...acc, ...flatten(value, path) };
  }, {});
}

const enKeys = flatten(en);

describe.each([
  ["mr", flatten(mr)],
  ["hi", flatten(hi)],
])("%s translations", (_lang, translated) => {
  it("has every English key", () => {
    const missing = Object.keys(enKeys).filter((k) => !(k in translated));
    expect(missing).toEqual([]);
  });

  it("has no extra keys", () => {
    const extra = Object.keys(translated).filter((k) => !(k in enKeys));
    expect(extra).toEqual([]);
  });

  it("has no empty values and keeps {{placeholders}}", () => {
    for (const [key, value] of Object.entries(enKeys)) {
      const other = translated[key] ?? "";
      expect(other.trim(), key).not.toBe("");
      const placeholders = value.match(/{{\w+}}/g) ?? [];
      for (const p of placeholders) expect(other, key).toContain(p);
    }
  });
});

it("disclaimer text matches the required wording in English", () => {
  expect(en.disclaimer).toBe("Pre-check only. Final verification by the government authority.");
});
