import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import path from "node:path";
import {
  bookNoteFileName,
  highlightHash,
  renderHighlight,
  mergeBookIntoNote,
  SECTION_START,
  SECTION_END,
  SECTION_HEADING,
} from "@/lib/export/obsidian";
import { parseMyClippingsLenient } from "@/lib/import/parsers/my-clippings";
import { parseAmazonNotebookLenient } from "@/lib/import/parsers/amazon-notebook";
import type { ImportedBook } from "@/lib/import/types";

const FIXTURES = path.resolve(__dirname, "../../fixtures");
const EXPORTED_AT = "2026-07-15T00:00:00.000Z";

function fixture(name: string): string {
  return readFileSync(path.join(FIXTURES, name), "utf8");
}

// ColorNote 移行済みの手書きノートを模したサンプル
const HANDWRITTEN = `---
created: 2023-10-28T00:01:15.732000+09:00
modified: 2023-10-28T00:19:38.101000+09:00
colornote_id: 61
---

■課題の分離
「馬を水辺に連れていけるが、水を飲ませることはできない」
自己の課題と他者の課題を分離する。
`;

const BOOK: ImportedBook = {
  title: "架空の勇気の本",
  author: "試験 太郎",
  highlights: [
    {
      text: "「試験は通る」を前提に考えよ",
      location: "位置No. 412-413",
      highlighted_at: "2023-09-04T14:03:31.000Z",
    },
    {
      text: "「出来事それ自体」ではなく、「出来事への解釈」によって自らを形づくる",
      location: "位置No. 295-296",
      highlighted_at: "2023-09-04T13:53:55.000Z",
    },
  ],
};

