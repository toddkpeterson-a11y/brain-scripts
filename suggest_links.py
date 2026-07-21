import os
import re
import csv
from collections import Counter
from math import log

# ========== CONFIGURATION ==========
VAULT_PATH = r"C:\USERS\TODDK\DOCUMENTS\BRAIN"
OUTPUT_CSV = r"C:\USERS\TODDK\DOCUMENTS\BRAIN\link_suggestions_final.csv"

# --- Text Processing ---
MIN_WORD_LENGTH = 4                 # Ignores "ai", "vm", "os", "api"
TITLE_BOOST = 3                     # Boosts title words to prioritize thematic matches
MAX_SUGGESTIONS = 5                 # Top N suggestions per file
MIN_SIMILARITY = 0.20               # Only scores >= 0.20 appear in CSV

# --- Folder Filters ---
SCAN_EXCLUDE_FOLDERS = {".obsidian"}        # Don't read files from these folders
TARGET_EXCLUDE_FOLDERS = {"00_CORE"}        # Don't suggest files from these folders as targets

# --- Stopwords ---
STOPWORDS = {
    'a', 'an', 'the', 'to', 'for', 'of', 'with', 'on', 'at', 'from', 'by',
    'in', 'without', 'but', 'or', 'so', 'for', 'nor', 'yet', 'via', 'upon',
    'using', 'use', 'used', 'how', 'what', 'why', 'when', 'where', 'which',
    'who', 'whom', 'whose', 'etc', 'eg', 'ie', 'vs', 'versus',
    'guide', 'setup', 'set', 'up', 'down', 'step', 'steps', 'way', 'ways',
    'best', 'practice', 'practices', 'full', 'complete', 'basic', 'advanced',
    'beginner', 'intermediate', 'expert', 'master', 'masterclass'
}
# ===================================

def read_md_file(filepath):
    """Return (title, clean_text) by safely skipping structural errors and frontmatter tags."""
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
    except Exception as e:
        print(f"  [WARN] Skipping unreadable file path: {filepath} ({e})")
        return None, ""
    
    # Strip YAML frontmatter
    if content.startswith('---'):
        parts = content.split('---', 2)
        if len(parts) >= 3:
            content = parts[2].strip()
    
    # Remove Markdown links but keep text
    content = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', content)
    # Remove image links
    content = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', content)
    # Remove inline code and code blocks
    content = re.sub(r'`[^`]+`', '', content)
    content = re.sub(r'```.*?```', '', content, flags=re.DOTALL)
    # Remove HTML tags
    content = re.sub(r'<[^>]+>', '', content)
    
    # Extract title string loosely via line scanning to bypass YAML delimiter errors
    title = os.path.splitext(os.path.basename(filepath))[0]
    for line in content.split('\n')[:15]:
        if line.startswith('title:'):
            extracted = line.split(':', 1)[1].strip()
            if extracted.startswith(('"', "'")) and extracted.endswith(('"', "'")):
                extracted = extracted[1:-1]
            title = extracted
            break
    
    # Clean remaining text tokens
    clean = re.sub(r'[^a-zA-Z0-9\s]', ' ', content)
    clean = re.sub(r'\s+', ' ', clean).strip().lower()
    return title, clean

def tokenize(text, title):
    """Split, filter stopwords, and boost title words."""
    words = text.split()
    filtered = [w for w in words if w not in STOPWORDS and len(w) >= MIN_WORD_LENGTH]
    title_words = [w for w in title.lower().split() if w not in STOPWORDS and len(w) >= MIN_WORD_LENGTH]
    boosted = filtered + (title_words * TITLE_BOOST)
    return boosted

def compute_tfidf(doc_tokens_list):
    """Build TF-IDF vectors."""
    df = Counter()
    for tokens in doc_tokens_list:
        unique = set(tokens)
        df.update(unique)
    N = len(doc_tokens_list)
    
    doc_vectors = []
    for tokens in doc_tokens_list:
        tf = Counter(tokens)
        vec = {}
        for word, count in tf.items():
            idf = log((N + 1) / (df[word] + 1)) + 1
            vec[word] = count * idf
        doc_vectors.append(vec)
    return doc_vectors

def cosine_similarity(vec1, vec2):
    """Dot product / (norm1 * norm2)."""
    common = set(vec1.keys()) & set(vec2.keys())
    if not common:
        return 0.0
    dot = sum(vec1[w] * vec2[w] for w in common)
    norm1 = sum(v**2 for v in vec1.values()) ** 0.5
    norm2 = sum(v**2 for v in vec2.values()) ** 0.5
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)

def main():
    md_files = []
    for root, dirs, files in os.walk(VAULT_PATH):
        dirs[:] = [d for d in dirs if d not in SCAN_EXCLUDE_FOLDERS]
        for f in files:
            if f.endswith('.md'):
                md_files.append(os.path.join(root, f))
    
    print(f"Found {len(md_files)} markdown files.")
    if len(md_files) < 2:
        print("Need at least 2 files to compare.")
        return
    
    file_info = []
    for fp in md_files:
        title, clean_text = read_md_file(fp)
        if not title or not clean_text:
            continue
        tokens = tokenize(clean_text, title)
        if not tokens:
            continue
        rel_path = os.path.relpath(fp, VAULT_PATH)
        file_info.append((rel_path, title, tokens, fp))
    
    print(f"Processed {len(file_info)} valid files.")
    if len(file_info) < 2:
        return
    
    token_lists = [info[2] for info in file_info]
    vectors = compute_tfidf(token_lists)
    
    results = []
    for i, (rel_path, title, _, full_path) in enumerate(file_info):
        scores = []
        for j, (other_rel, other_title, _, other_full) in enumerate(file_info):
            if i == j:
                continue
            
            target_dir = os.path.basename(os.path.dirname(other_full))
            if target_dir in TARGET_EXCLUDE_FOLDERS:
                continue
            
            sim = cosine_similarity(vectors[i], vectors[j])
            if sim >= MIN_SIMILARITY:
                scores.append((other_rel, other_title, sim))
        
        scores.sort(key=lambda x: x[2], reverse=True)
        top = scores[:MAX_SUGGESTIONS]
        for other_rel, other_title, sim in top:
            results.append({
                'source_file': rel_path,
                'source_title': title,
                'target_file': other_rel,
                'target_title': other_title,
                'similarity': round(sim, 4)
            })
    
    with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['source_file', 'source_title', 'target_file', 'target_title', 'similarity'])
        writer.writeheader()
        writer.writerows(results)
    
    print(f"Done. Wrote {len(results)} suggestions to {OUTPUT_CSV}")

if __name__ == '__main__':
    main()