# -*- coding: utf-8 -*-
"""kindle_progress のテスト (架空の Kindle フォルダを作って読む)。

実行: npm run test:dashboard  (= python -m unittest discover -s tools/dashboard)
"""
import json
import struct
import tempfile
import unittest
from pathlib import Path

import kindle_progress as kp

# 2026-01-01 03:00 UTC (= 日本時間 12:00。どちらの時間帯でも日付は 2026-01-01)
TS_2026 = 1767236400000
TS_2024 = 1704078000000  # 2024-01-01 03:00 UTC


def _s(text):
    b = text.encode("utf-8")
    return b"\x00" + struct.pack(">H", len(b)) + b


def _obj(name, *vals):
    return b"\xfe" + _s(name) + b"".join(vals) + b"\xff"


def _long(v):
    return b"\x02" + struct.pack(">q", v)


def _dbl(v):
    return b"\x04" + struct.pack(">d", v)


def yjf_bytes(ratio=None, last_ms=None, hours=None):
    """実機の .yjf と同じ並び: 版・組の数・timer.model・book.info.store・lpr。"""
    parts = [kp.MAGIC, _long(1), b"\x01" + struct.pack(">i", 3)]
    if hours is not None:
        parts.append(_obj("timer.model", _long(0), _long(int(hours * 3_600_000)), _long(100), _dbl(ratio or 0)))
    if ratio is not None:
        parts.append(_obj("book.info.store", _long(1000), _dbl(ratio)))
    if last_ms is not None:
        parts.append(_obj("lpr", b"\x07\x02", b"\x03" + _s("AAAA:1"), _long(last_ms)))
    return b"".join(parts)


