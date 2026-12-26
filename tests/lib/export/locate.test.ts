import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync, utimesSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import {
  findBooksDirInVaults,
  findKindleInputs,
  findVaults,
  resolveBooksDir,
} from "@/lib/export/locate";

let home: string;

function touch(p: string, body = "", mtimeSec?: number): void {
  mkdirSync(path.dirname(p), { recursive: true });
  writeFileSync(p, body, "utf8");
  if (mtimeSec !== undefined) utimesSync(p, mtimeSec, mtimeSec);
}

// Vault を作る: <root>/.obsidian と、指定フォルダに 【本】ノートを n 件
function makeVault(root: string, books: Record<string, number>): void {
  mkdirSync(path.join(root, ".obsidian"), { recursive: true });
  for (const [rel, n] of Object.entries(books)) {
    const dir = path.join(root, rel);
    mkdirSync(dir, { recursive: true });
    for (let i = 0; i < n; i += 1) touch(path.join(dir, `【本】本${i}.md`), "# x");
  }
}

beforeEach(() => {
  home = mkdtempSync(path.join(tmpdir(), "locate-"));
});
afterEach(() => {
  rmSync(home, { recursive: true, force: true });
});

describe("findVaults", () => {
  it("Desktop 直下と Documents の2階層下にある vault を両方見つける", () => {
    const a = path.join(home, "Desktop", "サンプルVault");
    const b = path.join(home, "Documents", "サンプルVault", "サンプルVault");
    makeVault(a, {});
    makeVault(b, {});
    const found = findVaults([path.join(home, "Desktop"), path.join(home, "Documents")]);
    expect(found.sort()).toEqual([a, b].sort());
  });

  it("存在しない起点は無視する (エラーにしない)", () => {
    expect(findVaults([path.join(home, "nope")])).toEqual([]);
  });

  it("起点から4階層目以降と node_modules の中は探さない", () => {
    makeVault(path.join(home, "Documents", "a", "b", "c", "deep"), {});
    makeVault(path.join(home, "Documents", "node_modules", "pkg"), {});
    expect(findVaults([path.join(home, "Documents")])).toEqual([]);
  });
});

describe("findBooksDirInVaults", () => {
  it("フォルダを移動しても 【本】ノートが最も多いフォルダを選ぶ (2026-09 の プライベート/ 移動)", () => {
    const vault = path.join(home, "Desktop", "v");
    // 旧置き場所は空フォルダだけが残り、本体は プライベート/ 配下へ移った実態を再現
    makeVault(vault, { 読書履歴: 0, "プライベート/読書履歴": 5, "ColorNote-Import": 1 });
    const r = findBooksDirInVaults([vault]);
    expect(r).toEqual({ ok: true, dir: path.join(vault, "プライベート", "読書履歴"), count: 5 });
  });

  it(".obsidian / .trash 配下のノートは数えない", () => {
    const vault = path.join(home, "v");
    makeVault(vault, { 読書履歴: 2, ".trash": 9 });
    const r = findBooksDirInVaults([vault]);
    expect(r.ok && r.dir).toBe(path.join(vault, "読書履歴"));
  });

  it("リンク・ジャンクションの先は数えない (Python 側と同じ規則・循環防止)", () => {
    const vault = path.join(home, "v");
    makeVault(vault, { 読書履歴: 2 });
    makeVault(path.join(home, "outside"), { 本: 9 });
    symlinkSync(path.join(home, "outside", "本"), path.join(vault, "link"), "junction");
    const r = findBooksDirInVaults([vault]);
    expect(r.ok && r.dir).toBe(path.join(vault, "読書履歴"));
  });

  it("最多が同数で2か所あるときは推測せず失敗する", () => {
    const vault = path.join(home, "v");
    makeVault(vault, { A: 3, B: 3 });
    const r = findBooksDirInVaults([vault]);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/OBSIDIAN_BOOKS_DIR/);
  });

  it("【本】ノートがどこにも無ければ失敗する", () => {
    const vault = path.join(home, "v");
    makeVault(vault, { 読書履歴: 0 });
    expect(findBooksDirInVaults([vault]).ok).toBe(false);
  });
});

