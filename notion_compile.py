"""
notion_compile.py  (v2 — keyword search mode)
──────────────────────────────────────────────
Searches your entire Notion workspace for pages matching your
keywords (e.g. "issue", "fix", "bug"), shows you a preview list
so you can confirm before compiling, then recursively fetches all
content and writes a single structured Markdown file.

SETUP (one-time):
  pip install notion-client python-dotenv
  

HOW TO GET YOUR CREDENTIALS:
  1. Go to https://www.notion.so/my-integrations
  2. Click "New integration" → give it a name → Submit
  3. Copy the "Internal Integration Token" → paste as NOTION_TOKEN below
  4. ⚠️  IMPORTANT: For EACH Notion page you want included, you must
     share it with your integration:
     Open the page → ··· (top right) → "Add connections" → select integration
     (Do this for top-level pages; child pages are inherited automatically)

USAGE:
  python notion_compile.py
  → Shows discovered pages, asks for confirmation
  → Outputs: issues_compiled.md
"""
# Add this at the top of the imports
from dotenv import load_dotenv
import os
import sys
from datetime import datetime
from notion_client import Client

# ──────────────────────────────────────────────────────────────
# ✏️  FILL THIS IN
load_dotenv()
NOTION_TOKEN = os.getenv("NOTION_TOKEN")

# Keywords to search — pages whose titles contain ANY of these will be found.
# Customize to match your Notion page naming style.
SEARCH_KEYWORDS = ["issue", "fix", "bug", "error", "problem", "patch", "debug", "ISSUE", "FIX", "BUG", "ERROR", "PROBLEM", "PATCH", "DEBUG","Issue"]

# Set to True to skip the confirmation prompt and compile immediately
AUTO_CONFIRM = False

# Page titles to always EXCLUDE even if they match a keyword (exact match)
EXCLUDE_TITLES = []

OUTPUT_FILE = "issues_compiled.md"
# ──────────────────────────────────────────────────────────────

notion = Client(auth=NOTION_TOKEN)


# ── helpers ───────────────────────────────────────────────────

def rich_text_to_str(rich_text_list: list) -> str:
    return "".join(rt.get("plain_text", "") for rt in rich_text_list)


def get_page_title(page: dict) -> str:
    props = page.get("properties", {})
    for prop in props.values():
        if prop.get("type") == "title":
            return rich_text_to_str(prop.get("title", [])) or "Untitled"
    return "Untitled"


def block_to_markdown(block: dict, indent: int = 0) -> str:
    btype = block.get("type", "")
    data  = block.get(btype, {})
    pad   = "  " * indent
    text  = rich_text_to_str(data.get("rich_text", []))

    mapping = {
        "heading_1":           f"## {text}",
        "heading_2":           f"### {text}",
        "heading_3":           f"#### {text}",
        "paragraph":           text if text else "",
        "bulleted_list_item":  f"{pad}- {text}",
        "numbered_list_item":  f"{pad}1. {text}",
        "to_do":               f"{pad}- [{'x' if data.get('checked') else ' '}] {text}",
        "toggle":              f"{pad}**{text}**",
        "quote":               f"> {text}",
        "callout":             f"> 💡 {text}",
        "code":                f"```{data.get('language', '')}\n{text}\n```",
        "divider":             "---",
        "image":               f"![image]({data.get('file', data.get('external', {})).get('url', '')})",
    }
    return mapping.get(btype, text)


def get_all_blocks(page_id: str) -> list:
    """Paginated block fetch."""
    blocks, cursor = [], None
    while True:
        kwargs = {"block_id": page_id, "page_size": 100}
        if cursor:
            kwargs["start_cursor"] = cursor
        resp = notion.blocks.children.list(**kwargs)
        blocks.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return blocks


