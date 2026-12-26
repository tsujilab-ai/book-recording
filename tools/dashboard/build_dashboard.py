# -*- coding: utf-8 -*-
"""読書ダッシュボード生成ツール

Obsidian Vault の「読書履歴」フォルダの全ノートを解析し、2つを出力する:
  1. 読書ダッシュボード.md   — Obsidian 内で見る SVG 埋め込み版
  2. 読書ダッシュボード.html — ブラウザで見るリッチ版
出力先は読書フォルダ。ただし読書フォルダから Vault の一番上までのどこかに既存のダッシュボードがあればそこ (移動に追従)。

使い方:
  npm run dashboard            # または python tools/dashboard/build_dashboard.py
  読書フォルダは自動検出 (vault_locator.py: 【本】ノートが最も多いフォルダ)。
  環境変数 OBSIDIAN_BOOKS_DIR (読書フォルダ) / OBSIDIAN_VAULT (vault) で固定も可能。

「今日の一節」は日付シードのため、同じ日に再実行しても同じ引用になる(日替わり)。
"""
import json
import random
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, date
from pathlib import Path

import kindle_progress as kp
import svg_charts
from vault_locator import dashboard_candidate_dirs, resolve_books_dir, resolve_dashboard_dir

HERE = Path(__file__).parent
VAULT = None  # main() で resolve_books_dir() により決まる (固定パスは持たない)
OUT_DIR = None  # 出力先。main() で resolve_dashboard_dir() により決まる (既定は VAULT)

FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)
# メタ行 = "[位置][ ・ ][YYYY-MM-DD] <!-- kh:… -->" (TS 側 renderHighlight の書式)。
# 位置は Kindle なら "位置No. 295-296"、Kobo は無し、CSV は任意の文字列。日付も無いことがある。
# kh マーカー必須 = 取り込みで書いたものだけ数え、手書きの引用は数えない
HL_RE = re.compile(r"^> (.+?)\n\n([^\n]*?)\s*<!-- kh:[0-9a-f]{10} -->", re.M)
META_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})$")
SOURCE_LABELS = {"kindle": "Kindle", "kobo": "Kobo", "csv": "CSV 取り込み"}

# ---- ジャンル分類（タイトル部分一致、上から先勝ち） ----
# 書名を並べると本棚の中身が見えるので、コードではなく JSON に置く。
# genre_rules.json (自分用) があればそれを、無ければ genre_rules.example.json (見本) を使う
GENRE_FILES = ("genre_rules.json", "genre_rules.example.json")
DEFAULT_GENRE = "教養・その他"

# ---- 頻出テーマ（ハイライト本文にキーワード群を含む件数） ----
THEMES = {
    "人生・生き方": ["人生", "生き方", "生きる"],
    "お金・投資": ["お金", "投資", "資産", "株式", "リターン"],
    "自分・自己": ["自分", "自己"],
    "他者・人間関係": ["他者", "他人", "人間関係"],
    "仕事・キャリア": ["仕事", "キャリア", "働"],
    "幸福・幸せ": ["幸福", "幸せ"],
    "時間": ["時間"],
    "企業・経営": ["企業", "経営", "会社"],
    "経済・市場": ["経済", "市場"],
    "テクノロジー・AI": ["テクノロジー", "技術", "AI", "人工知能", "アルゴリズム"],
    "リスク・不確実性": ["リスク", "不確実", "確率"],
    "成功・成長": ["成功", "成長"],
    "死・有限性": ["死"],
    "脳・心理": ["脳", "心理", "認知", "バイアス"],
    "選択・意思決定": ["選択", "意思決定", "決断"],
    "情報・物語": ["情報", "物語", "ストーリー"],
}

DASHBOARD_STEM = "読書ダッシュボード"
ASSETS_DIRNAME = "読書ダッシュボード_assets"

def clean_highlights(hls):
    """音声入力の途中断片を除去する。

    Kindle の音声検索経由で入った「げんかいひ」「げんかいひよう」のような
    入力途中のプレフィックス断片が大量に残ることがある(実測で1冊70件超)。
    ルール: ①空白正規化で完全一致は1件に ②同じ本の別ハイライトの前方部分に
    一致するものは断片とみなす ③句読点・括弧類を含まない12字以下も断片扱い。
    """
    seen = set()
    uniq = []
    for h in hls:
        key = re.sub(r"\s", "", h["text"])
        if key and key not in seen:
            seen.add(key)
            uniq.append((key, h))
    texts = [k for k, _ in uniq]
    kept = []
    for key, h in uniq:
        if any(t != key and t.startswith(key) for t in texts):
            continue
        if len(key) <= 12 and not re.search(r"[。、！？「」『』（）()]", key):
            continue
        kept.append(h)
    return kept


