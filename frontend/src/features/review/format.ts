/** Small helpers to show rule values and read the reviewer's edits back. */

export function formatValue(value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join(", ");
  return String(value);
}

/** Turn the text in an edit box back into the rule's value type. */
export function parseEdit(text: string, original: unknown): unknown {
  if (Array.isArray(original)) {
    const parts = text
      .split(",")
      .map((p) => p.trim())
      .filter(Boolean);
    return parts.map((p) => (typeof original[0] === "number" ? Number(p) : p));
  }
  if (typeof original === "number") return Number(text);
  if (typeof original === "boolean") return text.trim().toLowerCase() === "true";
  return text.trim();
}
