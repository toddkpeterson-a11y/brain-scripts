import os
import re
import csv
import argparse
from pathlib import Path
from collections import Counter

try:
    from config import VAULT_CONFIG
except ImportError:
    class MockConfig:
        vault_path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
    VAULT_CONFIG = MockConfig()

try:
    from vault_utils import read_file_safe, parse_frontmatter, parse_yaml_simple
except ImportError:
    def read_file_safe(filepath):
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        return content, 'utf-8'
    def parse_frontmatter(content):
        match = re.match(r'^---\s*\n([\s\S]*?)\n---\s*\n', content)
        if match:
            return match.group(1), match.group(0), content[match.end():]
        return None, "", content
    def parse_yaml_simple(yaml_text):
        data = {}
        for line in yaml_text.split('\n'):
            if ':' in line and not line.startswith('#'):
                parts = line.split(':', 1)
                key = parts[0].strip()
                val = parts[1].strip()
                data[key] = val
        return data

def update_graph_map(dry_run=False):
    """Scans vault notes, builds or updates the directional Mermaid graph map in graph_map.md."""
    vault_path = Path(VAULT_CONFIG.vault_path)
    graph_map_path = vault_path / "00_CORE" / "graph_map.md"
    
    print(f"🔍 Scanning vault at: {vault_path}")
    excluded_dirs = {'.git', '.obsidian', '.trash', '00_CORE', 'Google AI Studio', 'Personal', 'Templates', 'scripts'}
    print(f"🚫 Ignoring control/private directories: {', '.join(sorted(excluded_dirs))}")
    
    if not vault_path.exists():
        print(f"❌ [ERROR] Vault path does not exist: {vault_path}")
        return False
        
    nodes = set()
    edges = set()
    
    for filepath in vault_path.rglob("*.md"):
        parts = filepath.parts
        if any(exc in parts for exc in excluded_dirs):
            continue
            
        note_name = filepath.stem
        nodes.add(note_name)
        
        try:
            content, _ = read_file_safe(filepath)
            # Find all internal wikilinks
            wikilinks = re.findall(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', content)
            for link in wikilinks:
                target = link.strip()
                if target:
                    nodes.add(target)
                    edges.add((note_name, target))
        except Exception as e:
            print(f"   ⚠️ [ERROR] Failed processing {filepath.name}: {e}")
            
    print(f"📊 Discovered {len(nodes)} unique nodes and {len(edges)} directional edges.")
    
    # Format graph for Mermaid block
    mermaid_lines = ["graph TD"]
    mermaid_lines.append("    %% Node Labels Definitions")
    for node in sorted(nodes):
        safe_id = re.sub(r'[^a-zA-Z0-9_]', '_', node)
        mermaid_lines.append(f"    {safe_id}[\"{node}\"]")
        
    mermaid_lines.append("")
    mermaid_lines.append("    %% Core Connections %%")
    for source, target in sorted(edges):
        src_id = re.sub(r'[^a-zA-Z0-9_]', '_', source)
        tgt_id = re.sub(r'[^a-zA-Z0-9_]', '_', target)
        mermaid_lines.append(f"    {src_id} --> {tgt_id}")
        
    new_mermaid_block = "```mermaid\n" + "\n".join(mermaid_lines) + "\n```"
    
    if graph_map_path.exists():
        map_content, _ = read_file_safe(graph_map_path)
        mermaid_pattern = re.compile(r"```mermaid\n.*?```", re.DOTALL)
        
        if mermaid_pattern.search(map_content):
            updated_content = mermaid_pattern.sub(new_mermaid_block, map_content)
        else:
            updated_content = map_content + "\n\n## Generated Graph\n\n" + new_mermaid_block
    else:
        updated_content = "---\ntype: system\ntitle: Graph Map\nstatus: active\n---\n# Graph Map\n\n" + new_mermaid_block
        
    if dry_run:
        print("   [DRY RUN] Graph map would be updated successfully.")
    else:
        graph_map_path.parent.mkdir(parents=True, exist_ok=True)
        with open(graph_map_path, 'w', encoding='utf-8') as f:
            f.write(updated_content)
        print(f"✅ Successfully updated graph map at: {graph_map_path}")
        
    return True

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Graph Updater (v2 - Updated)")
    parser.add_argument("--dry-run", action="store_true", help="Perform dry run without modifying files")
    args = parser.parse_args()
    
    update_graph_map(dry_run=args.dry_run)