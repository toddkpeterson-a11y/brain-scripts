#!/usr/bin/env python3
"""
tag_vault_folders.py - Updated for Flat Vault
Version: 3.1 (Fixed tuple return from read_file_safe)
- Handles read_file_safe returning (content, encoding).
"""

import re
from pathlib import Path
from datetime import datetime
import sys

sys.path.append(str(Path(__file__).parent))
try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe
except ImportError:
    from dataclasses import dataclass

    @dataclass
    class VAULT_CONFIG:
        vault_path: Path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
        backup_dir: Path = Path(r"C:\USERS\TODDK\Local Documents\Vault_Backups")

    VAULT_CONFIG = VAULT_CONFIG()


# Mapping: YAML 'type' -> suggested domain tag
TYPE_TO_DOMAIN = {
    "playbook": "#domain/doing",
    "execution_plan": "#domain/doing",
    "infrastructure": "#domain/doing",
    "script": "#domain/doing",
    "index": "#domain/doing",
    "manifest": "#domain/doing",
    "hub": "#domain/doing",
    "knowledge": "#domain/thinking",
    "knowledge_asset": "#domain/thinking",
    "concept": "#domain/thinking",
    "reference": "#domain/thinking",
    "analysis": "#domain/thinking",
    "strategy": "#domain/thinking",
    "research": "#domain/thinking",
    "research_extraction": "#domain/thinking",
    "summary": "#domain/thinking",
    "assessment": "#domain/thinking",
    "architecture": "#domain/thinking",
    "directory": "#domain/thinking",
    "system": "#domain/thinking",
    "log": "#domain/doing",
}

# Folders to skip entirely
SKIP_DIRS = {
    ".obsidian", "00_CORE", "Templates", "Developer",
    "Personal", "Taxes", "Vault_Backups", "WindowsPowerShell",
    ".trash", ".git", "__pycache__"
}


def parse_frontmatter(content: str) -> tuple[dict, str]:
    """Extract YAML frontmatter from Markdown content."""
    frontmatter = {}
    body = content
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n(.*)', content, re.DOTALL)
    if match:
        yaml_text = match.group(1)
        body = match.group(2)
        for line in yaml_text.split('\n'):
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip()
                val = val.strip()
                if val.startswith('[') and val.endswith(']'):
                    val = [v.strip().strip('"').strip("'") for v in val[1:-1].split(',')]
                frontmatter[key] = val
    return frontmatter, body


def serialize_frontmatter(frontmatter: dict) -> str:
    """Convert frontmatter dict back to YAML string."""
    lines = ['---']
    for key, val in frontmatter.items():
        if isinstance(val, list):
            val = [v for v in val if v and v.strip()]
            val = sorted(set(val))
            if not val:
                continue
            val_str = ', '.join(f'"{v}"' if ' ' in v else v for v in val)
            lines.append(f'{key}: [{val_str}]')
        else:
            lines.append(f'{key}: {val}')
    lines.append('---')
    return '\n'.join(lines) + '\n'


def ensure_domain_tag(frontmatter: dict) -> tuple[dict, bool]:
    """Ensure tags contain #domain/doing or #domain/thinking."""
    if 'tags' not in frontmatter or not frontmatter['tags']:
        frontmatter['tags'] = []
    tags = frontmatter['tags']

    has_doing = any('#domain/doing' in str(t) for t in tags)
    has_thinking = any('#domain/thinking' in str(t) for t in tags)

    if has_doing or has_thinking:
        return frontmatter, False

    doc_type = frontmatter.get('type', '').lower().strip()
    suggested = TYPE_TO_DOMAIN.get(doc_type, None)
    if suggested:
        tags.append(suggested)
        frontmatter['tags'] = tags
        return frontmatter, True
    return frontmatter, False


def main():
    vault_path = VAULT_CONFIG.vault_path
    print(f"🔍 Scanning vault root: {vault_path}")

    updated_files = 0
    skipped_files = 0
    problematic_files = []

    for md_file in vault_path.glob("*.md"):
        if any(part in SKIP_DIRS for part in md_file.parts):
            continue
        if len(md_file.parents) > 0 and md_file.parent.name != "Brain":
            continue

        try:
            # --- FIX: read_file_safe returns a tuple (content, encoding) ---
            result = read_file_safe(md_file)
            if isinstance(result, tuple):
                content, _ = result  # unpack encoding or other metadata
            else:
                content = result

            frontmatter, body = parse_frontmatter(content)

            if not frontmatter:
                print(f"⚠️  Skipping {md_file.name}: No frontmatter found.")
                skipped_files += 1
                continue

            updated_frontmatter, was_updated = ensure_domain_tag(frontmatter)

            if was_updated:
                new_content = serialize_frontmatter(updated_frontmatter) + body
                write_file_safe(md_file, new_content)
                updated_files += 1
                print(f"✅ Updated tags in: {md_file.name}")

        except Exception as e:
            problematic_files.append((md_file.name, str(e)))

    print("\n--- Summary ---")
    print(f"✅ Files updated with domain tag: {updated_files}")
    print(f"⚠️  Files skipped (no frontmatter): {skipped_files}")
    if problematic_files:
        print("❌ Errors encountered:")
        for fname, err in problematic_files:
            print(f"   - {fname}: {err}")
    print("🎉 Tagging complete.")


if __name__ == "__main__":
    main()