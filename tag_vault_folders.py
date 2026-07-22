import os
import re
from pathlib import Path
from config import VAULT_CONFIG
import vault_utils

# Folder mapping: subfolder name -> normalized tag to ensure is in frontmatter
FOLDER_TAG_MAP = {
    "00_CORE": "core",
    "01_ACTIVE": "active",
    "02_KNOWLEDGE": "knowledge",
    "03_ARCHIVE": "archive"
}

def tag_vault_folders(dry_run=False):
    """Scan all markdown files in the vault and ensure their YAML tags reflect their parent folders."""
    vault_path = Path(VAULT_CONFIG.vault_path)
    
    print(f"🏷️  Starting folder-based metadata tag synchronization...")
    print(f"   Vault Path: {vault_path}")
    print(f"   Mode:       {'[DRY RUN - No files will be modified]' if dry_run else '[LIVE - Updating Frontmatter]'}")
    
    if not vault_path.exists():
        print(f"❌ [ERROR] Vault path does not exist: {vault_path}")
        return False
        
    modified_count = 0
    scanned_count = 0
    errors_count = 0
    
    # Recurse through vault
    for root, dirs, files in os.walk(vault_path):
        # Skip system or hidden directories
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'transcripts']
        
        parent_folder_name = Path(root).name
        if parent_folder_name not in FOLDER_TAG_MAP:
            continue
            
        target_tag = FOLDER_TAG_MAP[parent_folder_name]
        
        for file in files:
            if not file.endswith(".md"):
                continue
                
            filepath = Path(root) / file
            scanned_count += 1
            
            try:
                # 1. Read file safely with automatic encoding detection
                content, encoding = vault_utils.read_file_safe(filepath)
                
                # 2. Extract YAML Frontmatter
                fm_text, raw_fm, body_text = vault_utils.parse_frontmatter(content)
                
                if fm_text is None:
                    # No frontmatter exists yet. Let's create empty frontmatter with our folder tag
                    metadata = {"tags": [target_tag], "type": target_tag}
                    needs_update = True
                else:
                    # 3. Parse YAML simple representation
                    metadata = vault_utils.parse_yaml_simple(fm_text)
                    needs_update = False
                    
                    # Ensure tags exists in metadata
                    if "tags" not in metadata:
                        metadata["tags"] = []
                    elif isinstance(metadata["tags"], str):
                        # Convert comma separated string or single item to list
                        raw_tags = metadata["tags"]
                        if raw_tags.startswith('[') and raw_tags.endswith(']'):
                            metadata["tags"] = [t.strip().strip('"\'') for t in raw_tags[1:-1].split(',') if t.strip()]
                        else:
                            metadata["tags"] = [t.strip() for t in raw_tags.split(',') if t.strip()]
                            
                    # Normalize current tags
                    current_tags = [str(t).lower().strip() for t in metadata["tags"]]
                    
                    # If target tag is missing, add it
                    if target_tag not in current_tags:
                        metadata["tags"].append(target_tag)
                        needs_update = True
                        
                    # Also ensure type/category is set if empty
                    if "type" not in metadata or not metadata["type"]:
                        metadata["type"] = target_tag
                        needs_update = True
                
                if needs_update:
                    modified_count += 1
                    
                    # 4. Reconstruct frontmatter
                    reconstructed_lines = ["---"]
                    for k, v in metadata.items():
                        if k == "tags" and isinstance(v, list):
                            # Render list as clean YAML inline format: [tag1, tag2]
                            v_str = "[" + ", ".join(v) + "]"
                            reconstructed_lines.append(f"{k}: {v_str}")
                        else:
                            reconstructed_lines.append(f"{k}: {v}")
                    reconstructed_lines.append("---")
                    reconstructed_lines.append(body_text if body_text else "")
                    
                    new_content = "\n".join(reconstructed_lines)
                    
                    if dry_run:
                        print(f"   [PROPOSED UPDATE] {file} inside '{parent_folder_name}' -> Missing tag '{target_tag}'")
                    else:
                        # Write safely back in utf-8
                        with open(filepath, 'w', encoding='utf-8') as f:
                            f.write(new_content)
                        print(f"   [UPDATED] {file} -> Added folder tag '{target_tag}'")
                        
            except Exception as e:
                print(f"   ⚠️ [ERROR] Failed to process {file}: {e}")
                errors_count += 1
                
    print(f"\n================================================================================")
    print(f"Tag Sync Sequence Complete!")
    print(f"  - Files Scanned: {scanned_count}")
    print(f"  - Files Updated: {modified_count}")
    print(f"  - Process Errors: {errors_count}")
    print(f"================================================================================")
    return True

if __name__ == "__main__":
    import sys
    # Support dry run flag via CLI argument
    is_dry = "--dry-run" in sys.argv
    tag_vault_folders(dry_run=is_dry)
