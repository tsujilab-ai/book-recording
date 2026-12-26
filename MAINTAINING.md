# 保守ガイド

このリポ（book-recording）を AI を使わずに保守するための案内です。何をするものかは [README.md](README.md) を先に読んでください。

要点だけ先に書くと、このリポには 2 つの顔があります。

- **電子書籍のハイライトを Obsidian（メモアプリ）の読書ノートへ流し込み、読書ダッシュボード（集計ページ）を作るコマンド群**。現在の実運用はこちらです（README の「実装フェーズ」冒頭の注記が現行方針）。
- ISBN で本を登録する Web アプリ（Next.js + Supabase）。コードは完成していますが、Supabase 接続待ちで凍結中です。

## 地図

| 場所 | 中身 | 種類 |
|---|---|---|
| [scripts/](scripts/) | `npm run sync` / `npm run export:obsidian` の本体（export-obsidian.ts）。取り込み元を読んで Obsidian のノートへ書く | コード |
| [src/lib/import/](src/lib/import/) | 取り込み元ごとのパーサー（My Clippings・Amazon ノートブック JSON・CSV・Kobo） | コード |
| [src/lib/export/](src/lib/export/) | ノートの書式・読書フォルダの自動検出・ダッシュボード再生成の可否判定 | コード |
| [tools/dashboard/](tools/dashboard/) | 読書ダッシュボードの生成（Python。標準ライブラリのみ）とそのテスト | コード |
| [src/app/](src/app/)・[src/components/](src/components/)・[src/db/](src/db/)・[src/lib/books/](src/lib/books/)・[src/lib/supabase/](src/lib/supabase/)・[src/middleware.ts](src/middleware.ts) | Web アプリ本体（画面・DB・書誌検索・ログイン）。凍結中 | コード |
| [drizzle/](drizzle/) | DB のマイグレーション（テーブル定義の変更履歴） | 設定・生成物 |
| [public/bookmarklet/](public/bookmarklet/) | Kindle の Web ノートブックから JSON を取り出すブックマークレット（ブラウザのブックマークに登録して使う小さな JavaScript） | コード |
| [tests/](tests/) | Vitest（JavaScript のテストツール）のテストと、テスト用データ（fixtures） | テスト |
| [.github/workflows/](.github/workflows/) | GitHub 上で自動で回る検査（CI）と依存更新の自動マージ | 設定 |
| [docs/](docs/README.md) | 設計・デプロイ・調査メモ。入口は [docs/README.md](docs/README.md) | 文書 |
| [AGENTS.md](AGENTS.md)・[CLAUDE.md](CLAUDE.md) | AI への指示書（下記） | AI への指示書 |

## ファイルの種類

このリポには「普通のコード」「設定」「文書」「AI への指示書」があります。どれもテキストエディタで直せます。

| 種類 | 例 | 何か | 直すときの注意 |
|---|---|---|---|
| 普通のコード | [scripts/export-obsidian.ts](scripts/export-obsidian.ts)・[tools/dashboard/build_dashboard.py](tools/dashboard/build_dashboard.py) | 人が書いたプログラム。AI なしで動く | 直したら「直したあとの確認」を回す |
| 設定 | [package.json](package.json)・[.github/workflows/ci.yml](.github/workflows/ci.yml) | 動き方のスイッチ | ci.yml は GitHub に載せて初めて動くので、手元では中のコマンドを個別に打って確かめる |
| 文書 | [README.md](README.md)・[docs/README.md](docs/README.md) | 人向けの説明 | 下記「文書の食い違い」を参照 |
| AI への指示書 | [AGENTS.md](AGENTS.md)・[CLAUDE.md](CLAUDE.md) | AI に渡す作業手順書（日本語の文章）。CLAUDE.md は AGENTS.md を取り込むだけの 1 行 | プログラムの動きは変わらない。AGENTS.md の先頭ブロックは Next.js が開発サーバー起動時に自動で書き換えることがある（下記） |

## よくある作業（逆引き）

テストの確かめ方は共通で、「直したあとの確認」の 1 と 2（全部 passed）を回します。表の「合わせる所」は、次のコマンドで文言や識別子を探して、出た所を手で合わせます。

```bash
git grep -n "<識別子や文言>" -- tests tools docs README.md README.en.md src scripts
```

