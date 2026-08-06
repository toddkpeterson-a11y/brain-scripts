#!/usr/bin/env python3
"""
vault_utils.py - Safe file reading/writing with encoding fallbacks,
and common frontmatter helpers for the flat vault.
"""
import re
from pathlib import Path
from typing import Union, Tuple

def read_file_safe(file_path: Path) -> Tuple[str, str]:
    """
    Read a file with automatic encoding detection.
    Returns (content, encoding_used) as a tuple.
    """
    encodings = ['utf-8', 'utf-16', 'latin-1', 'cp1252']
    for enc in encodings:
        try:
            with open(file_path, 'r', encoding=enc) as f:
                return f.read(), enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    # Fallback: read as binary and ignore errors
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        return f.read(), 'utf-8-ignore'

def write_file_safe(file_path: Path, content: str) -> None:
    """Write content to file using UTF-8 encoding."""
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)

def strip_transcript_timestamps(text: str) -> str:
    """Remove common timestamp patterns like [00:12:34] from transcripts."""
    return re.sub(r'\[\d{2}:\d{2}:\d{2}\]', '', text)

# ============================================================
# FRONTMATTER HELPERS (shared across scripts)
# ============================================================
def parse_frontmatter(content: str) -> tuple[dict, str]:
    """
    Extract YAML frontmatter from Markdown content.
    Returns (frontmatter_dict, body_without_frontmatter).
    """
    frontmatter = {}
    body = content
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n(.*)', content, re.DOTALL)
    if match:
        yaml_text = match.group(1)
        body = match.group(2)
        for line in yaml_text.split('\n'):
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip()
                val = val.strip()
                if val.startswith('[') and val.endswith(']'):
                    # Simple list parsing
                    val = [v.strip().strip('"').strip("'") for v in val[1:-1].split(',')]
                frontmatter[key] = val
    return frontmatter, body

def serialize_frontmatter(frontmatter: dict) -> str:
    """Convert frontmatter dict back to YAML string with '---' delimiters."""
    lines = ['---']
    for key, val in frontmatter.items():
        if isinstance(val, list):
            val = [v for v in val if v and v.strip()]
            val = sorted(set(val))
            if not val:
                continue
            val_str = ', '.join(f'"{v}"' if ' ' in v else v for v in val)
            lines.append(f'{key}: [{val_str}]')
        else:
            lines.append(f'{key}: {val}')
    lines.append('---')
    return '\n'.join(lines) + '\n'

def has_frontmatter(content: str) -> bool:
    """Check if content starts with a YAML frontmatter block."""
    return content.strip().startswith('---')