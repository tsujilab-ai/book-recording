// 電子書籍のハイライト (Kindle の My Clippings.txt / Amazon notebook JSON、
// 楽天Kobo の KoboReader.sqlite、汎用 CSV) を
// Obsidian vault の読書ノート (【本】<タイトル>.md) へ冪等マージする CLI。
//
// 使い方:
//   npm run sync                                   # 取り込み元・出力先とも自動検出 → ダッシュボード再生成
//   npm run sync -- --dry-run                      # 書き込まずに差分だけ確認
//   npx tsx scripts/export-obsidian.ts --input "My Clippings.txt" --out <vaultの読書フォルダ>
//   npm run sync -- --input highlights.csv         # 汎用 CSV (列: Highlight,Title,Author,Note,Location,Date)
//
// --input 省略時: Kindle 実機 (USB ドライブの documents/My Clippings.txt)・Kobo 実機
//   (.kobo/KoboReader.sqlite) と Desktop / Downloads の My Clippings*.txt・kindle-export-*.json
//   から最も新しい1つを使う。CSV は自動では選ばない。
// --out 省略時: OBSIDIAN_BOOKS_DIR > OBSIDIAN_VAULT 内の探索 > Desktop / Documents の vault 探索
//   (【本】ノートが最も多いフォルダ)。PC 固有パスはコードに埋めない。
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { parseMyClippingsLenient } from "../src/lib/import/parsers/my-clippings";
import {
  parseAmazonNotebookLenient,
  type ParseWarning,
} from "../src/lib/import/parsers/amazon-notebook";
import { parseHighlightsCsvLenient } from "../src/lib/import/parsers/csv";
import { parseKoboBookmarks } from "../src/lib/import/parsers/kobo";
import { readKoboBookmarks } from "../src/lib/import/kobo-db";
import type { ImportPayload } from "../src/lib/import/types";
import {
  bookNoteFileName,
  mergeBookIntoNote,
  type NoteSource,
} from "../src/lib/export/obsidian";
import {
  findKindleInputs,
  resolveBooksDir,
  windowsDriveRoots,
} from "../src/lib/export/locate";
import { decideDashboard } from "../src/lib/export/dashboard-gate";

const FORMATS = ["my-clippings", "amazon-notebook", "csv", "kobo"] as const;
type Format = (typeof FORMATS)[number];

type CliArgs = {
  input?: string;
  out?: string;
  format?: Format;
  dryRun: boolean;
  dashboard: boolean;
};

const REPO_ROOT = path.resolve(__dirname, "..");

function parseArgs(argv: string[]): CliArgs {
  const args: CliArgs = { dryRun: false, dashboard: false };
  // 値なしで次のフラグを値と誤読しない (例: `--input --dry-run`)
  const valueOf = (flag: string, v: string | undefined): string => {
    if (!v || v.startsWith("--")) fail(`${flag} の値がありません`);
    return v;
  };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === "--input") args.input = valueOf(a, argv[++i]);
    else if (a === "--out") args.out = valueOf(a, argv[++i]);
    else if (a === "--format") {
      const f = valueOf(a, argv[++i]);
      if (!(FORMATS as readonly string[]).includes(f)) {
        fail(`--format は ${FORMATS.join(" | ")} のみ (受領: ${f})`);
      }
      args.format = f as Format;
    } else if (a === "--dry-run") args.dryRun = true;
    else if (a === "--dashboard") args.dashboard = true;
    else fail(`不明な引数: ${a}`);
  }
  return args;
}

function fail(msg: string): never {
  console.error(`error: ${msg}`);
  process.exit(1);
}

function formatTime(ms: number): string {
  return new Date(ms).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" });
}

function pickInput(explicit: string | undefined): string {
  if (explicit) return explicit;
  const home = homedir();
  const candidates = findKindleInputs({ home, driveRoots: windowsDriveRoots() });
  if (candidates.length === 0) {
    fail(
      [
        "取り込み元が見つかりません。次のどれかを用意してください:",
        "  - Kindle を USB 接続する (ドライブとして見える機種のみ。documents\\My Clippings.txt を読む)",
        "  - Kobo を USB 接続する (.kobo\\KoboReader.sqlite を読み取り専用で読む)",
        `  - My Clippings.txt を ${path.join(home, "Desktop")} か ${path.join(home, "Downloads")} に置く`,
        "    (ドライブとして見えない新しい Kindle は、エクスプローラーで本体から上記へコピー)",
        "  - Kindle ノートブックのブックマークレットで kindle-export-*.json を Downloads に保存する",
        "  - --input <ファイル> で直接指定する (他ストアは CSV: Highlight,Title,Author,Note,Location,Date)",
      ].join("\n"),
    );
  }
  const [chosen, ...rest] = candidates;
  const where = { kindle: "Kindle 実機", kobo: "Kobo 実機", file: "ファイル" }[chosen.origin];
  console.log(`取り込み元: ${chosen.path} (${where}・更新 ${formatTime(chosen.mtimeMs)})`);
  if (rest.length > 0) {
    console.log(`  (より古い候補 ${rest.length} 件は使いません。別のものを使うなら --input で指定)`);
  }
  return chosen.path;
}

