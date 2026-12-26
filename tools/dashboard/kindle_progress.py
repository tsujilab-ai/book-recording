# -*- coding: utf-8 -*-
"""Kindle 本体の読書状態ファイル (.yjf) から、本ごとの「読んだ割合」「最後に開いた日」「読書時間」を読む。

USB で見えるファイルだけを読み取り専用で開く (本体には書き込まない)。
読み取った結果は kindle_progress.json (ローカル専用・gitignore 済) に保存し、
Kindle をつないでいない日 (毎朝の自動更新など) はその記録を使う。

.yjf の形式 (KRDS) は Amazon 非公開。実ファイルのバイト列と本どうしの比較から読み取ったもの:
  先頭 8 バイトの印のあと、型 1 バイト + 値 の並び
    0x00 真偽(1) / 0x01 整数(4) / 0x02 整数(8) / 0x03 文字列(空印1 + 長さ2 + UTF-8) / 0x04 小数(8)
    0x05 整数(2) / 0x06 小数(4) / 0x07 整数(1) / 0xfe 名前つきの組の開始(名前=文字列) / 0xff 組の終わり
  book.info.store = [読んだ量, 読んだ割合]   … 読みかけの本が 8%・22%、読み終えた本が 80〜110% (推定)
  timer.model     = [0, 読書時間(ミリ秒と推定), 量, 割合]
  lpr             = [版, 位置, 最後に開いた時刻(ミリ秒)]
"""
import json
import math
import os
import re
import string
import struct
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

MAGIC = b"\x00\x00\x00\x00\x00\x1a\xb1\x26"
SDR_RE = re.compile(r"^(?P<title>.+)_(?P<asin>[A-Z0-9]{10})\.sdr$")
# ファイル名に使えない文字・記号の揺れ (ノートのファイル名と Kindle の書名の差) を比較から外す
_STRIP_RE = re.compile(r"[\s\\/:*?\"<>|・]")


class _Reader:
    def __init__(self, data):
        self.d, self.i = data, 0

    def take(self, n):
        b = self.d[self.i:self.i + n]
        if len(b) < n:
            raise ValueError(f"途中で切れている @ {self.i}")
        self.i += n
        return b

    def string(self):
        if self.take(1) == b"\x01":
            return None
        (n,) = struct.unpack(">H", self.take(2))
        return self.take(n).decode("utf-8", "replace")

    def value(self):
        t = self.take(1)[0]
        if t == 0x00: return bool(self.take(1)[0])
        if t == 0x01: return struct.unpack(">i", self.take(4))[0]
        if t == 0x02: return struct.unpack(">q", self.take(8))[0]
        if t == 0x03: return self.string()
        if t == 0x04: return struct.unpack(">d", self.take(8))[0]
        if t == 0x05: return struct.unpack(">h", self.take(2))[0]
        if t == 0x06: return struct.unpack(">f", self.take(4))[0]
        if t == 0x07: return self.take(1)[0]
        if t == 0xFE:
            name, items = self.string(), []
            while True:
                if self.i >= len(self.d):
                    raise ValueError(f"組「{name}」が閉じていない")
                if self.d[self.i] == 0xFF:
                    self.i += 1
                    return (name, items)
                items.append(self.value())
        raise ValueError(f"未知の型 0x{t:02x} @ {self.i - 1}")


def parse_krds(data):
    if not data.startswith(MAGIC):
        raise ValueError("KRDS の印がない")
    r = _Reader(data)
    r.i = len(MAGIC)
    out = []
    while r.i < len(data):
        out.append(r.value())
    return out


def named(tree):
    """最上位の名前つきの組を {名前: 値の並び} に。"""
    return {v[0]: v[1] for v in tree if isinstance(v, tuple)}


def _number(items, i):
    """i 番目が有限の数ならその値、それ以外 (無い・文字列・真偽・NaN・無限大) は None。"""
    v = items[i] if items and len(items) > i else None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v if math.isfinite(v) else None


def _date(ms):
    """ミリ秒の時刻を日付に。ありえない値 (壊れたファイル) は日付なし。"""
    if not ms or ms <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d")
    except (OverflowError, ValueError, OSError):
        return ""


def read_yjf(data):
    g = named(parse_krds(data))
    ratio = _number(g.get("book.info.store"), 1)
    ms = _number(g.get("timer.model"), 1)
    return {
        "ratio": float(ratio) if ratio is not None else None,
        "hours": round(ms / 3_600_000, 2) if ms and ms > 0 else None,
        "last_opened": _date(_number(g.get("lpr"), 2)),
    }


def scan(root):
    """Kindle の documents 以下 (直下と Downloads/Items01) の .sdr を読む。戻り値 = ({ASIN: 記録}, 読めなかった数)。"""
    docs = Path(root) / "documents"
    books, broken = {}, 0
    for sdr in sorted([*docs.glob("*.sdr"), *docs.glob("Downloads/Items01/*.sdr")]):
        m = SDR_RE.match(sdr.name)
        title, key = (m["title"], m["asin"]) if m else (sdr.name[:-4], sdr.name[:-4])
        yjf = next(iter(sorted(sdr.glob("*.yjf"))), None)
        if yjf is None:
            continue
        try:
            books[key] = {"title": title, **read_yjf(yjf.read_bytes())}
        except (ValueError, OSError, OverflowError, RecursionError):  # 壊れたファイル 1 つで全体を止めない
            broken += 1
    return books, broken


