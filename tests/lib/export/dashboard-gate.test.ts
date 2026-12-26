import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { decideDashboard } from "@/lib/export/dashboard-gate";

let repo: string;

beforeEach(() => {
  repo = mkdtempSync(path.join(tmpdir(), "gate-"));
  mkdirSync(path.join(repo, "tools", "dashboard"), { recursive: true });
});
afterEach(() => {
  rmSync(repo, { recursive: true, force: true });
});

describe("decideDashboard", () => {
  it("insight.md が無い PC では再生成しない (欠落版を Obsidian Sync で広げない)", () => {
    const d = decideDashboard(repo);
    expect(d.run).toBe(false);
    if (!d.run) expect(d.reason).toMatch(/insight\.md/);
  });

  it("insight.md があれば build_dashboard.py を実行する", () => {
    writeFileSync(path.join(repo, "tools", "dashboard", "insight.md"), "x", "utf8");
    expect(decideDashboard(repo)).toEqual({
      run: true,
      script: path.join(repo, "tools", "dashboard", "build_dashboard.py"),
    });
  });
});
