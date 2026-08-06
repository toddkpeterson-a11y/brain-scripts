#!/usr/bin/env python3
"""
process_breakdown_recommendations.py (v2)
Processes the note_breakdown_recommendations_v2.csv to:
- Update 'playbook' notes to type: playbook
- Split 'split_atomic' notes into separate atomic notes (and delete original)
- Enhance 'keep_atomic' notes (ensure required metadata)
- Preserves source metadata (source_video, source_channel) when splitting
Version: 2.0
"""

import csv
import re
import sys
import time
import shutil
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe, parse_frontmatter, serialize_frontmatter
    from gemini_client import GeminiClient
except ImportError as e:
    print(f"❌ Error importing modules: {e}")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path
CSV_PATH = VAULT_PATH / "00_CORE" / "note_breakdown_recommendations_v2.csv"
BACKUP_DIR = VAULT_PATH / "00_CORE" / "split_originals"  # archive originals of split notes

# ============================================================
# SPLIT PROMPT (preserves source metadata)
# ============================================================
SPLIT_PROMPT = """
You are an expert knowledge engineer. You are given a single Markdown note that covers multiple distinct concepts. Your task is to split this note into several **atomic notes**, each focused on one core concept.

For each atomic note, you must provide:
- A descriptive filename (without extension) starting with "A - ".
- Full YAML frontmatter following the standard schema:
  type: knowledge_asset or playbook (choose appropriately)
  title: "Descriptive Title"
  description: "One-sentence summary"
  tags: [list, of, tags] including either #domain/thinking or #domain/doing
  status: active
  folder: root
  last_updated: YYYY-MM-DD
  supports: [] (you may leave empty or add plausible [[Links]])
  depends_on: []
  contradicts: []
  derived_from: []
  source_video: "{source_video}"
  source_channel: "{source_channel}"
- The body should contain the core insight, presented clearly (use headings, bullet points, etc.).
- Include a "## Related Notes" section with at least 2 wikilinks to other notes (use [[Placeholder]] if unknown).

IMPORTANT: Output each atomic note as a separate Markdown file block starting with `### File: A - [Topic].md`.

Original note content:
---
{content}
---

Return the split notes only, no extra commentary.
"""

# ============================================================
# FUNCTIONS
# ============================================================

def backup_file(filepath: Path) -> Path:
    archive_dir = BACKUP_DIR
    archive_dir.mkdir(parents=True, exist_ok=True)
    dest = archive_dir / filepath.name
    shutil.copy2(filepath, dest)
    return dest

def update_playbook(filepath: Path) -> bool:
    try:
        result = read_file_safe(filepath)
        content, _ = result if isinstance(result, tuple) else (result, 'utf-8')
        fm, body = parse_frontmatter(content)
        if fm.get('type') == 'playbook':
            return False
        fm['type'] = 'playbook'
        fm['folder'] = 'root'
        if 'last_updated' not in fm:
            fm['last_updated'] = datetime.now().strftime('%Y-%m-%d')
        new_content = serialize_frontmatter(fm) + body
        write_file_safe(filepath, new_content)
        return True
    except Exception as e:
        print(f"   ❌ Error updating playbook: {e}")
        return False

def split_note(filepath: Path, client: GeminiClient) -> list[str]:
    try:
        result = read_file_safe(filepath)
        content, _ = result if isinstance(result, tuple) else (result, 'utf-8')
        fm, body = parse_frontmatter(content)
        source_video = fm.get('source_video', 'Unknown')
        source_channel = fm.get('source_channel', 'Unknown')
        prompt = SPLIT_PROMPT.format(
            content=content,
            source_video=source_video,
            source_channel=source_channel
        )
        response = client.generate_content(prompt, temperature=0.4, max_output_tokens=8192)
        blocks = re.split(r"###\s*File:\s*", response)
        saved_files = []
        for block in blocks:
            if not block.strip():
                continue
            lines = block.strip().split('\n')
            raw_filename = lines[0].strip()
            if not raw_filename:
                continue
            filename = re.sub(r'[\\/*?:"<>|]', '', raw_filename)
            if not filename.endswith('.md'):
                filename += '.md'
            file_content = '\n'.join(lines[1:]).strip()
            if not file_content.startswith('---'):
                # Add minimal frontmatter if missing
                base = filename.replace('.md', '')
                minimal_fm = {
                    'type': 'knowledge_asset',
                    'title': base,
                    'description': f'Atomic note derived from {filepath.name}',
                    'tags': ['#domain/thinking', 'todo'],
                    'status': 'active',
                    'folder': 'root',
                    'last_updated': datetime.now().strftime('%Y-%m-%d'),
                    'source_video': source_video,
                    'source_channel': source_channel
                }
                file_content = serialize_frontmatter(minimal_fm) + file_content
            dest_path = VAULT_PATH / filename
            if dest_path.exists():
                print(f"   ⚠️ Warning: {filename} already exists, skipping.")
                continue
            write_file_safe(dest_path, file_content)
            saved_files.append(filename)
            print(f"   ✅ Created atomic note: {filename}")
        return saved_files
    except Exception as e:
        print(f"   ❌ Error splitting note: {e}")
        return []

