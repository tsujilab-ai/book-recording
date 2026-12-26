# -*- coding: utf-8 -*-
"""読書フォルダ (【本】ノートの置き場所) を自動で見つける。

固定パスを持たない理由: 2026-09 に Vault 内で 読書履歴/ → プライベート/読書履歴/ へ
移動しただけで、既定パスを抱えた日次ダッシュボード更新が黙って止まった。
「【本】ノートが最も多いフォルダ」を毎回探せば、Vault 内の移動に追従できる。
TS 側 (src/lib/export/locate.ts) も同じ規則で探す:
  - ドット始まり (.obsidian / .trash / .git 等) と node_modules の中は探さない
  - リンク・ジャンクション (Windows のリパースポイント) は辿らない (循環も防ぐ)

優先順: OBSIDIAN_BOOKS_DIR (そのまま使う) > OBSIDIAN_VAULT (その中を探す) > home の自動探索
"""
import os
import stat
from pathlib import Path

NOTE_PREFIX = "【本】"
SKIP_DIRS = {"node_modules"}
VAULT_SEARCH_DEPTH = 3


def _is_link(entry) -> bool:
    if entry.is_symlink():
        return True
    # ジャンクションは is_symlink() が False になるため属性で判定する (Windows のみ値あり)
    attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _scan(d: Path):
    """(探索対象の子フォルダ, 【本】ノート数) を返す。読めないものは黙って除外する。"""
    dirs, notes = [], 0
    try:
        with os.scandir(d) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if not (_is_link(e) or e.name.startswith(".") or e.name in SKIP_DIRS):
                            dirs.append(Path(e.path))
                    elif (e.is_file(follow_symlinks=False)
                          and e.name.startswith(NOTE_PREFIX) and e.name.endswith(".md")):
                        notes += 1
                except OSError:
                    continue  # 1件の stat 失敗で兄弟まで落とさない
    except OSError:
        pass  # 権限なし・存在しない等は探索対象外
    return dirs, notes


def default_vault_search_roots(home: Path):
    """home の Desktop / Documents だけを探す (ルート起点の全探索はしない)。"""
    return [home / "Desktop", home / "Documents"]


def find_vaults(roots, max_depth=VAULT_SEARCH_DEPTH):
    """起点から max_depth 階層以内で .obsidian を持つフォルダ (= vault) を集める。"""
    vaults = []

    def walk(d: Path, depth: int):
        if os.path.exists(d / ".obsidian"):  # 例外を投げない (権限エラーも False)
            vaults.append(d)
            return  # vault の中の vault は探さない
        if depth >= max_depth:
            return
        for c in _scan(d)[0]:
            walk(c, depth + 1)

    for r in roots:
        walk(Path(r), 0)
    return vaults


def find_books_dir_in_vaults(vaults):
    """vault 群の中で 【本】ノートが最も多いフォルダを (path, 件数) で返す。

    同数の最多が複数ある / どこにも無い場合は推測せず LookupError。
    """
    counts = []

    def walk(d: Path):
        dirs, n = _scan(d)
        if n > 0:
            counts.append((d, n))
        for c in dirs:
            walk(c)

    for v in vaults:
        walk(Path(v))

    if not counts:
        searched = ", ".join(str(v) for v in vaults) or "なし"
        raise LookupError(f"【本】ノートのあるフォルダが見つかりません (探した vault: {searched})。"
                          "環境変数 OBSIDIAN_BOOKS_DIR で読書フォルダを指定してください。")
    counts.sort(key=lambda x: -x[1])
    if len(counts) > 1 and counts[0][1] == counts[1][1]:
        raise LookupError(f"【本】ノートが同数のフォルダが複数あり決められません: "
                          f"{counts[0][0]} / {counts[1][0]}。環境変数 OBSIDIAN_BOOKS_DIR で指定してください。")
    return counts[0]


def resolve_books_dir(env=None, home=None):
    """読書フォルダと「どう決めたか」の説明を返す。見つからなければ LookupError。"""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)

    explicit = env.get("OBSIDIAN_BOOKS_DIR")
    if explicit:
        if not os.path.isdir(explicit):
            raise LookupError(f"OBSIDIAN_BOOKS_DIR のフォルダが存在しません: {explicit}")
        return Path(explicit), "環境変数 OBSIDIAN_BOOKS_DIR"

    pinned = env.get("OBSIDIAN_VAULT")
    vaults = [Path(pinned)] if pinned else find_vaults(default_vault_search_roots(home))
    if not vaults:
        raise LookupError("Obsidian vault が Desktop / Documents に見つかりません。"
                          "環境変数 OBSIDIAN_VAULT (vault の場所) か OBSIDIAN_BOOKS_DIR (読書フォルダ) を指定してください。")
    d, n = find_books_dir_in_vaults(vaults)
    return d, f"自動検出: 【本】ノート {n} 件"


def dashboard_candidate_dirs(books_dir):
    """ダッシュボードを置いてよい場所。読書フォルダから Vault の一番上 (.obsidian のあるフォルダ) まで。

    Vault が見つからない (読書フォルダを環境変数で Vault 外に直指定した等) ときは 1 つ上までに留める。
    先頭が読書フォルダ、末尾が一番上。
    """
    books_dir = Path(books_dir).resolve()  # 相対パス・'.' でも親を正しく取る
    chain = [books_dir, *books_dir.parents]
    for i, d in enumerate(chain):
        if os.path.exists(d / ".obsidian"):
            return chain[: i + 1]
    return chain[:2]


def resolve_dashboard_dir(books_dir, stem):
    """ダッシュボードの出力先。候補 (dashboard_candidate_dirs) のうち既存の {stem}.md がある所、無ければ読書フォルダ。

    ユーザーが Vault 内でダッシュボードを移した場所に追従する (固定パスは持たない)。
    2 か所以上にあれば推測せず LookupError (片方が古いまま放置されるのを防ぐ)。
    """
    dirs = dashboard_candidate_dirs(books_dir)
    found = [d for d in dirs if (d / f"{stem}.md").is_file()]
    if len(found) > 1:
        paths = " / ".join(str(d / f"{stem}.md") for d in found)
        raise LookupError(f"{stem}.md が {len(found)} か所にあり出力先を決められません: {paths}。"
                          "使わない方を消してください。")
    return found[0] if found else dirs[0]
