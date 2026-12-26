import {
  ImportedHighlightSchema,
  type ImportedBook,
  type ImportedHighlight,
} from "../types";
import type { ParseWarning } from "./amazon-notebook";

// 1行=1ハイライトの形式 (CSV / Kobo) を本ごとに束ねる共通部分。
// my-clippings.ts の parseCore と同じ規則: 書名+著者で1冊、同じ本の本文完全一致は1件に統合、
// types.ts の上限超過は切り詰めて warning。

const MAX_TEXT = 10_000;
const MAX_TITLE = 500;
const MAX_AUTHOR = 200;
const MAX_LOCATION = 100;
const MAX_NOTE = 2_000;
const MAX_HIGHLIGHTS = 10_000;

export type RowInput = {
  index: number;
  title?: string;
  author?: string;
  text?: string;
  note?: string;
  location?: string;
  highlighted_at?: string;
};

function clean(s: string | undefined): string | undefined {
  const t = s?.replace(/^[\s　﻿]+|[\s　﻿]+$/g, "");
  return t ? t : undefined;
}

export class BookCollector {
  readonly skipped: ParseWarning[] = [];
  readonly warnings: ParseWarning[] = [];
  dedupRemoved = 0;
  private readonly books = new Map<string, { book: ImportedBook; seen: Set<string> }>();

  skip(index: number, title: string | undefined, reason: string): void {
    this.skipped.push({ bookIndex: index, title, reason });
  }

  warn(index: number, title: string | undefined, reason: string): void {
    this.warnings.push({ bookIndex: index, title, reason });
  }

  private cap(value: string | undefined, max: number, label: string, row: RowInput, title?: string) {
    if (value === undefined || value.length <= max) return value;
    this.warn(row.index, title, `${label} exceeds max ${max} (${value.length}); truncated`);
    return value.slice(0, max);
  }

  add(row: RowInput): void {
    const text = this.cap(clean(row.text), MAX_TEXT, "text", row, clean(row.title));
    const title = this.cap(clean(row.title), MAX_TITLE, "title", row, clean(row.title));
    if (!text) return this.skip(row.index, title, "empty");
    if (!title) return this.skip(row.index, undefined, "no title");
    const author = this.cap(clean(row.author), MAX_AUTHOR, "author", row, title);

    const key = `${title.replace(/[\s　]+/g, " ")} ${author?.replace(/[\s　]+/g, " ") ?? ""}`;
    let entry = this.books.get(key);
    if (!entry) {
      const book: ImportedBook = { title, highlights: [] };
      if (author) book.author = author;
      entry = { book, seen: new Set() };
      this.books.set(key, entry);
    }
    if (entry.seen.has(text)) {
      this.dedupRemoved += 1;
      return;
    }
    entry.seen.add(text);
    if (entry.book.highlights.length >= MAX_HIGHLIGHTS) {
      return this.warn(row.index, title, `highlights exceed max ${MAX_HIGHLIGHTS}; extra dropped`);
    }

    const h: ImportedHighlight = { text };
    const note = this.cap(clean(row.note), MAX_NOTE, "note", row, title);
    // 位置はノートのメタ行 (1行) に入るので改行を潰す (CSV の引用セルは改行を持てる)
    const location = this.cap(
      clean(row.location?.replace(/\s+/g, " ")),
      MAX_LOCATION,
      "location",
      row,
      title,
    );
    if (note) h.note = note;
    if (location) h.location = location;
    if (row.highlighted_at) h.highlighted_at = row.highlighted_at;

    const checked = ImportedHighlightSchema.safeParse(h);
    if (!checked.success) {
      return this.skip(
        row.index,
        title,
        checked.error.issues.map((i) => `${i.path.join(".")}: ${i.message}`).join("; "),
      );
    }
    entry.book.highlights.push(checked.data);
  }

  result(): ImportedBook[] {
    return [...this.books.values()].map((e) => e.book).filter((b) => b.highlights.length > 0);
  }
}

// 日時文字列 → UTC ISO (Z 終端)。オフセット (Z / +09:00) があればそれに従い、
// 無ければ assumeOffsetHours の時刻として解釈する。日付だけなら 00:00。読めなければ undefined。
// 受ける形: 2024-01-02 / 2024/1/2 / 2024-01-02 03:04[:05[.678]] / 2024-01-02T03:04:05Z
export function parseLooseDatetime(raw: string, assumeOffsetHours: number): string | undefined {
  const m = raw
    .trim()
    .match(
      /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3})\d*)?)?)?\s*(Z|[+-]\d{2}:?\d{2})?$/i,
    );
  if (!m) return undefined;
  const [, y, mo, d, h = "0", mi = "0", s = "0", ms = "0", tz] = m;
  const nums = [y, mo, d, h, mi, s].map(Number);
  const [year, month, day, hour, minute, second] = nums;
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 59) {
    return undefined;
  }
  let offsetMin = assumeOffsetHours * 60;
  if (tz) {
    if (tz.toUpperCase() === "Z") offsetMin = 0;
    else {
      const sign = tz.startsWith("-") ? -1 : 1;
      const digits = tz.slice(1).replace(":", "");
      offsetMin = sign * (Number(digits.slice(0, 2)) * 60 + Number(digits.slice(2)));
    }
  }
  const epoch =
    Date.UTC(year, month - 1, day, hour, minute, second, Number(ms.padEnd(3, "0"))) -
    offsetMin * 60_000;
  const date = new Date(epoch);
  // 2月30日のような繰り上がりを弾く (現地時刻で組み立て直して一致するか)
  const local = new Date(epoch + offsetMin * 60_000);
  if (local.getUTCMonth() !== month - 1 || local.getUTCDate() !== day) return undefined;
  return date.toISOString();
}