| やりたいこと | 触るファイル | 注意 |
|---|---|---|
| CSV の列名を増やす・変える | [src/lib/import/parsers/csv.ts](src/lib/import/parsers/csv.ts) の `COLUMNS` | `tests/lib/import/parsers/csv.test.ts` が `Highlight,Title` などの列名を使っている（`highlight` を別の名前に変えると多数のテストが失敗するのを確認済み）。README.md・README.en.md の CSV 説明と export-obsidian.ts のエラーメッセージ内の列名は手で合わせる |
| 取り込む文字数・件数の上限を変える | [src/lib/import/types.ts](src/lib/import/types.ts)・[src/lib/import/parsers/collect.ts](src/lib/import/parsers/collect.ts)（CSV・Kobo 用）・[src/lib/import/parsers/my-clippings.ts](src/lib/import/parsers/my-clippings.ts)（Kindle の My Clippings.txt 用。題名・著者・本文・件数の上限を別に持つ） | 同じ上限が 3 か所に書いてあり、手で揃える（`git grep -n -a -e "MAX_" -e "10_000" -- src/lib/import` で探す）。`tests/lib/import/parsers/csv.test.ts` の「位置が上限 (100字)」が位置の上限 100 を見ている（99 にすると失敗するのを確認済み）。他の上限を見るテストがあるかは上の grep で探す。docs/dev/architecture.md にも 10,000 件の記述がある |
| ノート 1 行の書式（ハイライトの並び・`kh` マーカー）を変える | [src/lib/export/obsidian.ts](src/lib/export/obsidian.ts) の `renderHighlight` | ダッシュボード側の正規表現 `HL_RE`（[tools/dashboard/build_dashboard.py](tools/dashboard/build_dashboard.py)）が同じ書式を読むので手で合わせる。Python 側のテスト用ノート文字列（tools/dashboard/test_build_dashboard.py）も手で直す |
| 読書フォルダの自動検出の規則を変える | [src/lib/export/locate.ts](src/lib/export/locate.ts)（TypeScript）と [tools/dashboard/vault_locator.py](tools/dashboard/vault_locator.py)（Python） | **同じ規則が 2 つの言語で書かれている**ので両方を直す。検索の深さ（`VAULT_SEARCH_DEPTH`）を 3 から 2 に変えてもテストは失敗しなかった（検出されない）ので、手で確かめる |
| ダッシュボードのジャンル分けを変える | `tools/dashboard/genre_rules.json`（自分用）。無ければ [genre_rules.example.json](tools/dashboard/genre_rules.example.json)（見本）が使われるので、写して書き換える | `{"ジャンル名": ["書名に含まれる語"]}` の形で、上から先に当たったものになる。形が崩れていると止まる。「小説」の名前は指標「物語比率」が数えるので変えない。自分用のファイルは本棚の中身が見えるので、公開するリポには入れない |
| ダッシュボードの頻出テーマを変える | [tools/dashboard/build_dashboard.py](tools/dashboard/build_dashboard.py) の `THEMES` | 自動テストは見ていない。確かめ方は下記「サンプルデータでダッシュボードを作る」 |
| ダッシュボードの見た目を変える | [tools/dashboard/dashboard_template.html](tools/dashboard/dashboard_template.html)・[tools/dashboard/svg_charts.py](tools/dashboard/svg_charts.py) | 自動テストは見た目を確かめない。サンプルデータで生成して、できた HTML をブラウザで開いて目で確かめる |
| 書誌検索（openBD → Google Books）を変える | [src/lib/books/](src/lib/books/) | 外部サービスに接続するため、実サービスでの確認が必要。`npm run typecheck` と `npm run lint` は通すが、検索結果の正しさは確かめられない |
| DB のテーブルを変える | [src/db/schema.ts](src/db/schema.ts) | Supabase に反映した結果はリポの中では確かめられない（実サービスでの確認が必要）。`npm run db:push` / `npm run db:migrate` は接続先の DB を実際に書き換えるので、接続先を確認してから打つ |

## 直したあとの確認

最初に 1 回だけ依存を入れます（Node.js 22 以上。CI も 22 です）。

```bash
npm ci
```

CI（[.github/workflows/ci.yml](.github/workflows/ci.yml)）と同じ順に、次を 1 行ずつ打ちます。

1. `npm test` — TypeScript 側のテスト。全部 passed なら OK
2. `python -m unittest discover -s tools/dashboard -p "test_*.py"` — ダッシュボード（Python）側のテスト。`OK` なら通過（CI は `python3`、Windows は `python`）
3. `npm run lint` — 書き方の検査。error が 0 なら OK（warning は合否に関係しない）
4. `npm run build` — 本番用ビルド。CI は接続先にダミー値を入れて通しています。手元では次のように環境変数を付けます
   - bash: `NEXT_PUBLIC_SUPABASE_URL=https://placeholder.supabase.co NEXT_PUBLIC_SUPABASE_ANON_KEY=placeholder-anon-key npm run build`
   - PowerShell: 先に `$env:NEXT_PUBLIC_SUPABASE_URL = "https://placeholder.supabase.co"` と `$env:NEXT_PUBLIC_SUPABASE_ANON_KEY = "placeholder-anon-key"` を打ち、`npm run build` のあとで `Remove-Item Env:NEXT_PUBLIC_SUPABASE_URL` と `Remove-Item Env:NEXT_PUBLIC_SUPABASE_ANON_KEY` で外す（外さないと同じ窓で動かすアプリがダミーの接続先を見る）
