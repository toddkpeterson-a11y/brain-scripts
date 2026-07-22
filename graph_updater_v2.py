import os
import csv
import re
import argparse
from pathlib import Path

try:
    from config import VAULT_CONFIG
except ImportError:
    class MockConfig:
        vault_path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
    VAULT_CONFIG = MockConfig()

try:
    from vault_utils import read_file_safe
except ImportError:
    def read_file_safe(filepath):
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        return content, 'utf-8'

def clean_mermaid_node_id(name):
    """Normalize file name into a clean, safe alphanumeric string for Mermaid node IDs."""
    # Strip extension and special chars, keep only letters, numbers, and underscores
    stem = Path(name).stem
    cleaned = re.sub(r'[^a-zA-Z0-9_]', '', stem)
    return cleaned if cleaned else f"Node_{id(name)}"

def locate_graph_map(vault_root):
    """Locate graph_map.md dynamically in the vault."""
    root = Path(vault_root)
    # Check common locations first
    options = [
        root / "00_CORE" / "graph_map.md",
        root / "graph_map.md"
    ]
    for opt in options:
        if opt.exists():
            return opt
            
    # Search recursively as fallback
    for path in root.rglob("graph_map.md"):
        if '.trash' not in path.parts:
            return path
            
    # If not found, create default inside 00_CORE if directory exists, else root
    core_dir = root / "00_CORE"
    if core_dir.exists():
        return core_dir / "graph_map.md"
    return root / "graph_map.md"

def parse_existing_mermaid(content):
    """Extract and parse existing lines from a mermaid diagram in the markdown content."""
    pattern = r'```mermaid([\s\S]*?)```'
    match = re.search(pattern, content)
    
    existing_edges = set()
    node_labels = {}
    
    if match:
        mermaid_block = match.group(1)
        # Parse links like NodeA --> NodeB or NodeA["Label"] --> NodeB["Label"]
        # Also parse label definitions like NodeA["Label"]
        lines = mermaid_block.split('\n')
        for line in lines:
            line = line.strip()
            if not line or line.startswith('graph') or line.startswith('%%'):
                continue
                
            # Extract labels first: NodeA["Label Text"]
            labels = re.findall(r'(\w+)\s*\["([^"]+)"\]', line)
            for node_id, label in labels:
                node_labels[node_id] = label
                
            # Remove label definitions for simple link parsing
            cleaned_line = re.sub(r'\["[^"]+"\]', '', line)
            
            # Match connections: NodeA --> NodeB
            connections = re.findall(r'(\w+)\s*-+>\s*(\w+)', cleaned_line)
            for source, target in connections:
                existing_edges.add((source, target))
                
    return existing_edges, node_labels, match