def load_genre_rules(folder=HERE):
    """{"ジャンル名": ["書名に含まれる語", …]} を読む。壊れていたら ValueError (黙って見本に切り替えない)。"""
    for name in GENRE_FILES:
        path = folder / name
        if not path.is_file():
            continue
        rules = json.loads(path.read_text(encoding="utf-8"))  # JSONDecodeError は ValueError の一種
        if not isinstance(rules, dict) or not all(
            isinstance(keys, list) and all(isinstance(k, str) and k for k in keys) for keys in rules.values()
        ):
            raise ValueError(f'{path}: {{"ジャンル名": ["書名に含まれる語"]}} の形で書いてください')
        return list(rules.items())
    return []


def genre_of(title, rules):
    for g, keys in rules:
        if any(k in title for k in keys):
            return g
    return DEFAULT_GENRE


def meta_date(meta):
    m = META_DATE_RE.search(meta.strip())
    return m.group(1) if m else ""  # 日付なし (CSV / Kobo の一部)


# ノートのプロパティ「読了」(例 2026-11-29)。2026/11/29・2026-11・引用符つきも受け付ける
FINISHED_RE = re.compile(r"""^\s*["']?((?:19|20)\d{2})[-/.]\d{1,2}""")


# Kindle 本体の「読んだ割合」がこれ以上なら読了とみなす。ビジネス書は注・索引で 80〜95%、
# 年版の論点本などは 70〜79% で止まるため、2026-11-29 に本人判断で 80% → 70%
KINDLE_FINISHED = 0.7
KINDLE_SNAPSHOT = HERE / "kindle_progress.json"  # ローカル専用 (gitignore 済)。Kindle 未接続の日はこれを使う
# Amazon「コンテンツと端末の管理」の既読 (ローカル専用・gitignore 済)。Amazon へのログインが要るので自動では更新しない。
# ブラウザで読み取って保存する (手順は MAINTAINING.md)
AMAZON_SNAPSHOT = HERE / "amazon_read.json"


def finished_year(book, kentry=None):
    """読了年と根拠。上から優先:
      ("2026", "exact")  = ノートのプロパティ「読了」
      ("2026", "kindle") = Kindle で KINDLE_FINISHED 以上 (年 = 最後に線を引いた日、線が無ければ最後に開いた日)
      ("2026", "amazon") = Amazon で既読 (スマホなど別の端末で読み終えた本も入る)。
                           年 = 最後に線を引いた日 → 本体で読んだ形跡があれば最後に開いた日 → 取得日 (推定)
      ("",     "reading")= Kindle で KINDLE_FINISHED 未満 (読みかけ。数えない)
      ("2026", "est")    = Kindle の記録が無い (または 0% = 別の端末で読んだ) → 最後に線を引いた年
      ("",     "")       = 年が分からない

    読了が書いてあっても読めない値 (「済」など) は推定に戻す (黙って捨てると数え漏れが見えなくなるので警告)。
    """
    raw = book.get("finished", "")
    m = FINISHED_RE.match(raw)
    if m:
        return m.group(1), "exact"
    if raw.strip():
        print(f"WARNING: 『{book['title']}』の読了「{raw}」を日付として読めません。推定で数えます", file=sys.stderr)
    dates = [h["date"] for h in book["highlights"] if h["date"]]
    last_hl = max(dates)[:4] if dates else ""
    kentry = kentry or {}
    ratio = kentry.get("ratio")
    # 割合が 0 / 無い本の「最後に開いた日」は同期でまとめて付く (2025-02-21 など) ので、本体で読んだ形跡があるときだけ使う
    opened = (kentry.get("last_opened") or "")[:4] if ratio else ""
    # 読了と分かっていて年が分からない本は (年 "", 種別) で返す (数え漏らさず「日付の無い本」に入れる)
    if ratio and ratio >= KINDLE_FINISHED:
        return last_hl or opened, "kindle"
    if kentry.get("amazon_read"):
        return last_hl or opened or (kentry.get("acquired") or "")[:4], "amazon"
    if ratio:
        return "", "reading"
    return (last_hl, "est") if last_hl else ("", "")


