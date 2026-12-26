# -*- coding: utf-8 -*-
"""build_dashboard のノート読み取りのテスト。

ノートの書式は TS 側 src/lib/export/obsidian.ts の renderHighlight / buildNewNote が書くもの。
実行: npm run test:dashboard
"""
import json
import tempfile
import unittest
from pathlib import Path

import build_dashboard as bd

KINDLE_NOTE = """---
author: 試験 太郎
source: kindle
---

# 架空の勇気の本

<!-- kindle-highlights:start -->
## Kindleハイライト

> 位置つきの一文です。

位置No. 295-296 ・ 2023-09-04 <!-- kh:0123456789 -->
<!-- kindle-highlights:end -->
"""

# Kobo / CSV は位置が無い (あっても "p.12" のような任意の文字列)。
# 本文は句読点入りにする (clean_highlights が句読点なし12字以下を断片として捨てるため)
KOBO_NOTE = """---
source: kobo
---

# 本B

<!-- kindle-highlights:start -->
## Kindleハイライト

> 位置なしの一文です。

2024-03-01 <!-- kh:abcdefabcd -->

> 任意の位置の一文です。

p.12 ・ 2024-03-02 <!-- kh:abcdef0000 -->

> 日付の無い一文です。

p.30 <!-- kh:abcdef1111 -->
<!-- kindle-highlights:end -->
"""

# 位置も日付も無い CSV 取り込みと、kh マーカーの無い手書きの引用 (後者は数えない)
CSV_NOTE = """---
source: csv
---

# 本C

> 位置も日付も無い一文です。

<!-- kh:cccccccccc -->

> 手書きで写した一文です。

2024-05-01 に読んだ
"""


class ParseVaultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "【本】架空の勇気の本.md").write_text(KINDLE_NOTE, encoding="utf-8")
        (root / "【本】本B.md").write_text(KOBO_NOTE, encoding="utf-8")
        (root / "【本】本C.md").write_text(CSV_NOTE, encoding="utf-8")
        (root / "【本】手書き.md").write_text("# 手書き\n\nメモだけ", encoding="utf-8")
        self._saved = (bd.VAULT, bd.OUT_DIR)
        bd.VAULT = bd.OUT_DIR = root

    def tearDown(self):
        bd.VAULT, bd.OUT_DIR = self._saved
        self.tmp.cleanup()

    def test_位置の無いハイライトも数える(self):
        books = {b["title"]: b for b in bd.parse_vault()}
        self.assertEqual(len(books["架空の勇気の本"]["highlights"]), 1)
        self.assertEqual(
            [h["date"] for h in books["本B"]["highlights"]], ["2024-03-01", "2024-03-02", ""]
        )

    def test_日付が無くても数え_kh_マーカーの無い手書き引用は数えない(self):
        books = {b["title"]: b for b in bd.parse_vault()}
        self.assertEqual([h["text"] for h in books["本C"]["highlights"]], ["位置も日付も無い一文です。"])
        kpi = bd.aggregate(bd.parse_vault())["kpi"]
        self.assertEqual(kpi["highlights"], 5)
        self.assertEqual(kpi["span"], "2023–2024")

    def test_日付付きハイライトが0件でも集計できる(self):
        for p in Path(bd.VAULT).glob("*.md"):
            if p.stem != "【本】本C":
                p.unlink()
        data = bd.aggregate(bd.parse_vault())
        self.assertEqual(data["kpi"]["highlights"], 1)
        self.assertEqual(data["kpi"]["span"], "—")
        self.assertEqual(data["monthly"], [])
        # main() と同じ3段 (SVG・md・HTML) が落ちずに書けること
        bd.build_svgs(data)
        bd.build_md(data)
        bd.build_html(data)

    def test_取り込み元をストア別に集計する(self):
        source = {s["name"]: s["n"] for s in bd.aggregate(bd.parse_vault())["source"]}
        self.assertEqual(source, {"Kindle": 1, "Kobo": 1, "CSV 取り込み": 1, "手書きメモ(ColorNote)": 1})

    def test_引用候補が3件未満でも生成できる(self):
        # 使い始めの人の Vault。以前は random.sample が ValueError で落ちていた
        md = bd.build_md(bd.aggregate(bd.parse_vault())).read_text(encoding="utf-8")
        self.assertIn("## 今日の一節", md)
        self.assertNotIn("Kindle ハイライト", md)


