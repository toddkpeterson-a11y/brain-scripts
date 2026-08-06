#!/usr/bin/env python3
"""
enhance_low_scoring_notes.py
Targeted AI enhancement for notes scoring < 60 in the vault audit.
Version: 2.0 - Typed Edges & Internal Links Upgrade

- Processes all notes with score < 60 (configurable)
- Uses Gemini to generate enriched metadata, typed edges, and related links
- Merges new data with existing frontmatter
- Writes improvements back to the file
- Respects system file exclusions
"""

import csv
import re
import sys
import time
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe
    from gemini_client import GeminiClient
except ImportError as e:
    print(f"❌ Error: {e}")
    sys.exit(1)

# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------
VAULT_PATH = VAULT_CONFIG.vault_path
AUDIT_CSV = VAULT_PATH / "00_CORE" / "vault_audit.csv"
MIN_SCORE_TO_REINGEST = 60   # Process all notes below this score

# All valid note names (without .md) for link suggestions
ALL_NOTES = sorted([f.stem for f in VAULT_PATH.glob("*.md") if f.parent == VAULT_PATH])

# Files we should never touch (system core)
SYSTEM_FILES = {
    "Index", "data_schema", "graph_map", "maintenance_playbook",
    "system_instructions", "System_Persona_Parameters", "YT_Analysis",
    "YT_Ingestor_v5", "Vault_Manifest", "Production_Hub_Hardware_Profile",
    "Hardware Profile - Production Hub (HP EliteBook 840 G5)",
    "Hardware Profile - Research Engine (Surface Pro X)",
    "CDE_BrainOS_State_Recap", "BrainOS_Master_State_Recap",
    "Automated Ingestion Protocol", "active-toolkit-playbook"
}

# ----------------------------------------------------------------------
# Frontmatter Helpers
# ----------------------------------------------------------------------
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
    """Convert frontmatter dict to YAML string."""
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

def extract_yaml_from_response(response: str) -> str:
    """
    Extract YAML from Gemini response.
    Handles raw YAML, code-fenced YAML, and partial YAML blocks.
    """
    response = response.strip()
    # Try code fences first
    code_pattern = r'```(?:yaml)?\s*\n(.*?)\n```'
    match = re.search(code_pattern, response, re.DOTALL)
    if match:
        return match.group(1).strip()
    # Look for key-value pairs at start
    if re.match(r'^(description|tags|supports|depends_on|contradicts|derived_from|related_concepts)\s*:', response, re.MULTILINE):
        return response
    # Fallback: extract between `---` delimiters
    yaml_match = re.search(r'---\s*\n(.*?)\n---', response, re.DOTALL)
    if yaml_match:
        return yaml_match.group(1).strip()
    # Last resort: collect lines that look like YAML
    lines = []
    in_yaml = False
    for line in response.split('\n'):
        if re.match(r'^(description|tags|supports|depends_on|contradicts|derived_from|related_concepts)\s*:', line):
            in_yaml = True
        if in_yaml and line.strip():
            lines.append(line)
        elif in_yaml and not line.strip():
            break
    return '\n'.join(lines)

def parse_yaml_block(yaml_text: str) -> dict:
    """Parse YAML text into a dictionary, handling lists."""
    result = {}
    for line in yaml_text.split('\n'):
        if ':' in line:
            key, val = line.split(':', 1)
            key = key.strip()
            val = val.strip()
            if val.startswith('[') and val.endswith(']'):
                val = [v.strip().strip('"').strip("'") for v in val[1:-1].split(',')]
            result[key] = val
    return result

