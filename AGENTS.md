<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

# AGENTS.md — AI エージェント向けの入口

1. まず `MAINTAINING.md` を読む（地図・逆引き・確認手順）
2. 変更したら `MAINTAINING.md` の「直したあとの確認」を通す
3. `main` へ直接 push しない。ブランチを切って PR で出す
4. 読書記録・書名の一覧・秘密値・個人の連絡先をコミットしない

## Code Review Rules
- レビューコメントは日本語で書く
- ある箇所に条件（除外・フィルタ・権限チェックなど）を足す変更では、同じデータを読む他の箇所にも同じ条件が入っているか確認し、漏れを指摘する
- 脅威モデルの外にある、わざと抜けようとする入力（普段の利用では書かれない不自然な構文・回避の形）だけで成り立つ指摘は P2 以下にする