5. `npm run typecheck` — 型の検査。エラーが出なければ OK（4 のあとに打つ。型の生成が build で行われるため）

テストが見ているのは特定の値・境界だけです。上の逆引き表のとおり、テストが見ていない変更（ジャンル分け、検索の深さ、見た目、外部サービスとの接続）は手で確かめてください。

### サンプルデータでダッシュボードを作る

自分の Obsidian には触れず、リポ同梱のテスト用データから試します。次の例は `$HOME/book-sample/books` に書き込むだけです（実在の本棚には書きません）。

1. `npm run export:obsidian -- --input tests/fixtures/my-clippings-valid.txt --out "$HOME/book-sample/books" --dry-run` — まず書き込まずに差分を見る
2. `npm run export:obsidian -- --input tests/fixtures/my-clippings-valid.txt --out "$HOME/book-sample/books"` — サンプルのノートを作る
3. ダッシュボードを作る
   - bash: `OBSIDIAN_BOOKS_DIR="$HOME/book-sample/books" python tools/dashboard/build_dashboard.py`
   - PowerShell: `$env:OBSIDIAN_BOOKS_DIR = "$HOME\book-sample\books"` を打ち、`python tools/dashboard/build_dashboard.py` を打ち、最後に `Remove-Item Env:OBSIDIAN_BOOKS_DIR` で外す。**外し忘れて `npm run sync` や `npm run dashboard` を打つと、本物の Obsidian ではなくサンプルのフォルダに書き込みます**（逆に、本物の読書フォルダを指したまま試すと本物のダッシュボードを上書きします）
4. `$HOME/book-sample/books` にできたダッシュボードの html ファイルをブラウザで開く
5. 終わったら `$HOME/book-sample` フォルダを削除する

**注意**: `npm run dashboard` と `python tools/dashboard/build_dashboard.py` は、`OBSIDIAN_BOOKS_DIR` を設定しないで打つと、Desktop / Documents から本物の読書フォルダを自動で探して、ダッシュボードを上書きします。しかも内面分析ファイルがあるかの確認をしません（その確認は `npm run sync` の中にしかありません）。内面分析ファイルが無い PC で打つと、その節が欠けた版で本物を上書きし、Obsidian Sync で他の PC にも広がります。試すときは必ず上の手順 3 の形（`OBSIDIAN_BOOKS_DIR` をサンプルに向ける）で打ってください。

`npm run sync`（`--dashboard` 付き）は、tools/dashboard 直下に作者のローカル専用の内面分析ファイルが無い PC ではダッシュボードを再生成しません。これは仕様です（理由は [README.md](README.md) の「ダッシュボード」の項目）。

## 開発サーバーを動かすとき

Next.js の開発サーバーは、何も指定しないと**同じネットワークの他の端末からも見える状態**（全インターフェースで待ち受け）で起動します（Next.js のドキュメントで既定値 0.0.0.0 と確認）。自分の PC だけで見るなら次で起動します。

```bash
npm run dev -- --hostname 127.0.0.1
```

ブラウザで http://localhost:3000 を開きます。`127.0.0.1` で開くと、ログインメールの戻り先（既定は http://localhost:3000）と別のサイト扱いになり、ログインが食い違う恐れがあります（コードの戻り先は確認済み。ログインが実際に失敗するかは未確認で、実サービスでの確認が必要）。止めるときは、起動した窓で Ctrl+C を押します。

注意: 開発サーバーを起動すると、Next.js が [AGENTS.md](AGENTS.md) の先頭ブロックに説明文を足して書き換えることがあります（16.3.8 で確認）。これは動作には無関係です。コミットしないよう、起動後に `git diff AGENTS.md` を見て、差分が出ていたら手で元に戻してください。

ログイン・本棚の画面は Supabase への接続設定（[docs/ops/deployment.md](docs/ops/deployment.md)）が要ります。

## 壊れたとき

