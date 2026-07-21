import csv
import os
import re
import shutil
from datetime import datetime
import yaml

# ========== CONFIGURATION ==========
VAULT_PATH = r"C:\USERS\TODDK\DOCUMENTS\BRAIN"
CSV_PATH = os.path.join(VAULT_PATH, "link_suggestions_final.csv")
BACKUP_DIR = os.path.join(VAULT_PATH, ".trash", "backups")

# ===================================

def create_backup(filepath, rel_path):
    """Creates a timestamped backup of the specific file being modified."""
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # Sanitize filename for backup
    safe_name = rel_path.replace(os.sep, "_").replace(".md", "")
    backup_path = os.path.join(BACKUP_DIR, f"{safe_name}_{timestamp}.md")
    
    shutil.copy2(filepath, backup_path)
    return backup_path

def update_last_updated(content):
    """Refreshes the last_updated field in the YAML frontmatter."""
    today = datetime.now().strftime("%Y-%m-%d")
    if 'last_updated:' in content:
        content = re.sub(r'last_updated: \d{4}-\d{2}-\d{2}', f'last_updated: {today}', content)
    else:
        # If missing, try to inject after the first '---'
        content = content.replace("---", f"---\nlast_updated: {today}", 1)
    return content

def update_related_concepts(content, new_links):
    """Manages the ## Related Concepts section."""
    # Create the markdown list
    new_links_set = set(new_links)
    bullets = "\n".join([f"- [[{link}]]" for link in sorted(new_links_set)])
    section = f"\n## Related Concepts\n{bullets}\n"

    # Check if section exists
    if "## Related Concepts" in content:
        # Regex to replace existing list under the header
        pattern = re.compile(r"## Related Concepts\n(.*?)(?=\n#|$)", re.DOTALL)
        content = pattern.sub(f"## Related Concepts\n{bullets}", content)
    else:
        # Append to end
        content = content.rstrip() + section
    
    return content

def main():
    if not os.path.exists(CSV_PATH):
        print(f"  [ERROR] CSV not found at {CSV_PATH}")
        return

    # Group links by source file
    tasks = {}
    with open(CSV_PATH, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            source = row['source_file']
            target = row['target_title']
            if source not in tasks:
                tasks[source] = []
            tasks[source].append(target)

    # Process files
    print(f"🔍 Processing {len(tasks)} files for graph updates...")
    for rel_path, targets in tasks.items():
        full_path = os.path.join(VAULT_PATH, rel_path)
        
        if not os.path.exists(full_path):
            print(f"  [WARN] File not found: {rel_path}")
            continue
            
        # 1. Backup
        create_backup(full_path, rel_path)
        
        # 2. Read and Modify
        with open(full_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        new_content = update_related_concepts(content, targets)
        new_content = update_last_updated(new_content)
        
        # 3. Write
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
        
        print(f"  [UPDATED] {rel_path} (+{len(targets)} links)")

    print("✅ Graph successfully updated.")

if __name__ == "__main__":
    main()