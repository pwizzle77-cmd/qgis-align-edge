# -*- coding: utf-8 -*-
"""Scan and apply reviewed edge alignments against a fixed reference layer."""

from dataclasses import dataclass
from math import dist

from .edge_writer import AlignFailed, apply_changes, build_changes
from .graph_builder import FeatureCache, build_from_snapshot


@dataclass(frozen=True)
class EdgeKey:
    owners: frozenset
    path: tuple


@dataclass(frozen=True)
class Target:
    edge: EdgeKey
    path: tuple
    label: str
    shift: float
    gap: tuple


@dataclass
class Candidate:
    source: EdgeKey
    label: str
    targets: list


def _build_graph(cache, base_id):
    cache.sync_layers()
    if base_id not in cache.layers:
        raise AlignFailed("The reference layer is no longer visible or participating.")
    cache.read()
    snapshot = cache.snapshot(cache.settings.cluster_tolerance(cache.canvas))
    snapshot.parts = [(key, coords, closed, locked or key[0] == base_id)
                      for key, coords, closed, locked in snapshot.parts]
    return build_from_snapshot(snapshot)


def _edge_key(graph, edge, owners):
    path = tuple(graph.edge_coords(edge.id))
    return EdgeKey(frozenset(owners), min(path, path[::-1]))


def _edge_label(ctx, key):
    features = sorted({owner[:2] for owner in key.owners})
    return ", ".join("{} {}".format(ctx.layers[lid].name(), ctx.label((lid, fid)))
                     for lid, fid in features)


def _in_view(path, extent):
    xmin, ymin = extent.xMinimum(), extent.yMinimum()
    xmax, ymax = extent.xMaximum(), extent.yMaximum()
    return all(xmin <= x <= xmax and ymin <= y <= ymax for x, y in path)


def _plan(graph, src, tgt, owners, max_shift):
    plan = graph.plan_align(src, tgt, preferred_target_owners=owners)
    if not plan.ok:
        raise AlignFailed(plan.error)
    # The graph measures against clustered points. Also check original
    # endpoints and joined vertices that the writer will move.
    shift = plan.max_shift
    for key in plan.src.owners:
        part = graph.parts[key]
        for pid, index in part.entries:
            if index is not None and pid in (plan.src.start, plan.src.end):
                xy = plan.target_vertices[pid][2]
                shift = max(shift, *(dist(part.coords[i], xy) for i in part.originals(index)))
    for (key, index), pid in plan.moved.items():
        shift = max(shift, dist(graph.parts[key].coords[index], plan.target_vertices[pid][2]))
    if shift > max_shift:
        raise AlignFailed("The move exceeds the maximum shift.")
    return plan, shift


def _target_path(plan):
    path = tuple(plan.target_vertices[pid][2] for pid in plan.tgt.pids)
    return min(path, path[::-1])


def _reference_pair(graph, edge, base_id, nearby_factor):
    for tgt, _shift in graph.targets(edge.id, nearby_factor):
        if any(key[0] == base_id for key in graph.edges[tgt].owners):
            return True
    return False


def find_candidates(graph, ctx, base_id, max_shift, nearby_factor, extent):
    """Group valid reference-layer targets by source edge.

    Also counts reference pairs that were left out: ``over_shift`` edges move
    farther than the maximum, and ``outside`` edges are not fully in the view.
    """
    candidates, skipped = [], []
    over_shift = outside = 0
    for edge in graph.edges:
        if edge.is_loop or any(graph.parts[key].locked for key in edge.owners):
            continue
        source = _edge_key(graph, edge, edge.owners)
        if not _in_view(source.path, extent):
            if _reference_pair(graph, edge, base_id, 0):
                outside += 1
            continue
        options, reasons, dropped_shift, missed_view = [], [], False, False
        for tgt, shift in graph.targets(edge.id, nearby_factor):
            target = graph.edges[tgt]
            owners = {key for key in target.owners if key[0] == base_id}
            if not owners:
                continue
            if shift > max_shift:
                dropped_shift = True
                continue
            try:
                plan, actual_shift = _plan(graph, edge.id, tgt, owners, max_shift)
                path = _target_path(plan)
                if not _in_view(path, extent):
                    missed_view = True
                    continue
                build_changes(plan, graph, ctx)
            except AlignFailed as ex:
                reasons.append(str(ex))
                continue
            key = _edge_key(graph, target, owners)
            options.append(Target(key, path, _edge_label(ctx, key),
                                  actual_shift, tuple(plan.gap_ring)))
        if options or reasons:
            label = _edge_label(ctx, source)
            if options:
                candidates.append(Candidate(source, label, sorted(options, key=lambda t: t.shift)))
            else:
                skipped.append((label, "; ".join(dict.fromkeys(reasons))))
        elif missed_view:
            outside += 1
        elif dropped_shift:
            over_shift += 1
    return candidates, skipped, {"over_shift": over_shift, "outside": outside}


def scan(canvas, settings, base_id, max_shift):
    cache = FeatureCache(canvas, settings, lambda reason: None)
    try:
        graph, ctx = _build_graph(cache, base_id)
        return find_candidates(graph, ctx, base_id, max_shift, settings.get("max_shift_ratio"),
                               canvas.extent())
    finally:
        cache.clear()


def _edge_indexes(graph, base_id):
    sources, targets = {}, {}
    for edge in graph.edges:
        owners = {key for key in edge.owners if key[0] == base_id}
        if owners:
            targets[_edge_key(graph, edge, owners)] = edge.id
        elif not edge.is_loop:
            sources[_edge_key(graph, edge, edge.owners)] = edge.id
    return sources, targets


def run_batch(canvas, settings, base_id, max_shift, reviewed, on_progress=None):
    """Apply only reviewed pairs. Rebuild after each write and revalidate the pair."""
    cache = FeatureCache(canvas, settings, lambda reason: None)
    done, skipped = [], []
    graph = None
    try:
        for candidate, target in reviewed:
            label = "{} → {}".format(candidate.label, target.label)
            if on_progress is not None:
                on_progress(len(done) + len(skipped), len(reviewed))
            if graph is None:
                graph, ctx = _build_graph(cache, base_id)
                sources, targets = _edge_indexes(graph, base_id)
            src, tgt = sources.get(candidate.source), targets.get(target.edge)
            extent = canvas.extent()
            if (src is None or tgt is None or not _in_view(candidate.source.path, extent)
                    or not _in_view(target.path, extent)):
                skipped.append((label, "The reviewed edges are no longer available in the view. "
                                       "Scan again to review."))
                continue
            if not any(eid == tgt for eid, _ in graph.targets(src, settings.get("max_shift_ratio"))):
                skipped.append((label, "The reviewed target is no longer available."))
                continue
            try:
                plan, _ = _plan(graph, src, tgt, target.edge.owners, max_shift)
                if _target_path(plan) != target.path:
                    raise AlignFailed("The reference geometry changed. Scan again to review.")
                changes = build_changes(plan, graph, ctx)
                # A failed write can also invalidate the snapshot.
                graph = None
                apply_changes(changes, ctx)
            except AlignFailed as ex:
                skipped.append((label, str(ex)))
            else:
                done.append(label)
    except Exception as ex:
        skipped.append(("Batch stopped", str(ex)))
    finally:
        cache.clear()
    return done, skipped
