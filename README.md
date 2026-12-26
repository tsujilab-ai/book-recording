**日本語** | [English](./README.en.md)

# book-recording

読書履歴を有効に管理し、読書モチベを高めるための個人向けWebアプリ。

保守する人（AI を使わない人を含む）は [`MAINTAINING.md`](./MAINTAINING.md) から読んでください。フォルダの地図・逆引き・確認手順・用語集があります。

## 技術スタック

- **Next.js 16** (App Router, Turbopack)
- **React 19**
- **Tailwind CSS v4**
- **shadcn/ui** (base-ui ベース)
- **Drizzle ORM** + **Supabase Postgres**
- **Supabase Auth** (`@supabase/ssr`) — Email magic link
- **Vercel** デプロイ前提

## 機能

| エンドポイント / ページ | 役割 |
|------------------------|------|
| `/` | ランディングページ |
| `GET /api/books/lookup?isbn=xxx` | openBD → Google Books fallback で書誌取得 |
| `/login` | Email magic link でログイン |
| `/auth/callback` | Supabase OAuth callback |
| `/books` | 自分の本棚一覧（auth required） |
| `/books/new` | ISBN 入力 → プレビュー → 登録 |
| `/books/[isbn]` | 書誌＋読書ログ編集（★ / 感想 / 公開トグル / 日付） |
| `/import` | Kindle My Clippings.txt / Amazon ノートブック JSON から一括取り込み |

## ディレクトリ構成

```
src/
├── app/
│   ├── (app)/               # ナビ付きアプリシェル (route group)
│   │   ├── books/           # 一覧 / 登録 / 詳細
│   │   ├── import/          # Kindle ハイライト取り込みページ
│   │   └── layout.tsx       # sticky ナビヘッダ共通レイアウト
│   ├── api/books/lookup/    # 書誌ルックアップ API
│   ├── auth/callback/       # Supabase 認証 callback
│   ├── login/               # ログインページ
│   └── page.tsx             # ランディングページ
├── components/
│   ├── nav-header.tsx       # アプリナビゲーション
│   └── ui/                  # shadcn/ui コンポーネント
├── db/
│   ├── index.ts             # Drizzle client (Lazy Proxy)
│   └── schema.ts            # books / reading_logs / highlights
├── lib/
│   ├── auth.ts              # requireUserId() ヘルパ
│   ├── books/               # openBD / Google Books / ISBN 正規化
│   ├── import/              # 取り込みパイプライン
│   │   ├── types.ts         # 中間表現スキーマ (zod)
│   │   └── parsers/
│   │       ├── amazon-notebook.ts   # Amazon ノートブック JSON (Strict / Lenient)
│   │       └── my-clippings.ts      # Kindle My Clippings.txt (Strict / Lenient)
│   ├── supabase/            # server / client / middleware
│   └── utils.ts             # cn ユーティリティ
└── middleware.ts            # 認証ガード
drizzle/                     # マイグレーション
public/bookmarklet/          # Kindle Webノートブック抽出ブックマークレット
docs/import/                 # 取り込み経路の DOM 構造調査メモ
tests/                       # Vitest ユニットテスト + fixture
scripts/                     # npm run sync / export:obsidian の本体 (export-obsidian.ts)
tools/dashboard/             # 読書ダッシュボード生成 (Python) とそのテスト
vitest.config.ts             # Vitest 設定
```

## セットアップ

```bash
# 1. 依存インストール
npm install

# 2. 環境変数を埋める
cp .env.example .env.local
#   - NEXT_PUBLIC_SUPABASE_URL          (Supabase Settings → API)
#   - NEXT_PUBLIC_SUPABASE_ANON_KEY     (Supabase Settings → API → anon public)
#   - DATABASE_URL                       (Supabase Settings → Database → Transaction pooler)

# 3. Supabase Auth 設定
#   - Authentication → Providers → Email を有効化（デフォルト ON）
#   - Authentication → URL Configuration → Site URL: http://localhost:3000
#                                          Redirect URLs に http://localhost:3000/** を追加

# 4. DBスキーマを反映
npm run db:push

# 5. 開発サーバ起動
npm run dev
```

> `npm run dev` は既定で同じネットワークの他の端末からも見える状態で起動します。自分の PC だけで使うなら [`MAINTAINING.md`](./MAINTAINING.md) の「開発サーバーを動かすとき」の起動方法を使ってください。

開いたら `/login` から magic link を送り、メールのリンクをクリック → `/books/new` で ISBN を登録。

