"""Git co-change analysis, deterministic clustering, and seam-drift detection."""
import subprocess
from collections import defaultdict


def git_cochange_commits(root, window_commits=300):
    """Return list of commit file-sets from `git log` (empty list if git unavailable)."""
    try:
        proc = subprocess.run(
            ['git', '-C', str(root), 'log', f'-n{int(window_commits)}', '--name-only', '--pretty=format:__COMMIT__'],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    commits, current = [], []
    for line in proc.stdout.splitlines():
        if line == '__COMMIT__':
            if current:
                commits.append(sorted(set(current)))
            current = []
        elif line.strip():
            current.append(line.strip())
    if current:
        commits.append(sorted(set(current)))
    return commits


def detect_seam_drift(commits, cluster_paths, threshold=0.25):
    """Flag pairs of cells modified together in > `threshold` of commits touching either."""
    if not commits or not cluster_paths:
        return []
    cell_commits = defaultdict(int)
    pair_commits = defaultdict(int)
    ordered_cells = sorted(cluster_paths.items())

    for files in commits:
        touched = [cell_id for cell_id, cpath in ordered_cells if any(f.startswith(cpath.rstrip('/') + '/') for f in files)]
        for cell_id in touched:
            cell_commits[cell_id] += 1
        for i in range(len(touched)):
            for j in range(i + 1, len(touched)):
                pair_commits[(touched[i], touched[j])] += 1

    drift = []
    for (cell_a, cell_b), shared in sorted(pair_commits.items()):
        denom = min(cell_commits[cell_a], cell_commits[cell_b])
        if denom <= 0:
            continue
        ratio = round(shared / denom, 2)
        if ratio > threshold:
            drift.append({
                'cells': [cell_a, cell_b],
                'cochange_ratio': ratio,
                'shared_commits': shared,
                'recommendation': 'Review shared contract or merge cells',
            })
    return drift


def propose_clusters(facts, prefix='src/legacy'):
    """Group files under `prefix` by top-level sub-folder and compute cut-set counts."""
    buckets = defaultdict(list)
    norm_prefix = prefix.rstrip('/') + '/'
    for rel in sorted(facts):
        if rel.startswith(norm_prefix):
            remainder = rel[len(norm_prefix):]
            group = remainder.split('/', 1)[0] if '/' in remainder else 'core'
            buckets[group].append(rel)

    proposals = []
    for gid, group_files in sorted(buckets.items()):
        group_set = set(group_files)
        cut_set = []
        for src in group_files:
            for dst in facts[src].imports:
                if dst not in group_set:
                    cut_set.append({'from': src, 'to': dst, 'kind': 'direct-import'})
        loc = sum(facts[f].loc for f in group_files if not facts[f].is_test)
        tokens = sum(facts[f].tokens for f in group_files)
        proposals.append({
            'id': gid,
            'source_globs': [f'{norm_prefix}{gid}/**'] if gid != 'core' else [f'{norm_prefix}*'],
            'loc': loc,
            'tokens': tokens,
            'cut_set_count': len(cut_set),
            'cut_set': cut_set[:20],
        })
    proposals.sort(key=lambda item: (item['cut_set_count'], item['id']))
    return proposals