describe("resolveBooksDir", () => {
  it("OBSIDIAN_BOOKS_DIR があれば探索せずそれを使う", () => {
    const books = path.join(home, "pinned-books");
    mkdirSync(books);
    const r = resolveBooksDir({ env: { OBSIDIAN_BOOKS_DIR: books }, home });
    expect(r).toEqual({ ok: true, dir: books, via: "env" });
  });

  it("OBSIDIAN_BOOKS_DIR が存在しないフォルダなら失敗する (打ち間違いで全冊を新規作成しない)", () => {
    const r = resolveBooksDir({ env: { OBSIDIAN_BOOKS_DIR: path.join(home, "typo") }, home });
    expect(r.ok).toBe(false);
  });

  it("OBSIDIAN_VAULT があればその vault の中だけを探す", () => {
    const pinned = path.join(home, "elsewhere", "vault");
    makeVault(pinned, { 本棚: 2 });
    makeVault(path.join(home, "Desktop", "other"), { 本棚: 9 });
    const r = resolveBooksDir({ env: { OBSIDIAN_VAULT: pinned }, home });
    expect(r.ok && r.dir).toBe(path.join(pinned, "本棚"));
  });

  it("環境変数が無ければ home の Desktop / Documents から自動で探す", () => {
    const vault = path.join(home, "Documents", "サンプルVault", "サンプルVault");
    makeVault(vault, { "プライベート/読書履歴": 4 });
    const r = resolveBooksDir({ env: {}, home });
    expect(r).toMatchObject({ ok: true, dir: path.join(vault, "プライベート", "読書履歴"), via: "scan" });
  });

  it("vault が1つも無ければ失敗する", () => {
    const r = resolveBooksDir({ env: {}, home });
    expect(r.ok).toBe(false);
  });
});

describe("findKindleInputs", () => {
  it("Kindle 実機の documents/My Clippings.txt を拾う", () => {
    const drive = path.join(home, "E");
    touch(path.join(drive, "documents", "My Clippings.txt"), "x");
    const c = findKindleInputs({ home, driveRoots: [drive] });
    expect(c.map((x) => x.path)).toEqual([path.join(drive, "documents", "My Clippings.txt")]);
    expect(c[0].origin).toBe("kindle");
  });

  it("Desktop / Downloads のコピーとブックマークレット JSON を拾い、新しい順に並べる", () => {
    const oldTxt = path.join(home, "Desktop", "My Clippings.txt");
    const copyTxt = path.join(home, "Downloads", "My Clippings (1).txt");
    const json = path.join(home, "Downloads", "kindle-export-2026-10-01.json");
    touch(oldTxt, "x", 1_700_000_000);
    touch(json, "{}", 1_750_000_000);
    touch(copyTxt, "x", 1_760_000_000);
    touch(path.join(home, "Downloads", "unrelated.json"), "{}", 1_790_000_000);
    const c = findKindleInputs({ home, driveRoots: [] });
    expect(c.map((x) => x.path)).toEqual([copyTxt, json, oldTxt]);
  });

  it("Kobo 実機の .kobo/KoboReader.sqlite も拾い、origin=kobo にする", () => {
    const drive = path.join(home, "F");
    touch(path.join(drive, ".kobo", "KoboReader.sqlite"), "x");
    const c = findKindleInputs({ home, driveRoots: [drive] });
    expect(c.map((x) => [x.path, x.origin])).toEqual([
      [path.join(drive, ".kobo", "KoboReader.sqlite"), "kobo"],
    ]);
  });

  it("候補が無ければ空配列", () => {
    expect(findKindleInputs({ home, driveRoots: [path.join(home, "Z")] })).toEqual([]);
  });
});
