import { describe, it, expect } from "vitest";
import { parseCsvRows, parseHighlightsCsvLenient } from "@/lib/import/parsers/csv";
import { ImportPayloadSchema } from "@/lib/import/types";

const EXPORTED_AT = "2026-10-21T00:00:00.000Z";

describe("parseCsvRows", () => {
  it("引用符内のカンマ・改行・二重引用符を1セルとして扱う", () => {
    const rows = parseCsvRows('a,b\r\n"x, y","line1\nline2 ""q"""\r\n');
    expect(rows).toEqual([
      ["a", "b"],
      ["x, y", 'line1\nline2 "q"'],
    ]);
  });

  it("先頭の BOM を除去し、末尾の空行は行にしない", () => {
    expect(parseCsvRows("﻿a,b\n1,2\n\n")).toEqual([
      ["a", "b"],
      ["1", "2"],
    ]);
  });

  it("閉じていない引用符は Error", () => {
    expect(() => parseCsvRows('a,b\n"open,1\n')).toThrow(/引用符/);
  });
});

describe("parseHighlightsCsvLenient - Readwise 形式", () => {
  const csv = [
    "Highlight,Title,Author,URL,Note,Location,Date",
    '"本文1, カンマ入り",架空の勇気の本,試験 太郎,,メモ1,123,2023-09-04 22:53:55',
    "本文2,架空の勇気の本,試験 太郎,,,,2023-09-05T01:00:00Z",
    '"本文1, カンマ入り",架空の勇気の本,試験 太郎,,,,',
    "別の本の本文,FICTIONALNESS,,,,,",
  ].join("\n");

  it("同じ書名+著者を1冊にまとめ、Zod を通る payload を返す", () => {
    const { payload } = parseHighlightsCsvLenient(csv, EXPORTED_AT);
    expect(payload.source).toBe("csv");
    expect(() => ImportPayloadSchema.parse(payload)).not.toThrow();
    expect(payload.books.map((b) => b.title)).toEqual(["架空の勇気の本", "FICTIONALNESS"]);
    const b = payload.books[0];
    expect(b.author).toBe("試験 太郎");
    expect(payload.books[1].author).toBeUndefined();
  });

  it("note / location / 日付 (オフセットなし=JST、Z 付きはそのまま) を保持する", () => {
    const { payload } = parseHighlightsCsvLenient(csv, EXPORTED_AT);
    const [h1, h2] = payload.books[0].highlights;
    expect(h1).toEqual({
      text: "本文1, カンマ入り",
      note: "メモ1",
      location: "123",
      highlighted_at: "2023-09-04T13:53:55.000Z",
    });
    expect(h2.highlighted_at).toBe("2023-09-05T01:00:00.000Z");
  });

  it("同一本の本文完全一致は1件に統合し dedupRemoved に数える", () => {
    const dup = [
      "Highlight,Title",
      "同じ文,本A",
      "同じ文,本A",
      "同じ文,本B",
    ].join("\n");
    const r = parseHighlightsCsvLenient(dup, EXPORTED_AT);
    expect(r.dedupRemoved).toBe(1);
    expect(r.payload.books.map((b) => b.highlights.length)).toEqual([1, 1]);
  });
});

describe("parseHighlightsCsvLenient - 日本語見出し・異常系", () => {
  it("日本語の列名 (ハイライト/書名/著者/メモ/位置/日付) と大文字小文字ゆれを受ける", () => {
    const csv = ["ハイライト,書名,著者,メモ,位置,日付", "本文,本,著者名,,p.12,2024/1/2"].join("\n");
    const { payload } = parseHighlightsCsvLenient(csv, EXPORTED_AT);
    expect(payload.books[0]).toMatchObject({ title: "本", author: "著者名" });
    expect(payload.books[0].highlights[0]).toMatchObject({
      location: "p.12",
      highlighted_at: "2024-01-01T15:00:00.000Z",
    });
    const lower = parseHighlightsCsvLenient("highlight,TITLE\n本文,本", EXPORTED_AT);
    expect(lower.payload.books).toHaveLength(1);
  });

  it("本文列か書名列が無ければ、受け付ける列名を添えて Error", () => {
    expect(() => parseHighlightsCsvLenient("Title,Author\n本,人", EXPORTED_AT)).toThrow(
      /Highlight/,
    );
    expect(() => parseHighlightsCsvLenient("", EXPORTED_AT)).toThrow();
  });

  it("本文が空 / 書名が空の行は skipped、読めない日付は warnings に残して本文は取り込む", () => {
    const csv = [
      "Highlight,Title,Date",
      ",本,",
      "本文,,",
      "日付が壊れた本文,本,昨日の夜",
    ].join("\n");
    const r = parseHighlightsCsvLenient(csv, EXPORTED_AT);
    expect(r.skipped.map((s) => s.reason)).toEqual(["empty", "no title"]);
    expect(r.warnings).toHaveLength(1);
    expect(r.warnings[0].reason).toMatch(/昨日の夜/);
    expect(r.payload.books[0].highlights[0]).toEqual({ text: "日付が壊れた本文" });
  });

  it("13月などあり得ない日付も warnings 扱い", () => {
    const r = parseHighlightsCsvLenient("Highlight,Title,Date\n本文,本,2024-13-01", EXPORTED_AT);
    expect(r.warnings).toHaveLength(1);
    expect(r.payload.books[0].highlights[0].highlighted_at).toBeUndefined();
  });

  it("Readwise の書き出し形式 (Book Title / Book Author / Highlighted at) も読める", () => {
    const r = parseHighlightsCsvLenient(
      "Highlight,Book Title,Book Author,Highlighted at\n本文,本,著者名,2024-01-02",
      EXPORTED_AT,
    );
    expect(r.payload.books[0]).toMatchObject({ title: "本", author: "著者名" });
  });

  it("位置の改行は空白に潰す (ノートのメタ行が割れないように)", () => {
    const r = parseHighlightsCsvLenient('Highlight,Title,Location\n本文,本,"第3章\np.12"', EXPORTED_AT);
    expect(r.payload.books[0].highlights[0].location).toBe("第3章 p.12");
  });

  it("位置が上限 (100字) を超えたら切り詰めて warning", () => {
    const r = parseHighlightsCsvLenient(
      `Highlight,Title,Location\n本文,本,${"x".repeat(150)}`,
      EXPORTED_AT,
    );
    expect(r.payload.books[0].highlights[0].location).toHaveLength(100);
    expect(r.warnings).toHaveLength(1);
  });
});
