import { createHash } from "node:crypto";
import type { ImportedBook, ImportedHighlight } from "../import/types";
import { extractLocationNumber } from "../import/parsers/my-clippings";

// Obsidian vault 内の読書ノートへ Kindle ハイライトを冪等マージするコア。
// 手書き部分は一切変更せず、マーカーで囲った管理セクションのみを触る。

export const SECTION_START = "<!-- kindle-highlights:start -->";
export const SECTION_END = "<!-- kindle-highlights:end -->";
export const SECTION_HEADING = "## Kindleハイライト";

// 既存 vault の命名規約 (ColorNote 移行分) に合わせる: 【本】<タイトル>.md
export const NOTE_PREFIX = "【本】";

const MAX_FILENAME_TITLE = 120;

// Windows で使えない文字を除去し、末尾のドット/空白 (Windows 禁止) も落とす
export function bookNoteFileName(title: string): string {
  let name = title
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/[\u0000-\u001f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (name.length > MAX_FILENAME_TITLE) {
    name = name.slice(0, MAX_FILENAME_TITLE).trim();
  }
  name = name.replace(/[.\s]+$/, "");
  // 病的ケース (全部禁止文字だった等) のフォールバック
  if (name.length === 0) {
    name = "無題";
  }
  return `${NOTE_PREFIX}${name}.md`;
}

// dedup キー: 本文の空白ゆれを吸収した sha256 先頭10桁。
// location は含めない (同一文の location ずれで重複追記しないため)。
export function highlightHash(text: string): string {
  const normalized = text.replace(/[\s　]+/g, " ").trim();
  return createHash("sha256").update(normalized, "utf8").digest("hex").slice(0, 10);
}

// highlighted_at (UTC ISO) → JST の日付 YYYY-MM-DD。ロケール非依存。
function formatDateJst(iso: string | undefined): string | undefined {
  if (!iso) return undefined;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return undefined;
  return new Date(t + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

// 1ハイライトを Markdown ブロックにする。
// > 引用行 (複数行対応)
//
// 位置No. 295-296 ・ 2023-09-04 <!-- kh:xxxxxxxxxx -->
export function renderHighlight(h: ImportedHighlight): string {
  const quote = h.text
    .split(/\r?\n/)
    .map((line) => (line.length > 0 ? `> ${line}` : ">"))
    .join("\n");

  const metaParts: string[] = [];
  if (h.location) metaParts.push(h.location);
  const date = formatDateJst(h.highlighted_at);
  if (date) metaParts.push(date);
  const metaText = metaParts.join(" ・ ");
  const marker = `<!-- kh:${highlightHash(h.text)} -->`;
  const metaLine = metaText.length > 0 ? `${metaText} ${marker}` : marker;

  const lines = [quote, "", metaLine];
  if (h.note) {
    lines.push(`メモ: ${h.note}`);
  }
  return lines.join("\n");
}

// 位置No. → highlighted_at → 入力順 で安定ソート
function sortHighlights(highlights: ImportedHighlight[]): ImportedHighlight[] {
  return highlights
    .map((h, i) => ({ h, i }))
    .sort((a, b) => {
      const la = extractLocationNumber(a.h.location);
      const lb = extractLocationNumber(b.h.location);
      if (la !== undefined && lb !== undefined && la !== lb) return la - lb;
      if (la !== undefined && lb === undefined) return -1;
      if (la === undefined && lb !== undefined) return 1;
      const ta = a.h.highlighted_at ?? "";
      const tb = b.h.highlighted_at ?? "";
      if (ta !== tb) return ta < tb ? -1 : 1;
      return a.i - b.i;
    })
    .map((x) => x.h);
}

export type MergeResult = {
  content: string;
  added: number;
  skippedExisting: number;
};

// frontmatter の source (ダッシュボードの取り込み元集計が読む)
export type NoteSource = "kindle" | "kobo" | "csv";

// 見出しは取り込み元ごと。マーカー (SECTION_START/END) は共通なので既存ノートの追記位置は変わらない
const SECTION_HEADINGS: Record<NoteSource, string> = {
  kindle: SECTION_HEADING,
  kobo: "## Koboハイライト",
  csv: "## ハイライト",
};

function buildSection(entries: string[], source: NoteSource): string {
  return [SECTION_START, SECTION_HEADINGS[source], "", entries.join("\n\n"), SECTION_END].join(
    "\n",
  );
}

function buildNewNote(book: ImportedBook, entries: string[], source: NoteSource): string {
  const front = ["---"];
  if (book.author) front.push(`author: ${book.author}`);
  front.push(`source: ${source}`, "---");
  return `${front.join("\n")}\n\n# ${book.title}\n\n${buildSection(entries, source)}\n`;
}

// 既存ノート (null = 新規) に book のハイライトを冪等マージする。
// - 既存本文はバイト単位で温存 (管理セクションへの挿入のみ)
// - dedup は kh:<hash> マーカーのファイル全体走査 (手書き転記済みでも kh が無ければ追記される
//   保守的設計。本文改変よりも重複の方が安全に人間が解消できるため)
export function mergeBookIntoNote(
  existing: string | null,
  book: ImportedBook,
  source: NoteSource = "kindle",
): MergeResult {
  const sorted = sortHighlights(book.highlights);

  if (existing === null) {
    const fresh = sorted.filter(
      (h, i, arr) =>
        arr.findIndex((x) => highlightHash(x.text) === highlightHash(h.text)) === i,
    );
    if (fresh.length === 0) {
      return { content: "", added: 0, skippedExisting: 0 };
    }
    return {
      content: buildNewNote(book, fresh.map(renderHighlight), source),
      added: fresh.length,
      skippedExisting: sorted.length - fresh.length,
    };
  }

  const seenInFile = new Set<string>();
  for (const m of existing.matchAll(/<!-- kh:([0-9a-f]{10}) -->/g)) {
    seenInFile.add(m[1]);
  }

  const newEntries: string[] = [];
  let skippedExisting = 0;
  for (const h of sorted) {
    const key = highlightHash(h.text);
    if (seenInFile.has(key)) {
      skippedExisting += 1;
      continue;
    }
    seenInFile.add(key);
    newEntries.push(renderHighlight(h));
  }

  if (newEntries.length === 0) {
    return { content: existing, added: 0, skippedExisting };
  }

  const endIdx = existing.indexOf(SECTION_END);
  let content: string;
  if (endIdx >= 0) {
    // 管理セクションあり → end マーカー直前に追記
    const before = existing.slice(0, endIdx).replace(/\n*$/, "\n\n");
    const after = existing.slice(endIdx);
    content = `${before}${newEntries.join("\n\n")}\n${after}`;
  } else {
    // 手書きノートのみ → 末尾に管理セクションごと追記 (既存本文は無改変)
    const base = existing.replace(/\n*$/, "\n");
    content = `${base}\n${buildSection(newEntries, source)}\n`;
  }

  return { content, added: newEntries.length, skippedExisting };
}