MIN_PREFIX_TITLE = 6  # 前方一致で突き合わせる書名の最短 (正規化後の字数)。短い書名は別の本に当たりやすい


def match_kindle(titles, groups):
    """ノートの書名 (正規化済み) と Kindle の記録を突き合わせる。戻り値 = {ノートの番号: 正規化した Kindle 書名}。

    1. 完全一致を先に決める
    2. 残りは前方一致 (どちらかが他方で始まる)。シリーズ名・出版社名が片側にだけ付く揺れを拾う。
       ノートの候補が 1 つに決まり、かつその Kindle の本に関係するノートの中で一致部分が一番長い (=いちばん具体的な)
       ときだけ突き合わせる。年版のない総合ノートのように決められないものは突き合わせない
    """
    matched = {}
    for i, t in enumerate(titles):  # 正規化して同じ書名のノートが複数あれば最初の 1 冊だけ (残りはノート側の重複)
        if t in groups and t not in matched.values():
            matched[i] = t
    left_notes = {i: t for i, t in enumerate(titles) if i not in matched and len(t) >= MIN_PREFIX_TITLE}
    left_kindle = [k for k in groups if k not in matched.values() and len(k) >= MIN_PREFIX_TITLE]

    def overlap(a, b):  # 前方一致なら一致した長さ (= 短い方の長さ)、そうでなければ 0
        return min(len(a), len(b)) if a.startswith(b) or b.startswith(a) else 0

    for i, t in left_notes.items():
        cands = [k for k in left_kindle if overlap(t, k)]
        if len(cands) != 1:
            continue
        k = cands[0]
        others = [overlap(t2, k) for j, t2 in left_notes.items() if j != i]
        if all(overlap(t, k) > o for o in others):
            matched[i] = k
    return matched


def yearly_finished(books, kindle):
    """年ごとの読了冊数と読書時間。Kindle の記録はノートと書名で突き合わせ (同じ本を2回数えない)、
    ノートの無い Kindle の本は割合 KINDLE_FINISHED 以上を最後に開いた年で数える。
    読書時間は読了と数えた年、それ以外は最後に開いた年に足す。"""
    groups = {}  # 正規化した書名 → 割合が最大の記録 (同じ本の別の版をまとめる。読書時間は全部の版を合算)
    for e in (kindle or {}).values():
        t = kp.norm_title(e.get("title", ""))
        if not t:
            continue
        g = groups.get(t)
        total = (g.get("hours") or 0 if g else 0) + (e.get("hours") or 0)
        amazon = [x for x in (g, e) if x and x.get("amazon_read")]  # どれかの版が既読なら既読 (取得日は古い方)
        if g is None or (e.get("ratio") or 0) > (g.get("ratio") or 0):
            g = dict(e)
        g["hours"] = round(total, 2) or None
        if amazon:
            g["amazon_read"], g["acquired"] = True, min(x["acquired"] for x in amazon)
        groups[t] = g
    counts, hours = {}, Counter()
    undated = reading = 0

    def tally(year, kind, e):
        nonlocal undated, reading
        if kind == "reading":
            reading += 1
        elif year:
            counts.setdefault(year, Counter())[kind] += 1
        else:
            undated += 1
        if e and e.get("hours"):
            hours[year or (e.get("last_opened") or "")[:4]] += e["hours"]

    pairs = match_kindle([kp.norm_title(b["title"]) for b in books], groups)
    for i, b in enumerate(books):
        e = groups.pop(pairs[i]) if i in pairs else None
        tally(*finished_year(b, e), e)
    for e in groups.values():  # ノートの無い本 (線を引かずに読んだ本)。判定はノートのある本と同じ規則
        year, kind = finished_year({"title": e.get("title", ""), "finished": "", "highlights": []}, e)
        if kind:
            tally(year, kind, e)
        elif e.get("hours"):  # 読了でも読みかけでもない本 (見本・辞書など) も、計った読書時間は最後に開いた年に足す
            hours[(e.get("last_opened") or "")[:4]] += e["hours"]

    years = sorted(set(counts) | {y for y in hours if y})
    rows = [{"y": y, **{k: counts.get(y, Counter())[k] for k in ("exact", "kindle", "amazon", "est")},
             "hours": round(hours[y], 1) if hours[y] else None} for y in years]
    return {"yearly": rows, "yearlyUndated": undated, "yearlyReading": reading,
            "kindleHours": round(sum(hours.values()), 1), "kindleHoursUnknown": round(hours[""], 1),
            "kindleBooks": len(kindle or {})}


