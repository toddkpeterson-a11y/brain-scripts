import os
import re
from pathlib import Path

# Base vault directory
VAULT_DIR = Path(r"C:\USERS\TODDK\DOCUMENTS\BRAIN")

# Target folders and their corresponding required tags
FOLDER_TAG_MAP = {
    VAULT_DIR / "01_ACTIVE": "domain/doing",
    VAULT_DIR / "02_KNOWLEDGE": "domain/thinking"
}

def update_yaml_tags(file_path: Path, target_tag: str):
    """
    Ensures target_tag exists in the file's YAML frontmatter block.
    Preserves existing metadata and creates frontmatter if missing.
    """
    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"[ERROR] Could not read file {file_path.name}: {e}")
        return

    # Check for frontmatter delimited by ---
    fm_match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)", content, re.DOTALL)
    
    if fm_match:
        yaml_text = fm_match.group(1)
        body_text = fm_match.group(2)
        
        # Check if tags key already exists in the YAML
        tags_match = re.search(r"^tags:\s*(.*)$", yaml_text, re.MULTILINE)
        
        if tags_match:
            existing_tags_raw = tags_match.group(1).strip()
            
            # Case 1: Square bracket list style -> tags: [domain/doing, other/tag]
            if existing_tags_raw.startswith("[") and existing_tags_raw.endswith("]"):
                tags_inner = existing_tags_raw[1:-1].strip()
                tag_list = [t.strip().strip("'\"").lstrip("#") for t in tags_inner.split(",") if t.strip()]
                
                if target_tag not in tag_list:
                    tag_list.append(target_tag)
                    formatted_tags = "[" + ", ".join([f"#{t}" if not t.startswith("#") else t for t in tag_list]) + "]"
                    new_yaml = re.sub(r"^tags:\s*.*$", f"tags: {formatted_tags}", yaml_text, flags=re.MULTILINE)
                else:
                    print(f"[SKIP] '{target_tag}' already in {file_path.name}")
                    return
                    
            # Case 2: Inline or empty tags
            else:
                if target_tag not in existing_tags_raw:
                    new_tags = f"{existing_tags_raw} #{target_tag}".strip()
                    new_yaml = re.sub(r"^tags:\s*.*$", f"tags: {new_tags}", yaml_text, flags=re.MULTILINE)
                else:
                    print(f"[SKIP] '{target_tag}' already in {file_path.name}")
                    return
        else:
            # Add 'tags' line to existing YAML
            new_yaml = yaml_text + f"\ntags:\n  - #{target_tag}"
            
        new_content = f"---\n{new_yaml.strip()}\n---\n{body_text}"

    else:
        # No existing YAML frontmatter -> Create one
        new_content = f"---\ntags:\n  - #{target_tag}\n---\n\n{content}"

    # Write updated content back to the file
    try:
        file_path.write_text(new_content, encoding="utf-8")
        print(f"[UPDATED] Added '#{target_tag}' -> {file_path.name}")
    except Exception as e:
        print(f"[ERROR] Could not write to file {file_path.name}: {e}")


def process_vault():
    for folder_path, tag in FOLDER_TAG_MAP.items():
        if not folder_path.exists():
            print(f"[WARNING] Folder not found: {folder_path}")
            continue

        print(f"\nProcessing folder: {folder_path.name} (Applying #{tag})...")
        for file in folder_path.rglob("*.md"):
            update_yaml_tags(file, tag)


if __name__ == "__main__":
    process_vault()