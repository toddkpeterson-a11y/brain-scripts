# vault_utils.py
"""
Shared utilities for Vault management.
Consolidates file system operations, dynamic encoding detection, safe writing, and frontmatter/YAML parsing.
Import this directly into your local scripts to unify how files are read and updated.
"""

import os
import re
import shutil
from pathlib import Path
from typing import Tuple, Dict, Any, Optional, List

# Standard order of fallback encodings to prevent decoding errors
COMMON_ENCODINGS = ['utf-8', 'utf-16', 'utf-16-le', 'utf-16-be', 'latin-1', 'cp1252']

def read_file_safe(filepath: Path, encodings: List[str] = None) -> Tuple[str, str]:
    """
    Reads a file's content, cycling through candidate encodings.
    Returns a tuple: (content_string, successful_encoding).
    Raises UnicodeDecodeError if none of the candidate encodings succeed.
    """
    if encodings is None:
        encodings = COMMON_ENCODINGS
        
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
        
    for enc in encodings:
        try:
            with open(path, 'r', encoding=enc) as f:
                content = f.read()
            return content, enc
        except (UnicodeDecodeError, LookupError):
            continue
            
    raise UnicodeDecodeError(
        f"Could not decode {filepath} with any of the tried encodings: {encodings}"
    )

def write_file_safe(filepath: Path, content: str, encoding: str = 'utf-8', make_backup: bool = False, backup_dir: Path = None):
    """
    Safely writes text content to a file, with optional backup logic.
    Ensures directory paths exist before writing.
    """
    path = Path(filepath)
    
    # 1. Back up existing file if requested
    if make_backup and path.exists() and backup_dir:
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{path.stem}_backup_{timestamp}{path.suffix}"
        shutil.copy2(path, backup_path)
        
    # 2. Write file
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding=encoding) as f:
        f.write(content)

def parse_frontmatter(content: str) -> Tuple[Optional[str], str, str]:
    """
    Extracts YAML frontmatter from a markdown file.
    Returns: (frontmatter_text_or_None, full_frontmatter_block_including_delimiters, remaining_body_text)
    """
    match = re.match(r'^---\s*\n([\s\S]*?)\n---\s*\n', content)
    if match:
        fm_text = match.group(1)
        full_block = match.group(0)
        body = content[match.end():]
        return fm_text, full_block, body
    return None, "", content

def parse_yaml_simple(yaml_text: str) -> Dict[str, Any]:
    """
    A robust, simple YAML parser that splits lines and extracts keys, values, and array lists.
    Consolidates custom parsers across previous scripts.
    """
    data = {}
    if not yaml_text:
        return data
        
    for line in yaml_text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
            
        if ':' in line:
            key, val = line.split(':', 1)
            key = key.strip()
            val = val.strip()
            
            # Strip quotes
            if val.startswith(('"', "'")) and val.endswith(('"', "'")):
                val = val[1:-1]
                
            # Parse inline lists e.g., [SOP, Guide] or ["Tag1", "Tag2"]
            if val.startswith('[') and val.endswith(']'):
                items = []
                for item in val[1:-1].split(','):
                    item = item.strip().strip('"').strip("'")
                    if item:
                        items.append(item)
                data[key] = items
            else:
                data[key] = val
    return data

def get_file_metadata(filepath: Path) -> Dict[str, Any]:
    """
    Quickly retrieves a file's parsed frontmatter metadata dictionary without reading the whole file.
    """
    try:
        content, _ = read_file_safe(filepath)
        fm_text, _, _ = parse_frontmatter(content)
        if fm_text:
            return parse_yaml_simple(fm_text)
    except Exception:
        pass
    return {}

def strip_timestamps(text: str) -> str:
    """
    Cleans transcript timestamp indicators (e.g., [00:12:34], (1:23) or 12:34) from raw video transcripts.
    """
    # Strips bracketed/parenthetical timestamps e.g. [12:34] or (01:23:45)
    text = re.sub(r'[\[\(]\d{1,2}:\d{2}(:\d{2})?[\]\)]', '', text)
    # Strips standalone line timestamps e.g. 12:34 or 01:23:45 on its own line
    text = re.sub(r'^\s*\d{1,2}:\d{2}(:\d{2})?\s*$', '', text, flags=re.MULTILINE)
    return text.strip()