def parse_vault(rules=None):
    if rules is None:
        rules = load_genre_rules()
    books = []
    for p in sorted(VAULT.glob("*.md")):
        if p.stem == DASHBOARD_STEM:
            continue
        text = p.read_text(encoding="utf-8")
        fm = {}
        m = FM_RE.match(text)
        if m:
            for line in m.group(1).splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    fm[k.strip()] = v.strip()
        title = p.stem.replace("【本】", "")
        hls = clean_highlights(
            [{"text": t.strip(), "date": meta_date(meta)} for t, meta in HL_RE.findall(text)]
        )
        body = re.sub(r"<!-- kindle-highlights:start -->.*?(<!-- kindle-highlights:end -->|$)", "", text, flags=re.S)
        body = FM_RE.sub("", body)
        books.append({
            "title": title,
            "author": fm.get("author", ""),
            "source": fm.get("source", "colornote" if "colornote_id" in fm else ""),
            "highlights": hls,
            "memo_chars": len(re.sub(r"\s", "", body)),
            "genre": genre_of(title, rules),
            "finished": fm.get("読了", ""),
        })
    return books


def aggregate(books, kindle=None):
    all_hl = [(b["title"], h["text"], h["date"]) for b in books for h in b["highlights"]]
    genre_books = Counter(b["genre"] for b in books)
    genre_hl = Counter()
    for b in books:
        genre_hl[b["genre"]] += len(b["highlights"])
    # 月・年の集計は日付のあるハイライトだけ (件数・テーマ・本棚は日付なしも含める)
    monthly = Counter(h["date"][:7] for b in books for h in b["highlights"] if h["date"])
    source = Counter(SOURCE_LABELS.get(b["source"], "手書きメモ(ColorNote)") for b in books)
    top_books = sorted(books, key=lambda b: -len(b["highlights"]))[:10]
    theme_counts = {
        name: sum(1 for _, t, _ in all_hl if any(k in t for k in kws))
        for name, kws in THEMES.items()
    }
    themes_sorted = sorted(theme_counts.items(), key=lambda x: -x[1])[:12]

    # ---- 関心の変遷: テーマ×年 ----
    years = sorted({h["date"][:4] for b in books for h in b["highlights"] if h["date"]})
    theme_years = []
    for name, kws in THEMES.items():
        per_year = {y: 0 for y in years}
        for _, t, d in all_hl:
            if d and any(k in t for k in kws):
                per_year[d[:4]] += 1
        total = sum(per_year.values())
        if total:
            theme_years.append({"name": name, "total": total, "years": per_year})
    theme_years.sort(key=lambda x: -x["total"])
    theme_years = theme_years[:8]

    # ---- 読書人格メトリクス ----
    import math
    g_total = sum(genre_books.values())
    entropy = -sum((n / g_total) * math.log2(n / g_total) for n in genre_books.values())
    divergence = round(entropy / math.log2(len(genre_books)) * 100) if len(genre_books) > 1 else 0
    novel_ratio = round(genre_books.get("小説", 0) / g_total * 100)
    hl_counts = sorted((len(b["highlights"]) for b in books), reverse=True)
    top20 = max(1, round(len(hl_counts) * 0.2))
    depth = round(sum(hl_counts[:top20]) / max(1, sum(hl_counts)) * 100)
    active_months = len(monthly)
    span_months = ((int(max(monthly)[:4]) - int(min(monthly)[:4])) * 12
                   + int(max(monthly)[5:7]) - int(min(monthly)[5:7]) + 1) if monthly else 0
    consistency = round(active_months / span_months * 100) if span_months else 0
    persona = [
        {"name": "発散度", "value": divergence,
         "desc": f"ジャンルの散らばり(エントロピー)。100に近いほど雑食。{len(genre_books)}ジャンルに分散"},
        {"name": "物語比率", "value": novel_ratio,
         "desc": "小説が占める割合。構造の本と物語の本の両輪バランス"},
        {"name": "深掘り度", "value": depth,
         "desc": "上位2割の本にハイライトが集中する度合い。刺さった本をとことん掘るタイプか"},
        {"name": "習慣性", "value": consistency,
         "desc": f"記録期間{span_months}か月のうちハイライトを付けた月の割合"},
    ]

    return {
        **yearly_finished(books, kindle),  # 年ごとの読了冊数と読書時間
        "kpi": {
            "books": len(books),
            "highlights": len(all_hl),
            "memoChars": sum(b["memo_chars"] for b in books),
            "span": f"{min(monthly)[:4]}–{max(monthly)[:4]}" if monthly else "—",
        },
        "genres": [{"name": g, "books": genre_books[g], "hl": genre_hl[g]}
                   for g, _ in sorted(genre_books.items(), key=lambda x: -x[1])],
        "monthly": [{"m": m, "n": monthly[m]} for m in sorted(monthly)],
        "source": [{"name": k, "n": v} for k, v in source.most_common()],
        "topBooks": [{"title": b["title"], "author": b["author"], "n": len(b["highlights"])} for b in top_books],
        "themes": [{"name": n, "n": c} for n, c in themes_sorted],
        "themeYears": {"years": years, "rows": theme_years},
        "persona": persona,
        "shelf": [{"genre": b["genre"], "n": len(b["highlights"])} for b in books],
        "quotes": [{"b": t, "t": txt, "d": d} for t, txt, d in all_hl if 20 <= len(txt) <= 220],
    }


