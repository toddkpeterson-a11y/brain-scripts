# index_updater_v2.py
"""
Vault Navigation Index Updater (v2 Modular Edition).
Scans active and knowledge markdown folders and rebuilds list directories within Index.md.
Uses centralized config.py and vault_utils.py.
"""

import sys
import re
from pathlib import Path
from typing import List

# Ensure we can import config and vault_utils
sys.path.append(str(Path(__file__).parent))

try:
    from config import VAULT_CONFIG
    from vault_utils import read_file_safe, write_file_safe, parse_frontmatter, parse_yaml_simple
except ImportError:
    print("[ERROR] Could not import 'config' or 'vault_utils'. Please ensure config.py and vault_utils.py are in the same folder.")
    sys.exit(1)

def get_sorted_links(folder_path: Path) -> List[str]:
    """Scans a directory for .md files and returns sorted wiki-link strings."""
    links = []
    if not folder_path.exists():
        print(f"  [WARN] Path does not exist: {folder_path}")
        return links
        
    for file_path in sorted(folder_path.glob("*.md")):
        # Ignore dotfiles and the index file itself
        if file_path.name.startswith(".") or file_path.name == VAULT_CONFIG.index_filename:
            continue
            
        # Extract title from frontmatter if possible, fallback to stem
        try:
            content, _ = read_file_safe(file_path)
            fm_text, _, _ = parse_frontmatter(content)
            metadata = parse_yaml_simple(fm_text) if fm_text else {}
            title = metadata.get("title", file_path.stem)
        except Exception:
            title = file_path.stem
            
        # Format as standard Obsidian bullet wiki-link: - [[Filename|Title]]
        links.append(f"- [[{file_path.stem}|{title}]]")
        
    return links

def update_index():
    index_path = VAULT_CONFIG.index_path
    print(f"🔍 Scanning vault at: {VAULT_CONFIG.vault_path}")
    print(f"📄 Target Index file: {index_path}")
    
    if not index_path.exists():
        print(f"[!] Index.md not found at {index_path}. Creating a fresh one...")
        initial_content = (
            "# Obsidian Brain OS Index\n\n"
            "## 01_ACTIVE\n"
            "<!-- START ACTIVE -->\n"
            "<!-- END ACTIVE -->\n\n"
            "## 02_KNOWLEDGE\n"
            "<!-- START KNOWLEDGE -->\n"
            "<!-- END KNOWLEDGE -->\n"
        )
        write_file_safe(index_path, initial_content, encoding='utf-8')

    content, enc = read_file_safe(index_path)
    
    # Scan files in folders
    active_links = get_sorted_links(VAULT_CONFIG.active_path)
    knowledge_links = get_sorted_links(VAULT_CONFIG.knowledge_path)
    
    # Define block replacement patterns
    blocks = [
        ("ACTIVE", active_links),
        ("KNOWLEDGE", knowledge_links)
    ]
    
    updated_content = content
    for block_name, links in blocks:
        start_tag = f"<!-- START {block_name} -->"
        end_tag = f"<!-- END {block_name} -->"
        
        # Look for comment patterns
        pattern = re.compile(rf"{re.escape(start_tag)}[\s\S]*?{re.escape(end_tag)}")
        
        links_block = "\n".join(links)
        replacement = f"{start_tag}\n{links_block}\n{end_tag}"
        
        if pattern.search(updated_content):
            updated_content = pattern.sub(replacement, updated_content)
            print(f"  [SUCCESS] Updated {block_name} file list block ({len(links)} entries).")
        else:
            print(f"  [WARN] Insertion markers '{start_tag}' and '{end_tag}' not found in Index.md.")
            # If markers not found, let's append a section to the end of the file so we don't drop the data
            updated_content += f"\n\n## {block_name} (Auto-Recovered Section)\n{start_tag}\n{links_block}\n{end_tag}\n"
            print(f"  [INFO] Appended auto-recovered {block_name} block to the end of file.")

    # Save with automatic backup to safety directory
    try:
        write_file_safe(
            index_path, 
            updated_content, 
            encoding='utf-8', 
            make_backup=True, 
            backup_dir=VAULT_CONFIG.backup_dir
        )
        print("✅ Index successfully updated.")
    except Exception as e:
        print(f"[!] Failed to write updated Index: {e}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Modular Vault Indexer")
    parser.add_argument("--vault", type=str, help="Override default vault path")
    args = parser.parse_args()
    
    if args.vault:
        VAULT_CONFIG.vault_path = Path(args.vault)
        
    update_index()