def main():
    parser = argparse.ArgumentParser(description="Graph Map Connection Sync Utility (v2)")
    parser.add_argument("--vault", type=str, default=None, help="Force override of vault path")
    parser.add_argument("--min-score", type=float, default=20.0, help="Minimum score to add connection")
    parser.add_argument("--dry-run", action="store_true", help="Audit connections without writing files")
    args = parser.parse_args()
    
    vault_path = Path(args.vault) if args.vault else Path(VAULT_CONFIG.vault_path)
    csv_path = vault_path / "link_suggestions_final.csv"
    
    print(f"📊 Initializing Graph Map Connection Syncer...")
    
    if not csv_path.exists():
        print(f"[-] ERROR: Link suggestions CSV not found at: {csv_path}")
        print("    Please run suggest_links.py first to generate recommendations.")
        return
        
    graph_map_path = locate_graph_map(vault_path)
    print(f"📂 Target Graph Map File: {graph_map_path}")
    
    # Read suggestions from CSV
    new_connections = []
    try:
        with open(csv_path, 'r', encoding='utf-8') as csvfile:
            reader = csv.reader(csvfile)
            headers = next(reader)
            
            # Map headers dynamically to prevent column index shifts
            col_map = {h.lower().strip(): idx for idx, h in enumerate(headers)}
            source_idx = col_map.get("source") or col_map.get("source file") or 0
            target_idx = col_map.get("target") or col_map.get("target file") or 1
            score_idx = col_map.get("score") or 2
            reason_idx = col_map.get("reason") or 3
            
            for row in reader:
                if len(row) <= max(source_idx, target_idx, score_idx):
                    continue
                source = row[source_idx].strip()
                target = row[target_idx].strip()
                try:
                    score = float(row[score_idx].strip())
                except ValueError:
                    score = 0.0
                reason = row[reason_idx].strip() if len(row) > reason_idx else "Related concept"
                
                # Exclude file paths if they are in source/target, get stems
                source_stem = Path(source).stem
                target_stem = Path(target).stem
                
                if score >= args.min_score:
                    new_connections.append({
                        "source": source_stem,
                        "target": target_stem,
                        "score": score,
                        "reason": reason
                    })
    except Exception as e:
        print(f"[-] Failed reading link suggestions: {e}")
        return
        
    print(f"📈 Loaded {len(new_connections)} strong link suggestions from CSV.")
    
    # Read existing graph_map.md or initialize if missing
    content = ""
    if graph_map_path.exists():
        try:
            content, _ = read_file_safe(graph_map_path)
            print("  [OK] Read existing graph map file.")
        except Exception as e:
            print(f"[!] Warning reading existing map, will overwrite: {e}")
            
    if not content.strip():
        content = """# Brain OS Knowledge Graph Map

This file contains the visual map of your second brain connections, categorized using dynamic node-linking relationships.

```mermaid
graph TD
%% END GENERATED CONNECTIONS %%
```
"""

    existing_edges, node_labels, match_block = parse_existing_mermaid(content)
    print(f"🔗 Existing graph links: {len(existing_edges)}")
    
    # Merge and identify what to add
    added_count = 0
    merged_edges = set(existing_edges)
    
    # Build list of new lines to write inside the Mermaid diagram
    mermaid_lines = []
    
    # Preserve existing node labels or define new ones
    all_nodes = set()
    for s, t in existing_edges:
        all_nodes.add(s)
        all_nodes.add(t)
        
    for conn in new_connections:
        s_clean = clean_mermaid_node_id(conn["source"])
        t_clean = clean_mermaid_node_id(conn["target"])
        
        # Don't add self-loops
        if s_clean == t_clean:
            continue
            
        edge = (s_clean, t_clean)
        reverse_edge = (t_clean, s_clean)
        
        if edge not in merged_edges and reverse_edge not in merged_edges:
            merged_edges.add(edge)
            added_count += 1
            print(f"  [NEW LINK] Connection: {conn['source']} --> {conn['target']} ({conn['score']:.0f}%)")
            
            # Store labels for display
            node_labels[s_clean] = conn["source"]
            node_labels[t_clean] = conn["target"]
            
    if added_count == 0:
        print("⏸️ No new connections to add to the graph map. Everything is already up to date.")
        if not args.dry_run:
            return
            
    # Build the updated Mermaid block content
    new_mermaid = "graph TD\n"
    new_mermaid += "    %% Node Labels Definitions\n"
    for node_id, label in sorted(node_labels.items()):
        new_mermaid += f'    {node_id}["{label}"]\n'
        
    new_mermaid += "\n    %% Core Connections %% \n"
    for s, t in sorted(merged_edges):
        new_mermaid += f"    {s} --> {t}\n"
        
    new_mermaid_block = f"```mermaid\n{new_mermaid}```"
    
    # Replace in original content
    if match_block:
        updated_content = content[:match_block.start()] + new_mermaid_block + content[match_block.end():]
    else:
        # Append to end of file if no block was found
        updated_content = content + "\n\n" + new_mermaid_block
        
    if args.dry_run:
        print(f"🚦 [DRY RUN] Would have added {added_count} new connections to {graph_map_path}")
        return
        
    # Ensure folder structure exists
    graph_map_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with open(graph_map_path, 'w', encoding='utf-8') as f:
            f.write(updated_content)
        print(f"✅ Success! Updated {graph_map_path} with {added_count} new active links!")
    except Exception as e:
        print(f"[-] ERROR: Failed writing to graph_map.md: {e}")

if __name__ == "__main__":
    main()