def script_safe_json(data):
    """<script> 内へそのまま埋め込める JSON 文字列を返す。

    書名・引用に "</script>" や "<!--" があると HTML パーサがそこで script を閉じる。
    "<" を \\u003c にすれば JSON としても JS としても同じ文字列に戻る
    ("<\\/" は "<!--" を防げず、"<\\!--" は JSON として不正になる)。
    """
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def build_html(data):
    tpl = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
    html = tpl.replace("/*__DATA__*/null", script_safe_json(data))
    out = OUT_DIR / f"{DASHBOARD_STEM}.html"
    out.write_text(html, encoding="utf-8")
    return out


def build_svgs(data):
    """Obsidian 埋め込み用の SVG 一式を Vault の assets フォルダに出力する。"""
    assets = OUT_DIR / ASSETS_DIRNAME
    assets.mkdir(exist_ok=True)
    colors = svg_charts.genre_colors(data["genres"])
    files = {
        "bookshelf.svg": svg_charts.bookshelf(data["shelf"], colors),
        "persona_radar.svg": svg_charts.persona_radar(data["persona"]),
        "theme_year_heatmap.svg": svg_charts.theme_year_heatmap(data["themeYears"]),
        "heatmap_calendar.svg": svg_charts.calendar_heatmap(data["monthly"]),
        "genre_bars.svg": svg_charts.hbar(
            [{"name": g["name"], "n": g["books"], "label": f"{g['books']}冊 · {g['hl']}件"}
             for g in data["genres"]], colors),
        "theme_bars.svg": svg_charts.hbar(
            [{"name": t["name"], "n": t["n"]} for t in data["themes"]]),
    }
    for name, svg in files.items():
        (assets / name).write_text(svg, encoding="utf-8")
    return assets, len(files)


def embed(name):
    return f"![[{ASSETS_DIRNAME}/{name}]]"


def source_revision():
    """生成に使ったコード側のリビジョンを "branch@hash" 形式で返す。

    ブランチを切り替えたまま日次タスクが走ると、古いコードが Vault の生成物を
    上書きする(2026-08-20 実発生: main から離れていた間に SVG 未対応版が
    ダッシュボードを上書きした)。生成物自身に出所を刻んでおくと、翌朝ノートを
    開いた時点で気づける。git が無い/リポ外での実行も想定して unknown で続行する。
    """
    def git(*args):
        return subprocess.run(["git", "-C", str(HERE), *args],
                              capture_output=True, text=True, timeout=5)

    try:
        branch = git("rev-parse", "--abbrev-ref", "HEAD")
        commit = git("rev-parse", "--short", "HEAD")
        if branch.returncode or commit.returncode:
            return "unknown"
        rev = f"{branch.stdout.strip()}@{commit.stdout.strip()}"
        dirty = git("status", "--porcelain")
        if dirty.returncode == 0 and dirty.stdout.strip():
            rev += "+dirty"
        return rev
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def insight_section(data):
    """tools/dashboard/insight.md (AI 執筆の質的内面分析) を埋め込む。

    insight.md は gitignore 済みのローカル専用ファイルのため、クローン直後や
    誤削除で不在になりうる。不在を黙ってスキップすると日次自動生成が欠落を
    毎朝上書き固定化する(2026-07-22 実発生)ので、出力にも stderr にも警告を出す。
    """
    path = HERE / "insight.md"
    if not path.is_file():
        print(f"WARNING: {path} が見つかりません。内面分析セクションは欠落します。", file=sys.stderr)
        return (
            "\n## 読書から見える内面\n\n"
            "> [!warning] insight.md が見つからないため、このセクションを生成できませんでした\n"
            f"> `{path}` はローカル専用ファイル(gitignore 済)です。"
            "誤って削除された可能性があります。Claude に再執筆を依頼してください。\n"
        )
    body = re.sub(r"<!--.*?-->\s*", "", path.read_text(encoding="utf-8"), flags=re.S).strip()
    return f"\n## 読書から見える内面\n\n{body}\n"


