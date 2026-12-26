# Changelog

このプロジェクトの注目すべき変更点を記録します。

フォーマットは [Keep a Changelog 1.1.0](https://keepachangelog.com/ja/1.1.0/) に準拠し、
バージョニングは [Semantic Versioning](https://semver.org/lang/ja/) に従います。

## [Unreleased]

### Added

- ジャンル分けの書名を設定ファイル (`tools/dashboard/genre_rules.json`・無ければ見本の `genre_rules.example.json`) へ分離。
- ダッシュボード (md) に「年ごとの読了冊数」。ノートのプロパティ `読了: YYYY-MM-DD` があればその年、無ければ最後に線を引いた年で推定し、両者を分けて表示する。
- 年ごとの読了冊数に Kindle 本体の「読んだ割合」と「読書時間」を反映。70% 以上を読了 (線を引かずに読んだ本も含む。当初 80% から本人判断で変更)。Amazon「コンテンツと端末の管理」の既読 (`tools/dashboard/amazon_read.json`・ローカル専用・ブラウザで取り込み) も読了に数え、スマホで読んだ本・マンガを拾う、未満を読みかけとして分け、年ごとの読書時間を表示する。記録は Kindle 接続時に `tools/dashboard/kindle_progress.json` (ローカル専用) へ保存。

- Kindle 以外の取り込み元: 楽天Kobo 端末の `KoboReader.sqlite` (Node 22 標準の `node:sqlite` で読み取り専用。依存追加なし・USB 接続時は自動検出) と汎用 CSV (Readwise 形式の列名 + 日本語見出し)。ノートの `source` と見出しは取り込み元ごと、ダッシュボードの取り込み元集計もストア別に。
- Kindle ハイライト → Obsidian 読書ノートへの冪等エクスポート CLI (`npm run export:obsidian`)。`My Clippings.txt` / Amazon notebook JSON を `【本】<タイトル>.md` へマージし、管理セクションのみ追記して重複を防ぐ。
- 読書ダッシュボード生成ツール (`npm run dashboard`)。Obsidian 読書ノートを集計し、Mermaid ネイティブ版 (`読書ダッシュボード.md`) とブラウザ用リッチ版 (`読書ダッシュボード.html`) を出力する（ジャンル分布・頻出テーマ・四半期推移・ハイライト Top10・日替わりの「今日の一節」）。
- 1コマンド同期 `npm run sync`。取り込み元 (Kindle 実機の `My Clippings.txt` / Desktop・Downloads の `My Clippings*.txt`・`kindle-export-*.json`) から最新の1つを自動選択し、取り込み後にダッシュボードを再生成する（`insight.md` が無い PC では再生成しない）。
- ダッシュボード (Python) のテスト `npm run test:dashboard` と CI ステップ。
- ダッシュボードの出力先が移動に追従する。読書フォルダから Vault の一番上までのどこかに既存の `読書ダッシュボード.md` があればそこへ出力（固定パスなし・2 か所以上にあれば停止。Vault が見つからないときは 1 つ上まで）。

### Changed

### Fixed

- ダッシュボードが「位置No.」の無いハイライト (Kobo / CSV) を数えていなかった。
- 引用候補が3件未満の Vault (使い始め) でダッシュボード生成が `random.sample` の ValueError で落ちていた。

### Changed

- 読書フォルダを固定パスではなく「`【本】` ノートが最も多いフォルダ」として自動検出するよう変更 (`export:obsidian` / `dashboard` 共通。`OBSIDIAN_BOOKS_DIR` / `OBSIDIAN_VAULT` で固定も可)。2026-09 に Vault 内で `読書履歴/` → `プライベート/読書履歴/` へ移動した結果、ダッシュボードの既定パスが空フォルダを指し、日次更新が 09-02 以降止まっていたため。
- **方針転換 (2026-07)**: 読書記録の正本を Obsidian Vault（Bases 本棚 + 生成ダッシュボード）に移行。Supabase 接続を前提とする Phase 1/2 の残作業は凍結（再開条件 = Web 公開・スマホ閲覧の需要）。

### Planned

- Phase 3: ハイライトを起点とした LinkedIn 投稿下書きの生成と読書ストリーク。
- Phase 4: OGP 画像生成・公開ページ・ジャンルレーダー。

## [0.1.0] - 2026-06-06

ISBN を起点に読書履歴を記録する個人向け Web アプリの初期実装。Phase 1 はコード完了（実機検証待ち）、Phase 2 の取り込みパイプラインは雛形まで実装済み。

### Added

- ISBN ルックアップ API (`GET /api/books/lookup?isbn=xxx`)。openBD を優先し、ヒットしない場合は Google Books へフォールバック。
- 本棚機能: 一覧 (`/books`)、新規登録 (`/books/new`、ISBN 入力 → プレビュー → 登録)、詳細・編集 (`/books/[isbn]`、★評価 / 感想 Markdown / 公開トグル / 日付)。
- Supabase Auth による Email magic link ログイン (`/login`、`/auth/callback`) と、`middleware` + Server Action `requireUserId()` の二重認証ガード。
- Drizzle ORM スキーマ: `books` / `reading_logs` / `highlights`（Supabase Postgres）。マイグレーション `drizzle/0000_pink_cerise.sql` を同梱。
- Phase 2 取り込み基盤: zod 中間表現スキーマ (`src/lib/import/types.ts`) と Amazon Web ノートブック用パーサ (`src/lib/import/parsers/amazon-notebook.ts`、Strict / Lenient / 位置抽出)。
- Kindle Web ノートブック (`read.amazon.co.jp/notebook`) をローカルで JSON 化するブックマークレット (`public/bookmarklet/amazon-notebook.js`)。
- Vitest によるユニットテストと fixture（`tests/`）、v8 カバレッジ計測スクリプト。
- 公開リポジトリ向けメタ整備: `LICENSE` (MIT)、`SECURITY.md`、`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`。
- CI: CodeQL 解析と Dependabot 自動マージ（non-major）ワークフロー。

### Changed

- DB クライアントを Lazy Proxy 化し、`DATABASE_URL` 未設定でも import / build / lint / typecheck が通るように（実クエリ時のみ env を要求）。
- GitHub Actions をコミット SHA でピン留めし、サプライチェーンを硬化。

### Fixed

- 認証コールバックのオープンリダイレクト（`next=@evil.com`）を修正し、リダイレクト先を `NEXT_PUBLIC_SITE_URL` ベースに固定 (H-1)。
- `getTrustedOrigin` の本番 Host ヘッダフォールバックを削除し、Host Header Injection を防止 (H-1)。
- 取り込み中間表現で `cover_url` を http(s) スキーム・長さ 2048 に限定し、`data:` / `javascript:` URI を遮断 (M-3)。
- text / note / location / title / author の長さ上限と books / highlights 配列の上限 (10,000) を導入、ASIN / ISBN を正規表現で検証 (CISO レビュー HIGH/MEDIUM/LOW)。
- postcss・esbuild の MEDIUM 脆弱性を `overrides` で解消し、`npm audit` の指摘を削減。

---

> なお、このチェンジログ導入以前の履歴は記録対象外です。詳細は `git log` を参照してください。

[Unreleased]: https://github.com/tsujilab-ai/book-recording/compare/main...HEAD
[0.1.0]: https://github.com/tsujilab-ai/book-recording/commits/main
