import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { parseKoboBookmarks, type KoboBookmarkRow } from "@/lib/import/parsers/kobo";
import { readKoboBookmarks } from "@/lib/import/kobo-db";
import { ImportPayloadSchema } from "@/lib/import/types";

const EXPORTED_AT = "2026-10-21T00:00:00.000Z";

function row(over: Partial<KoboBookmarkRow>): KoboBookmarkRow {
  return {
    title: "本A",
    author: "著者A",
    text: "本文",
    annotation: null,
    date_created: "2024-03-01T12:00:00.000",
    type: "highlight",
    ...over,
  };
}

describe("parseKoboBookmarks", () => {
  it("本ごとにまとめ、メモ付きハイライトは note に入れる", () => {
    const r = parseKoboBookmarks(
      [
        row({ text: "  前後に空白\n" }),
        row({ type: "note", text: "メモした文", annotation: "考えたこと" }),
        row({ title: "本B", author: null, text: "B の文" }),
      ],
      EXPORTED_AT,
    );
    expect(r.payload.source).toBe("kobo");
    expect(() => ImportPayloadSchema.parse(r.payload)).not.toThrow();
    expect(r.payload.books.map((b) => [b.title, b.author])).toEqual([
      ["本A", "著者A"],
      ["本B", undefined],
    ]);
    expect(r.payload.books[0].highlights).toEqual([
      { text: "前後に空白", highlighted_at: "2024-03-01T12:00:00.000Z" },
      { text: "メモした文", note: "考えたこと", highlighted_at: "2024-03-01T12:00:00.000Z" },
    ]);
  });

  it("しおり (dogear) と本文なし・書名なしは skipped", () => {
    const r = parseKoboBookmarks(
      [row({ type: "dogear", text: null }), row({ text: "  " }), row({ title: null })],
      EXPORTED_AT,
    );
    expect(r.skipped.map((s) => s.reason)).toEqual(["bookmark", "empty", "no title"]);
    expect(r.payload.books).toEqual([]);
  });

  it("読めない日付は warning にして本文は残す", () => {
    const r = parseKoboBookmarks([row({ date_created: "not-a-date" })], EXPORTED_AT);
    expect(r.warnings).toHaveLength(1);
    expect(r.payload.books[0].highlights[0]).toEqual({ text: "本文" });
  });
});

// ---- 実ファイル: Kobo の KoboReader.sqlite と同じ列だけ持つ DB を作って読む ----

type Db = { exec(sql: string): void; close(): void };
const { DatabaseSync } = createRequire(__filename)("node:sqlite") as {
  DatabaseSync: new (p: string) => Db;
};

let dir: string;
beforeEach(() => {
  dir = mkdtempSync(path.join(tmpdir(), "kobo-"));
});
afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

function makeKoboDb(p: string): void {
  const db = new DatabaseSync(p);
  db.exec(`
    CREATE TABLE content (ContentID TEXT, ContentType TEXT, Title TEXT, Attribution TEXT);
    CREATE TABLE Bookmark (BookmarkID TEXT, VolumeID TEXT, ContentID TEXT, Text TEXT,
      Annotation TEXT, DateCreated TEXT, Type TEXT);
    INSERT INTO content VALUES ('vol1', '6', '架空の勇気の本', '試験 太郎');
    INSERT INTO content VALUES ('vol1!ch1', '9', '第一夜', NULL);
    -- 同じ ContentID で本以外の種別の行があっても二重に数えない (ContentType 条件の確認用)
    INSERT INTO content VALUES ('vol1', '899', '別種の行', NULL);
    INSERT INTO Bookmark VALUES ('b2', 'vol1', 'vol1!ch1', '二番目', NULL, '2024-03-02T00:00:00.000', 'highlight');
    INSERT INTO Bookmark VALUES ('b1', 'vol1', 'vol1!ch1', '一番目', 'メモ', '2024-03-01T00:00:00.000', 'note');
    INSERT INTO Bookmark VALUES ('b3', 'gone', 'gone!ch', '本が端末から消えた', NULL, '2024-03-03T00:00:00.000', 'highlight');
  `);
  db.close();
}

describe("readKoboBookmarks", () => {
  it("本 (ContentType=6) に紐づく行だけを作成日順に返し、DB を書き換えない", () => {
    const p = path.join(dir, "KoboReader.sqlite");
    makeKoboDb(p);
    const before = readFileSync(p);
    const rows = readKoboBookmarks(p);
    expect(rows.map((r) => [r.title, r.author, r.text, r.annotation, r.type])).toEqual([
      ["架空の勇気の本", "試験 太郎", "一番目", "メモ", "note"],
      ["架空の勇気の本", "試験 太郎", "二番目", null, "highlight"],
    ]);
    expect(readFileSync(p).equals(before)).toBe(true);
  });

  it("Kobo の DB でなければ分かる言葉で Error", () => {
    const p = path.join(dir, "other.sqlite");
    const db = new DatabaseSync(p);
    db.exec("CREATE TABLE t (a)");
    db.close();
    expect(() => readKoboBookmarks(p)).toThrow(/KoboReader\.sqlite/);
  });

  it("SQLite ですらないファイルも同じ分かる言葉で Error", () => {
    const p = path.join(dir, "broken.sqlite");
    writeFileSync(p, "not a database at all, just text");
    expect(() => readKoboBookmarks(p)).toThrow(/KoboReader\.sqlite/);
  });
});
