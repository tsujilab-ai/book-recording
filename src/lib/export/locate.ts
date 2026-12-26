import { existsSync, readdirSync, statSync, type Dirent } from "node:fs";
import path from "node:path";
import { NOTE_PREFIX } from "./obsidian";

// 読書フォルダ (【本】ノートの置き場所) と Kindle の取り込み元を自動で見つける。
//
// 固定パスを持たない理由: 2026-09 に Vault 内で 読書履歴/ → プライベート/読書履歴/ へ
// 移動しただけで、既定パスを抱えた日次ダッシュボード更新が黙って止まった。
// 「【本】ノートが最も多いフォルダ」を毎回探せば、Vault 内の移動に追従できる。
// Python 側 (tools/dashboard/vault_locator.py) も同じ規則で探す:
//   - ドット始まり (.obsidian / .trash / .git 等) と node_modules の中は探さない
//   - リンク・ジャンクションは辿らない (Dirent はリパースポイントを isDirectory()=false で返す)

const SKIP_DIRS = new Set(["node_modules"]);
const VAULT_SEARCH_DEPTH = 3;

type Miss = { ok: false; reason: string };
export type BooksDirScan = { ok: true; dir: string; count: number } | Miss;
export type BooksDirResult =
  | { ok: true; dir: string; via: "env" | "scan"; count?: number }
  | Miss;

function readEntries(dir: string): Dirent[] {
  try {
    return readdirSync(dir, { withFileTypes: true });
  } catch {
    return []; // 権限なし・存在しない等は探索対象外
  }
}

function childDirs(dir: string, entries: Dirent[]): string[] {
  return entries
    .filter((d) => d.isDirectory() && !d.name.startsWith(".") && !SKIP_DIRS.has(d.name))
    .map((d) => path.join(dir, d.name));
}

// home の Desktop / Documents だけを探す (ルート起点の全探索はしない)
export function defaultVaultSearchRoots(home: string): string[] {
  return [path.join(home, "Desktop"), path.join(home, "Documents")];
}

// 起点から VAULT_SEARCH_DEPTH 階層以内で .obsidian を持つフォルダ (= vault) を集める
export function findVaults(roots: string[], maxDepth = VAULT_SEARCH_DEPTH): string[] {
  const vaults: string[] = [];
  const walk = (dir: string, depth: number) => {
    if (existsSync(path.join(dir, ".obsidian"))) {
      vaults.push(dir);
      return; // vault の中の vault は探さない
    }
    if (depth >= maxDepth) return;
    for (const child of childDirs(dir, readEntries(dir))) walk(child, depth + 1);
  };
  for (const root of roots) walk(root, 0);
  return vaults;
}

// vault 群の中で 【本】ノートが最も多いフォルダを返す。同数の最多が複数なら推測しない。
export function findBooksDirInVaults(vaults: string[]): BooksDirScan {
  const counts: { dir: string; count: number }[] = [];
  const walk = (dir: string) => {
    const entries = readEntries(dir);
    const n = entries.filter(
      (e) => e.isFile() && e.name.startsWith(NOTE_PREFIX) && e.name.endsWith(".md"),
    ).length;
    if (n > 0) counts.push({ dir, count: n });
    for (const child of childDirs(dir, entries)) walk(child);
  };
  for (const v of vaults) walk(v);

  if (counts.length === 0) {
    return {
      ok: false,
      reason:
        `【本】ノートのあるフォルダが見つかりません (探した vault: ${vaults.join(", ") || "なし"})。` +
        "--out か環境変数 OBSIDIAN_BOOKS_DIR で読書フォルダを指定してください。",
    };
  }
  counts.sort((a, b) => b.count - a.count);
  if (counts.length > 1 && counts[0].count === counts[1].count) {
    return {
      ok: false,
      reason:
        `【本】ノートが同数のフォルダが複数あり決められません: ${counts[0].dir} / ${counts[1].dir}。` +
        "--out か環境変数 OBSIDIAN_BOOKS_DIR で指定してください。",
    };
  }
  return { ok: true, dir: counts[0].dir, count: counts[0].count };
}

