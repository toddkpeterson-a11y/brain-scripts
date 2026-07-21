import os
import re
import shutil
from datetime import datetime

# ========== CONFIGURATION ==========
VAULT_PATH = r"C:\USERS\TODDK\DOCUMENTS\BRAIN"
INDEX_FILE = os.path.join(VAULT_PATH, "00_CORE", "Index.md")
TARGET_FOLDERS = ["01_ACTIVE", "02_KNOWLEDGE"]
BACKUP_DIR = os.path.join(VAULT_PATH, ".trash", "backups")

# ===================================

def create_backup(filepath):
    """Creates a timestamped backup of the file before modifying."""
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"Index_backup_{timestamp}.md")
    shutil.copy2(filepath, backup_path)
    print(f"  [BACKUP] Saved to {backup_path}")

def get_frontmatter_loose(filepath):
    """Extracts metadata tags line-by-line to gracefully bypass strict YAML validation errors."""
    meta = {}
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        match = re.match(r'^---\s*\n(.*?)\n---\s*\n', content, re.DOTALL)
        if match:
            frontmatter_text = match.group(1)
            for line in frontmatter_text.split('\n'):
                if ':' in line and not line.startswith('#'):
                    key, value = line.split(':', 1)
                    key = key.strip().lower()
                    value = value.strip()
                    # Strip wrapping quotes if present
                    if value.startswith(('"', "'")) and value.endswith(('"', "'")):
                        value = value[1:-1]
                    meta[key] = value
            return meta
    except Exception as e:
        print(f"  [WARN] Fallback parsing skipped for {filepath}: {e}")
    return None

def update_index():
    print(f"🔍 Scanning vault at: {VAULT_PATH}")
    
    if not os.path.exists(INDEX_FILE):
        print(f"  [ERROR] Index file not found at {INDEX_FILE}")
        return

    create_backup(INDEX_FILE)

    vault_data = {folder: [] for folder in TARGET_FOLDERS}

    for folder in TARGET_FOLDERS:
        path = os.path.join(VAULT_PATH, folder)
        if os.path.exists(path):
            for root, dirs, files in os.walk(path):
                for filename in files:
                    if filename.endswith(".md"):
                        full_filepath = os.path.join(root, filename)
                        meta = get_frontmatter_loose(full_filepath)
                        
                        # Fallback to file name if explicit title isn't recovered
                        title = filename.replace('.md', '')
                        if meta and 'title' in meta:
                            title = meta['title']
                        
                        desc = 'No description provided.'
                        if meta and 'description' in meta:
                            desc = meta['description']
                            
                        vault_data[folder].append(f"* [[{filename.replace('.md', '')}]] - {desc}")
        else:
            print(f"  [WARN] Folder not found: {folder}")

    with open(INDEX_FILE, 'r', encoding='utf-8') as f:
        index_content = f.read()

    for folder in TARGET_FOLDERS:
        marker_name = folder.split('_')[1] # Extracts ACTIVE or KNOWLEDGE
        start_marker = f"<!-- START_SECTION: {marker_name} -->"
        end_marker = f"<!-- END_SECTION: {marker_name} -->"
        
        pattern = re.compile(f"{re.escape(start_marker)}.*?{re.escape(end_marker)}", re.DOTALL)
        
        new_list = "\n".join(sorted(list(set(vault_data[folder]))))
        replacement = f"{start_marker}\n{new_list}\n{end_marker}"
        
        if pattern.search(index_content):
            index_content = pattern.sub(replacement, index_content)
            print(f"  [UPDATED] {marker_name} section.")
        else:
            print(f"  [WARN] Markers not found for {marker_name}.")

    with open(INDEX_FILE, 'w', encoding='utf-8') as f:
        f.write(index_content)
    print("✅ Index successfully updated.")

if __name__ == "__main__":
    update_index()