describe("bookNoteFileName", () => {
  it("既存 vault の命名規約 【本】<title>.md を生成する", () => {
    expect(bookNoteFileName("架空の勇気の本")).toBe("【本】架空の勇気の本.md");
  });

  it("Windows 禁止文字を除去する", () => {
    const name = bookNoteFileName('恋愛/仕事: 究極?の<本>|"試験"');
    expect(name).toBe("【本】恋愛 仕事 究極 の 本 試験.md");
    expect(name).not.toMatch(/[\\/:*?"<>|]/);
  });

  it("末尾ドットを落とし、空になったらフォールバックする", () => {
    expect(bookNoteFileName("Vol. 1.")).toBe("【本】Vol. 1.md");
    expect(bookNoteFileName("???")).toBe("【本】無題.md");
  });

  it("長大タイトルは切り詰める", () => {
    const name = bookNoteFileName("あ".repeat(500));
    expect(name.length).toBeLessThanOrEqual("【本】".length + 120 + ".md".length);
  });
});

describe("highlightHash", () => {
  it("空白ゆれ (改行/全角スペース) を同一視する", () => {
    expect(highlightHash("人は\n変われる")).toBe(highlightHash("人は　変われる"));
  });

  it("本文が違えば異なる", () => {
    expect(highlightHash("a")).not.toBe(highlightHash("b"));
  });
});

describe("renderHighlight", () => {
  it("引用 + 位置 + JST日付 + kh マーカーを含む", () => {
    const md = renderHighlight(BOOK.highlights[1]);
    expect(md).toContain("> 「出来事それ自体」ではなく");
    expect(md).toContain("位置No. 295-296 ・ 2023-09-04");
    expect(md).toMatch(/<!-- kh:[0-9a-f]{10} -->/);
  });

  it("複数行テキストは全行引用になり、メモも出力される", () => {
    const md = renderHighlight({ text: "L1\nL2", note: "あとで読む" });
    expect(md).toContain("> L1\n> L2");
    expect(md).toContain("メモ: あとで読む");
  });

  it("UTC→JST 換算で日付が繰り上がる (深夜ハイライト)", () => {
    // 2026-01-01T15:37:52Z = JST 2026-01-02 00:37:52
    const md = renderHighlight({
      text: "深夜の一節",
      highlighted_at: "2026-01-01T15:37:52.000Z",
    });
    expect(md).toContain("2026-01-02");
  });
});

describe("mergeBookIntoNote: 新規ノート", () => {
  it("取り込み元を渡すと frontmatter の source になる (省略時は kindle)", () => {
    expect(mergeBookIntoNote(null, BOOK, "kobo").content).toContain("source: kobo");
    expect(mergeBookIntoNote(null, BOOK, "kobo").content).not.toContain("source: kindle");
  });

  it("見出しは取り込み元に合わせる (マーカーは共通なので冪等性は変わらない)", () => {
    expect(mergeBookIntoNote(null, BOOK, "kobo").content).toContain("## Koboハイライト");
    expect(mergeBookIntoNote(null, BOOK, "csv").content).toContain("## ハイライト");
    expect(mergeBookIntoNote(null, BOOK).content).toContain(SECTION_HEADING);
    expect(mergeBookIntoNote(HANDWRITTEN, BOOK, "kobo").content).toContain("## Koboハイライト");
  });

  it("frontmatter + タイトル見出し + 管理セクションを生成し、位置順に並ぶ", () => {
    const { content, added } = mergeBookIntoNote(null, BOOK);
    expect(added).toBe(2);
    expect(content).toContain("author: 試験 太郎");
    expect(content).toContain("source: kindle");
    expect(content).toContain("# 架空の勇気の本");
    expect(content).toContain(SECTION_START);
    expect(content).toContain(SECTION_END);
    // 入力は 412 → 295 の順だが、出力は位置昇順
    expect(content.indexOf("位置No. 295-296")).toBeLessThan(
      content.indexOf("位置No. 412-413"),
    );
  });

  it("同一本文の重複は新規作成時も統合される", () => {
    const dup: ImportedBook = {
      title: "t",
      highlights: [{ text: "同じ" }, { text: "同じ" }],
    };
    const { added, skippedExisting } = mergeBookIntoNote(null, dup);
    expect(added).toBe(1);
    expect(skippedExisting).toBe(1);
  });

  it("ハイライト0件なら何も生成しない", () => {
    const { content, added } = mergeBookIntoNote(null, { title: "t", highlights: [] });
    expect(added).toBe(0);
    expect(content).toBe("");
  });
});

describe("mergeBookIntoNote: 手書きノートへの追記", () => {
  it("既存本文をバイト単位で温存し、末尾に管理セクションを足す", () => {
    const { content, added } = mergeBookIntoNote(HANDWRITTEN, BOOK);
    expect(added).toBe(2);
    expect(content.startsWith(HANDWRITTEN.trimEnd())).toBe(true);
    expect(content).toContain("■課題の分離");
    expect(content).toContain(SECTION_START);
    // frontmatter は増設しない (手書きの frontmatter がそのまま先頭)
    expect(content.indexOf("colornote_id")).toBeLessThan(content.indexOf(SECTION_START));
  });

  it("冪等: 同じ本を2回マージしても2回目は無変更", () => {
    const first = mergeBookIntoNote(HANDWRITTEN, BOOK);
    const second = mergeBookIntoNote(first.content, BOOK);
    expect(second.added).toBe(0);
    expect(second.skippedExisting).toBe(2);
    expect(second.content).toBe(first.content);
  });

  it("増分: 新しいハイライトだけが管理セクション内に追記される", () => {
    const first = mergeBookIntoNote(HANDWRITTEN, BOOK);
    const grown: ImportedBook = {
      ...BOOK,
      highlights: [...BOOK.highlights, { text: "新しい一節", location: "位置No. 999" }],
    };
    const second = mergeBookIntoNote(first.content, grown);
    expect(second.added).toBe(1);
    expect(second.skippedExisting).toBe(2);
    expect(second.content).toContain("新しい一節");
    // 追記は end マーカーの内側
    expect(second.content.indexOf("新しい一節")).toBeLessThan(
      second.content.indexOf(SECTION_END),
    );
    // 既存エントリは1回だけ (重複追記なし)
    const occurrences = second.content.split("位置No. 412-413").length - 1;
    expect(occurrences).toBe(1);
  });
});

describe("fixture 統合: My Clippings.txt", () => {
  it("パース → マージで全冊のノートが生成でき、重複ハイライトは1件に統合される", () => {
    const { payload } = parseMyClippingsLenient(
      fixture("my-clippings-valid.txt"),
      EXPORTED_AT,
    );
    expect(payload.books.length).toBeGreaterThan(0);

    const notes = new Map<string, string>();
    for (const book of payload.books) {
      const fileName = bookNoteFileName(book.title);
      const existing = notes.get(fileName) ?? null;
      const { content } = mergeBookIntoNote(existing, book);
      if (content) notes.set(fileName, content);
    }

    const courageNote = notes.get("【本】架空の勇気の本.md");
    expect(courageNote).toBeDefined();
    // fixture 内の完全重複 (位置295-296が2回) は1エントリに統合
    const dupCount =
      courageNote!.split("「出来事それ自体」ではなく、「出来事への解釈」によって自らを形づくる\n").length - 1;
    expect(dupCount).toBe(1);
    // 句点違いの微差分は別エントリとして残る (保守的 dedup)
    expect(courageNote).toContain("自らを形づくる。");

    // 複数行ハイライトが引用として維持される
    const unno = notes.get("【本】架空の幸運の法則 (架空文庫).md");
    expect(unno).toContain("> L1\n> L2");

    // Windows 禁止文字なしのファイル名のみ
    for (const name of notes.keys()) {
      expect(name).not.toMatch(/[\\/:*?"<>|]/);
    }
  });
});

describe("fixture 統合: Amazon notebook JSON", () => {
  it("note つきハイライトが メモ: 行として出力される", () => {
    const { payload } = parseAmazonNotebookLenient(
      JSON.parse(fixture("amazon-notebook-valid.json")),
    );
    const bookNihon = payload.books.find((b) => b.title === "架空ニホン")!;
    const { content, added } = mergeBookIntoNote(null, bookNihon);
    expect(added).toBe(2);
    expect(content).toContain("メモ: 後で深掘りする");
    expect(content).toContain("位置 No.1234");
  });
});