def looks_like_kindle(root):
    """Kindle の置き方: 新しい機種は documents/Downloads/Items01、古い機種は documents 直下に .sdr。
    documents があるだけの普通の USB メモリは対象にしない。"""
    docs = Path(root) / "documents"
    return (docs / "Downloads" / "Items01").is_dir() or next(docs.glob("*.sdr"), None) is not None


def find_kindle_root(env=None):
    """KINDLE_ROOT (「none」で無効) > Windows の D:〜Z: のうち Kindle の置き方 (looks_like_kindle) のドライブ。"""
    env = os.environ if env is None else env
    given = env.get("KINDLE_ROOT", "")
    if given.lower() == "none":
        return None
    if given:
        p = Path(given)
        return p if (p / "documents").is_dir() else None
    if sys.platform != "win32":
        return None
    for letter in string.ascii_uppercase[3:]:
        p = Path(f"{letter}:/")
        try:
            if looks_like_kindle(p):
                return p
        except OSError:
            continue
    return None


def load(path):
    """前回の記録。無い・壊れている (書きかけ・中身が辞書でない) ときは空 (壊れていれば警告)。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        print(f"WARNING: {path} を読めません ({e})。Kindle の記録なしとして続けます", file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print(f"WARNING: {path} の中身が想定と違います。Kindle の記録なしとして続けます", file=sys.stderr)
        return {}
    valid = {k: e for k, e in data.items() if _valid_entry(e)}
    if len(valid) < len(data):
        print(f"WARNING: {path} の {len(data) - len(valid)} 件が壊れているので除きます", file=sys.stderr)
    return valid


def _finite_or_none(v):
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v))


def _valid_entry(e):
    """保存済みの 1 件が read_yjf と同じ形か (未接続の朝はこれだけが入力なので、壊れた 1 件で全体を止めない)。"""
    return (isinstance(e, dict) and isinstance(e.get("title"), str) and e["title"] != ""
            and _finite_or_none(e.get("ratio"))
            and _finite_or_none(e.get("hours")) and (e.get("hours") or 0) >= 0
            and isinstance(e.get("last_opened", ""), str))


def refresh(path, root):
    """本体を読み、前回の記録に上書きして保存する (本体から消えた本は前回の記録を残す)。
    一時ファイルに書いてから差し替える (途中で止まっても書きかけの記録を残さない)。"""
    scanned, broken = scan(root)
    merged = {**load(path), **scanned}
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    return merged, len(scanned), broken


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_amazon(path):
    """Amazon「コンテンツと端末の管理」で既読になっている本 (ブラウザで読み取って保存したもの)。
    形式: {"fetched": "YYYY-MM-DD", "books": {ASIN: {"acquired": "YYYY-MM-DD", "title": 任意}}}
    無い・壊れているときは空 (壊れていれば警告)。壊れた件だけ除く。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        print(f"WARNING: {path} を読めません ({e})。Amazon の既読なしとして続けます", file=sys.stderr)
        return {}
    books = data.get("books") if isinstance(data, dict) else None
    if not isinstance(books, dict):
        print(f"WARNING: {path} の中身が想定と違います。Amazon の既読なしとして続けます", file=sys.stderr)
        return {}
    valid = {a: e for a, e in books.items()
             if isinstance(e, dict) and isinstance(e.get("acquired"), str) and _DATE_RE.match(e["acquired"])
             and isinstance(e.get("title", ""), str)}
    if len(valid) < len(books):
        print(f"WARNING: {path} の {len(books) - len(valid)} 件が壊れているので除きます", file=sys.stderr)
    return valid


def merge_amazon(kindle, amazon):
    """Kindle の記録に Amazon の既読 (amazon_read) と取得日 (acquired) を ASIN で重ねた写しを返す。
    Kindle 本体に無い本は書名があるときだけ足す (書名が無いとノートと突き合わせられず 2 回数えうるため)。"""
    merged = {k: dict(e) for k, e in (kindle or {}).items()}
    for asin, a in (amazon or {}).items():
        if asin in merged:
            merged[asin].update(amazon_read=True, acquired=a["acquired"])
        elif a.get("title"):
            merged[asin] = {"title": a["title"], "ratio": None, "hours": None, "last_opened": "",
                            "amazon_read": True, "acquired": a["acquired"]}
    return merged


def norm_title(title):
    """ノートの書名と Kindle の書名を突き合わせるための正規化 (全角半角・空白・記号の揺れを吸収)。"""
    t = unicodedata.normalize("NFKC", title)
    t = t[3:] if t.startswith("【本】") else t
    return _STRIP_RE.sub("", t)
