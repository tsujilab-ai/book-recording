# -*- coding: utf-8 -*-
"""vault_locator のテスト (TS 側 tests/lib/export/locate.test.ts と同じ規則を確認する)。

実行: npm run test:dashboard  (= python -m unittest discover -s tools/dashboard)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

from vault_locator import (dashboard_candidate_dirs, find_books_dir_in_vaults, find_vaults,
                           resolve_books_dir, resolve_dashboard_dir)

STEM = "読書ダッシュボード"


def make_vault(root: Path, books: dict) -> None:
    (root / ".obsidian").mkdir(parents=True, exist_ok=True)
    for rel, n in books.items():
        d = root / rel
        d.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            (d / f"【本】本{i}.md").write_text("# x", encoding="utf-8")


def make_dir_link(target: Path, link: Path) -> None:
    """Windows はジャンクション (管理者権限不要)、それ以外はシンボリックリンク。"""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


class VaultLocatorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_moved_folder_is_followed(self):
        # 2026-09: 読書履歴/ が空になり プライベート/読書履歴/ へ移った実態を再現
        vault = self.home / "Desktop" / "v"
        make_vault(vault, {"読書履歴": 0, "プライベート/読書履歴": 5, "ColorNote-Import": 1})
        self.assertEqual(find_books_dir_in_vaults([vault]), (vault / "プライベート" / "読書履歴", 5))

    def test_trash_is_ignored(self):
        vault = self.home / "v"
        make_vault(vault, {"読書履歴": 2, ".trash": 9})
        self.assertEqual(find_books_dir_in_vaults([vault])[0], vault / "読書履歴")

    def test_links_are_not_followed(self):
        # TS 側と同じ規則 (リンク・ジャンクションの先は数えない。循環も防ぐ)
        vault = self.home / "v"
        make_vault(vault, {"読書履歴": 2})
        make_vault(self.home / "outside", {"本": 9})
        make_dir_link(self.home / "outside" / "本", vault / "link")
        self.assertEqual(find_books_dir_in_vaults([vault])[0], vault / "読書履歴")

    def test_tie_is_refused(self):
        vault = self.home / "v"
        make_vault(vault, {"A": 3, "B": 3})
        with self.assertRaisesRegex(LookupError, "OBSIDIAN_BOOKS_DIR"):
            find_books_dir_in_vaults([vault])

    def test_no_book_notes(self):
        vault = self.home / "v"
        make_vault(vault, {"読書履歴": 0})
        with self.assertRaises(LookupError):
            find_books_dir_in_vaults([vault])

    def test_find_vaults_desktop_and_nested_documents(self):
        a = self.home / "Desktop" / "サンプルVault"
        b = self.home / "Documents" / "サンプルVault" / "サンプルVault"
        make_vault(a, {})
        make_vault(b, {})
        found = find_vaults([self.home / "Desktop", self.home / "Documents"])
        self.assertEqual(sorted(found), sorted([a, b]))

    def test_find_vaults_missing_root_is_ignored(self):
        self.assertEqual(find_vaults([self.home / "nope"]), [])

    def test_find_vaults_depth_limit_and_node_modules(self):
        make_vault(self.home / "Documents" / "a" / "b" / "c" / "deep", {})
        make_vault(self.home / "Documents" / "node_modules" / "pkg", {})
        self.assertEqual(find_vaults([self.home / "Documents"]), [])

    def test_env_books_dir_wins(self):
        books = self.home / "pinned-books"
        books.mkdir()
        self.assertEqual(
            resolve_books_dir(env={"OBSIDIAN_BOOKS_DIR": str(books)}, home=self.home),
            (books, "環境変数 OBSIDIAN_BOOKS_DIR"),
        )

    def test_env_books_dir_must_exist(self):
        with self.assertRaises(LookupError):
            resolve_books_dir(env={"OBSIDIAN_BOOKS_DIR": str(self.home / "typo")}, home=self.home)

    def test_env_vault_limits_search(self):
        pinned = self.home / "elsewhere" / "vault"
        make_vault(pinned, {"本棚": 2})
        make_vault(self.home / "Desktop" / "other", {"本棚": 9})
        d, _ = resolve_books_dir(env={"OBSIDIAN_VAULT": str(pinned)}, home=self.home)
        self.assertEqual(d, pinned / "本棚")

    def test_scan_home_without_env(self):
        vault = self.home / "Documents" / "サンプルVault" / "サンプルVault"
        make_vault(vault, {"プライベート/読書履歴": 4})
        d, how = resolve_books_dir(env={}, home=self.home)
        self.assertEqual(d, vault / "プライベート" / "読書履歴")
        self.assertIn("自動検出", how)

    def test_no_vault(self):
        with self.assertRaises(LookupError):
            resolve_books_dir(env={}, home=self.home)


class DashboardDirTest(unittest.TestCase):
    """出力先: 読書フォルダの 1 つ上に既存ダッシュボードがあればそこ、無ければ読書フォルダ。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.books = Path(self._tmp.name) / "読書履歴" / "読書メモ"
        self.books.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, d: Path) -> None:
        (d / f"{STEM}.md").write_text("# x", encoding="utf-8")

    def test_defaults_to_books_dir_when_none_exists(self):
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books)

    def test_stays_in_books_dir_when_dashboard_is_there(self):
        self.put(self.books)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books)

    def test_follows_dashboard_moved_to_parent(self):
        self.put(self.books.parent)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books.parent)

    def test_relative_books_dir_resolves_parent(self):
        self.put(self.books.parent)
        cwd = os.getcwd()
        os.chdir(self.books)
        try:
            self.assertEqual(resolve_dashboard_dir(".", STEM), self.books.parent.resolve())
        finally:
            os.chdir(cwd)

    def test_refuses_to_guess_when_both_exist(self):
        self.put(self.books)
        self.put(self.books.parent)
        with self.assertRaises(LookupError):
            resolve_dashboard_dir(self.books, STEM)

    def test_without_vault_does_not_look_above_parent(self):
        # .obsidian が見つからない読書フォルダ (環境変数で直指定など) は従来どおり 1 つ上まで
        self.put(self.books.parent.parent)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books)