class KrdsTest(unittest.TestCase):
    def test_名前つきの組を読む(self):
        g = kp.named(kp.parse_krds(yjf_bytes(ratio=0.92, last_ms=TS_2026, hours=2.5)))
        self.assertEqual(g["book.info.store"], [1000, 0.92])
        self.assertEqual(g["lpr"][1:], ["AAAA:1", TS_2026])

    def test_印が無ければ読まない(self):
        with self.assertRaises(ValueError):
            kp.parse_krds(b"not a krds file")

    def test_未知の型は例外(self):
        with self.assertRaises(ValueError):
            kp.parse_krds(kp.MAGIC + b"\x09\x00")

    def test_途中で切れていたら例外(self):
        with self.assertRaises(ValueError):
            kp.parse_krds(yjf_bytes(ratio=0.5, last_ms=TS_2026)[:-3])

    def test_ありえない時刻は日付なしにして他の値は読む(self):
        rec = kp.read_yjf(yjf_bytes(ratio=0.9, last_ms=2 ** 62, hours=1.0))
        self.assertEqual((rec["ratio"], rec["last_opened"]), (0.9, ""))

    def test_NaN_の割合と時間は無いものとして扱う(self):
        nan = float("nan")
        data = (kp.MAGIC + _obj("book.info.store", _long(1), _dbl(nan))
                + _obj("timer.model", _long(0), _dbl(nan), _long(1), _dbl(nan)))
        rec = kp.read_yjf(data)
        self.assertIsNone(rec["ratio"])
        self.assertIsNone(rec["hours"])


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.items = self.root / "documents" / "Downloads" / "Items01"
        self.items.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def book(self, title, asin, data, where=None):
        d = (where or self.items) / f"{title}_{asin}.sdr"
        d.mkdir(parents=True)
        (d / f"{title}_{asin}0123abcd.yjf").write_bytes(data)

    def test_本ごとに割合と最後に開いた日と読書時間を取る(self):
        self.book("架空の本　副題", "B0ABCDEFGH", yjf_bytes(ratio=0.92, last_ms=TS_2026, hours=2.5))
        books, broken = kp.scan(self.root)
        self.assertEqual(broken, 0)
        self.assertEqual(books["B0ABCDEFGH"], {
            "title": "架空の本　副題", "ratio": 0.92, "hours": 2.5, "last_opened": "2026-01-01"})

    def test_割合が無い本は_None(self):
        self.book("古い本", "B000000001", yjf_bytes(last_ms=TS_2024))
        books, _ = kp.scan(self.root)
        self.assertIsNone(books["B000000001"]["ratio"])
        self.assertIsNone(books["B000000001"]["hours"])

    def test_壊れたファイルは飛ばして数える(self):
        self.book("壊れ", "B000000002", b"broken")
        self.book("正常", "B000000003", yjf_bytes(ratio=1.0, last_ms=TS_2026))
        books, broken = kp.scan(self.root)
        self.assertEqual(set(books), {"B000000003"})
        self.assertEqual(broken, 1)

    def test_深く入れ子に壊れたファイルも飛ばして数える(self):
        self.book("入れ子", "B000000005", kp.MAGIC + b"\xfe\x01" * 20000)
        self.book("正常", "B000000006", yjf_bytes(ratio=1.0, last_ms=TS_2026))
        books, broken = kp.scan(self.root)
        self.assertEqual((set(books), broken), ({"B000000006"}, 1))

    def test_documents_直下の本も読む(self):
        self.book("直下", "B000000004", yjf_bytes(ratio=0.5, last_ms=TS_2026), where=self.root / "documents")
        self.assertIn("B000000004", kp.scan(self.root)[0])


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.snap = self.dir / "kindle_progress.json"
        self.root = self.dir / "kindle"
        (self.root / "documents").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, asin, ratio):
        d = self.root / "documents" / f"本{asin}_{asin}.sdr"
        d.mkdir(exist_ok=True)
        (d / "x.yjf").write_bytes(yjf_bytes(ratio=ratio, last_ms=TS_2026))

    def test_本体から消えた本も前回の記録を残す(self):
        self.put("B000000010", 0.3)
        self.put("B000000011", 1.0)
        kp.refresh(self.snap, self.root)
        for p in (self.root / "documents").glob("本B000000011*"):
            for f in p.iterdir():
                f.unlink()
            p.rmdir()
        self.put("B000000010", 0.6)
        merged, scanned, broken = kp.refresh(self.snap, self.root)
        self.assertEqual((scanned, broken), (1, 0))
        self.assertEqual(merged["B000000010"]["ratio"], 0.6)  # 最新で上書き
        self.assertEqual(merged["B000000011"]["ratio"], 1.0)  # 消えても残る
        self.assertEqual(json.loads(self.snap.read_text(encoding="utf-8")), merged)

    def test_記録が無ければ空(self):
        self.assertEqual(kp.load(self.snap), {})

    def test_壊れた記録は空として読み警告する(self):
        for broken in ('{"B0', "[]", ""):
            self.snap.write_text(broken, encoding="utf-8")
            self.assertEqual(kp.load(self.snap), {}, broken)

    def test_壊れたエントリは除いて残りを読む(self):
        # 保存済みの記録は Kindle 未接続の朝の唯一の入力。1 件の壊れで全体を止めない (Codex #127 指摘)
        good = {"title": "正常", "ratio": 0.9, "hours": 1.0, "last_opened": "2026-01-01"}
        self.snap.write_text(json.dumps({
            "B0OK": good,
            "B0NULL": None,
            "B0LIST": [1, 2],
            "B0NOTITLE": {"ratio": 0.9},
            "B0BADRATIO": {**good, "ratio": "九割"},
            "B0INF": {**good, "hours": 1e999},
            "B0BADDATE": {**good, "last_opened": 20260101},
        }), encoding="utf-8")
        self.assertEqual(kp.load(self.snap), {"B0OK": good})

    def test_割合や時間が無いエントリは有効として残す(self):
        rec = {"title": "古い本", "ratio": None, "hours": None, "last_opened": ""}
        self.snap.write_text(json.dumps({"B0OLD": rec}), encoding="utf-8")
        self.assertEqual(kp.load(self.snap), {"B0OLD": rec})

    def test_保存は一時ファイル経由で途中の状態を残さない(self):
        self.put("B000000012", 0.5)
        kp.refresh(self.snap, self.root)
        self.assertEqual(list(self.dir.glob("*.tmp")), [])
        self.assertIn("B000000012", kp.load(self.snap))