## スクリプト

| コマンド | 用途 |
|---------|------|
| `npm run dev` | 開発サーバ (Turbopack) |
| `npm run build` | プロダクションビルド |
| `npm run start` | プロダクション起動 |
| `npm run lint` | ESLint |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Vitest (1回実行) |
| `npm run test:watch` | Vitest watch モード |
| `npm run test:coverage` | Vitest + v8 カバレッジ |
| `npm run db:generate` | スキーマからマイグレーション生成 |
| `npm run db:push` | スキーマをDBに直接反映 (開発初期向け) |
| `npm run db:migrate` | マイグレーションを適用 |
| `npm run db:studio` | Drizzle Studio でDBを覗く |
| `npm run sync` | 電子書籍のハイライト (Kindle / Kobo / CSV) を取り込み、ダッシュボードも再生成 (1コマンド同期) |
| `npm run export:obsidian` | ハイライトを Obsidian 読書ノートへ冪等マージ |
| `npm run dashboard` | Obsidian 読書ノートを集計しダッシュボード (md + HTML) を生成 |
| `npm run test:dashboard` | ダッシュボード (Python) のテスト |

### 電子書籍 → Obsidian 同期 (`npm run sync`)

次の取り込み元のハイライトを、
Obsidian vault の `【本】<タイトル>.md` へマージする。既存の手書きノートは改変せず、
`<!-- kindle-highlights:start/end -->` で囲った管理セクションだけを追記する。
各ハイライトは `<!-- kh:ハッシュ -->` マーカーで重複判定するため、何度実行しても増殖しない。

| 取り込み元 | 形式 |
|---|---|
| Kindle | `My Clippings.txt` / Amazon notebook JSON (ブックマークレット出力) |
| 楽天Kobo | 端末の `.kobo\KoboReader.sqlite` (読み取り専用で開き、端末側は書き換えない。Node 22 以上) |
| その他のストア・書き写し | CSV。1行目に列名: `Highlight,Title,Author,Note,Location,Date` (Readwise の CSV 取り込みと同じ)。日本語の `ハイライト,書名,著者,メモ,位置,日付` も可。必須は本文と書名、日付にタイムゾーンが無ければ日本時間 |

```bash
npm run sync                 # 取り込み元・出力先とも自動検出 → ダッシュボード再生成
npm run sync -- --dry-run    # 書き込まずに差分確認
# 手動指定も可
npm run export:obsidian -- --input "My Clippings.txt" --out "<vaultの読書フォルダ>"
npm run sync -- --input highlights.csv   # CSV は自動では選ばないので必ず指定
```

- **取り込み元の自動検出** (`--input` 省略時): 次の中から**最も新しい1つ**を使う
  - Kindle 実機を USB 接続したドライブの `documents\My Clippings.txt` (ドライブとして見える機種のみ)
  - Kobo 実機を USB 接続したドライブの `.kobo\KoboReader.sqlite`
  - Desktop / Downloads の `My Clippings*.txt` と `kindle-export-*.json` (ブックマークレットの保存名)
  - ドライブとして見えない新しい Kindle は、エクスプローラーで本体の `My Clippings.txt` を Desktop へコピーしてから実行する
- **出力先の自動検出** (`--out` 省略時): `OBSIDIAN_BOOKS_DIR` > `OBSIDIAN_VAULT` の中 > Desktop / Documents の vault の順に探し、
  **`【本】` ノートが最も多いフォルダ**を使う。Vault 内で読書フォルダを移動しても追従する (同数の候補が複数あるときは推測せず停止)
- **ダッシュボード**: `tools/dashboard/insight.md` (ローカル専用) がある PC でだけ再生成する。
  無い PC で生成すると内面分析が欠けた版が Obsidian Sync で他の PC に広がるため、その PC の日次更新に任せる

### 読書ダッシュボード

Vault の読書ノート群 (frontmatter + Kindle ハイライト) を解析し、2形式のダッシュボードを
Vault へ出力する。本棚ビジュアル・人格レーダー・ヒートマップ・ジャンル/テーマ横棒・ハイライト Top10・日替わりの「今日の一節」を収録。

- `読書ダッシュボード.md` — 静的 SVG 埋め込み (`読書ダッシュボード_assets/` に出力。プラグイン不要、ライト/ダーク両対応、スマホ幅にも追従)
- `読書ダッシュボード.html` — ブラウザ用リッチ版 (ホバーツールチップ付き)

