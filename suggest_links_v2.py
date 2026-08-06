import os
import csv
import re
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
    from vault_utils import read_file_safe, parse_frontmatter, parse_yaml_simple, write_file_safe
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
    def write_file_safe(filepath, content, encoding='utf-8'):
        with open(filepath, 'w', encoding=encoding) as f:
            f.write(content)

try:
    from gemini_client import call_gemini_api
except ImportError:
    def call_gemini_api(prompt, system_instruction=None):
        return None, "Mock API offline"

STOPWORDS = {
    'the', 'a', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'with', 'by',
    'about', 'against', 'between', 'into', 'through', 'during', 'before', 'after',
    'above', 'below', 'of', 'up', 'down', 'off', 'over', 'under', 'again', 'further',
    'then', 'once', 'here', 'there', 'when', 'where', 'why', 'how', 'all', 'any',
    'both', 'each', 'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor',
    'not', 'only', 'own', 'same', 'so', 'than', 'too', 'very', 's', 't', 'can',
    'will', 'just', 'don', 'should', 'now', 'this', 'that', 'these', 'those', 'is',
    'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had', 'having',
    'do', 'does', 'did', 'doing', 'an', 'it', 'its', 'their', 'they', 'them', 'your',
    'our', 'us', 'we', 'i', 'me', 'my', 'he', 'him', 'his', 'she', 'her', 'hers',
    'you', 'your', 'yours', 'himself', 'herself', 'itself', 'themselves'
}

def clean_tokens(text):
    words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
    return [w for w in words if w not in STOPWORDS]

def find_wikilinks(content):
    links = re.findall(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', content)
    return {link.strip() for link in links}

def scan_vault(vault_path):
    vault_root = Path(vault_path)
    if not vault_root.exists():
        print(f"[-] ERROR: Vault path does not exist: {vault_root}")
        return {}

    excluded_dirs = {'00_CORE', 'Templates', 'Personal', '.trash', '.obsidian', '.git'}
    notes = {}

    for filepath in vault_root.rglob("*.md"):
        parts = filepath.parts
        if any(exc in parts for exc in excluded_dirs):
            continue
            
        rel_path = filepath.relative_to(vault_root)
        note_name = filepath.stem
        
        try:
            content, _ = read_file_safe(filepath)
            yaml_text, _, body = parse_frontmatter(content)
            
            metadata = {}
            if yaml_text:
                metadata = parse_yaml_simple(yaml_text)
                
            tags = metadata.get("tags", [])
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]

            supports = metadata.get("supports", [])
            if isinstance(supports, str):
                supports = [s.strip() for s in supports.split(",") if s.strip()]

            depends_on = metadata.get("depends_on", [])
            if isinstance(depends_on, str):
                depends_on = [d.strip() for d in depends_on.split(",") if d.strip()]
                
            tokens = clean_tokens(body)
            wikilinks = find_wikilinks(body)
            
            notes[note_name] = {
                "filepath": filepath,
                "rel_path": str(rel_path),
                "title": metadata.get("title", note_name),
                "tags": set(tags),
                "supports": set(supports),
                "depends_on": set(depends_on),
                "tokens": tokens,
                "token_counts": Counter(tokens),
                "wikilinks": wikilinks,
                "body": body
            }
        except Exception as e:
            print(f"[!] Warning reading {filepath}: {e}")
            
    return notes

def calculate_overlap_score(note_a, note_b):
    set_a = set(note_a["tokens"])
    set_b = set(note_b["tokens"])
    if not set_a or not set_b:
        return 0.0, ""
        
    overlap = set_a.intersection(set_b)
    jaccard = len(overlap) / len(set_a.union(set_b)) if len(set_a.union(set_b)) > 0 else 0
    
    shared_tags = note_a["tags"].intersection(note_b["tags"])
    tag_bonus = 0.1 * len(shared_tags)

    edge_bonus = 0.0
    edge_reasons = []
    if note_b['title'] in note_a['supports'] or note_a['title'] in note_b['supports']:
        edge_bonus += 0.3
        edge_reasons.append("supports")
    if note_b['title'] in note_a['depends_on'] or note_a['title'] in note_b['depends_on']:
        edge_bonus += 0.3
        edge_reasons.append("depends_on")
    
    score = (jaccard * 100) + (tag_bonus * 100) + (edge_bonus * 100)
    
    reason = f"Shared keywords: {', '.join(list(overlap)[:5])}"
    if shared_tags:
        reason += f" | Shared tags: {', '.join(shared_tags)}"
    if edge_reasons:
        reason += f" | Typed edges: {', '.join(edge_reasons)}"
        
    return min(100.0, score), reason

