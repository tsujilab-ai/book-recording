import { createRequire } from "node:module";
import type { KoboBookmarkRow } from "./parsers/kobo";

// KoboReader.sqlite (Kobo 端末の .kobo/ 配下) からハイライトを読む。CLI 専用 (Node のみ)。
// Node 22 標準の node:sqlite を使い依存を足さない。端末の DB を壊さないよう読み取り専用で開く。
// @types/node 20 には node:sqlite の型が無いため、使う範囲だけ型を書いて require する。

type StatementSync = { all(): unknown[] };
type DatabaseSync = { prepare(sql: string): StatementSync; close(): void };
type SqliteModule = {
  DatabaseSync: new (path: string, options?: { readOnly?: boolean }) => DatabaseSync;
};

// Bookmark.VolumeID = 本の ContentID。content の ContentType '6' が本 (章は '9')
const QUERY = `
  SELECT c.Title AS title, c.Attribution AS author, b.Text AS text,
         b.Annotation AS annotation, b.DateCreated AS date_created, b.Type AS type
  FROM Bookmark b
  JOIN content c ON c.ContentID = b.VolumeID AND c.ContentType = '6'
  ORDER BY b.VolumeID, b.DateCreated`;

export function readKoboBookmarks(dbPath: string): KoboBookmarkRow[] {
  let sqlite: SqliteModule;
  try {
    sqlite = createRequire(__filename)("node:sqlite") as SqliteModule;
  } catch {
    throw new Error(
      `Kobo: この Node (${process.version}) では node:sqlite を使えません。Node 22.13 以上にしてください`,
    );
  }
  let db: DatabaseSync | undefined;
  try {
    db = new sqlite.DatabaseSync(dbPath, { readOnly: true });
    return db.prepare(QUERY).all() as KoboBookmarkRow[];
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    throw new Error(
      `Kobo: ${dbPath} を KoboReader.sqlite として読めません (Bookmark / content 表が必要): ${msg}`,
    );
  } finally {
    db?.close();
  }
}