def kindle_note(dates, finished=None):
    """日付つきハイライトを並べた架空ノート。finished はプロパティ「読了」の値 (None なら行ごと無し)。"""
    fm = "source: kindle\n" + (f"読了: {finished}\n" if finished is not None else "")
    body = "\n\n".join(
        f"> 架空の一文その{i}です。\n\n位置No. {i} ・ {d} <!-- kh:{i:010d} -->" for i, d in enumerate(dates)
    )
    return f"---\n{fm}---\n\n# 架空\n\n<!-- kindle-highlights:start -->\n{body}\n<!-- kindle-highlights:end -->\n"


class YearlyFinishedTest(unittest.TestCase):
    """年ごとの読了冊数: プロパティ「読了」があればその年 (正確)、無ければ最後に線を引いた年 (推定)。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._saved = (bd.VAULT, bd.OUT_DIR)
        bd.VAULT = bd.OUT_DIR = self.root

    def tearDown(self):
        bd.VAULT, bd.OUT_DIR = self._saved
        self.tmp.cleanup()

    def put(self, name, text):
        (self.root / f"【本】{name}.md").write_text(text, encoding="utf-8")

    def yearly(self):
        data = bd.aggregate(bd.parse_vault())
        return {r["y"]: (r["exact"], r["est"]) for r in data["yearly"]}, data["yearlyUndated"]

    def test_読了があればその年で数える(self):
        self.put("A", kindle_note(["2023-12-30"], finished="2024-01-05"))
        self.assertEqual(self.yearly(), ({"2024": (1, 0)}, 0))

    def test_読了が無ければ最後に線を引いた年で推定する(self):
        self.put("A", kindle_note(["2023-11-01", "2024-02-01"]))
        self.assertEqual(self.yearly(), ({"2024": (0, 1)}, 0))

    def test_日付も読了も無い本は年に入れず別に数える(self):
        self.put("A", kindle_note(["2023-11-01"]))
        self.put("手書き", "# 手書き\n\nメモだけ")
        self.assertEqual(self.yearly(), ({"2023": (0, 1)}, 1))

    def test_読了の書き方の揺れを受け付ける(self):
        self.put("A", kindle_note([], finished="2025/3/1"))
        self.put("B", kindle_note([], finished='"2025-04-02"'))
        self.put("C", kindle_note([], finished="2025-05"))
        self.assertEqual(self.yearly(), ({"2025": (3, 0)}, 0))

    def test_読めない読了は推定に戻す(self):
        self.put("A", kindle_note(["2023-11-01"], finished="済"))
        self.put("B", kindle_note(["2024-11-01"], finished=""))
        self.assertEqual(self.yearly(), ({"2023": (0, 1), "2024": (0, 1)}, 0))

    def test_年は古い順に並ぶ(self):
        self.put("A", kindle_note(["2025-01-01"]))
        self.put("B", kindle_note(["2023-01-01"]))
        data = bd.aggregate(bd.parse_vault())
        self.assertEqual([r["y"] for r in data["yearly"]], ["2023", "2025"])

    def test_md_に年ごとの表が出る(self):
        self.put("A", kindle_note(["2023-11-01"]))
        self.put("B", kindle_note([], finished="2023-12-01"))
        self.put("手書き", "# 手書き\n\nメモだけ")
        md = bd.build_md(bd.aggregate(bd.parse_vault())).read_text(encoding="utf-8")
        self.assertIn("## 年ごとの読了冊数", md)
        self.assertIn("| 2023 | 2 | 1 | 0 | 0 | 1 | — |", md)
        self.assertIn("日付の無い 1 冊", md)

    def test_数えられる本が無くても_md_が書ける(self):
        self.put("手書き", "# 手書き\n\nメモだけ")
        md = bd.build_md(bd.aggregate(bd.parse_vault())).read_text(encoding="utf-8")
        self.assertIn("## 年ごとの読了冊数", md)
        self.assertNotIn("| 年 |", md)


def kentry(title, ratio, last="2026-01-01", hours=None):
    return {"title": title, "ratio": ratio, "hours": hours, "last_opened": last}


class KindleYearlyTest(unittest.TestCase):
    """Kindle の読んだ割合: 80% 以上は読了 (年 = 最後の線、無ければ最後に開いた日)、未満は読みかけで数えない。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._saved = (bd.VAULT, bd.OUT_DIR)
        bd.VAULT = bd.OUT_DIR = self.root
        # 実際の Vault には必ずノートがある (main() は 0 冊なら止まる)。日付の無い手書きメモを 1 冊置く
        self.put("手書き", "# 手書き\n\nメモだけ")

    def tearDown(self):
        bd.VAULT, bd.OUT_DIR = self._saved
        self.tmp.cleanup()

    def put(self, name, text):
        (self.root / f"【本】{name}.md").write_text(text, encoding="utf-8")

    def data(self, kindle):
        return bd.aggregate(bd.parse_vault(), kindle=kindle)

    def yearly(self, kindle):
        d = self.data(kindle)
        return {r["y"]: (r["exact"], r["kindle"], r["est"]) for r in d["yearly"]}, d["yearlyReading"]

    def test_基準は70パーセント_境目の前後(self):
        # 2026-11-29 本人判断で 80% → 70%。ビジネス書・年版の論点本が 70〜79% で止まるため
        self.put("A", kindle_note(["2025-03-01"]))
        self.put("B", kindle_note(["2025-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("A", 0.70), "B0B": kentry("B", 0.69)}),
                         ({"2025": (0, 1, 0)}, 1))

    def test_基準以上は最後に線を引いた年で読了(self):
        self.put("A", kindle_note(["2025-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("A", 0.92, last="2026-02-01")}), ({"2025": (0, 1, 0)}, 0))

    def test_基準未満は読みかけで数えない(self):
        self.put("A", kindle_note(["2025-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("A", 0.22)}), ({}, 1))

    def test_ノートの無い本は最後に開いた年で数える(self):
        self.assertEqual(self.yearly({"B0X": kentry("線を引かなかった本", 1.01, last="2024-08-22")}),
                         ({"2024": (0, 1, 0)}, 0))

    def test_ノートの無い読みかけは読みかけに数える(self):
        self.assertEqual(self.yearly({"B0X": kentry("途中の本", 0.5)}), ({}, 1))

    def test_読了プロパティは_Kindle_より優先(self):
        self.put("A", kindle_note(["2025-03-01"], finished="2025-04-01"))
        self.assertEqual(self.yearly({"B0A": kentry("A", 0.3)}), ({"2025": (1, 0, 0)}, 0))

    def test_0パーセントで線がある本は別の端末で読んだとみなし推定に戻す(self):
        self.put("A", kindle_note(["2025-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("A", 0.0)}), ({"2025": (0, 0, 1)}, 0))

    def test_割合が無いか0の_Kindle_だけの本は無視(self):
        self.assertEqual(self.yearly({"B0X": kentry("見本", 0.0), "B0Y": kentry("辞書", None)}), ({}, 0))

    def test_書名の全角空白の違いでも同じ本として1冊に数える(self):
        self.put("架空 の本", kindle_note(["2025-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("架空　の本", 0.95)}), ({"2025": (0, 1, 0)}, 0))

    def test_Kindle_側の書名にシリーズ名が付いていても1冊に数える(self):
        self.put("架空の少女は旅に出る", kindle_note(["2024-09-04"]))
        self.assertEqual(self.yearly({"B0A": kentry("架空の少女は旅に出る 「架空の少女」シリーズ", 0.98)}),
                         ({"2024": (0, 1, 0)}, 0))

    def test_ノート側の書名に出版社名が付いていても1冊に数える(self):
        self.put("サンプル・インベスター 最強の (架空パブリッシング)", kindle_note(["2024-03-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("サンプル・インベスター　最強の", 0.84)}),
                         ({"2024": (0, 1, 0)}, 0))

    def test_候補が複数なら突き合わせない(self):
        # 年版のない総合ノートは 2024 版・2025 版のどちらとも決められない → ノートは推定、Kindle の 2 冊は別に数える
        self.put("架空社が読む経営の論点", kindle_note(["2025-12-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("架空社が読む経営の論点2024", 0.96, last="2024-01-08"),
                                      "B0B": kentry("架空社が読む経営の論点2025", 0.85, last="2025-02-10")}),
                         ({"2024": (0, 1, 0), "2025": (0, 1, 1)}, 0))

    def test_総合ノートと年版ノートがあれば年版ノートと突き合わせる(self):
        self.put("A.B. サンプル 業界別 経営アジェンダ", kindle_note(["2024-02-12"]))
        self.put("A.B. サンプル 業界別 経営アジェンダ 2026", kindle_note(["2025-12-09"]))
        self.assertEqual(
            self.yearly({"B0A": kentry("A.B. サンプル　業界別 経営アジェンダ 2026 (架空新聞出版)", 1.0, last="2025-12-09")}),
            ({"2024": (0, 0, 1), "2025": (0, 1, 0)}, 0))

    def test_書名が完全に一致する組を先に決める(self):
        self.put("架空の幸運の法則 (架空文庫)", kindle_note(["2023-09-10"]))
        self.put("架空の幸運の法則", kindle_note(["2023-09-10"]))
        self.assertEqual(self.yearly({"B0A": kentry("架空の幸運の法則 (架空文庫)", 0.63)}),
                         ({"2023": (0, 0, 1)}, 1))

    def test_短すぎる書名は前方一致で突き合わせない(self):
        self.put("人生", kindle_note(["2024-01-01"]))
        self.assertEqual(self.yearly({"B0A": kentry("人生の教養", 0.9, last="2025-01-01")}),
                         ({"2024": (0, 0, 1), "2025": (0, 1, 0)}, 0))

    def test_正規化すると同じ書名のノートが2冊あっても落ちない(self):
        # 1 冊目にだけ Kindle の記録を付け、2 冊目は推定 (同じ本のノートが 2 つあるのはノート側の重複)
        self.put("ＡＩの本", kindle_note(["2025-03-01"]))
        self.put("AIの本", kindle_note(["2025-04-01"]))
        d = self.data({"B0A": kentry("AIの本", 0.9, hours=2.0)})
        self.assertEqual({r["y"]: (r["kindle"], r["est"], r["hours"]) for r in d["yearly"]}, {"2025": (1, 1, 2.0)})

    def test_同じ本の別の版の読書時間は合算する(self):
        d = self.data({"B0A": kentry("同じ本", 0.9, last="2026-01-01", hours=3.0),
                       "B0B": kentry("同じ本", 0.05, last="2026-01-01", hours=0.5)})
        self.assertEqual([(r["kindle"], r["hours"]) for r in d["yearly"]], [(1, 3.5)])

    def test_割合の無い本の読書時間もノートの有無に関係なく足す(self):
        # Codex #127 指摘: ノートがあると 2.5 時間、無いと 0 時間になっていた
        rec = kentry("割合なし", None, last="2026-03-01", hours=2.5)
        without_note = self.data({"B0A": rec})
        self.put("割合なし", kindle_note(["2026-03-01"]))
        with_note = self.data({"B0A": rec})
        self.assertEqual(without_note["kindleHours"], 2.5)
        self.assertEqual(with_note["kindleHours"], 2.5)
        self.assertEqual([r["hours"] for r in without_note["yearly"]], [2.5])
        self.assertEqual(without_note["yearlyReading"], 0)  # 冊数には入れない

    def test_年の分からない読書時間は注記に分けて出す(self):
        d = self.data({"B0A": kentry("途中", 0.3, last="", hours=1.5),
                       "B0B": kentry("昔の本", 1.0, last="2024-01-01", hours=2.0)})
        md = bd.build_md(d).read_text(encoding="utf-8")
        self.assertIn("合計 3.5 時間", md)
        self.assertIn("年の分からない 1.5 時間", md)

    def amz(self, title, ratio, last="2026-01-01", acquired="2024-06-03", hours=None):
        return {**kentry(title, ratio, last=last, hours=hours), "amazon_read": True, "acquired": acquired}

    def test_Amazon_既読は基準未満でも読了_年は最後の線(self):
        self.put("A", kindle_note(["2025-03-01"]))
        d = self.data({"B0A": self.amz("A", 0.3)})
        self.assertEqual({r["y"]: (r["kindle"], r["amazon"], r["est"]) for r in d["yearly"]}, {"2025": (0, 1, 0)})
        self.assertEqual(d["yearlyReading"], 0)

    def test_Kindle_で基準以上なら_Amazon_既読でも_Kindle_に1冊(self):
        self.assertEqual({r["y"]: (r["kindle"], r["amazon"]) for r in self.data(
            {"B0A": self.amz("本", 0.95, last="2026-02-01")})["yearly"]}, {"2026": (1, 0)})

    def test_Amazon_既読で本体では読んでいない本は取得年(self):
        # 本体の割合 0 / 記録なしの「最後に開いた日」は同期でまとめて付くので使わない
        d = self.data({"B0A": self.amz("スマホで読んだ本", 0.0, last="2025-02-21", acquired="2022-05-09"),
                       "B0B": self.amz("古い本", None, last="", acquired="2023-03-25")})
        self.assertEqual({r["y"]: r["amazon"] for r in d["yearly"]}, {"2022": 1, "2023": 1})

    def test_Amazon_既読で本体でも途中まで読んだ本は最後に開いた年(self):
        d = self.data({"B0A": self.amz("途中から別端末", 0.4, last="2025-07-01", acquired="2022-05-09")})
        self.assertEqual({r["y"]: r["amazon"] for r in d["yearly"]}, {"2025": 1})

    def test_Amazon_既読の列が表に出る(self):
        md = bd.build_md(self.data({"B0A": self.amz("本", 0.0, acquired="2024-06-03")})).read_text(encoding="utf-8")
        self.assertIn("| 2024 | 1 | 0 | 0 | 1 | 0 | — |", md)
        self.assertIn("Amazon 既読", md)

    def test_読書時間は読了の年か最後に開いた年に足す(self):
        self.put("A", kindle_note(["2025-03-01"]))
        d = self.data({"B0A": kentry("A", 0.9, last="2026-01-01", hours=3.0),
                       "B0B": kentry("途中", 0.3, last="2026-05-01", hours=1.5),
                       "B0C": kentry("昔の本", 1.0, last="2024-01-01", hours=2.0)})
        self.assertEqual({r["y"]: r["hours"] for r in d["yearly"]}, {"2024": 2.0, "2025": 3.0, "2026": 1.5})
        self.assertEqual(d["kindleHours"], 6.5)

    def test_md_に_Kindle_の列と読みかけと読書時間が出る(self):
        self.put("A", kindle_note(["2025-03-01"]))
        md = bd.build_md(self.data({"B0A": kentry("A", 0.9, hours=3.0),
                                    "B0B": kentry("途中", 0.3, hours=1.5)})).read_text(encoding="utf-8")
        self.assertIn("| 2025 | 1 | 0 | 1 | 0 | 0 | 3.0 |", md)
        self.assertIn("読みかけ 1 冊", md)
        self.assertIn("4.5 時間", md)


class BuildHtmlEscapeTest(unittest.TestCase):
    """書名・引用は利用者の Vault 由来の任意文字列。<script> へ埋め込んでも抜けられないこと。"""

    HOSTILE = [
        "</script><script>alert(1)</script>",
        "</SCRIPT>大文字",
        "<!--<script>",
        "普通の書名",
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = bd.OUT_DIR
        bd.OUT_DIR = Path(self.tmp.name)

    def tearDown(self):
        bd.OUT_DIR = self._saved
        self.tmp.cleanup()

    def _embedded_json(self, data):
        html = bd.build_html(data).read_text(encoding="utf-8")
        prefix = "const DATA = "
        line = next(ln for ln in html.splitlines() if ln.startswith(prefix))
        return html, line[len(prefix):].rstrip(";")

    def test_書名に_script_終端や_HTML_コメントがあっても抜けられない(self):
        data = {"topBooks": [{"title": t, "author": t, "n": 1} for t in self.HOSTILE]}
        html, payload = self._embedded_json(data)
        self.assertNotIn("</", payload)
        self.assertNotIn("<!--", payload)
        # テンプレート自身の </script> 以外に終端が増えていないこと
        self.assertEqual(html.lower().count("</script>"), 1)
        # JS としても JSON としても元の文字列に戻ること
        self.assertEqual(json.loads(payload), data)

    def test_空データでも埋め込める(self):
        _, payload = self._embedded_json({})
        self.assertEqual(json.loads(payload), {})


class GenreRulesTest(unittest.TestCase):
    """ジャンル分けの書名は個人の本棚が見えるので、コードではなく JSON に置く。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        (self.dir / name).write_text(text, encoding="utf-8")

    def test_own_file_wins_over_example(self):
        self.write("genre_rules.example.json", {"見本": ["架空"]})
        self.write("genre_rules.json", {"自分用": ["架空"]})
        self.assertEqual(bd.genre_of("架空の本", bd.load_genre_rules(self.dir)), "自分用")

    def test_example_is_used_when_own_file_is_missing(self):
        self.write("genre_rules.example.json", {"見本": ["架空"]})
        self.assertEqual(bd.genre_of("架空の本", bd.load_genre_rules(self.dir)), "見本")

    def test_first_match_wins_and_unmatched_goes_to_default(self):
        self.write("genre_rules.json", {"先": ["架空"], "後": ["架空の本"]})
        rules = bd.load_genre_rules(self.dir)
        self.assertEqual(bd.genre_of("架空の本", rules), "先")
        self.assertEqual(bd.genre_of("ほか", rules), bd.DEFAULT_GENRE)

    def test_broken_own_file_stops_instead_of_silently_using_example(self):
        self.write("genre_rules.example.json", {"見本": ["架空"]})
        for broken in ("{", ["架空"], {"小説": "架空"}, {"小説": [1]}, {"小説": [""]}):
            with self.subTest(broken=broken):
                self.write("genre_rules.json", broken)
                with self.assertRaises(ValueError):
                    bd.load_genre_rules(self.dir)

    def test_bundled_example_is_valid(self):
        self.assertTrue(bd.load_genre_rules(bd.HERE))
        example = json.loads((bd.HERE / "genre_rules.example.json").read_text(encoding="utf-8"))
        self.assertIn("小説", example)  # 「物語比率」がこの名前を数える


if __name__ == "__main__":
    unittest.main()