```bash
npm run dashboard   # 読書フォルダは上と同じ規則で自動検出 (OBSIDIAN_BOOKS_DIR で固定も可)
```

出力先は読書フォルダ。読書フォルダから Vault の一番上 (`.obsidian` のあるフォルダ) までのどこかに `読書ダッシュボード.md` を移しておけば、以後はそこへ出力する
(Vault が見つからないときは 1 つ上まで)
(md・html・`_assets` をまとめて移すこと。html は Obsidian のツリーに出ないのでエクスプローラーで移す。
旧位置に html / `_assets` が残っていれば実行時に WARNING。md が 2 か所以上にあると推測せず停止する)。

タスクスケジューラ等で日次実行すると「今日の一節」が日替わりになる (日付シードのため同日再実行は冪等)。

**年ごとの読了冊数と読書時間** (md のみ)。数え方は上から優先:

1. ノートのプロパティ `読了: 2026-11-29` の年 (`2026/11/29`・`2026-11` も可。読めない値は WARNING を出して下へ)
2. Kindle 本体で 70% 以上読んだ本 (ビジネス書は注・索引で、年版の論点本などは 70〜79% で止まるため)。年は最後に線を引いた日、線が無ければ最後に開いた日。線を引かずに読んだ本も入る
3. Amazon で既読の本 (スマホなど別の端末で読み終えた本・マンガも入る)。年は最後に線を引いた日 → 本体で読んだ形跡があれば最後に開いた日 → 買った日 (推定) の順
4. それ以外は最後に線を引いた日の年で推定

Kindle で 70% 未満の本は「読みかけ」として数えない (基準は `build_dashboard.py` の `KINDLE_FINISHED`) (0% で線のある本は別の端末で読んだとみなし 4 へ)。

Amazon の既読は Amazon「コンテンツと端末の管理」の各本の「その他のアクション」が「未読としてマーク」になっているもの。
Amazon へのログインが要るので自動では取り込まず、ブラウザで読み取って `tools/dashboard/amazon_read.json`
(ローカル専用・gitignore 済) に保存する (手順は MAINTAINING.md)。本体の割合が 0% や記録なしの本の「最後に開いた日」は
同期でまとめて付く日付なので、年の推定には使わない。
日付が一つも無い本は年に入れず冊数だけ添える。

Kindle の記録は、Kindle を USB でつないだ状態で `npm run dashboard` (`npm run sync` も同じ) を実行したときに
本体の `documents/**/*.sdr/*.yjf` を読み取り専用で読み、`tools/dashboard/kindle_progress.json` (ローカル専用・gitignore 済) に保存する。
つないでいない日 (毎朝の自動更新など) はこの記録を使う。本体から消した本も前回の記録が残る。
`.yjf` は Amazon 非公開の形式で、「読んだ割合」「読書時間」は実ファイルの比較から読み取った推定値 (詳細は `tools/dashboard/kindle_progress.py` の先頭)。
ノートと Kindle の書名は全角半角・空白・記号の揺れを吸収して突き合わせ、シリーズ名や出版社名が片側にだけ付く場合は
前方一致で拾う (候補が 1 つに決まるときだけ)。環境変数 `KINDLE_ROOT` で Kindle の場所を指定でき、`none` で読み取りを止める。

## 実装フェーズ

> **2026-07 方針転換**: 読書記録の正本は Obsidian Vault とし、Bases 本棚 + ダッシュボード生成で運用中。
> Supabase 接続を前提とする Phase 1/2 の残作業は凍結 (再開条件 = Web 公開・スマホ閲覧の需要)。

| Phase | 内容 | 状態 |
|-------|------|------|
| **Phase 1** | ISBN登録 → 書誌取得 → 一覧/詳細 → ★/感想 + Auth | ✅ コード完了 / ❄️ 凍結 (Supabase 接続待ち) |
| **Phase 2** | Kindle 一括取り込み (`My Clippings.txt` パーサー + `/import` UI) | ✅ UI 完成 / ❄️ DB upsert は凍結 |
| Phase 3 | LinkedIn 投稿下書き生成 / ストリーク | 未着手 |
| Phase 4 | OGP 画像 / 公開ページ / ジャンルレーダー | 未着手 |
| Phase 5 (任意) | Obsidian / MCP 連携 / 外向け公開 (D-Gmail 連携) | 未着手 |

## ライセンス

個人利用を想定した読書記録アプリ。[MIT License](./LICENSE) で公開。