# ----------------------------------------------------------------------
# Main Enhancement Logic
# ----------------------------------------------------------------------
def main():
    print("🧠 Enhancing low‑scoring notes (v2 with Typed Edges)")

    if not AUDIT_CSV.exists():
        print(f"❌ Audit file not found: {AUDIT_CSV}")
        print("   Run python audit_vault_v2.py first.")
        return

    # Read audit CSV to find files with score < MIN_SCORE_TO_REINGEST
    targets = []
    with open(AUDIT_CSV, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                score = float(row.get('Score', 100))
                fname = row.get('Filename', '')
                if score < MIN_SCORE_TO_REINGEST and fname not in SYSTEM_FILES:
                    targets.append(fname)
            except (ValueError, TypeError):
                continue

    if not targets:
        print(f"🎉 No files scoring below {MIN_SCORE_TO_REINGEST} found!")
        return

    print(f"📝 Found {len(targets)} files to enhance.")

    # Initialize Gemini client
    try:
        client = GeminiClient()
        # Test connection
        client.generate_content("Just say 'OK'.")
        print("✅ Gemini client ready.")
    except Exception as e:
        print(f"❌ Gemini client failed: {e}")
        return

    # Build the list of available notes for the prompt
    notes_list = "\n".join(ALL_NOTES)

    processed = 0
    errors = []

    for fname in targets:
        fpath = VAULT_PATH / fname
        if not fpath.exists():
            print(f"   ⚠️  File not found: {fname}")
            continue

        print(f"\n--- Processing: {fname} ---")

        try:
            # Read file
            result = read_file_safe(fpath)
            content = result[0] if isinstance(result, tuple) else result

            # Parse existing frontmatter and body
            existing_fm, body = parse_frontmatter(content)

            # Extract existing description/tags for context
            current_desc = existing_fm.get('description', 'None')
            current_tags = existing_fm.get('tags', [])
            current_supports = existing_fm.get('supports', [])
            current_depends = existing_fm.get('depends_on', [])
            current_contradicts = existing_fm.get('contradicts', [])
            current_derived = existing_fm.get('derived_from', [])

            # Build prompt for Gemini - now with typed edges
            prompt = f"""
You are enhancing a knowledge base note with improved metadata and typed edges.

**Filename:** {fname}

**Current frontmatter:**
- description: {current_desc}
- tags: {current_tags}
- supports: {current_supports}
- depends_on: {current_depends}
- contradicts: {current_contradicts}
- derived_from: {current_derived}

**Note body (first 2000 characters):**
{body[:2000]}

**Available notes to link to (use ONLY these exact names):**
{notes_list}

**Task:**
Generate improved frontmatter for this note. Provide:
1. A **concise, specific description** (1 sentence, no "TODO").
2. An **enriched list of tags** (3-5 relevant tags, include #domain/doing or #domain/thinking).
3. **Typed edge lists** – each a list of note names from the available notes:
   - `supports`: notes that this note supports or substantiates
   - `depends_on`: notes that this note relies on
   - `contradicts`: notes that this note contradicts or challenges
   - `derived_from`: notes from which this note is derived
4. **related_concepts**: a list of 3-5 note names that are related (these will become a "Related Notes" section).

**Output format (YAML only, no markdown):**
description: "Your improved description here"
tags: [tag1, tag2, tag3]
supports: [NoteName1, NoteName2]
depends_on: [NoteName3]
contradicts: []
derived_from: []
related_concepts: [NoteA, NoteB, NoteC]

Do NOT wrap in ```yaml`` or ```. Return ONLY the YAML block.
"""

            response = client.generate_content(prompt)

            # Extract YAML from response
            yaml_text = extract_yaml_from_response(response)
            if not yaml_text:
                print(f"   ❌ Could not extract YAML from Gemini response.")
                print(f"   Response preview: {response[:200]}...")
                errors.append((fname, "No YAML extracted"))
                continue

            # Parse the extracted YAML
            response_fm = parse_yaml_block(yaml_text)
            if not response_fm:
                print(f"   ❌ Could not parse YAML.")
                errors.append((fname, "Failed to parse YAML"))
                continue

            # Merge improvements into existing frontmatter
            changed = False

            # Description
            if 'description' in response_fm and response_fm['description']:
                existing_fm['description'] = response_fm['description']
                print(f"   ✅ Updated description")
                changed = True

            # Tags
            if 'tags' in response_fm and response_fm['tags']:
                tags = response_fm['tags']
                if isinstance(tags, str):
                    tags = [t.strip() for t in tags.split(',')]
                # Ensure domain tags
                has_doing = any('#domain/doing' in str(t) for t in tags)
                has_thinking = any('#domain/thinking' in str(t) for t in tags)
                if not has_doing and not has_thinking:
                    doc_type = existing_fm.get('type', 'knowledge_asset')
                    if doc_type in ['playbook', 'execution_plan', 'infrastructure']:
                        tags.append('#domain/doing')
                    else:
                        tags.append('#domain/thinking')
                existing_fm['tags'] = tags
                print(f"   ✅ Updated tags: {tags}")
                changed = True

            # Typed edges - merge (preserve existing, add new)
            edge_fields = ['supports', 'depends_on', 'contradicts', 'derived_from']
            for field in edge_fields:
                if field in response_fm and response_fm[field]:
                    new_list = response_fm[field]
                    if isinstance(new_list, str):
                        new_list = [v.strip() for v in new_list.split(',')]
                    # Filter to ensure they are valid note names (from ALL_NOTES)
                    valid = [n for n in new_list if n in ALL_NOTES]
                    if valid:
                        existing_fm[field] = list(set(existing_fm.get(field, []) + valid))
                        print(f"   ✅ Added {len(valid)} to {field}")
                        changed = True

            # Ensure folder is 'root'
            if existing_fm.get('folder') != 'root':
                existing_fm['folder'] = 'root'
                changed = True

            existing_fm['last_updated'] = datetime.now().strftime('%Y-%m-%d')
            if 'status' not in existing_fm:
                existing_fm['status'] = 'active'

            # Add related notes section to body
            related_links = response_fm.get('related_concepts', [])
            if isinstance(related_links, str):
                related_links = [l.strip() for l in related_links.split(',')]

            new_body = body

            if related_links:
                # Filter out any empty strings and ensure they exist in ALL_NOTES
                valid_links = []
                for link in related_links:
                    link = link.strip()
                    if link and link in ALL_NOTES:
                        valid_links.append(link)

                if valid_links:
                    # Remove any existing "## Related Notes" section to avoid duplication
                    if "## Related Notes" in new_body:
                        new_body = re.sub(
                            r'\n?## Related Notes.*$',
                            '',
                            new_body,
                            flags=re.DOTALL
                        ).rstrip()

                    # Append new section
                    links_section = "\n\n## Related Notes"
                    for note in valid_links:
                        links_section += f"\n- [[{note}]]"
                    new_body += links_section
                    print(f"   ✅ Added {len(valid_links)} internal links")
                    changed = True

            if changed:
                new_content = serialize_frontmatter(existing_fm) + new_body
                write_file_safe(fpath, new_content)
                processed += 1
                print(f"   ✅ Saved changes to: {fname}")
            else:
                print(f"   ℹ️  No changes needed for: {fname}")

        except Exception as e:
            errors.append((fname, str(e)))
            print(f"   ❌ Error: {e}")

        # Rate limiting: 4 calls per minute = 15 seconds pause
        time.sleep(15)

    # Summary
    print("\n" + "=" * 50)
    print("📊 SUMMARY")
    print("=" * 50)
    print(f"✅ Files successfully enhanced: {processed}")
    print(f"❌ Errors encountered: {len(errors)}")
    if errors:
        print("\nErrors:")
        for fname, err in errors:
            print(f"   - {fname}: {err}")

    print("\n🎉 Enhancement complete! Run the audit again to see your new scores.")
    print("   python audit_vault_v2.py")

if __name__ == "__main__":
    main()