| 症状 | まず見る所 | よくある原因 |
|---|---|---|
| `npm run sync` が「取り込み元が見つかりません」と止まる | 表示された案内（置くべき場所が出る） | My Clippings.txt を Desktop / Downloads に置いていない。`--input <ファイル>` で直接指定もできる |
| `npm run sync` が「同数のフォルダが複数あり決められません」と止まる | 表示された 2 つのフォルダ | 【本】ノートが同数のフォルダが 2 つある。`--out` か環境変数 `OBSIDIAN_BOOKS_DIR` で指定する |
| ダッシュボードが更新されない | [README.md](README.md) の「ダッシュボード」の項目 | 内面分析ファイルが無い PC では仕様で再生成しない。毎朝の自動実行はリポの外のスクリプトが行い、リポ内には無い。必要なら自分の PC のタスクスケジューラ等で動かす |
| ダッシュボードが「2 か所にある」と止まる | 表示された 2 つのパス | ダッシュボードの md ファイルが読書フォルダから Vault の一番上までの間に 2 か所以上ある。使わない方を消す |
| Amazon の既読を最新にしたい | `tools/dashboard/amazon_read.json` の `fetched` | 自動では更新しない。Claude に「Amazon の既読を取り込んで」と頼む（Claude in Chrome で「コンテンツと端末の管理」の全ページを開き、各本の「その他のアクション」が「未読としてマーク」の本の ASIN と取得日を読み取り、`{"fetched": 日付, "books": {ASIN: {"acquired": "YYYY-MM-DD", "title": 書名}}}` で保存する。Amazon には書き込まない）。画面の作りが変わると読めなくなる |
| 年ごとの冊数に Kindle の記録が入らない | 実行時の「Kindle:」の行 | 「未接続・記録なし」なら Kindle をつないで実行していない。挿した直後はドライブが空に見えることがあるので、エクスプローラーで中身が見えてから実行する。記録は `tools/dashboard/kindle_progress.json`（この PC だけ） |
| 同じ本が 2 冊に数えられる | `kindle_progress.json` の書名とノートのファイル名 | 書名の揺れが大きく突き合わせられていない（ノートと Kindle の本が別々に数えられる）。ノートのファイル名を `kindle_progress.json` の `title` に寄せると 1 冊になる |
| Kobo の取り込みが失敗する | Node.js のバージョン（`node --version`） | Kobo の読み取りは Node.js 22.13 以上が必要（コードのエラーメッセージと同じ。22.0〜22.12 では動かない） |
| CI が赤い | GitHub の Actions 画面で最初に赤くなった手順 | 上の「直したあとの確認」の同じ番号を手元で打って再現する |

## AI なしでは保守できない所

- AGENTS.md の指示が AI に正しく伝わるかは、AI に実際に作業させないと分かりません。AI を使わない運用なら、AGENTS.md は読み飛ばして構いません（プログラムの動きには影響しません）。
- ダッシュボードの内面分析ファイルは、作者が AI に書かせた文章です。ファイルが無い環境ではこの節が欠けた版が出ます。

## 文書の食い違い（未解決）

- [docs/dev/architecture.md](docs/dev/architecture.md) は Supabase を軸にした設計の説明で、Kobo・CSV 取り込みや Obsidian 同期（scripts/・src/lib/export/）を含みません。また画面のパスを `src/app/books/...` と書いていますが、実際は `src/app/(app)/books/...` です。現行の方針は README の「実装フェーズ」冒頭の注記です。
- リンク切れの検査には、いくつか「切れて見えるが正常」なものが残ります。ローカル専用で Git に入らないファイル（todo.md・ダッシュボードの内面分析）への言及、Obsidian 内のダッシュボード md への言及、GitHub 画面でだけ有効な SECURITY.md の相対リンクです。

## 用語集

| 言葉 | 意味 |
|---|---|
| ハイライト | 電子書籍で線を引いた（マーカーした）箇所の文章 |
| Obsidian | Markdown（書式付きテキスト）でメモを書くアプリ。メモの置き場を Vault（保管庫）と呼ぶ |
| 読書ノート（【本】ノート） | Vault の中の `【本】<書名>.md`。1 冊 1 ファイル。ハイライトがここへ流し込まれる |
| `kh` マーカー | ノートの各ハイライト行の末尾にある `<!-- kh:ハッシュ -->`。重複して書かないための目印 |
| My Clippings.txt | Kindle 端末が自動で作るハイライトの書き出しファイル |
| ブックマークレット | ブラウザのブックマークに登録する小さな JavaScript。Kindle の Web ノートブックのハイライトを JSON ファイルにする |
| Kobo | 楽天の電子書籍端末。端末内の KoboReader.sqlite（データベースファイル）を読み取り専用で読む |
| ダッシュボード | 読書ノートを集計した表示ページ（md と html の 2 種類） |
| Supabase | 認証とデータベースを提供する外部サービス（Web アプリ側が使う） |
| Drizzle | データベースの定義とマイグレーションを TypeScript で書くための道具 |
| frontmatter | ファイル先頭の `---` で囲まれた設定部分。読書ノートでは著者や取り込み元を書く |
| CI | GitHub 上でコードの変更ごとに自動で検査を回す仕組み |
| AGENTS.md / CLAUDE.md | AI（Codex や Claude Code）への指示書 |