class DashboardDirInVaultTest(unittest.TestCase):
    """Vault 内なら、読書フォルダから Vault の一番上までのどこに移しても追従する。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name) / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        self.books = self.vault / "プライベート" / "読書履歴" / "読書メモ"
        self.books.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, d: Path) -> None:
        (d / f"{STEM}.md").write_text("# x", encoding="utf-8")

    def test_follows_dashboard_moved_to_vault_root(self):
        self.put(self.vault)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.vault.resolve())

    def test_follows_dashboard_moved_to_middle_folder(self):
        self.put(self.vault / "プライベート")
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), (self.vault / "プライベート").resolve())

    def test_parent_still_followed(self):
        self.put(self.books.parent)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books.parent.resolve())

    def test_does_not_look_above_vault_root(self):
        self.put(self.vault.parent)
        self.assertEqual(resolve_dashboard_dir(self.books, STEM), self.books.resolve())

    def test_refuses_when_root_and_old_place_both_exist(self):
        # 手で一番上へコピーし、元の場所を消し忘れたケース
        self.put(self.vault)
        self.put(self.books.parent)
        with self.assertRaises(LookupError):
            resolve_dashboard_dir(self.books, STEM)

    def test_books_dir_is_vault_root(self):
        # 退化ケース: 読書フォルダ = Vault の一番上 → 上は見ない
        (self.vault.parent / f"{STEM}.md").write_text("# x", encoding="utf-8")
        self.assertEqual(resolve_dashboard_dir(self.vault, STEM), self.vault.resolve())

    def test_candidate_dirs_cover_books_to_root(self):
        dirs = dashboard_candidate_dirs(self.books)
        self.assertEqual(dirs[0], self.books.resolve())
        self.assertEqual(dirs[-1], self.vault.resolve())
        self.assertEqual(len(dirs), 4)  # 読書メモ / 読書履歴 / プライベート / vault


if __name__ == "__main__":
    unittest.main()
