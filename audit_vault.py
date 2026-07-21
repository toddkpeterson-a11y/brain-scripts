import os
import re
import csv
import datetime
from pathlib import Path
from collections import defaultdict

# ========== CONFIGURATION ==========
VAULT_PATH = r"C:\USERS\TODDK\DOCUMENTS\BRAIN"
OUTPUT_CSV = r"C:\USERS\TODDK\DOCUMENTS\BRAIN\vault_audit.csv"

# Folders to scan - ALIGNED TO YOUR VAULT STRUCTURE
SCAN_INCLUDE_FOLDERS = {"00_CORE", "01_ACTIVE", "02_KNOWLEDGE"}
SCAN_EXCLUDE_FOLDERS = {".obsidian", ".git", "__pycache__"}

# Quality markers - CALIBRATED TO RECOGNIZE YOUR NATIVE PATTERNS
QUALITY_SECTIONS = {
    "quick_reference": ["## Quick Reference", "### Key Play", "## Key Play"],
    "overview": ["## Overview", "## Summary", "# Purpose"],
    "key_concepts": ["## Key Concepts", "### Extraction", "## Extraction"],
    "step_by_step": ["## Step-by-Step", "### Workflow Steps", "## Workflow Steps"],
    "important_insights": ["## Important Insights", "## Key Insights", "### Key Insights"],
    "pros_cons": ["## Pros & Cons", "### Decision Logic", "## Decision Logic"],
    "limitations": ["## Limitations", "## Caveats", "## Constraints"],
    "vault_context": ["## Vault Context", "### Related Connections", "## Related Connections", "## Relationships"]
}

# Section weights for scoring
SECTION_WEIGHTS = {
    "quick_reference": 5,
    "overview": 5,
    "key_concepts": 10,
    "step_by_step": 20,
    "important_insights": 10,
    "pros_cons": 10,
    "limitations": 10,
    "vault_context": 5
}

# Scoring thresholds
GOOD_WORD_COUNT = 500
GREAT_WORD_COUNT = 1500

# ===================================

def extract_yaml_frontmatter(content):
    """Extract frontmatter and body."""
    if content.startswith('---'):
        parts = content.split('---', 2)
        if len(parts) >= 3:
            return parts[1].strip(), parts[2].strip()
    return None, content

def parse_yaml(frontmatter):
    """Simple YAML parser for key fields."""
    data = {}
    if not frontmatter:
        return data
    for line in frontmatter.split('\n'):
        if ':' in line and not line.startswith('#'):
            key, value = line.split(':', 1)
            key = key.strip()
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1]
            data[key] = value
    return data

def extract_url(content, yaml_data):
    """Extract URL from YAML or body."""
    if 'url' in yaml_data:
        return yaml_data['url']
    if 'source' in yaml_data:
        return yaml_data['source']
    
    patterns = [
        r'\*\*Source:\*\*\s*\[([^\]]+)\]\(([^)]+)\)',
        r'\*\*Source URL:\*\*\s*([^\s]+)',
        r'\[Source\]\(([^)]+)\)',
        r'https?://[^\s]+',
    ]
    for pattern in patterns:
        match = re.search(pattern, content)
        if match:
            if len(match.groups()) >= 2:
                return match.group(2)
            if len(match.groups()) == 1:
                return match.group(1)
            return match.group(0)
    return None

def analyze_content(content):
    """Analyze content quality."""
    results = {}
    
    _, body = extract_yaml_frontmatter(content)
    word_count = len(re.findall(r'\b\w+\b', body))
    results['word_count'] = word_count
    
    for key, patterns in QUALITY_SECTIONS.items():
        results[key] = False
        for pattern in patterns:
            if pattern in content:
                results[key] = True
                break
    
    code_blocks = len(re.findall(r'```', content)) // 2
    results['code_blocks'] = code_blocks
    
    tables = len(re.findall(r'\|', content))
    results['tables'] = tables
    
    return results

def calculate_score(results):
    """Calculate a quality score (0-100)."""
    score = 0
    
    section_score = 0
    for key, weight in SECTION_WEIGHTS.items():
        if results.get(key, False):
            section_score += weight
    score += min(section_score, 50)
    
    word_count = results.get('word_count', 0)
    if word_count >= GREAT_WORD_COUNT:
        score += 25
    elif word_count >= GOOD_WORD_COUNT:
        score += 15
    elif word_count >= 200:
        score += 5
    
    code_blocks = results.get('code_blocks', 0)
    if code_blocks > 0:
        score += min(code_blocks * 2, 15)
    
    tables = results.get('tables', 0)
    if tables > 0:
        score += min(tables, 10)
    
    return min(score, 100)

def get_vault_assessment(score, yaml_data, has_url):
    """Generate a human-readable assessment."""
    if score >= 80:
        return "Excellent"
    elif score >= 60:
        return "Good"
    elif score >= 40:
        return "Needs Work"
    else:
        return "Poor"

