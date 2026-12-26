import type { ImportPayload } from "../types";
import type { LenientParseResult, ParseWarning } from "./amazon-notebook";
import { BookCollector, parseLooseDatetime } from "./collect";

// 汎用 CSV (1行=1ハイライト) のパーサー。Kindle 以外のストアや手作業の書き写しの受け口。
// 列名は Readwise の CSV 取り込み形式 (Highlight,Title,Author,URL,Note,Location,Date) と
// 日本語見出しの両方を受ける。大文字小文字・前後空白は無視。必須は本文と書名。
// 日付にオフセットが無ければ日本時間として読む (My Clippings と同じ扱い)。

const COLUMNS = {
  text: ["highlight", "text", "ハイライト", "本文"],
  title: ["title", "book title", "タイトル", "書名"],
  author: ["author", "book author", "著者"],
  note: ["note", "メモ"],
  location: ["location", "位置"],
  date: ["date", "highlighted at", "日付"],
} as const;
type Field = keyof typeof COLUMNS;

const JST_OFFSET_HOURS = 9;

// RFC 4180 の CSV を行×セルにする。引用符内のカンマ・改行・"" (エスケープ) に対応。
export function parseCsvRows(input: string): string[][] {
  const text = input.replace(/^﻿/, "");
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === ",") {
      row.push(cell);
      cell = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i += 1;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (quoted) throw new Error("CSV: 閉じていない引用符 (\") があります");
  if (cell !== "" || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  // 空行 (セル1つで空) は行として数えない
  return rows.filter((r) => !(r.length === 1 && r[0].trim() === ""));
}

function mapHeader(header: string[]): Partial<Record<Field, number>> {
  const map: Partial<Record<Field, number>> = {};
  header.forEach((name, i) => {
    const n = name.trim().toLowerCase();
    for (const [field, names] of Object.entries(COLUMNS) as [Field, readonly string[]][]) {
      if (map[field] === undefined && names.includes(n)) map[field] = i;
    }
  });
  return map;
}

export function parseHighlightsCsvLenient(
  text: string,
  exportedAt: string,
): LenientParseResult & { dedupRemoved: number; warnings: ParseWarning[] } {
  const [header, ...rows] = parseCsvRows(text);
  const col = header ? mapHeader(header) : {};
  if (col.text === undefined || col.title === undefined) {
    throw new Error(
      `CSV: 1行目に本文と書名の列が必要です (本文: ${COLUMNS.text.join(" / ")}、書名: ${COLUMNS.title.join(" / ")}。例: Highlight,Title,Author,Note,Location,Date)`,
    );
  }

  const collector = new BookCollector();
  const get = (r: string[], f: Field) => (col[f] === undefined ? undefined : r[col[f]!]);
  rows.forEach((r, i) => {
    const index = i + 2; // 見出し行を1行目とした CSV 上の行番号
    const rawDate = get(r, "date")?.trim();
    let highlightedAt: string | undefined;
    if (rawDate) {
      highlightedAt = parseLooseDatetime(rawDate, JST_OFFSET_HOURS);
      if (!highlightedAt) {
        collector.warn(index, get(r, "title"), `日付を読めません: "${rawDate}" (日付なしで取り込み)`);
      }
    }
    collector.add({
      index,
      title: get(r, "title"),
      author: get(r, "author"),
      text: get(r, "text"),
      note: get(r, "note"),
      location: get(r, "location"),
      highlighted_at: highlightedAt,
    });
  });

  const payload: ImportPayload = {
    source: "csv",
    exported_at: exportedAt,
    books: collector.result(),
  };
  return {
    payload,
    skipped: collector.skipped,
    warnings: collector.warnings,
    dedupRemoved: collector.dedupRemoved,
  };
}
