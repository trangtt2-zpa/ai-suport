const SUITE_OPTION = /^--suite=(.*)$/i;

/**
 * Đọc `--suite="CXM & CSToolv4 > Thu hồi"` thành ["CXM & CSToolv4", "Thu hồi"].
 * Dùng `>` làm dấu phân cách vì tên suite có thể chứa "/" (vd "ZPA/ZPI").
 * Trả về mảng rỗng nếu không truyền --suite.
 */
export function parseSuitePath(args: string[]): string[] {
  const raw = args.find((argument) => /^--suite(?:=|$)/i.test(argument));
  if (raw === undefined) return [];
  const value = raw.match(SUITE_OPTION)?.[1]?.trim();
  if (!value) {
    throw new Error('Missing suite path. Example: --suite="CXM & CSToolv4 > Thu hồi"');
  }
  const parts = value.split(">").map((part) => part.trim());
  if (parts.some((part) => part === "")) {
    throw new Error(`Invalid suite path "${value}": empty segment.`);
  }
  return parts;
}
