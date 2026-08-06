#!/usr/bin/env python3
"""
cleanup_metadata.py - Standardises metadata for all .md files in the vault root.
Version: 1.2 (case‑insensitive path comparison)
"""
import re
import sys
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).parent))
from config import VAULT_CONFIG
from vault_utils import read_file_safe, write_file_safe

VAULT_PATH = VAULT_CONFIG.vault_path.resolve()

SYSTEM_FILES = {
    "Index.md", "data_schema.md", "graph_map.md", "maintenance_playbook.md",
    "system_instructions.md", "System_Persona_Parameters.md", "YT_Analysis.md",
    "YT_Ingestor_v5.md", "Vault_Manifest.md", "Production_Hub_Hardware_Profile.md",
    "Hardware Profile - Production Hub (HP EliteBook 840 G5).md",
    "Hardware Profile - Research Engine (Surface Pro X).md",
    "CDE_BrainOS_State_Recap.md", "BrainOS_Master_State_Recap.md",
    "Automated Ingestion Protocol.md", "active-toolkit-playbook.md",
}

TYPE_MAPPING = {
    "knowledge": "knowledge_asset",
    "research": "research_extraction",
    "summary": "reference",
    "script": "playbook",
    "guide": "playbook",
    "manifest": "reference",
    "directory": "reference",
    "execution_plan": "execution_plan",
}

TYPE_TO_DOMAIN = {
    "playbook": "#domain/doing",
    "execution_plan": "#domain/doing",
    "infrastructure": "#domain/doing",
    "script": "#domain/doing",
    "index": "#domain/doing",
    "manifest": "#domain/doing",
    "hub": "#domain/doing",
    "knowledge_asset": "#domain/thinking",
    "concept": "#domain/thinking",
    "reference": "#domain/thinking",
    "analysis": "#domain/thinking",
    "strategy": "#domain/thinking",
    "research_extraction": "#domain/thinking",
    "summary": "#domain/thinking",
    "architecture": "#domain/thinking",
    "directory": "#domain/thinking",
    "system": "#domain/thinking",
    "log": "#domain/doing",
}

def parse_frontmatter(content: str) -> tuple[dict, str]:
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
    tags = frontmatter.get('tags', [])
    if any('#domain/doing' in str(t) for t in tags) or any('#domain/thinking' in str(t) for t in tags):
        return frontmatter, False
    doc_type = frontmatter.get('type', '').lower().strip()
    suggested = TYPE_TO_DOMAIN.get(doc_type)
    if suggested:
        tags.append(suggested)
        frontmatter['tags'] = tags
        return frontmatter, True
    return frontmatter, False

def cleanup_folder(frontmatter: dict) -> tuple[dict, bool]:
    folder = frontmatter.get('folder', '')
    if folder in ['01_ACTIVE', '02_KNOWLEDGE', '01_KNOWLEDGE', '02_OPERATIONS']:
        frontmatter['folder'] = 'root'
        return frontmatter, True
    if not folder:
        frontmatter['folder'] = 'root'
        return frontmatter, True
    return frontmatter, False

def cleanup_type(frontmatter: dict) -> tuple[dict, bool]:
    doc_type = frontmatter.get('type', '').lower().strip()
    new_type = TYPE_MAPPING.get(doc_type)
    if new_type and new_type != doc_type:
        frontmatter['type'] = new_type
        return frontmatter, True
    if not doc_type:
        frontmatter['type'] = 'knowledge_asset'
        return frontmatter, True
    return frontmatter, False

def main():
    print(f"🧹 Starting metadata cleanup: {VAULT_PATH}")
    files_processed = 0
    files_updated = 0
    skipped = 0
    errors = []

    for md_file in VAULT_PATH.glob("*.md"):
        if md_file.name in SYSTEM_FILES:
            skipped += 1
            continue
        # Compare resolved paths (case‑insensitive)
        if md_file.parent.resolve() != VAULT_PATH:
            continue

        files_processed += 1
        print(f"📄 Processing: {md_file.name}")

        try:
            result = read_file_safe(md_file)
            content = result[0] if isinstance(result, tuple) else result

            frontmatter, body = parse_frontmatter(content)
            if not frontmatter:
                print(f"   ⚠️  No frontmatter – skipping.")
                skipped += 1
                continue

            changed = False

            fm, folder_changed = cleanup_folder(frontmatter)
            if folder_changed:
                changed = True
                print(f"   ✅ Updated folder to: {fm.get('folder')}")
            frontmatter = fm

            fm, type_changed = cleanup_type(frontmatter)
            if type_changed:
                changed = True
                print(f"   ✅ Updated type to: {fm.get('type')}")
            frontmatter = fm

            fm, tag_changed = ensure_domain_tag(frontmatter)
            if tag_changed:
                changed = True
                print(f"   ✅ Added domain tag: {fm.get('tags')}")
            frontmatter = fm

            if 'last_updated' not in frontmatter:
                frontmatter['last_updated'] = datetime.now().strftime('%Y-%m-%d')
                changed = True
                print(f"   ✅ Added last_updated")
            if 'status' not in frontmatter:
                frontmatter['status'] = 'active'
                changed = True
                print(f"   ✅ Added status")

            if changed:
                new_content = serialize_frontmatter(frontmatter) + body
                write_file_safe(md_file, new_content)
                files_updated += 1
                print(f"   ✅ Saved changes")
            else:
                print(f"   ℹ️  No changes needed.")
        except Exception as e:
            errors.append((md_file.name, str(e)))
            print(f"   ❌ Error: {e}")

    print("\n" + "="*50)
    print("📊 SUMMARY")
    print("="*50)
    print(f"📁 Total root files scanned: {files_processed}")
    print(f"✅ Files updated: {files_updated}")
    print(f"⏭️  Skipped (system/no frontmatter): {skipped}")
    if errors:
        print("❌ Errors:")
        for fname, err in errors:
            print(f"   - {fname}: {err}")
    print("🎉 Cleanup complete!")

if __name__ == "__main__":
    main()