def enhance_keep_atomic(filepath: Path) -> bool:
    try:
        result = read_file_safe(filepath)
        content, _ = result if isinstance(result, tuple) else (result, 'utf-8')
        fm, body = parse_frontmatter(content)
        changed = False
        if 'folder' not in fm:
            fm['folder'] = 'root'
            changed = True
        if 'status' not in fm:
            fm['status'] = 'active'
            changed = True
        if 'last_updated' not in fm:
            fm['last_updated'] = datetime.now().strftime('%Y-%m-%d')
            changed = True
        if 'tags' in fm and isinstance(fm['tags'], list):
            has_domain = any('#domain/doing' in t or '#domain/thinking' in t for t in fm['tags'])
            if not has_domain:
                doc_type = fm.get('type', 'knowledge_asset')
                if doc_type in ['playbook', 'execution_plan', 'infrastructure']:
                    fm['tags'].append('#domain/doing')
                else:
                    fm['tags'].append('#domain/thinking')
                changed = True
        if changed:
            new_content = serialize_frontmatter(fm) + body
            write_file_safe(filepath, new_content)
            return True
        return False
    except Exception as e:
        print(f"   ❌ Error enhancing: {e}")
        return False

def main():
    print("🚀 Processing breakdown recommendations (v2)...")

    if not CSV_PATH.exists():
        print(f"❌ CSV not found: {CSV_PATH}")
        print("   Run analyze_notes_for_breakdown.py first.")
        return

    try:
        client = GeminiClient()
        client.test_connection()
        print("✅ Gemini client ready.")
    except Exception as e:
        print(f"❌ Failed to initialize Gemini: {e}")
        sys.exit(1)

    with open(CSV_PATH, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    playbook_updated = 0
    split_success = 0
    split_failed = 0
    keep_enhanced = 0
    errors = []

    for idx, row in enumerate(rows, 1):
        filename = row['Filename']
        recommendation = row['Recommendation']
        filepath = VAULT_PATH / filename

        if not filepath.exists():
            print(f"⚠️ [{idx}] File not found: {filename} – skipping.")
            continue

        print(f"\n[{idx}] Processing: {filename} -> {recommendation}")

        if recommendation == 'playbook':
            if update_playbook(filepath):
                playbook_updated += 1
                print(f"   ✅ Updated type to playbook.")
            else:
                print(f"   ℹ️ Already a playbook or no change needed.")

        elif recommendation == 'split_atomic':
            # Backup original
            backup_file(filepath)
            print(f"   📦 Backed up original to {BACKUP_DIR / filename}")
            # Split
            created_files = split_note(filepath, client)
            if created_files:
                filepath.unlink()
                print(f"   🗑️ Deleted original: {filename}")
                split_success += 1
            else:
                print(f"   ❌ Splitting failed – original preserved.")
                split_failed += 1
            time.sleep(15)  # rate limit

        elif recommendation == 'keep_atomic':
            if enhance_keep_atomic(filepath):
                keep_enhanced += 1
                print(f"   ✅ Enhanced metadata.")
            else:
                print(f"   ℹ️ Already compliant.")

        else:
            print(f"   ⚠️ Unknown recommendation: {recommendation}")

        if recommendation in ['split_atomic']:
            time.sleep(5)

    print("\n" + "=" * 60)
    print("📊 PROCESSING SUMMARY")
    print("=" * 60)
    print(f"✅ Playbook notes updated: {playbook_updated}")
    print(f"✅ Atomic splits successful: {split_success}")
    print(f"❌ Atomic splits failed: {split_failed}")
    print(f"✅ Keep_atomic notes enhanced: {keep_enhanced}")
    if errors:
        print("⚠️ Errors encountered:")
        for err in errors:
            print(f"   {err}")
    print("🎉 Processing complete.")

if __name__ == "__main__":
    main()