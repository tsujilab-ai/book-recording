# -*- coding: utf-8 -*-
"""読書ダッシュボード用の SVG チャート生成

Obsidian の .md に ![[ ]] で埋め込む静的 SVG を4枚生成する。
Obsidian は SVG を <img> として描画するため JS/外部フォントは使えない。
配色はライト/ダーク両テーマで読める前提で組む(Mermaid 版と同じ設計):
  - 背景は透明、文字・軸は中間グレー #898781
  - 塗りは categorical パレット(ライト/ダーク両面で検証済み)
"""
import math

MUTED = "#898781"
GRID = "rgba(137,135,129,0.28)"
BLUE = "#3987e5"
FONT = 'font-family="-apple-system, Segoe UI, sans-serif"'

# categorical 8 slot(冊数の多いジャンル順に割当。「教養・その他」は常にグレー)
SLOT_COLORS = ["#3987e5", "#d95926", "#199e70", "#c98500",
               "#d55181", "#008300", "#9085e9", "#e66767"]
OTHER_GENRE = "教養・その他"
OTHER_COLOR = "#898781"


def _svg(width, height, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" {FONT}>\n{body}\n</svg>\n')


def _empty(message="まだデータがありません"):
    """集計対象が0件のときの代わりの図 (使い始めの Vault や、日付の無いハイライトだけのとき)。"""
    return _svg(400, 40, f'<text x="8" y="24" font-size="13" fill="{MUTED}">{message}</text>')


def genre_colors(genres):
    """data["genres"](冊数降順)にスロット色を割り当てる。"""
    colors = {}
    i = 0
    for g in genres:
        if g["name"] == OTHER_GENRE:
            colors[g["name"]] = OTHER_COLOR
        else:
            colors[g["name"]] = SLOT_COLORS[i % len(SLOT_COLORS)]
            i += 1
    return colors


def calendar_heatmap(monthly):
    """GitHub 草スタイルの 年×月 ヒートマップ。"""
    counts = {row["m"]: row["n"] for row in monthly}
    if not counts:
        return _empty("日付のあるハイライトがまだありません")
    months = sorted(counts)
    first, last = months[0], months[-1]
    years = sorted({m[:4] for m in months})
    max_n = max(counts.values())

    cell, gap = 34, 5
    left, top = 52, 26
    parts = []
    for j in range(12):
        x = left + j * (cell + gap) + cell / 2
        parts.append(f'<text x="{x}" y="16" text-anchor="middle" font-size="11" fill="{MUTED}">{j + 1}月</text>')
    for i, y in enumerate(years):
        cy = top + i * (cell + gap)
        parts.append(f'<text x="{left - 10}" y="{cy + cell / 2 + 4}" text-anchor="end" font-size="12" fill="{MUTED}">{y}</text>')
        for j in range(12):
            key = f"{y}-{j + 1:02d}"
            if key < first or key > last:
                continue  # 記録期間外は空白(ゼロと区別)
            x = left + j * (cell + gap)
            n = counts.get(key, 0)
            if n == 0:
                parts.append(f'<rect x="{x}" y="{cy}" width="{cell}" height="{cell}" rx="5" fill="none" stroke="{GRID}"/>')
            else:
                op = 0.18 + 0.82 * math.sqrt(n / max_n)
                parts.append(f'<rect x="{x}" y="{cy}" width="{cell}" height="{cell}" rx="5" fill="{BLUE}" fill-opacity="{op:.2f}"/>')
    # 凡例
    ly = top + len(years) * (cell + gap) + 12
    lx = left
    parts.append(f'<text x="{lx}" y="{ly + 11}" font-size="11" fill="{MUTED}">少</text>')
    for k in range(5):
        x = lx + 18 + k * 18
        op = 0.18 + 0.82 * math.sqrt((k + 1) / 5)
        parts.append(f'<rect x="{x}" y="{ly}" width="14" height="14" rx="3" fill="{BLUE}" fill-opacity="{op:.2f}"/>')
    parts.append(f'<text x="{lx + 18 + 5 * 18 + 4}" y="{ly + 11}" font-size="11" fill="{MUTED}">多（最大 {max_n} 件/月）</text>')

    w = left + 12 * (cell + gap) + 8
    h = ly + 24
    return _svg(w, h, "\n".join(parts))


def persona_radar(persona):
    """読書人格 4 指標のレーダーチャート(ダイヤ型)。"""
    cx, cy, r = 300, 150, 104
    axes = [(0, -1), (1, 0), (0, 1), (-1, 0)]  # 上・右・下・左

    def pt(idx, ratio):
        dx, dy = axes[idx]
        return cx + dx * r * ratio, cy + dy * r * ratio

    parts = []
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, ring) for i in range(4)))
        parts.append(f'<polygon points="{pts}" fill="none" stroke="{GRID}" stroke-width="1"/>')
    for i in range(4):
        x, y = pt(i, 1.0)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
    parts.append(f'<text x="{cx + 6}" y="{cy - r * 0.5 + 4}" font-size="9" fill="{MUTED}">50</text>')

    vals = [p["value"] / 100 for p in persona]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, v) for i, v in enumerate(vals)))
    parts.append(f'<polygon points="{poly}" fill="{BLUE}" fill-opacity="0.16" stroke="{BLUE}" stroke-width="2"/>')
    for i, v in enumerate(vals):
        x, y = pt(i, v)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{BLUE}"/>')

    anchors = [("middle", 0, -14), ("start", 12, 4), ("middle", 0, 22), ("end", -12, 4)]
    for i, p in enumerate(persona):
        ax, ay = pt(i, 1.0)
        anchor, ox, oy = anchors[i]
        parts.append(f'<text x="{ax + ox:.1f}" y="{ay + oy:.1f}" text-anchor="{anchor}" font-size="13" fill="{MUTED}">'
                     f'{p["name"]} <tspan font-weight="700">{p["value"]}</tspan></text>')
    return _svg(600, 300, "\n".join(parts))


