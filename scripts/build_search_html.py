#!/usr/bin/env python3
"""Build single-file offline search page dist/tzlive-search.html from book/ and docs/.

Reuses the shared Markdown parser from skills/tzlive/scripts/search_tzlive.py,
validates required card fields strictly, preserves checklist list hierarchy,
and converts cross-references into clickable in-page jump links.
"""

from __future__ import annotations

import html
import importlib.util
import json
import re
import sys
from pathlib import Path

REQUIRED_FIELDS = ("执行门槛", "说人话", "收益与后果", "依据等级", "来源", "备注")


def _load_parser_module(repo_root: Path):
    script_path = repo_root / "skills" / "tzlive" / "scripts" / "search_tzlive.py"
    spec = importlib.util.spec_from_file_location("search_tzlive", script_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def validate_cards(cards: list[dict]) -> None:
    """Fail loudly if any card is missing required fields or has invalid level."""
    errors: list[str] = []
    for c in cards:
        cid = f"第 {c['chapter']} 节第 {c['item']} 条 ({c['title']})"
        for f in REQUIRED_FIELDS:
            if not c["fields"].get(f, "").strip():
                errors.append(f"{cid}: 缺少必填字段 `{f}`")
        lvl = c["fields"].get("依据等级", "").strip().upper()
        if lvl not in ("A", "B", "C"):
            errors.append(f"{cid}: 无效依据等级 `{lvl}` (必须为 A/B/C)")
    if errors:
        raise ValueError("卡片校验失败:\n" + "\n".join(errors))


def _book_anchor_from_target(target: str) -> tuple[int, int] | None:
    """Extract (chapter, item) from relative book/ link targets if present."""
    m_ch = re.search(r"book/(\d+)-[^)#]+#(\d+)-", target)
    if m_ch:
        return int(m_ch.group(1)), int(m_ch.group(2))
    return None


def _doc_id_from_filename(rel_file: str) -> str:
    stem = Path(rel_file).stem
    return "doc-" + re.sub(r"[^\w\u4e00-\u9fff-]+", "-", stem)


def render_checklist_html(md_text: str) -> str:
    """Convert timeline checklist Markdown to clean HTML keeping nested lists intact."""
    lines = md_text.splitlines()
    out: list[str] = []
    in_ol = False
    in_ol_li = False
    in_sub_ul = False
    in_top_ul = False

    def close_sub_ul():
        nonlocal in_sub_ul
        if in_sub_ul:
            out.append("</ul>")
            in_sub_ul = False

    def close_ol():
        nonlocal in_ol, in_ol_li
        close_sub_ul()
        if in_ol_li:
            out.append("</li>")
            in_ol_li = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def close_top_ul():
        nonlocal in_top_ul
        if in_top_ul:
            out.append("</ul>")
            in_top_ul = False

    def close_all():
        close_ol()
        close_top_ul()

    def fmt_inline(s: str) -> str:
        # Process links first while escaping non-link text cleanly
        tokens: list[str] = []
        pos = 0
        for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", s):
            tokens.append(html.escape(s[pos : m.start()]))
            label = html.escape(m.group(1))
            target = m.group(2).strip()
            ch_item = _book_anchor_from_target(target)
            if ch_item is not None:
                ch, it = ch_item
                tokens.append(
                    f'<a href="#card-{ch}-{it}" class="ref-link" '
                    f'onclick="jumpToCard({ch}, {it}); return false;">{label}</a>'
                )
            elif target.endswith(".md") and not target.startswith("http"):
                did = _doc_id_from_filename(target)
                tokens.append(
                    f'<a href="#{html.escape(did)}" class="ref-link" '
                    f'onclick="jumpToDoc(\'{html.escape(did)}\'); return false;">{label}</a>'
                )
            else:
                tokens.append(f'<span class="ref-chip">{label}</span>')
            pos = m.end()
        tokens.append(html.escape(s[pos:]))
        res = "".join(tokens)
        res = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", res)
        res = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", res)
        return res

    def split_row(line: str) -> list[str]:
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|"):
            s = s[:-1]
        return [c.strip() for c in s.split("|")]

    sep_re = re.compile(r"^\|?[\s:|-]+\|[\s:|-]*\|?$")
    ol_re = re.compile(r"^(\d+)\.\s+(.*)$")
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("[←"):
            i += 1
            continue
        if stripped == "---":
            close_all()
            out.append("<hr>")
            i += 1
            continue
        if (
            "|" in stripped
            and i + 1 < len(lines)
            and "|" in lines[i + 1]
            and sep_re.match(lines[i + 1].strip())
        ):
            close_all()
            headers = split_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < len(lines):
                row_s = lines[i].strip()
                if not row_s or "|" not in row_s or row_s.startswith("#"):
                    break
                rows.append(split_row(row_s))
                i += 1
            th_html = "".join(f"<th>{fmt_inline(h)}</th>" for h in headers)
            tr_html = "\n".join(
                "<tr>" + "".join(f"<td>{fmt_inline(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead>'
                f"<tbody>\n{tr_html}\n</tbody></table></div>"
            )
            continue
        if stripped.startswith("# "):
            close_all()
            out.append(f"<h2>{fmt_inline(stripped[2:])}</h2>")
        elif stripped.startswith("## "):
            close_all()
            out.append(f"<h3>{fmt_inline(stripped[3:])}</h3>")
        elif ol_re.match(stripped):
            close_top_ul()
            close_sub_ul()
            if in_ol_li:
                out.append("</li>")
                in_ol_li = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            text = ol_re.match(stripped).group(2)
            out.append(f"<li>{fmt_inline(text)}")
            in_ol_li = True
        elif stripped.startswith("- "):
            if in_ol and in_ol_li:
                if not in_sub_ul:
                    out.append("<ul>")
                    in_sub_ul = True
                out.append(f"<li>{fmt_inline(stripped[2:])}</li>")
            else:
                close_ol()
                if not in_top_ul:
                    out.append("<ul>")
                    in_top_ul = True
                out.append(f"<li>{fmt_inline(stripped[2:])}</li>")
        elif stripped.startswith("> "):
            quote_html = f'<blockquote>{fmt_inline(stripped[2:])}</blockquote>'
            if in_ol and in_ol_li:
                close_sub_ul()
                out.append(quote_html)
            else:
                close_all()
                out.append(quote_html)
        else:
            close_all()
            out.append(f"<p>{fmt_inline(stripped)}</p>")
        i += 1

    close_all()
    return "\n".join(out)


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>《体制内生存手册》（TZlive v0.4）在线/离线检索</title>
<style>
  :root {
    --bg: #f6f7f9;
    --card: #ffffff;
    --text: #1b2430;
    --muted: #5b6675;
    --border: #e1e6ed;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --level-a: #b91c1c;
    --level-a-bg: #fef2f2;
    --level-b: #1d4ed8;
    --level-b-bg: #eff6ff;
    --level-c: #047857;
    --level-c-bg: #ecfdf5;
    --risk-high: #991b1b;
    --risk-high-bg: #fee2e2;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.65;
  }
  header {
    background: #111827;
    color: #f9fafb;
    padding: 24px 20px 18px;
  }
  .wrap { max-width: 1040px; margin: 0 auto; padding: 0 16px; }
  header h1 { margin: 0 0 6px; font-size: 22px; }
  header p { margin: 0; color: #cbd5e1; font-size: 14px; }
  .tabs {
    display: flex;
    gap: 10px;
    margin-top: 14px;
    flex-wrap: wrap;
  }
  .tab-btn {
    border: 1px solid #374151;
    background: #1f2937;
    color: #e5e7eb;
    padding: 7px 14px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 14px;
  }
  .tab-btn.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
    font-weight: 600;
  }
  .controls {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    margin: 18px 0;
    display: grid;
    gap: 12px;
  }
  .search-input {
    width: 100%;
    padding: 11px 14px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    font-size: 15px;
    outline: none;
  }
  .search-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(29,78,216,0.12); }
  .filters {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  select {
    padding: 7px 10px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    background: #fff;
    font-size: 13px;
    color: var(--text);
  }
  .stats { font-size: 13px; color: var(--muted); margin-left: auto; }
  .cards { display: grid; gap: 14px; padding-bottom: 48px; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    transition: box-shadow 0.25s, border-color 0.25s;
  }
  .card.flash {
    border-color: var(--accent);
    box-shadow: 0 0 0 4px rgba(29,78,216,0.18);
  }
  .card-head {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    margin-bottom: 8px;
  }
  .card-id {
    font-size: 12px;
    font-weight: 700;
    color: var(--accent);
    background: var(--accent-soft);
    padding: 2px 8px;
    border-radius: 999px;
  }
  .badge {
    font-size: 12px;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 600;
  }
  .lvl-A { color: var(--level-a); background: var(--level-a-bg); }
  .lvl-B { color: var(--level-b); background: var(--level-b-bg); }
  .lvl-C { color: var(--level-c); background: var(--level-c-bg); }
  .risk-高 { color: var(--risk-high); background: var(--risk-high-bg); }
  .tag-muted { color: var(--muted); background: #f1f5f9; font-weight: 500; }
  .card h3 { margin: 4px 0 10px; font-size: 17px; }
  .plain {
    background: #f8fafc;
    border-left: 3px solid var(--accent);
    padding: 9px 12px;
    margin: 8px 0 10px;
    font-size: 14px;
  }
  details summary {
    cursor: pointer;
    color: var(--accent);
    font-size: 13px;
    font-weight: 600;
    user-select: none;
  }
  .meta-list { margin: 10px 0 0; padding-left: 18px; font-size: 13.5px; color: #334155; }
  .meta-list li { margin-bottom: 6px; }
  .checklist-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 18px 20px;
  }
  .checklist-card h2 { margin-top: 0; font-size: 18px; }
  .checklist-card h3 { font-size: 15px; margin: 16px 0 8px; color: #0f172a; border-bottom: 1px solid #eef2f7; padding-bottom: 4px; }
  .checklist-card blockquote {
    margin: 8px 0;
    padding: 8px 12px;
    background: #f8fafc;
    border-left: 3px solid #64748b;
    font-size: 13.5px;
    color: #334155;
  }
  .checklist-card hr { border: 0; border-top: 1px solid var(--border); margin: 16px 0; }
  .table-wrap { overflow-x: auto; margin: 10px 0 16px; }
  .checklist-card table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13.5px;
  }
  .checklist-card th, .checklist-card td {
    border: 1px solid var(--border);
    padding: 8px 10px;
    text-align: left;
    vertical-align: top;
  }
  .checklist-card th {
    background: #f8fafc;
    font-weight: 600;
    color: #0f172a;
    white-space: nowrap;
  }
  .checklist-card tbody tr:nth-child(even) { background: #fbfdff; }
  .checklist-card td:first-child { font-weight: 600; color: #0f172a; min-width: 130px; }
  .ref-link {
    display: inline-block;
    background: #eff6ff;
    color: #1d4ed8;
    border-radius: 4px;
    padding: 0 6px;
    font-size: 12px;
    text-decoration: underline;
    cursor: pointer;
  }
  .ref-chip {
    display: inline-block;
    background: #f1f5f9;
    color: #475569;
    border-radius: 4px;
    padding: 0 5px;
    font-size: 12px;
  }
  .hidden { display: none; }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <h1>《体制内生存手册》（TZlive v0.4）在线/离线检索页</h1>
    <p>适用人群：体制内新人 / 大型企业员工 / 与体制打交道的企业和从业者 · 支持正文、应急清单与黑话速查表实时检索</p>
    <div class="tabs">
      <button class="tab-btn active" id="tab-cards" onclick="switchTab('cards')">手册条目（__CARD_COUNT__ 条）</button>
      <button class="tab-btn" id="tab-docs" onclick="switchTab('docs')">应急清单与黑话速查（__DOC_COUNT__ 份）</button>
    </div>
  </div>
</header>

<main class="wrap">
  <section id="view-cards">
    <div class="controls">
      <input id="q" class="search-input" type="search" placeholder="输入关键词搜索，支持连续短语（如：先干后补、突击采访、政务钉、补签、政治骗子、谈话函询）...">
      <div class="filters">
        <select id="f-ch"><option value="">全部章节</option></select>
        <select id="f-lvl">
          <option value="">全部依据等级</option>
          <option value="A">A 级（硬法规/监测红线）</option>
          <option value="B">B 级（规范与实证机理）</option>
          <option value="C">C 级（实战经验）</option>
        </select>
        <select id="f-aud">
          <option value="">全部读者</option>
          <option value="体制内">体制内/国企</option>
          <option value="大企业">大型企业</option>
          <option value="政企">外单位/政企对接</option>
        </select>
        <select id="f-risk">
          <option value="">全部风险</option>
          <option value="高">高风险红线</option>
          <option value="中">中风险</option>
          <option value="低">低风险</option>
        </select>
        <span class="stats" id="stats"></span>
      </div>
    </div>
    <div class="cards" id="card-list"></div>
  </section>

  <section id="view-docs" class="hidden" style="padding-bottom:48px;">
    <div class="controls">
      <input id="q-doc" class="search-input" type="search" placeholder="在应急清单与黑话速查表中搜索（如：圈阅、含权量、传签、拟办、容缺受理、突发采访）...">
      <div class="filters">
        <span class="stats" id="doc-stats"></span>
      </div>
    </div>
    <div class="cards" id="doc-list"></div>
  </section>
</main>

<script>
const DATA = __JSON_PAYLOAD__;

function escapeHtml(str) {
  return String(str || '').replace(/[&<>"]/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[s]));
}

function initFilters() {
  const chSel = document.getElementById('f-ch');
  DATA.chapters.forEach(ch => {
    const opt = document.createElement('option');
    opt.value = String(ch.chapter);
    opt.textContent = `${String(ch.chapter).padStart(2, '0')}. ${ch.title} (${ch.count})`;
    chSel.appendChild(opt);
  });
}

function renderCards(openId) {
  const q = document.getElementById('q').value.trim().toLowerCase();
  const tokens = q ? q.split(/\\s+/) : [];
  const ch = document.getElementById('f-ch').value;
  const lvl = document.getElementById('f-lvl').value;
  const aud = document.getElementById('f-aud').value;
  const risk = document.getElementById('f-risk').value;

  const list = DATA.cards.filter(c => {
    if (ch && String(c.chapter) !== ch) return false;
    if (lvl && (c.fields['依据等级'] || '').toUpperCase() !== lvl) return false;
    if (aud && !(c.tags['读者'] || '').includes(aud)) return false;
    if (risk && (c.tags['风险'] || '') !== risk) return false;
    if (tokens.length) {
      const hay = [c.title, c.chapter_title, ...Object.values(c.tags), ...Object.values(c.fields)].join('\\n').toLowerCase();
      if (!tokens.every(t => hay.includes(t))) return false;
    }
    return true;
  });

  document.getElementById('stats').textContent = `显示 ${list.length} / ${DATA.cards.length} 条`;
  const container = document.getElementById('card-list');
  if (!list.length) {
    container.innerHTML = '<div class="card">没有匹配的条目，请换个关键词或放宽筛选条件。</div>';
    return;
  }

  container.innerHTML = list.map(c => {
    const cid = `card-${c.chapter}-${c.item}`;
    const l = (c.fields['依据等级'] || '?').toUpperCase();
    const r = c.tags['风险'] || '';
    const audTag = c.tags['读者'] || '';
    const scene = c.tags['场景'] || '';
    const threshold = c.fields['执行门槛'] || c.fields['成本'] || '';
    const openAttr = openId === cid ? ' open' : '';
    return `
      <article class="card" id="${cid}">
        <div class="card-head">
          <span class="card-id">第 ${c.chapter} 节第 ${c.item} 条</span>
          <span class="badge lvl-${escapeHtml(l)}">依据 ${escapeHtml(l)}</span>
          ${r ? `<span class="badge risk-${escapeHtml(r)}">风险：${escapeHtml(r)}</span>` : ''}
          ${audTag ? `<span class="badge tag-muted">${escapeHtml(audTag)}</span>` : ''}
          ${scene ? `<span class="badge tag-muted">${escapeHtml(scene)}</span>` : ''}
        </div>
        <h3>${escapeHtml(c.title)}</h3>
        <div class="plain"><strong>说人话：</strong>${escapeHtml(c.fields['说人话'] || '')}</div>
        <details${openAttr}>
          <summary>展开执行门槛、后果、依据来源与备注</summary>
          <ul class="meta-list">
            <li><strong>执行门槛：</strong>${escapeHtml(threshold)}</li>
            <li><strong>收益与后果：</strong>${escapeHtml(c.fields['收益与后果'] || '')}</li>
            <li><strong>来源：</strong>${escapeHtml(c.fields['来源'] || '')}</li>
            <li><strong>备注：</strong>${escapeHtml(c.fields['备注'] || '')}</li>
          </ul>
        </details>
      </article>
    `;
  }).join('');
}

function renderDocs() {
  const q = document.getElementById('q-doc').value.trim().toLowerCase();
  const tokens = q ? q.split(/\\s+/) : [];
  const container = document.getElementById('doc-list');

  const tmp = document.createElement('div');
  let matchedDocs = 0;
  const htmlParts = [];

  DATA.checklists.forEach(d => {
    tmp.innerHTML = d.html;
    const docText = (d.title + '\n' + d.file + '\n' + (tmp.textContent || '')).toLowerCase();
    if (tokens.length && !tokens.every(t => docText.includes(t))) {
      return;
    }
    if (tokens.length) {
      const wraps = tmp.querySelectorAll('.table-wrap');
      wraps.forEach(wrap => {
        const rows = Array.from(wrap.querySelectorAll('tbody tr'));
        let visibleRows = 0;
        rows.forEach(tr => {
          const rowText = (tr.textContent || '').toLowerCase();
          if (tokens.every(t => rowText.includes(t))) {
            visibleRows += 1;
          } else {
            tr.remove();
          }
        });
        if (visibleRows === 0) {
          const prev = wrap.previousElementSibling;
          if (prev && prev.tagName === 'H3') prev.remove();
          wrap.remove();
        }
      });
    }
    matchedDocs += 1;
    htmlParts.push(`
      <article class="checklist-card" id="${escapeHtml(d.id)}">
        <div style="font-size:12px;color:#64748b;margin-bottom:6px;">${escapeHtml(d.file)}</div>
        ${tmp.innerHTML}
      </article>
    `);
  });

  document.getElementById('doc-stats').textContent = `显示 ${matchedDocs} / ${DATA.checklists.length} 份`;
  if (!matchedDocs) {
    container.innerHTML = '<div class="card">没有匹配的应急清单或黑话词条，请换个关键词试试。</div>';
    return;
  }
  container.innerHTML = htmlParts.join('');
}

function switchTab(tab) {
  document.getElementById('tab-cards').classList.toggle('active', tab === 'cards');
  document.getElementById('tab-docs').classList.toggle('active', tab === 'docs');
  document.getElementById('view-cards').classList.toggle('hidden', tab !== 'cards');
  document.getElementById('view-docs').classList.toggle('hidden', tab !== 'docs');
}

function jumpToCard(ch, item) {
  document.getElementById('q').value = '';
  document.getElementById('f-ch').value = '';
  document.getElementById('f-lvl').value = '';
  document.getElementById('f-aud').value = '';
  document.getElementById('f-risk').value = '';
  const cid = `card-${ch}-${item}`;
  switchTab('cards');
  renderCards(cid);
  const el = document.getElementById(cid);
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 1800);
  }
}

function jumpToDoc(docId) {
  document.getElementById('q-doc').value = '';
  renderDocs();
  switchTab('docs');
  const el = document.getElementById(docId);
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

document.getElementById('q-doc').addEventListener('input', () => renderDocs());

['q', 'f-ch', 'f-lvl', 'f-aud', 'f-risk'].forEach(id => {
  document.getElementById(id).addEventListener('input', () => renderCards());
  document.getElementById(id).addEventListener('change', () => renderCards());
});

initFilters();
renderCards();
renderDocs();
</script>
</body>
</html>
"""


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    mod = _load_parser_module(repo_root)
    chapters, cards = mod.parse_book(repo_root)
    try:
        validate_cards(cards)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    checklists_raw = mod.parse_checklists(repo_root)
    checklists = [
        {
            "id": _doc_id_from_filename(cl["file"]),
            "file": cl["file"],
            "title": cl["title"],
            "html": render_checklist_html(cl["content"]),
        }
        for cl in checklists_raw
    ]

    payload = {
        "chapters": chapters,
        "cards": [
            {
                "chapter": c["chapter"],
                "chapter_title": c["chapter_title"],
                "item": c["item"],
                "title": c["title"],
                "tags": c["tags"],
                "fields": c["fields"],
            }
            for c in cards
        ],
        "checklists": checklists,
    }
    json_str = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    out_html = (
        HTML_TEMPLATE.replace("__CARD_COUNT__", str(len(cards)))
        .replace("__DOC_COUNT__", str(len(checklists)))
        .replace("__JSON_PAYLOAD__", json_str)
    )

    dist_dir = repo_root / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    out_path = dist_dir / "tzlive-search.html"
    out_path.write_text(out_html, encoding="utf-8")
    print(
        f"Built {out_path}: {len(chapters)} chapters, {len(cards)} cards, {len(checklists)} checklists "
        f"({out_path.stat().st_size} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
