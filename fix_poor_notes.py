#!/usr/bin/env python3
"""
fix_poor_notes.py
Automatically fixes the 3 poor notes (score <40) by merging duplicate frontmatter,
adding a minimal body, and preserving URLs.
"""

import sys
import csv
import re
from pathlib import Path

# Add parent directory to sys.path for imports
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe, parse_frontmatter, serialize_frontmatter
except ImportError as e:
    print(f"❌ Error importing modules: {e}")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path
AUDIT_CSV = VAULT_PATH / "00_CORE" / "vault_audit.csv"

def extract_urls(content: str) -> list:
    """Extract any URLs from the content."""
    return re.findall(r'https?://[^\s]+', content)

def fix_note(filepath: Path):
    """Clean up duplicate frontmatter and add a minimal body."""
    from datetime import datetime
    
    result = read_file_safe(filepath)
    content, _ = result if isinstance(result, tuple) else (result, 'utf-8')
    
    # Extract URLs before parsing
    urls = extract_urls(content)
    
    # Parse frontmatter (will merge duplicates automatically because it takes the last occurrence)
    fm, body = parse_frontmatter(content)
    
    # Ensure required fields
    if 'type' not in fm:
        fm['type'] = 'knowledge_asset'
    if 'title' not in fm:
        fm['title'] = filepath.stem.replace('A - ', '')
    if 'description' not in fm:
        fm['description'] = f"Overview of {filepath.stem.replace('A - ', '')} and its use cases."
    if 'tags' not in fm or not fm['tags']:
        fm['tags'] = ['#domain/thinking', 'todo']
    if 'folder' not in fm:
        fm['folder'] = 'root'
    if 'status' not in fm:
        fm['status'] = 'active'
    if 'last_updated' not in fm:
        fm['last_updated'] = datetime.now().strftime('%Y-%m-%d')
    
    # Ensure domain tag
    tags = fm.get('tags', [])
    has_domain = any('#domain/doing' in t or '#domain/thinking' in t for t in tags)
    if not has_domain:
        tags.append('#domain/thinking')
        fm['tags'] = tags
    
    # Build a minimal body if it's empty or too short
    body = body.strip()
    if len(body.split()) < 30:
        base = filepath.stem.replace('A - ', '')
        body_parts = [f"# {base}\n"]
        if fm.get('description'):
            body_parts.append(fm['description'])
        if urls:
            body_parts.append("\n**Resource URL:**")
            for url in urls:
                body_parts.append(f"- {url}")
        body_parts.append("\n## Related Notes\n- [[A - AI Tool Selection Strategy]]\n- [[A - Knowledge Work Automation Framework]]")
        body = "\n".join(body_parts)
    
    # Write the fixed content
    new_content = serialize_frontmatter(fm) + body
    write_file_safe(filepath, new_content)
    print(f"✅ Fixed: {filepath.name}")

def main():
    if not AUDIT_CSV.exists():
        print(f"❌ Audit CSV not found: {AUDIT_CSV}")
        return
    
    # Find poor notes
    poor_files = []
    with open(AUDIT_CSV, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                score = float(row['Score'])
                if score < 40:
                    poor_files.append(row['Filename'])
            except ValueError:
                continue
    
    if not poor_files:
        print("✅ No poor notes found.")
        return
    
    print(f"🔧 Fixing {len(poor_files)} poor notes...")
    for filename in poor_files:
        filepath = VAULT_PATH / filename
        if filepath.exists():
            fix_note(filepath)
        else:
            print(f"⚠️ File not found: {filename}")
    
    print("\n✅ Done! Run the audit again to see improvements.")

if __name__ == "__main__":
    main()