#!/usr/bin/env python3
"""Standard-library CLI search & parser for 《体制内生存手册》(TZlive).

Supports subcommands:
  search <query> [--chapter N] [--level A|B|C] [--audience 体制内|大企业|政企] [--limit 8] [--no-checklists]
  get <chapter> <item>
  list [--chapter N]
  checklist [keyword]
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
from pathlib import Path

BOOK_RE = re.compile(r"^(\d+)-(.+)\.md$")
CHAPTER_HEADING_RE = re.compile(r"^#\s*(\d+)\.\s*(.+)$")
ITEM_HEADING_RE = re.compile(r"^###\s*(\d+)\.\s*(.+)$")
TAG_RE = re.compile(r"<!--\s*标签:\s*(.+?)\s*-->")
FIELD_RE = re.compile(r"^-\s*(执行门槛|成本|说人话|收益与后果|依据等级|来源|备注)：(.*)$")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{3,}")


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise RuntimeError(f"Failed to read {path}: {e}") from e


def _is_tzlive_root(path: Path) -> bool:
    return (path / "book").is_dir() and (path / "docs").is_dir()


def resolve_repo_root() -> Path:
    """Resolve TZlive repository root requiring both book/ and docs/ directories."""
    env_root = os.environ.get("TZLIVE_ROOT")
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if _is_tzlive_root(p):
            return p
    candidate = Path(__file__).resolve().parents[3]
    if _is_tzlive_root(candidate):
        return candidate
    cwd = Path.cwd().resolve()
    if _is_tzlive_root(cwd):
        return cwd
    for parent in cwd.parents:
        if _is_tzlive_root(parent):
            return parent
    raise FileNotFoundError(
        "Cannot locate TZlive repository root (requires both book/ and docs/ directories). Set TZLIVE_ROOT."
    )


def parse_tags(raw: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for part in raw.strip().split():
        if "=" in part:
            k, v = part.split("=", 1)
            tags[k.strip()] = v.strip()
    return tags


def parse_book(repo_root: Path) -> tuple[list[dict], list[dict]]:
    """Parse all book/*.md files into (chapters, cards)."""
    book_dir = repo_root / "book"
    chapters: list[dict] = []
    cards: list[dict] = []

    for path in sorted(book_dir.glob("*.md")):
        m_file = BOOK_RE.match(path.name)
        if not m_file:
            continue
        ch_num = int(m_file.group(1))
        ch_title = m_file.group(2)
        lines = _read_text_safe(path).splitlines()

        intro_lines: list[str] = []
        current_item: dict | None = None
        seen_first_item = False

        for line in lines:
            m_ch = CHAPTER_HEADING_RE.match(line)
            if m_ch:
                ch_num = int(m_ch.group(1))
                ch_title = m_ch.group(2).strip()
                continue

            m_item = ITEM_HEADING_RE.match(line)
            if m_item:
                if current_item is not None:
                    cards.append(current_item)
                seen_first_item = True
                current_item = {
                    "chapter": ch_num,
                    "chapter_title": ch_title,
                    "chapter_file": f"book/{path.name}",
                    "item": int(m_item.group(1)),
                    "title": m_item.group(2).strip(),
                    "tags": {},
                    "fields": {},
                    "raw_lines": [line],
                }
                continue

            if not seen_first_item:
                if line.strip() and not line.startswith("[←") and not line.startswith("**"):
                    intro_lines.append(line.strip())
                continue

            current_item["raw_lines"].append(line)
            m_tag = TAG_RE.search(line)
            if m_tag:
                current_item["tags"] = parse_tags(m_tag.group(1))
                continue

            m_field = FIELD_RE.match(line)
            if m_field:
                current_item["fields"][m_field.group(1)] = m_field.group(2).strip()
            elif current_item["fields"] and line.startswith("  ") and line.strip():
                last_key = list(current_item["fields"].keys())[-1]
                current_item["fields"][last_key] += "\n" + line.strip()

        if current_item is not None:
            cards.append(current_item)

        chapters.append(
            {
                "chapter": ch_num,
                "title": ch_title,
                "file": f"book/{path.name}",
                "intro": " ".join(intro_lines),
                "count": sum(1 for c in cards if c["chapter"] == ch_num),
            }
        )

    return chapters, cards


def parse_checklists(repo_root: Path) -> list[dict]:
    """Parse all docs/*.md timeline checklists."""
    docs_dir = repo_root / "docs"
    items: list[dict] = []
    if not docs_dir.is_dir():
        return items
    for path in sorted(docs_dir.glob("*.md")):
        text = _read_text_safe(path)
        title = path.stem
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        items.append(
            {
                "file": f"docs/{path.name}",
                "title": title,
                "content": text,
            }
        )
    return items


def format_card(card: dict) -> str:
    level = card["fields"].get("依据等级", "?")
    tags = card.get("tags", {})
    tag_str = " ".join(f"{k}={v}" for k, v in tags.items())
    out = [
        f"【第 {card['chapter']} 节第 {card['item']} 条】{card['title']}",
        f"章节：{card['chapter_title']} ({card['chapter_file']}) | 依据等级：{level}"
        + (f" | {tag_str}" if tag_str else ""),
    ]
    for key in ("执行门槛", "成本", "说人话", "收益与后果", "来源", "备注"):
        val = card["fields"].get(key)
        if val:
            out.append(f"- {key}：{val}")
    return "\n".join(out)


def _extract_cjk_bigrams(tokens: list[str]) -> list[str]:
    bigrams: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        for run in CJK_RUN_RE.findall(tok):
            for i in range(len(run) - 1):
                bg = run[i : i + 2]
                if bg not in seen:
                    seen.add(bg)
                    bigrams.append(bg)
        # Keep short non-CJK or 1-2 char tokens too
        if not CJK_RUN_RE.search(tok) and tok.lower() not in seen:
            seen.add(tok.lower())
            bigrams.append(tok.lower())
    return bigrams


def _score_text_fields(title: str, sub_meta: str, body: str, tokens: list[str]) -> int:
    t_low = title.lower()
    m_low = sub_meta.lower()
    b_low = body.lower()

    # 1. Exact AND match across all space-separated tokens
    score = 0
    all_hit = True
    for tok in tokens:
        t = tok.lower()
        in_t = t in t_low
        in_m = t in m_low
        in_b = t in b_low
        if not (in_t or in_m or in_b):
            all_hit = False
            break
        if in_t:
            score += 8
        if in_m:
            score += 4
        if in_b:
            score += min(6, b_low.count(t))
    if all_hit and score > 0:
        return 1000 + score

    # 2. Fallback: continuous Chinese bigram matching (handles queries like "先干后补合同")
    bigrams = _extract_cjk_bigrams(tokens)
    if len(bigrams) < 2:
        return 0
    min_hits = max(2, math.ceil(len(bigrams) * 0.5))
    hits = 0
    bg_score = 0
    for bg in bigrams:
        in_t = bg in t_low
        in_m = bg in m_low
        in_b = bg in b_low
        if in_t or in_m or in_b:
            hits += 1
            bg_score += (4 if in_t else 0) + (2 if in_m else 0) + (1 if in_b else 0)
    if hits >= min_hits:
        return hits * 20 + bg_score
    return 0


def score_card(card: dict, tokens: list[str]) -> int:
    sub_meta = " ".join(card.get("tags", {}).values()) + " " + card["chapter_title"]
    body = "\n".join(card["fields"].values())
    return _score_text_fields(card["title"], sub_meta, body, tokens)


def score_checklist(cl: dict, tokens: list[str]) -> int:
    return _score_text_fields(cl["title"], cl["file"], cl["content"], tokens)


def cmd_search(args: argparse.Namespace, repo_root: Path) -> int:
    if args.limit <= 0:
        print("ERROR: --limit must be a positive integer.", file=sys.stderr)
        return 1

    _, cards = parse_book(repo_root)
    tokens = [tok for tok in re.split(r"\s+", args.query.strip()) if tok]
    if not tokens:
        print("Query cannot be empty.", file=sys.stderr)
        return 1

    matches: list[tuple[int, dict]] = []
    for c in cards:
        if args.chapter is not None and c["chapter"] != args.chapter:
            continue
        if args.level and c["fields"].get("依据等级", "").upper() != args.level.upper():
            continue
        if args.audience and args.audience not in c.get("tags", {}).get("读者", ""):
            continue
        s = score_card(c, tokens)
        if s > 0:
            matches.append((s, c))

    matches.sort(key=lambda x: (-x[0], x[1]["chapter"], x[1]["item"]))

    cl_matches: list[tuple[int, dict]] = []
    if not args.no_checklists and args.chapter is None and not args.level and not args.audience:
        for cl in parse_checklists(repo_root):
            s = score_checklist(cl, tokens)
            if s > 0:
                cl_matches.append((s, cl))
        cl_matches.sort(key=lambda x: (-x[0], x[1]["file"]))

    if not matches and not cl_matches:
        print(f'未在《体制内生存手册》正文或应急清单中检索到与 "{args.query}" 匹配的条目。')
        return 0

    if matches:
        shown = matches[: args.limit]
        print(f"正文共匹配 {len(matches)} 条（展示前 {len(shown)} 条）：\n")
        for _, c in shown:
            print(format_card(c))
            print()
    else:
        print("正文无直接匹配，但找到相关应急清单：\n")

    if cl_matches:
        print("=== 相关时间线应急清单（docs/） ===")
        for _, cl in cl_matches[:4]:
            print(f"- {cl['title']} -> {cl['file']}")
        print("可用 `python3 scripts/search_tzlive.py checklist <关键词>` 查看清单全文。")
    return 0


def cmd_get(args: argparse.Namespace, repo_root: Path) -> int:
    _, cards = parse_book(repo_root)
    for c in cards:
        if c["chapter"] == args.chapter and c["item"] == args.item:
            print(format_card(c))
            return 0
    print(f"未找到第 {args.chapter} 节第 {args.item} 条。", file=sys.stderr)
    return 1


def cmd_list(args: argparse.Namespace, repo_root: Path) -> int:
    chapters, cards = parse_book(repo_root)
    if args.chapter is None:
        print(f"《体制内生存手册》（TZlive）共 {len(chapters)} 节，{len(cards)} 条：\n")
        for ch in chapters:
            print(f"{ch['chapter']:02d}. {ch['title']}（{ch['count']} 条） -> {ch['file']}")
        return 0

    filtered = [c for c in cards if c["chapter"] == args.chapter]
    if not filtered:
        print(f"未找到第 {args.chapter} 节。", file=sys.stderr)
        return 1
    print(f"第 {args.chapter} 节《{filtered[0]['chapter_title']}》（共 {len(filtered)} 条）：\n")
    for c in filtered:
        level = c["fields"].get("依据等级", "?")
        risk = c.get("tags", {}).get("风险", "?")
        print(f"  {c['item']}. [{level} | 风险={risk}] {c['title']}")
    return 0


def cmd_checklist(args: argparse.Namespace, repo_root: Path) -> int:
    checklists = parse_checklists(repo_root)
    kw = (args.keyword or "").strip().lower()
    if not kw:
        print(f"共 {len(checklists)} 份时间线应急清单：\n")
        for idx, cl in enumerate(checklists, 1):
            print(f"{idx}. {cl['title']} -> {cl['file']}")
        return 0

    tokens = [tok for tok in re.split(r"\s+", kw) if tok]
    scored = []
    for cl in checklists:
        s = score_checklist(cl, tokens)
        if s > 0:
            scored.append((s, cl))
    scored.sort(key=lambda x: (-x[0], x[1]["file"]))
    if not scored:
        print(f'未找到匹配 "{args.keyword}" 的应急清单。')
        return 0
    for _, cl in scored:
        print(f"=== {cl['title']} ({cl['file']}) ===\n")
        print(cl["content"].strip())
        print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search 《体制内生存手册》(TZlive) entries & checklists")
    sub = parser.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("search", help="Search entries and checklists by keyword")
    sp.add_argument("query", help="Search query (supports space-separated AND or continuous Chinese phrase)")
    sp.add_argument("--chapter", type=int, help="Filter by chapter number (1-8)")
    sp.add_argument("--level", choices=["A", "B", "C"], help="Filter by evidence level (A/B/C)")
    sp.add_argument("--audience", help="Filter by audience tag, e.g. 体制内 / 大企业 / 政企")
    sp.add_argument("--limit", type=int, default=8, help="Max results to display (must be > 0, default 8)")
    sp.add_argument("--no-checklists", action="store_true", help="Exclude docs/ checklists from search output")

    gp = sub.add_parser("get", help="Get exact entry by chapter and item number")
    gp.add_argument("chapter", type=int, help="Chapter number")
    gp.add_argument("item", type=int, help="Item number")

    lp = sub.add_parser("list", help="List chapters or entries inside a chapter")
    lp.add_argument("--chapter", type=int, help="Optional chapter number")

    cp = sub.add_parser("checklist", help="List or view timeline emergency checklists in docs/")
    cp.add_argument("keyword", nargs="?", default="", help="Optional filter keyword")

    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        repo_root = resolve_repo_root()
        if args.command == "search":
            return cmd_search(args, repo_root)
        if args.command == "get":
            return cmd_get(args, repo_root)
        if args.command == "list":
            return cmd_list(args, repo_root)
        if args.command == "checklist":
            return cmd_checklist(args, repo_root)
    except (FileNotFoundError, RuntimeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