def yearly_section(data):
    """年ごとの読了冊数と読書時間の表。数え方 (優先順) と、数えていない本の冊数を添える。"""
    head = "\n## 年ごとの読了冊数\n\n"
    how = ("数え方（上から優先）: ① ノートのプロパティ `読了: 2026-11-29` の年 "
           f"② Kindle 本体で {KINDLE_FINISHED:.0%} 以上読んだ本（年は最後に線を引いた日、線が無ければ最後に開いた日。"
           "線を引かずに読んだ本も入る） ③ Amazon で既読の本（スマホなど別の端末で読んだ本も入る。"
           "年は最後に線を引いた日 → 本体で最後に開いた日 → 買った日の順で、買った日の年は推定） "
           "④ それ以外は最後に線を引いた日の年で推定。")
    notes = []
    if data["yearlyReading"]:
        notes.append(f"Kindle で {KINDLE_FINISHED:.0%} 未満の読みかけ {data['yearlyReading']} 冊は数えていない。")
    if data["yearlyUndated"]:
        notes.append(f"日付の無い {data['yearlyUndated']} 冊（手書きメモだけの本など）は表に入れていない。")
    if data["kindleHours"]:
        unknown = data.get("kindleHoursUnknown") or 0
        notes.append(f"読書時間は Kindle 本体が計った時間（推定）で、合計 {data['kindleHours']:.1f} 時間"
                     + (f"（うち年の分からない {unknown:.1f} 時間は表に入れていない）" if unknown else "")
                     + "。読了と数えた本はその年、読みかけは最後に開いた年に足している。")
    else:
        notes.append("Kindle の記録はまだ無い（Kindle をつないで `npm run dashboard` か `npm run sync` を実行すると取り込む）。")
    rest = "\n\n" + "\n".join(f"- {n}" for n in notes)
    if not data["yearly"]:
        return head + "まだ数えられる本がありません。" + how + rest + "\n"
    def hours(r):
        return "—" if r["hours"] is None else f"{r['hours']:.1f}"

    rows = "\n".join(
        f"| {r['y']} | {r['exact'] + r['kindle'] + r['amazon'] + r['est']} | {r['exact']} | {r['kindle']} "
        f"| {r['amazon']} | {r['est']} | {hours(r)} |"
        for r in data["yearly"]
    )
    table = (f"| 年 | 冊数 | うち読了日あり | うち Kindle {KINDLE_FINISHED:.0%}以上 | うち Amazon 既読 | うち推定（線） | 読書時間(h) |\n"
             "|---|--:|--:|--:|--:|--:|--:|\n")
    return head + how + rest + "\n\n" + table + rows + "\n"


