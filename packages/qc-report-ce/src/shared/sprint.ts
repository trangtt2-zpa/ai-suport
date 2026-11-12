export function normalizeSprint(
  input: string,
  year = new Date().getFullYear(),
): string {
  const value = input.trim().toUpperCase();

  let match = value.match(/^(\d{1,2})\.?([A-Z])$/);
  if (match) {
    return `${year}.${match[1].padStart(2, "0")}.${match[2]}`;
  }

  match = value.match(/^(\d{4})\.(\d{1,2})\.([A-Z])$/);
  if (match) {
    return `${match[1]}.${match[2].padStart(2, "0")}.${match[3]}`;
  }

  match = value.match(/(?:SPRINT\s+)?(\d{2})\.(\d{1,2})\.([A-Z])/);
  if (match) {
    return `20${match[1]}.${match[2].padStart(2, "0")}.${match[3]}`;
  }

  throw new Error(
    `Could not derive a sprint from "${input}". Use a value such as 8B, 08.B, or 2026.08.B.`,
  );
}

export function deriveSprint(value: unknown): string {
  const entries = Array.isArray(value) ? value : [value];
  const active = entries.find((entry) => /state=ACTIVE/i.test(String(entry)));
  return normalizeSprint(String(active ?? entries.at(-1) ?? ""));
}