// 優先順: OBSIDIAN_BOOKS_DIR (そのまま使う) > OBSIDIAN_VAULT (その中を探す) > home の自動探索
export function resolveBooksDir(opts: {
  env: Record<string, string | undefined>;
  home: string;
}): BooksDirResult {
  const explicit = opts.env.OBSIDIAN_BOOKS_DIR;
  if (explicit) {
    // 打ち間違いのまま mkdir して全冊を「新規」で書き出さないよう、存在を必須にする
    if (!existsSync(explicit)) {
      return { ok: false, reason: `OBSIDIAN_BOOKS_DIR のフォルダが存在しません: ${explicit}` };
    }
    return { ok: true, dir: explicit, via: "env" };
  }

  const vaults = opts.env.OBSIDIAN_VAULT
    ? [opts.env.OBSIDIAN_VAULT]
    : findVaults(defaultVaultSearchRoots(opts.home));
  if (vaults.length === 0) {
    return {
      ok: false,
      reason:
        "Obsidian vault が Desktop / Documents に見つかりません。" +
        "環境変数 OBSIDIAN_VAULT (vault の場所) か OBSIDIAN_BOOKS_DIR (読書フォルダ) を指定してください。",
    };
  }
  const r = findBooksDirInVaults(vaults);
  return r.ok ? { ...r, via: "scan" } : r;
}

// ---- Kindle の取り込み元 ----

export type InputCandidate = {
  path: string;
  mtimeMs: number;
  origin: "kindle" | "kobo" | "file";
};

const CLIPPINGS_RE = /^My Clippings.*\.txt$/i; // コピー時の "My Clippings (1).txt" も拾う
const NOTEBOOK_JSON_RE = /^kindle-export-.*\.json$/i; // ブックマークレットの保存名

// Windows のドライブ D:〜Z: (Kindle を USB 接続するとどれかに出る)
export function windowsDriveRoots(): string[] {
  if (process.platform !== "win32") return [];
  return "DEFGHIJKLMNOPQRSTUVWXYZ".split("").map((l) => `${l}:\\`);
}

function fileMtime(p: string): number | undefined {
  try {
    const s = statSync(p);
    return s.isFile() ? s.mtimeMs : undefined;
  } catch {
    return undefined;
  }
}

// 取り込み元の候補を新しい順に返す。
// - Kindle 実機 (USB 接続でドライブとして見えるもの) の documents/My Clippings.txt
// - Kobo 実機の .kobo/KoboReader.sqlite
// - Desktop / Downloads に置いた My Clippings*.txt と kindle-export-*.json
// (汎用 CSV は無関係な CSV を拾いうるので自動選択しない。--input で指定する)
export function findKindleInputs(opts: { home: string; driveRoots: string[] }): InputCandidate[] {
  const out: InputCandidate[] = [];
  for (const root of opts.driveRoots) {
    const devices = [
      { p: path.join(root, "documents", "My Clippings.txt"), origin: "kindle" as const },
      { p: path.join(root, ".kobo", "KoboReader.sqlite"), origin: "kobo" as const },
    ];
    for (const { p, origin } of devices) {
      const m = fileMtime(p);
      if (m !== undefined) out.push({ path: p, mtimeMs: m, origin });
    }
  }
  for (const dir of [path.join(opts.home, "Desktop"), path.join(opts.home, "Downloads")]) {
    for (const e of readEntries(dir)) {
      if (!CLIPPINGS_RE.test(e.name) && !NOTEBOOK_JSON_RE.test(e.name)) continue;
      const p = path.join(dir, e.name);
      const m = fileMtime(p);
      if (m !== undefined) out.push({ path: p, mtimeMs: m, origin: "file" });
    }
  }
  return out.sort((a, b) => b.mtimeMs - a.mtimeMs);
}