def build_md(data):
    rng = random.Random(date.today().isoformat())  # 日替わりシード(同日は同じ引用)
    picks = rng.sample(data["quotes"], min(3, len(data["quotes"])))  # 使い始めは3件に満たない
    kpi = data["kpi"]

    md = f"""# 📚 読書ダッシュボード

> [!summary] サマリー
> **{kpi['books']}冊** のノート ・ **{kpi['highlights']}件** のハイライト ・ 手書きメモ **{kpi['memoChars']:,}字** ・ 記録期間 **{kpi['span']}**
>
> 更新: {datetime.now().strftime('%Y-%m-%d %H:%M')}（`npm run dashboard` で再生成） ・ 生成元 `{source_revision()}`

## 今日の一節

""" + "\n\n".join(
        f"> [!quote] 『{p['b']}』" + (f"（{p['d']}）" if p["d"] else "") + f"\n> {p['t']}"
        for p in picks
    ) + f"""

## 私の本棚

背表紙の高さ＝ハイライト数、色＝ジャンル。左からジャンルの冊数順。

{embed('bookshelf.svg')}
{yearly_section(data)}
## 読書人格メトリクス

{embed('persona_radar.svg')}

| 指標 | スコア | 意味 |
|---|--:|---|
""" + "\n".join(
        f"| **{p['name']}** | {p['value']} | {p['desc']} |"
        for p in data["persona"]
    ) + f"""

## 関心の変遷（テーマ×年）

線を引いたテーマが年ごとにどう動いたか。数字はハイライト件数。

{embed('theme_year_heatmap.svg')}

## ジャンル分布

棒＝冊数、右の数字＝冊数とハイライト件数。色は本棚と同じ。

{embed('genre_bars.svg')}

## 読書ヒートマップ（月別）

線を引いた月ほど濃い。枠だけのマスはハイライト 0 の月。

{embed('heatmap_calendar.svg')}

## ハイライト頻出テーマ

{embed('theme_bars.svg')}
""" + """

## ハイライトが多い本 Top10

| 本 | 件数 |
|---|--:|
""" + "\n".join(
        f"| [[【本】{b['title']}\\|{b['title']}]] | {b['n']} |"
        for b in data["topBooks"]
    ) + "\n" + insight_section(data)

    out = OUT_DIR / f"{DASHBOARD_STEM}.md"
    out.write_text(md, encoding="utf-8")
    return out


def load_kindle():
    """Kindle がつながっていれば読書状態を読み直して保存、つながっていなければ前回の記録を使う。
    読み取りに失敗してもダッシュボード全体は止めない (前回の記録に戻る)。"""
    root = kp.find_kindle_root()
    if root:
        try:
            kindle, n, broken = kp.refresh(KINDLE_SNAPSHOT, root)
            print(f"Kindle: {root} から {n} 冊の読書状態を読み取り" + (f"（読めない {broken} 件）" if broken else ""))
            return kindle
        except Exception as e:  # Kindle の読み取りでダッシュボード全体を止めない (想定外の壊れ方も含む)
            print(f"WARNING: Kindle の読み取りに失敗しました ({e!r})。前回の記録を使います", file=sys.stderr)
    kindle = kp.load(KINDLE_SNAPSHOT)
    print(f"Kindle: 未接続。前回の記録 {len(kindle)} 冊を使います" if kindle
          else "Kindle: 未接続・記録なし（つないで実行すると読書状態を取り込みます）")
    return kindle


def main():
    global VAULT, OUT_DIR
    try:
        VAULT, how = resolve_books_dir()  # 存在確認込み (無ければ LookupError)
        OUT_DIR = resolve_dashboard_dir(VAULT, DASHBOARD_STEM)
    except LookupError as e:
        sys.exit(f"ERROR: {e}")
    print(f"読書フォルダ: {VAULT} ({how})")
    print(f"出力先: {OUT_DIR}")
    # 移動の取り残し (Obsidian のツリーに出ない html は特に残りやすい)。同名 assets が 2 つあると埋め込みが曖昧になる
    for d in dashboard_candidate_dirs(VAULT):
        if d == OUT_DIR:
            continue
        for stale in (d / f"{DASHBOARD_STEM}.html", d / ASSETS_DIRNAME):
            if stale.exists():
                print(f"WARNING: 旧出力が残っています。消してください: {stale}", file=sys.stderr)
    try:
        rules = load_genre_rules()
    except ValueError as e:
        sys.exit(f"ERROR: ジャンル分けの設定を読めません: {e}")
    books = parse_vault(rules)
    if not books:
        sys.exit(f"ERROR: {VAULT} に本のノートが見つかりません。")
    amazon = kp.load_amazon(AMAZON_SNAPSHOT)
    print(f"Amazon: 既読 {len(amazon)} 冊の記録を使います" if amazon else "Amazon: 既読の記録なし")
    data = aggregate(books, kindle=kp.merge_amazon(load_kindle(), amazon))
    assets_dir, n_svgs = build_svgs(data)
    md_path = build_md(data)
    html_path = build_html(data)
    print(f"OK: {data['kpi']['books']}冊 / {data['kpi']['highlights']}ハイライトを集計")
    print(f"  -> {md_path}")
    print(f"  -> {html_path}")
    print(f"  -> {assets_dir} (SVG {n_svgs}枚)")


if __name__ == "__main__":
    main()