function pickOutDir(args: CliArgs): string | undefined {
  if (args.out) return args.out;
  const r = resolveBooksDir({ env: process.env, home: homedir() });
  if (r.ok) {
    const how = r.via === "env" ? "環境変数 OBSIDIAN_BOOKS_DIR" : `自動検出: 【本】ノート ${r.count} 件`;
    console.log(`出力先: ${r.dir} (${how})`);
    return r.dir;
  }
  if (!args.dryRun) fail(r.reason);
  console.warn(`warn: ${r.reason}\n  dry-run のため既存ノートとの突合なしで続行します。`);
  return undefined;
}

function detectFormat(inputPath: string): Format {
  const ext = path.extname(inputPath).toLowerCase();
  if (ext === ".json") return "amazon-notebook";
  if (ext === ".txt") return "my-clippings";
  if (ext === ".csv") return "csv";
  if (ext === ".sqlite") return "kobo";
  // 拡張子で判別できない場合は中身で判定
  const head = readFileSync(inputPath).subarray(0, 16).toString("utf8");
  if (head.startsWith("SQLite format 3")) return "kobo";
  return head.trimStart().startsWith("{") ? "amazon-notebook" : "my-clippings";
}

function parseInput(
  input: string,
  format: Format,
  exportedAt: string,
): { payload: ImportPayload; skipped: ParseWarning[]; warnings: ParseWarning[] } {
  if (format === "kobo") return parseKoboBookmarks(readKoboBookmarks(input), exportedAt);
  const raw = readFileSync(input, "utf8");
  if (format === "my-clippings") return parseMyClippingsLenient(raw, exportedAt);
  if (format === "csv") return parseHighlightsCsvLenient(raw, exportedAt);
  return { ...parseAmazonNotebookLenient(JSON.parse(raw)), warnings: [] };
}

const NOTE_SOURCE: Record<Format, NoteSource> = {
  "my-clippings": "kindle",
  "amazon-notebook": "kindle",
  csv: "csv",
  kobo: "kobo",
};

// ダッシュボードを同じ読書フォルダに対して再生成する (可否の判定は dashboard-gate.ts)
function runDashboard(outDir: string): void {
  const decision = decideDashboard(REPO_ROOT);
  if (!decision.run) {
    console.log(`ダッシュボード: ${decision.reason}`);
    return;
  }
  console.log("ダッシュボードを再生成します...");
  const r = spawnSync("python", [decision.script], {
    stdio: "inherit",
    env: { ...process.env, OBSIDIAN_BOOKS_DIR: outDir },
  });
  if (r.error) fail(`ダッシュボード生成を起動できません (python が必要): ${r.error.message}`);
  if (r.status !== 0) process.exit(r.status ?? 1);
}

function main(): void {
  const args = parseArgs(process.argv.slice(2));
  const input = pickInput(args.input);
  const outDir = pickOutDir(args);

  const format = args.format ?? detectFormat(input);
  const exportedAt = new Date().toISOString();

  const { payload, skipped, warnings } = parseInput(input, format, exportedAt);
  const skippedCount = skipped.length;
  for (const w of [...skipped, ...warnings]) {
    console.warn(`  skip/warn: [${w.title ?? w.asin ?? "?"}] ${w.reason}`);
  }

  console.log(
    `${format}: ${payload.books.length} 冊を検出 (パーサー skip ${skippedCount} 件)`,
  );

  if (outDir && !args.dryRun && !existsSync(outDir)) {
    mkdirSync(outDir, { recursive: true });
  }

  let totalAdded = 0;
  let totalDedup = 0;
  for (const book of payload.books) {
    const fileName = bookNoteFileName(book.title);
    const target = outDir ? path.join(outDir, fileName) : fileName;
    const existing =
      outDir && existsSync(target) ? readFileSync(target, "utf8") : null;
    const { content, added, skippedExisting } = mergeBookIntoNote(
      existing,
      book,
      NOTE_SOURCE[format],
    );
    totalAdded += added;
    totalDedup += skippedExisting;

    const status = existing === null ? "新規" : "追記";
    if (added === 0) {
      console.log(`  = ${fileName}: 追加なし (既存 ${skippedExisting} 件)`);
      continue;
    }
    if (args.dryRun) {
      console.log(`  ~ ${fileName}: ${status} +${added} 件 (dry-run)`);
      continue;
    }
    writeFileSync(target, content, "utf8");
    console.log(`  + ${fileName}: ${status} +${added} 件 (既存スキップ ${skippedExisting})`);
  }

  console.log(
    `完了: ハイライト追加 ${totalAdded} 件 / 既存スキップ ${totalDedup} 件${args.dryRun ? " (dry-run、書き込みなし)" : ""}`,
  );

  if (args.dashboard && !args.dryRun && outDir) runDashboard(outDir);
}

main();