def page_to_markdown(page_id: str, page_title: str, depth: int = 1) -> str:
    """Recursively render a page + all child pages as Markdown."""
    heading_prefix = "#" * min(depth, 4)
    lines = [f"{heading_prefix} {page_title}", ""]

    try:
        blocks = get_all_blocks(page_id)
    except Exception as e:
        lines.append(f"*[Could not fetch content: {e}]*")
        return "\n".join(lines)

    for block in blocks:
        btype = block.get("type", "")

        if btype == "child_page":
            child_id    = block["id"]
            child_title = block.get("child_page", {}).get("title", "Untitled")
            lines.append(page_to_markdown(child_id, child_title, depth + 1))
        else:
            md_line = block_to_markdown(block)
            if md_line:
                lines.append(md_line)

            # Nested children (toggles, list sub-items, etc.)
            if block.get("has_children"):
                try:
                    child_blocks = get_all_blocks(block["id"])
                    for cb in child_blocks:
                        cb_md = block_to_markdown(cb, indent=1)
                        if cb_md:
                            lines.append(cb_md)
                except Exception:
                    pass

    lines.append("")
    return "\n".join(lines)


# ── search ────────────────────────────────────────────────────

def search_pages_by_keyword(keyword: str) -> list:
    """Paginated search for a single keyword."""
    results, cursor = [], None
    while True:
        kwargs = {
            "query": keyword,
            "filter": {"value": "page", "property": "object"},
            "page_size": 100,
        }
        if cursor:
            kwargs["start_cursor"] = cursor
        resp = notion.search(**kwargs)
        results.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")
    return results


def discover_pages(keywords: list, exclude_titles: list) -> list:
    """
    Search all keywords, deduplicate by page ID, filter exclusions.
    Returns list of (page_id, title) sorted alphabetically by title.
    """
    seen_ids = {}
    exclude_lower = {t.lower() for t in exclude_titles}

    for kw in keywords:
        print(f"  Searching: '{kw}'...")
        try:
            pages = search_pages_by_keyword(kw)
            for page in pages:
                pid   = page["id"]
                title = get_page_title(page)
                if pid not in seen_ids and title.lower() not in exclude_lower:
                    seen_ids[pid] = title
        except Exception as e:
            print(f"  WARNING: search for '{kw}' failed — {e}")

    return sorted(seen_ids.items(), key=lambda x: x[1].lower())


# ── main ──────────────────────────────────────────────────────

def main():
    print("=" * 55)
    print("  Notion Issues Compiler  (v2 — keyword search)")
    print("=" * 55)
    print(f"\nSearching workspace for: {SEARCH_KEYWORDS}\n")

    discovered = discover_pages(SEARCH_KEYWORDS, EXCLUDE_TITLES)

    if not discovered:
        print("\n❌  No pages found. Check that:")
        print("   1. NOTION_TOKEN is correct")
        print("   2. Pages are shared with your integration")
        print("   3. Page titles contain at least one search keyword")
        sys.exit(1)

    print(f"\n✅  Found {len(discovered)} matching page(s):\n")
    for i, (pid, title) in enumerate(discovered, 1):
        print(f"  [{i:>2}] {title}")

    # ── confirmation / exclusion step ─────────────────────────
    if not AUTO_CONFIRM:
        print("\nOptions:")
        print("  • Press ENTER to compile ALL pages above")
        print("  • Type numbers to EXCLUDE (e.g. '3 7 12') then ENTER")
        print("  • Type 'q' to quit")
        choice = input("\nYour choice: ").strip().lower()

        if choice == "q":
            print("Aborted.")
            sys.exit(0)

        if choice:
            try:
                exclude_nums = {int(n) for n in choice.split()}
                discovered = [
                    (pid, t) for i, (pid, t) in enumerate(discovered, 1)
                    if i not in exclude_nums
                ]
                print(f"\nCompiling {len(discovered)} page(s)...")
            except ValueError:
                print("Invalid input — compiling all pages.")

    # ── compile ───────────────────────────────────────────────
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    sections = [
        "# Issues & Fixes — Compiled Summary\n"
        f"*Auto-compiled from Notion on {now}*\n"
        f"*Keywords searched: {', '.join(SEARCH_KEYWORDS)}*\n\n"
        "---\n"
    ]

    total = len(discovered)
    for i, (pid, title) in enumerate(discovered, 1):
        print(f"  [{i}/{total}] Fetching: {title}")
        sections.append(page_to_markdown(pid, title, depth=1))
        sections.append("\n---\n")

    full_doc = "\n".join(sections)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(full_doc)

    print(f"\n✅  Done!  →  {OUTPUT_FILE}")
    print(f"    Pages compiled  : {total}")
    print(f"    Total characters: {len(full_doc):,}")


if __name__ == "__main__":
    main()