def theme_year_heatmap(theme_years):
    """テーマ×年の色濃淡マトリクス(セル内に件数を直書き)。"""
    years = theme_years["years"]
    rows = theme_years["rows"]
    if not rows:
        return _empty()
    max_n = max(max(r["years"].values()) for r in rows)

    cell_w, cell_h, gap = 72, 32, 5
    left, top = 148, 26
    parts = []
    for j, y in enumerate(years):
        x = left + j * (cell_w + gap) + cell_w / 2
        parts.append(f'<text x="{x}" y="16" text-anchor="middle" font-size="12" fill="{MUTED}">{y}</text>')
    for i, row in enumerate(rows):
        cy = top + i * (cell_h + gap)
        parts.append(f'<text x="{left - 10}" y="{cy + cell_h / 2 + 4}" text-anchor="end" font-size="12" fill="{MUTED}">{row["name"]}</text>')
        for j, y in enumerate(years):
            x = left + j * (cell_w + gap)
            n = row["years"][y]
            if n == 0:
                parts.append(f'<rect x="{x}" y="{cy}" width="{cell_w}" height="{cell_h}" rx="5" fill="none" stroke="{GRID}"/>')
                parts.append(f'<text x="{x + cell_w / 2}" y="{cy + cell_h / 2 + 4}" text-anchor="middle" font-size="11" fill="{MUTED}">·</text>')
                continue
            op = 0.15 + 0.85 * math.sqrt(n / max_n)
            # 濃いセルは白文字、薄いセルは中間グレー(両テーマで判読可)
            ink = "#ffffff" if op > 0.62 else MUTED
            parts.append(f'<rect x="{x}" y="{cy}" width="{cell_w}" height="{cell_h}" rx="5" fill="{BLUE}" fill-opacity="{op:.2f}"/>')
            parts.append(f'<text x="{x + cell_w / 2}" y="{cy + cell_h / 2 + 4}" text-anchor="middle" font-size="12" fill="{ink}">{n}</text>')
    w = left + len(years) * (cell_w + gap) + 8
    h = top + len(rows) * (cell_h + gap) + 8
    return _svg(w, h, "\n".join(parts))


def hbar(items, colors=None):
    """横棒グラフ。items: [{"name", "n", "label"?}](label 省略時は n を表示)。

    Markdown 表の ▇ 文字バーはスマホで見切れるため、画面幅に追従して
    縮小されるこの SVG に置き換える(幅は縮小時の文字可読性を優先して控えめ)。
    """
    if not items:
        return _empty()
    max_n = max(i["n"] for i in items) or 1
    label_w, value_w, bar_h, gap = 128, 84, 18, 8
    left, top, bar_area = label_w + 8, 6, 300
    parts = []
    for idx, it in enumerate(items):
        y = top + idx * (bar_h + gap)
        w = max(2, bar_area * it["n"] / max_n)
        color = colors[it["name"]] if colors else BLUE
        parts.append(f'<text x="{label_w}" y="{y + bar_h / 2 + 4}" text-anchor="end" font-size="12" fill="{MUTED}">{it["name"]}</text>')
        parts.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="{bar_h}" rx="3" fill="{color}"/>')
        label = it.get("label", str(it["n"]))
        parts.append(f'<text x="{left + w + 7:.1f}" y="{y + bar_h / 2 + 4}" font-size="12" fill="{MUTED}">{label}</text>')
    w_total = left + bar_area + value_w
    h_total = top + len(items) * (bar_h + gap) + 2
    return _svg(w_total, h_total, "\n".join(parts))


def bookshelf(shelf, colors):
    """本棚ビジュアル。背表紙の高さ=ハイライト数、色=ジャンル。

    shelf: [{"genre", "n"}] / ジャンル(冊数降順)→ハイライト数降順で並べる。
    """
    order = {g: i for i, g in enumerate(colors)}
    books = sorted(shelf, key=lambda b: (order[b["genre"]], -b["n"]))
    if not books:
        return _empty()
    max_n = max(b["n"] for b in books) or 1

    spine_w, spine_gap, group_gap = 11, 2, 10
    base_y, min_h, max_h = 128, 20, 100
    left = 14
    parts = []
    x = left
    prev_genre = None
    for b in books:
        if prev_genre is not None and b["genre"] != prev_genre:
            x += group_gap
        prev_genre = b["genre"]
        h = min_h + (max_h - min_h) * math.sqrt(b["n"] / max_n)
        parts.append(f'<rect x="{x}" y="{base_y - h:.1f}" width="{spine_w}" height="{h:.1f}" rx="2" '
                     f'fill="{colors[b["genre"]]}" stroke="rgba(137,135,129,0.35)" stroke-width="0.5"/>')
        x += spine_w + spine_gap
    w = max(x + 14, 700)
    # 棚板
    parts.append(f'<line x1="{left - 6}" y1="{base_y + 1}" x2="{x + 4}" y2="{base_y + 1}" stroke="{MUTED}" stroke-width="2"/>')
    # 凡例(2行に折返し)
    lx, ly = left, base_y + 22
    for g in colors:
        label = g
        est = 16 + len(label) * 13 + 18
        if lx + est > w - 10:
            lx, ly = left, ly + 22
        parts.append(f'<rect x="{lx}" y="{ly - 10}" width="11" height="11" rx="3" fill="{colors[g]}"/>')
        parts.append(f'<text x="{lx + 16}" y="{ly}" font-size="12" fill="{MUTED}">{label}</text>')
        lx += est
    h_total = ly + 14
    return _svg(w, h_total, "\n".join(parts))
