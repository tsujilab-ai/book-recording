import { existsSync } from "node:fs";
import path from "node:path";

// 取り込み後にダッシュボードを再生成してよいかを決める。
// insight.md (gitignore 済みのローカル専用ファイル) が無い PC では生成しない:
// 内面分析が欠けた版で上書きすると Obsidian Sync で他の PC にも広がるため
// (2026-07-22 に insight.md 欠落版が日次生成で固定化した事故と同型)。

export type DashboardDecision = { run: true; script: string } | { run: false; reason: string };

export function decideDashboard(repoRoot: string): DashboardDecision {
  const dir = path.join(repoRoot, "tools", "dashboard");
  if (!existsSync(path.join(dir, "insight.md"))) {
    return {
      run: false,
      reason:
        "この PC には tools/dashboard/insight.md が無いため再生成しません。\n" +
        "  (内面分析が欠けた版が Obsidian Sync で他の PC に広がるのを防ぐため。\n" +
        "   insight.md がある PC の毎朝の自動更新か `npm run dashboard` で反映されます)",
    };
  }
  return { run: true, script: path.join(dir, "build_dashboard.py") };
}