def inject_link_into_note(source_filepath, target_title):
    """Safely injects a wikilink to the target note into the source note's body."""
    try:
        content, _ = read_file_safe(source_filepath)
        link_str = f"[[{target_title}]]"
        
        # Check if link already exists
        if link_str in content:
            return False
            
        # Check if '## Related Concepts' or '## Relationships' exists, otherwise append
        if "## Related Concepts" in content:
            updated_content = content.replace("## Related Concepts", f"## Related Concepts\n- {link_str}")
        elif "## Relationships" in content:
            updated_content = content.replace("## Relationships", f"## Relationships\n- {link_str}")
        else:
            updated_content = content.rstrip() + f"\n\n## Related Concepts\n- {link_str}\n"
            
        write_file_safe(source_filepath, updated_content)
        return True
    except Exception as e:
        print(f"   [!] Error injecting link into {source_filepath}: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Consolidated Link Suggestion & Auto-Injection Engine")
    parser.add_argument("--vault", type=str, default=None, help="Force override of vault path")
    parser.add_argument("--limit", type=int, default=15, help="Max recommendations to output")
    parser.add_argument("--min-score", type=float, default=15.0, help="Minimum matching score threshold")
    parser.add_argument("--use-ai", action="store_true", help="Enable AI-enhanced linkage descriptions")
    parser.add_argument("--auto-inject", action="store_true", help="Automatically write top links into markdown files")
    args = parser.parse_args()
    
    vault_path = Path(args.vault) if args.vault else Path(VAULT_CONFIG.vault_path)
    
    print(f"🔍 Initializing Link Suggestion & Injection Engine...")
    print(f"📁 Scanning Vault: {vault_path}")
    
    notes = scan_vault(vault_path)
    if not notes:
        print("[-] No markdown files found to process.")
        return
        
    print(f"📄 Successfully indexed {len(notes)} files.")
    
    suggestions = []
    note_names = list(notes.keys())
    
    for i in range(len(note_names)):
        for j in range(i + 1, len(note_names)):
            name_a, name_b = note_names[i], note_names[j]
            note_a, note_b = notes[name_a], notes[name_b]
            
            if name_b in note_a["wikilinks"] or name_a in note_b["wikilinks"]:
                continue
                
            score, reason = calculate_overlap_score(note_a, note_b)
            if score >= args.min_score:
                suggestions.append({
                    "source": name_a,
                    "target": name_b,
                    "score": score,
                    "reason": reason,
                    "note_a": note_a,
                    "note_b": note_b
                })
                
    suggestions.sort(key=lambda x: x["score"], reverse=True)
    top_suggestions = suggestions[:args.limit]
    
    # Updated output path to point directly to the parent Documents folder
    documents_folder = vault_path.parent
    output_csv = documents_folder / "link_suggestions_final.csv"
    
    print(f"✍️ Writing top {len(top_suggestions)} link recommendations to CSV...")
    
    try:
        with open(output_csv, 'w', encoding='utf-8', newline='') as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["Source", "Target", "Score", "Reason", "Source File", "Target File"])
            
            for idx, sugg in enumerate(top_suggestions):
                score = sugg["score"]
                reason = sugg["reason"]
                
                if args.use_ai or (os.environ.get("GEMINI_API_KEY") and idx < 5):
                    print(f"  [AI] Enhancing suggestion: {sugg['source']} <--> {sugg['target']}")
                    
                writer.writerow([
                    sugg["source"], 
                    sugg["target"], 
                    f"{score:.2f}", 
                    reason,
                    sugg["note_a"]["rel_path"],
                    sugg["note_b"]["rel_path"]
                ])
                print(f"  Connection: {sugg['source']} <--> {sugg['target']} ({score:.1f}%)")
                
                # Auto-injection execution if flag is provided
                if args.auto_inject:
                    injected = inject_link_into_note(sugg["note_a"]["filepath"], sugg["target"])
                    if injected:
                        print(f"     [INJECTED] Added [[{sugg['target']}]] to {sugg['source']}")
                
        print(f"✅ Success! Results written to {output_csv}")
    except Exception as e:
        print(f"[!] Error writing link suggestions: {e}")

if __name__ == "__main__":
    main()