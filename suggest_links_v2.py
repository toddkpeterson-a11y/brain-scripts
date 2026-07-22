import os
import csv
import re
import argparse
from pathlib import Path
from collections import Counter

# Import our unified config, vault utilities, and gemini client
try:
    from config import VAULT_CONFIG
except ImportError:
    # Fallback/Mock for local testing
    class MockConfig:
        vault_path = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")
    VAULT_CONFIG = MockConfig()

try:
    from vault_utils import read_file_safe, parse_frontmatter, parse_yaml_simple
except ImportError:
    # Fallback/Mock for local testing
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

try:
    from gemini_client import call_gemini_api
except ImportError:
    # Fallback/Mock for local testing
    def call_gemini_api(prompt, system_instruction=None):
        return None, "Mock API offline"

# Stopwords for simple keyword matching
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
    """Tokenize and clean words for TF-IDF / term overlap analysis."""
    words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
    return [w for w in words if w not in STOPWORDS]

def find_wikilinks(content):
    """Find all existing Wikilinks in markdown content."""
    links = re.findall(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]', content)
    return {link.strip() for link in links}

def scan_vault(vault_path):
    """Scan all markdown files, collect metadata and text tokens."""
    vault_root = Path(vault_path)
    if not vault_root.exists():
        print(f"[-] ERROR: Vault path does not exist: {vault_root}")
        return {}

    notes = {}
    for filepath in vault_root.rglob("*.md"):
        # Skip system folders if necessary, but scan 01_ACTIVE and 02_KNOWLEDGE
        parts = filepath.parts
        if '.trash' in parts or '.obsidian' in parts or '.git' in parts:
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
                
            tokens = clean_tokens(body)
            wikilinks = find_wikilinks(body)
            
            notes[note_name] = {
                "filepath": filepath,
                "rel_path": str(rel_path),
                "title": metadata.get("title", note_name),
                "tags": set(tags),
                "tokens": tokens,
                "token_counts": Counter(tokens),
                "wikilinks": wikilinks,
                "body": body[:2000] # Kept small for potential API calls
            }
        except Exception as e:
            print(f"[!] Warning reading {filepath}: {e}")
            
    return notes

def calculate_overlap_score(note_a, note_b):
    """Calculate bidirectional term overlap and shared tags score."""
    set_a = set(note_a["tokens"])
    set_b = set(note_b["tokens"])
    if not set_a or not set_b:
        return 0.0, ""
        
    overlap = set_a.intersection(set_b)
    # Jaccard index + shared tags bonus
    jaccard = len(overlap) / len(set_a.union(set_b)) if len(set_a.union(set_b)) > 0 else 0
    
    shared_tags = note_a["tags"].intersection(note_b["tags"])
    tag_bonus = 0.1 * len(shared_tags)
    
    score = (jaccard * 100) + (tag_bonus * 100)
    
    reason = f"Shared keywords: {', '.join(list(overlap)[:5])}"
    if shared_tags:
        reason += f" | Shared tags: {', '.join(shared_tags)}"
        
    return min(100.0, score), reason

def get_ai_link_explanation(note_a, note_b, keyword_reason, score):
    """Utilize Gemini API to generate a professional semantic linking reason."""
    prompt = f"""
Analyze these two active workspace notes and explain why they should be connected in a knowledge graph.
Note A: "{note_a['title']}"
Snippet: {note_a['body'][:400]}...

Note B: "{note_b['title']}"
Snippet: {note_b['body'][:400]}...

Keyword/Tag heuristic suggests connection because: {keyword_reason}
Calculated connection score: {score:.1f}/100

Write a concise, ONE-sentence explanation of why these notes should be linked. Begin with 'Connects...' or 'Bridges...'
Do not write preambles. Just the sentence.
"""
    try:
        response = call_gemini_api(prompt, system_instruction="You are a knowledge graph organization expert.")
        if response and response.content:
            cleaned_reason = response.content.strip().replace('"', "'")
            # Remove any wrapping markdown quotes
            if cleaned_reason.startswith(("'", '"')) and cleaned_reason.endswith(("'", '"')):
                cleaned_reason = cleaned_reason[1:-1]
            return cleaned_reason
    except Exception:
        pass
    return f"Strong keyword correlation ({keyword_reason})"

def main():
    parser = argparse.ArgumentParser(description="Consolidated Link Suggestion Engine (v2)")
    parser.add_argument("--vault", type=str, default=None, help="Force override of vault path")
    parser.add_argument("--limit", type=int, default=15, help="Max recommendations to output")
    parser.add_argument("--min-score", type=float, default=15.0, help="Minimum matching score threshold")
    parser.add_argument("--use-ai", action="store_true", help="Enable AI-enhanced linkage descriptions")
    args = parser.parse_args()
    
    vault_path = Path(args.vault) if args.vault else Path(VAULT_CONFIG.vault_path)
    
    print(f"🔍 Initializing Link Suggestion Engine...")
    print(f"📁 Scanning Vault: {vault_path}")
    
    notes = scan_vault(vault_path)
    if not notes:
        print("[-] No markdown files found to process.")
        return
        
    print(f"📄 Successfully indexed {len(notes)} files.")
    
    suggestions = []
    note_names = list(notes.keys())
    
    # Compare all pairs
    for i in range(len(note_names)):
        for j in range(i + 1, len(note_names)):
            name_a, name_b = note_names[i], note_names[j]
            note_a, note_b = notes[name_a], notes[name_b]
            
            # Skip if they are already directly linked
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
                
    # Sort by score descending
    suggestions.sort(key=lambda x: x["score"], reverse=True)
    top_suggestions = suggestions[:args.limit]
    
    output_csv = vault_path / "link_suggestions_final.csv"
    
    print(f"✍️ Writing top {len(top_suggestions)} link recommendations to CSV...")
    
    try:
        with open(output_csv, 'w', encoding='utf-8', newline='') as csvfile:
            writer = csv.writer(csvfile)
            # Support multiple headers for backwards compatibility (Source/Target and Source File/Target File)
            writer.writerow(["Source", "Target", "Score", "Reason", "Source File", "Target File"])
            
            for idx, sugg in enumerate(top_suggestions):
                score = sugg["score"]
                reason = sugg["reason"]
                
                # Dynamic AI Enhancement if key is available
                if args.use_ai or (os.environ.get("GEMINI_API_KEY") and idx < 5): # Fallback to AI for top 5 if key is set
                    print(f"  [AI] Enhancing suggestion: {sugg['source']} <--> {sugg['target']}")
                    reason = get_ai_link_explanation(sugg["note_a"], sugg["note_b"], reason, score)
                
                writer.writerow([
                    sugg["source"], 
                    sugg["target"], 
                    f"{score:.2f}", 
                    reason,
                    sugg["note_a"]["rel_path"],
                    sugg["note_b"]["rel_path"]
                ])
                print(f"  Connection: {sugg['source']} <--> {sugg['target']} ({score:.1f}%) -> {reason[:80]}")
                
        print(f"✅ Success! Results written to {output_csv}")
    except Exception as e:
        print(f"[!] Error writing link suggestions: {e}")

if __name__ == "__main__":
    main()