def get_priority(score, has_url, status):
    """Determine priority for action."""
    if has_url and score < 50:
        return "High - Improve"
    if not has_url and score >= 60:
        return "High - Restore URL"
    if not has_url and score < 50:
        return "Medium - Review"
    if has_url and score >= 60:
        return "Low - Good"
    return "Low - Monitor"

def main():
    print("🔍 Scanning vault for markdown files...")
    
    all_files = []
    for root, dirs, files in os.walk(VAULT_PATH):
        rel_root = os.path.relpath(root, VAULT_PATH)
        if rel_root == '.':
            rel_root = ''
        
        if any(excl in os.path.normpath(rel_root).split(os.sep) for excl in SCAN_EXCLUDE_FOLDERS):
            continue
        
        for f in files:
            if f.endswith('.md'):
                full_path = os.path.join(root, f)
                rel_path = os.path.relpath(full_path, VAULT_PATH)
                
                path_parts = rel_path.split(os.sep)
                if len(path_parts) > 1:
                    folder = path_parts[0]
                    if folder not in SCAN_INCLUDE_FOLDERS:
                        continue
                else:
                    folder = "ROOT"
                
                all_files.append((full_path, rel_path, folder))
    
    print(f"📄 Found {len(all_files)} markdown files in vault directories")
    
    results = []
    for full_path, rel_path, folder in all_files:
        try:
            # INJECTED SYSTEM ENCODING SAFETY MARGIN
            with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception as e:
            print(f"  ⚠️ Error reading {rel_path}: {e}")
            continue
        
        frontmatter, body = extract_yaml_frontmatter(content)
        yaml_data = parse_yaml(frontmatter)
        
        title = yaml_data.get('title', os.path.splitext(os.path.basename(full_path))[0])
        description = yaml_data.get('description', '')
        status = yaml_data.get('status', 'unknown')
        tags = yaml_data.get('tags', [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(',') if t.strip()]
        
        has_url = bool(extract_url(content, yaml_data))
        url = extract_url(content, yaml_data)
        
        content_analysis = analyze_content(content)
        score = calculate_score(content_analysis)
        
        assessment = get_vault_assessment(score, yaml_data, has_url)
        priority = get_priority(score, has_url, status)
        
        is_video = False
        if url and ('youtube.com' in url or 'youtu.be' in url):
            is_video = True
        if 'video' in title.lower() or 'youtube' in title.lower():
            is_video = True
        
        result = {
            'file': rel_path,
            'folder': folder,
            'title': title,
            'description': description[:100] + '...' if len(description) > 100 else description,
            'status': status,
            'tags': ', '.join(tags[:5]) if tags else '',
            'word_count': content_analysis['word_count'],
            'has_url': 'Yes' if has_url else 'No',
            'url': url[:100] + '...' if url and len(url) > 100 else (url or ''),
            'is_video': 'Yes' if is_video else 'No',
            'sections_present': sum(1 for k in ['quick_reference', 'overview', 'key_concepts', 'step_by_step', 'important_insights', 'pros_cons', 'limitations', 'vault_context'] if content_analysis.get(k, False)),
            'code_blocks': content_analysis['code_blocks'],
            'score': score,
            'assessment': assessment,
            'priority': priority,
        }
        
        results.append(result)
    
    results.sort(key=lambda x: x['score'], reverse=True)
    
    fieldnames = ['file', 'folder', 'title', 'description', 'status', 'tags', 'word_count', 'has_url', 'url', 'is_video', 'sections_present', 'code_blocks', 'score', 'assessment', 'priority']
    
    with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    
    print(f"\n📊 Audit Complete!")
    print(f"   Total files: {len(results)}")
    print(f"   Files with URL: {sum(1 for r in results if r['has_url'] == 'Yes')}")
    print(f"   Files with Video URL: {sum(1 for r in results if r['is_video'] == 'Yes')}")
    print(f"   Average score: {sum(r['score'] for r in results) / len(results):.1f}")
    print(f"\n📈 Score Distribution:")
    print(f"   Excellent (80-100): {sum(1 for r in results if r['score'] >= 80)}")
    print(f"   Good (60-79): {sum(1 for r in results if r['score'] >= 60 and r['score'] < 80)}")
    print(f"   Needs Work (40-59): {sum(1 for r in results if r['score'] >= 40 and r['score'] < 60)}")
    print(f"   Poor (0-39): {sum(1 for r in results if r['score'] < 40)}")
    print(f"\n📋 Priority Breakdown:")
    
    priority_counts = defaultdict(int)
    for r in results:
        priority_counts[r['priority']] += 1
    for priority, count in priority_counts.items():
        print(f"   {priority}: {count}")
    
    print(f"\n✅ Output saved to: {OUTPUT_CSV}")

if __name__ == '__main__':
    main()