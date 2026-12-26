import type { ImportPayload } from "../types";
import type { LenientParseResult, ParseWarning } from "./amazon-notebook";
import { BookCollector, parseLooseDatetime } from "./collect";

// 楽天Kobo 端末の KoboReader.sqlite から読んだ Bookmark 行 (kobo-db.ts) を本ごとに束ねる。
// Type: highlight / note (Annotation に書いたメモ) / dogear (しおり・本文なし)。
// DateCreated はオフセットなしの UTC として読む (推測: 実機 DB での照合は未実施)。

export type KoboBookmarkRow = {
  title: string | null;
  author: string | null;
  text: string | null;
  annotation: string | null;
  date_created: string | null;
  type: string | null;
};

export function parseKoboBookmarks(
  rows: KoboBookmarkRow[],
  exportedAt: string,
): LenientParseResult & { dedupRemoved: number; warnings: ParseWarning[] } {
  const collector = new BookCollector();
  rows.forEach((r, index) => {
    const title = r.title ?? undefined;
    if (r.type === "dogear") return collector.skip(index, title, "bookmark");
    let highlightedAt: string | undefined;
    if (r.date_created) {
      highlightedAt = parseLooseDatetime(r.date_created, 0);
      if (!highlightedAt) {
        collector.warn(index, title, `日付を読めません: "${r.date_created}" (日付なしで取り込み)`);
      }
    }
    collector.add({
      index,
      title,
      author: r.author ?? undefined,
      text: r.text ?? undefined,
      note: r.annotation ?? undefined,
      highlighted_at: highlightedAt,
    });
  });

  const payload: ImportPayload = {
    source: "kobo",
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