class FindRootTest(unittest.TestCase):
    def test_環境変数で指定できる(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "documents").mkdir()
            self.assertEqual(kp.find_kindle_root({"KINDLE_ROOT": t}), Path(t))

    def test_none_で探さない(self):
        self.assertIsNone(kp.find_kindle_root({"KINDLE_ROOT": "none"}))

    def test_指定先に_documents_が無ければ_None(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(kp.find_kindle_root({"KINDLE_ROOT": t}))

    def test_Kindle_らしいドライブの判定(self):
        # 古い Kindle は .sdr を documents 直下に置く (Downloads/Items01 が無い)。Codex #127 指摘
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "documents").mkdir()
            self.assertFalse(kp.looks_like_kindle(root))  # documents だけの普通の USB メモリは対象外
            (root / "documents" / "本_B000000001.sdr").mkdir()
            self.assertTrue(kp.looks_like_kindle(root))
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "documents" / "Downloads" / "Items01").mkdir(parents=True)
            self.assertTrue(kp.looks_like_kindle(Path(t)))


class AmazonReadTest(unittest.TestCase):
    """Amazon「コンテンツと端末の管理」の既読 (ブラウザで読み取って保存したもの) を Kindle の記録に重ねる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "amazon_read.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, obj):
        self.path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def test_無ければ空(self):
        self.assertEqual(kp.load_amazon(self.path), {})

    def test_壊れていれば空(self):
        self.path.write_text('{"books": ', encoding="utf-8")
        self.assertEqual(kp.load_amazon(self.path), {})

    def test_壊れた件だけ除く(self):
        self.write({"fetched": "2026-11-29", "books": {
            "B0AAAAAAAA": {"acquired": "2024-06-03"},
            "B0BBBBBBBB": {"acquired": 20240603},
            "B0CCCCCCCC": None,
            "B0DDDDDDDD": {"acquired": "2024-06-03", "title": "題"},
        }})
        self.assertEqual(set(kp.load_amazon(self.path)), {"B0AAAAAAAA", "B0DDDDDDDD"})

    def test_ASIN_で_Kindle_の記録に既読と取得日を足す(self):
        kindle = {"B0AAAAAAAA": {"title": "本", "ratio": 0.3, "hours": 1.0, "last_opened": "2026-01-01"}}
        merged = kp.merge_amazon(kindle, {"B0AAAAAAAA": {"acquired": "2024-06-03"}})
        self.assertEqual(merged["B0AAAAAAAA"]["amazon_read"], True)
        self.assertEqual(merged["B0AAAAAAAA"]["acquired"], "2024-06-03")
        self.assertNotIn("amazon_read", kindle["B0AAAAAAAA"])  # 元の記録は書き換えない

    def test_Kindle_に無い本は書名があれば足し無ければ足さない(self):
        merged = kp.merge_amazon({}, {"B0AAAAAAAA": {"acquired": "2024-06-03", "title": "スマホで読んだ本"},
                                      "B0BBBBBBBB": {"acquired": "2024-06-03"}})
        self.assertEqual(set(merged), {"B0AAAAAAAA"})
        self.assertEqual(merged["B0AAAAAAAA"], {"title": "スマホで読んだ本", "ratio": None, "hours": None,
                                                "last_opened": "", "amazon_read": True, "acquired": "2024-06-03"})


class NormTitleTest(unittest.TestCase):
    def test_全角半角と空白と記号の違いを吸収する(self):
        self.assertEqual(kp.norm_title("架空の交渉術[第三版]　なぜ、人は動かされるのか"),
                         kp.norm_title("架空の交渉術[第三版] なぜ、人は動かされるのか"))
        self.assertEqual(kp.norm_title("サンプル・タロウ：「生成AI」"), kp.norm_title("サンプル・タロウ:「生成ＡＩ」"))

    def test_違う本は別(self):
        self.assertNotEqual(kp.norm_title("架空の少女は旅に出る"), kp.norm_title("架空の少女は海を渡る"))


if __name__ == "__main__":
    unittest.main()
