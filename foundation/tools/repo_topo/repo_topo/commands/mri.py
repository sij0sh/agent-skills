"""`repo-topo mri` command handler: structural and git co-change cluster report (mri)."""
from ..graph.cell_maps import discover_topology
from ..graph.cluster import detect_seam_drift, git_cochange_commits, propose_clusters
from ..graph.dag import build_adjacency, tarjan_sccs


def run_mri(root, facts, window_commits=300, cochange_threshold=0.25):
    outbound, _ = build_adjacency(facts)
    sccs = tarjan_sccs(outbound)
    largest_scc = max((len(c) for c in sccs), default=0)

    total_loc = sum(f.loc for f in facts.values() if not f.is_test)
    total_tokens = sum(f.tokens for f in facts.values())

    domains, flat_cells = discover_topology(root, facts)
    cluster_paths = dict(flat_cells)
    for dom in domains.values():
        cluster_paths.update(dom['cells'])

    commits = git_cochange_commits(root, window_commits=window_commits)
    seam_drift = detect_seam_drift(commits, cluster_paths, threshold=cochange_threshold)
    proposed_clusters = propose_clusters(facts)

    env_vars = sorted({v for f in facts.values() if not f.is_test for v in f.env_refs})
    hosts = sorted({h for f in facts.values() if not f.is_test for h in f.host_refs})

    return 0, {
        'schema': 'topo.mri/1',
        'status': 'ok',
        'exit_code': 0,
        'graph_stats': {
            'files': len(facts),
            'loc': total_loc,
            'tokens': total_tokens,
            'import_cycles': len(sccs),
            'largest_scc_files': largest_scc,
        },
        'proposed_cells': proposed_clusters,
        'seam_drift': seam_drift,
        'undeclared_externals': {
            'env_vars': env_vars,
            'hosts': hosts,
        },
        'suggested_ledger_seed': {
            'schema': 'repo.migration/1',
            'ratchet': {
                'legacy_root': 'src/legacy',
                'max_legacy_loc': total_loc,
                'max_illegal_edges': sum(p['cut_set_count'] for p in proposed_clusters),
            },
            'cells': [],
        },
    }
