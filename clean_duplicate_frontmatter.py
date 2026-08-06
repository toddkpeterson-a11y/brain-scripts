#!/usr/bin/env python3
"""
clean_duplicate_frontmatter.py – Remove duplicate frontmatter blocks that appear inside the body.
Dry‑run by default – use --apply to actually write changes.
"""

import sys
import re
import shutil
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe
except ImportError as e:
    print(f"❌ Error importing Brain OS modules: {e}")
    sys.exit(1)

VAULT_PATH = VAULT_CONFIG.vault_path
BACKUP_DIR = VAULT_PATH.parent / f"duplicate_frontmatter_cleanup_{datetime.now().strftime('%Y-%m-%d')}"

def has_duplicate_frontmatter(content: str) -> bool:
    """
    Check if the file has more than one `---` frontmatter block.
    We'll count the number of times `---` appears at the start of a line.
    """
    # Split by lines and count lines that start with '---'
    lines = content.splitlines()
    frontmatter_count = 0
    in_frontmatter = False
    for line in lines:
        if line.strip() == '---':
            if not in_frontmatter:
                # First frontmatter start
                in_frontmatter = True
                frontmatter_count += 1
            else:
                # Second frontmatter end (or another frontmatter start)
                # We just count all `---` lines
                frontmatter_count += 1
    return frontmatter_count >= 3  # At least two frontmatter blocks (start, end, start, end...)

def remove_duplicate_frontmatter(content: str) -> str:
    """
    Remove the second frontmatter block (and any surrounding ```yaml fence).
    Keeps the content of the second block as plain text, but removes the `---` delimiters and fences.
    """
    # First, extract the first frontmatter block
    parts = content.split('---', 2)
    if len(parts) < 3:
        # No second frontmatter
        return content
    
    first_frontmatter = parts[1]
    rest = parts[2]
    
    # Now look for the second frontmatter in the rest
    # It might be preceded by a ```yaml fence, or not.
    # We'll find the first `---` in the rest and remove up to the next `---`.
    
    # Pattern: optional fence, then ---, then content, then ---, then rest
    # We'll just remove the first occurrence of `---` and the next `---` and the content in between.
    # But we want to keep the content as plain text (no fence, no delimiters).
    
    # Simpler approach: Split by `---` and rejoin, keeping only the first frontmatter.
    # But we want to keep the body content (including the content of the second block).
    # So we'll do: everything before the second frontmatter start + content of second block + everything after second frontmatter end.
    
    # Find the second frontmatter start
    second_start = rest.find('---')
    if second_start == -1:
        return content  # No second frontmatter, shouldn't happen
    
    # Find the second frontmatter end
    second_end = rest.find('---', second_start + 1)
    if second_end == -1:
        return content  # No closing delimiter
    
    # Extract parts
    before_second = rest[:second_start]
    second_body = rest[second_start + 3:second_end]  # skip the opening `---`
    after_second = rest[second_end + 3:]  # skip the closing `---`
    
    # Remove any ```yaml fence that might be wrapping the second block
    # If the before_second ends with ```yaml, remove it
    # If the after_second starts with ```, remove it
    before_second = re.sub(r'```yaml\s*$', '', before_second).rstrip()
    after_second = re.sub(r'^\s*```', '', after_second).lstrip()
    
    # Combine: first_frontmatter + rest (without the second frontmatter delimiters)
    # Actually, we want to keep the first frontmatter intact, then the body (before_second + second_body + after_second)
    new_body = before_second + "\n" + second_body + "\n" + after_second
    new_content = f"---\n{first_frontmatter}\n---\n{new_body}"
    return new_content

def fix_file(filepath: Path, apply: bool = False) -> tuple[bool, str]:
    """Fix one file if it has duplicate frontmatter."""
    try:
        content, _ = read_file_safe(filepath)
        
        if not has_duplicate_frontmatter(content):
            return False, "No duplicate frontmatter"
        
        new_content = remove_duplicate_frontmatter(content)
        
        if apply:
            backup_path = BACKUP_DIR / filepath.relative_to(VAULT_PATH)
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(filepath, backup_path)
            write_file_safe(filepath, new_content)
            return True, "Fixed and saved (backup created)"
        else:
            return True, f"Would fix (content will be merged)"
            
    except Exception as e:
        return False, f"Error: {e}"

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Clean duplicate frontmatter from notes.")
    parser.add_argument('--apply', action='store_true', help='Actually write changes (dry‑run by default).')
    parser.add_argument('--limit', type=int, default=None, help='Limit to first N files (for testing).')
    args = parser.parse_args()
    
    print("🔍 Scanning for duplicate frontmatter (multiple `---` blocks)...")
    
    if args.apply:
        print("⚠️  --apply enabled: changes will be written.")
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        print(f"📦 Backup folder: {BACKUP_DIR}")
    else:
        print("ℹ️  DRY‑RUN mode: no changes will be written. Use --apply to execute.")
    
    files_to_fix = []
    for md_file in VAULT_PATH.glob("*.md"):
        if md_file.parent != VAULT_PATH:
            continue
        content, _ = read_file_safe(md_file)
        if has_duplicate_frontmatter(content):
            files_to_fix.append(md_file)
    
    if not files_to_fix:
        print("✅ No files with duplicate frontmatter found.")
        return
    
    print(f"📊 Found {len(files_to_fix)} files with duplicate frontmatter.")
    
    if args.limit:
        files_to_fix = files_to_fix[:args.limit]
        print(f"   🔢 Limit set to {args.limit} files.")
    
    fixed = 0
    for md_file in files_to_fix:
        print(f"\n📄 {md_file.name}")
        was_changed, msg = fix_file(md_file, apply=args.apply)
        if was_changed:
            fixed += 1
            print(f"   ✅ {msg}")
        else:
            print(f"   ⏭️  {msg}")
    
    print("\n" + "=" * 50)
    print(f"📊 Summary:")
    print(f"   Files scanned: {len(files_to_fix)}")
    print(f"   Files fixed: {fixed}")
    if args.apply:
        print(f"   Backup folder: {BACKUP_DIR}")
    else:
        print("   Run with --apply to actually write the changes.")

if __name__ == "__main__":
    main()