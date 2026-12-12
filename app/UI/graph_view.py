"""Interactive Knowledge Graph Visualization with Obsidian-style physics and anti-aliased retained Canvas rendering."""

from __future__ import annotations

import math
import time
import tkinter as tk
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageTk

from app.core.vault import Note
from .brand import icon_image
from .components import Tooltip, icon_button, secondary_button, text_entry
from .styles import Colors, Fonts, Metrics, blend_hex, graph_cluster_palette, resolve

# Physics tuning modeled after d3-force / Obsidian Graph View (2D 1/r repulsion + linear center pull)
ALPHA_MIN = 0.001
ALPHA_DECAY = 0.018        # smooth ~3.5s organic settling
VELOCITY_DECAY = 0.34      # fluid Obsidian feel with clean damping
REPEL_STRENGTH = 260.0     # 2D 1/r repulsion strength
SOFTENING_SQ = 225.0       # 15px softening radius prevents close-range explosions
LINK_DISTANCE = 112.0
LINK_STRENGTH = 0.42
CENTER_STRENGTH = 0.060
ORPHAN_CENTER_STRENGTH = 0.046
COLLIDE_PADDING = 24.0
MAX_VELOCITY = 48.0
THETA_SQ = 0.64            # Barnes-Hut opening angle squared (0.8^2)

_FRAME_MS = 16
_AMBIENT_MS = 33
_VIEWPORT_MARGIN = 90.0
_SPRITE_SUPERSAMPLE = 4
_SPRITE_CACHE_LIMIT = 480
_FOV_3D = 720.0
_DEFAULT_YAW_3D = 0.0
_DEFAULT_PITCH_3D = 1.32
_PITCH_LIMIT = 1.48

_COLOR_MODES = ("hierarchy", "folder", "topics")
_COLOR_MODE_LABELS = {"hierarchy": "Hierarchy", "folder": "Folder", "topics": "Topics"}
_TIER_NAMES = ("Hub", "Bridge", "Leaf", "Orphan")
_TIER_PALETTE_INDICES = (2, 1, 0)  # Hub=amber/gold, Bridge=teal, Leaf=indigo/blue
_TIER_Y_TARGETS = (-125.0, -20.0, 72.0, 128.0)
_HUB_TITLE_STEMS = frozenset({"_index", "index", "overview", "home", "readme", "moc", "00-brain", "brain"})


@dataclass
class GraphNode:
    id: int
    title: str
    folder_id: int
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    degree: int = 0
    cluster: int = 0
    tier: int = 3
    community: int = -1
    radius: float = 7.0
    pinned: bool = False
    neighbors: set[int] = field(default_factory=set)


class _QuadNode:
    """Slotted 2D Barnes-Hut quadtree node for O(N log N) many-body repulsion."""

    __slots__ = ("cx", "cy", "half", "mass", "sx", "sy", "mx", "my", "node", "nw", "ne", "sw", "se")

    def __init__(self, cx: float, cy: float, half: float):
        self.cx = cx
        self.cy = cy
        self.half = half
        self.mass = 0
        self.sx = 0.0
        self.sy = 0.0
        self.mx = 0.0
        self.my = 0.0
        self.node: GraphNode | None = None
        self.nw: _QuadNode | None = None
        self.ne: _QuadNode | None = None
        self.sw: _QuadNode | None = None
        self.se: _QuadNode | None = None

    def _subdivide(self) -> None:
        q = self.half * 0.5
        self.nw = _QuadNode(self.cx - q, self.cy - q, q)
        self.ne = _QuadNode(self.cx + q, self.cy - q, q)
        self.sw = _QuadNode(self.cx - q, self.cy + q, q)
        self.se = _QuadNode(self.cx + q, self.cy + q, q)

    def _child_for(self, x: float, y: float) -> _QuadNode:
        if x < self.cx:
            return self.nw if y < self.cy else self.sw  # type: ignore[return-value]
        return self.ne if y < self.cy else self.se  # type: ignore[return-value]

    def insert(self, node: GraphNode, depth: int = 0) -> None:
        self.mass += 1
        self.sx += node.x
        self.sy += node.y
        if self.mass == 1 and self.nw is None:
            self.node = node
            return
        if depth >= 16 or self.half <= 1e-3:
            self.node = None
            return
        if self.nw is None:
            self._subdivide()
            existing = self.node
            self.node = None
            if existing is not None:
                self._child_for(existing.x, existing.y).insert(existing, depth + 1)
        self._child_for(node.x, node.y).insert(node, depth + 1)

    def finalize(self) -> None:
        stack: list[_QuadNode] = [self]
        while stack:
            q = stack.pop()
            if q.mass > 0:
                q.mx = q.sx / q.mass
                q.my = q.sy / q.mass
            if q.nw is not None:
                stack.append(q.nw)
                stack.append(q.ne)  # type: ignore[arg-type]
                stack.append(q.sw)  # type: ignore[arg-type]
                stack.append(q.se)  # type: ignore[arg-type]

    def compute_force(self, target: GraphNode, strength_alpha: float) -> tuple[float, float]:
        dvx = 0.0
        dvy = 0.0
        tx, ty = target.x, target.y
        tid = target.id
        stack: list[_QuadNode] = [self]
        while stack:
            q = stack.pop()
            if q.mass == 0 or q.node is target:
                continue
            dx = tx - q.mx
            dy = ty - q.my
            dist_sq = dx * dx + dy * dy
            if q.nw is None or (4.0 * q.half * q.half) < (THETA_SQ * dist_sq):
                if dist_sq < 1e-4:
                    dx = ((tid % 5) - 2) * 0.35 + 0.17
                    dy = ((tid % 7) - 3) * 0.35 - 0.13
                    dist_sq = dx * dx + dy * dy
                # True 2D 1/r repulsion: vector (dx, dy) * (strength_alpha * mass) / (r^2 + softening^2)
                scale = (strength_alpha * q.mass) / (dist_sq + SOFTENING_SQ)
                dvx += dx * scale
                dvy += dy * scale
            else:
                if q.nw.mass:
                    stack.append(q.nw)
                if q.ne is not None and q.ne.mass:
                    stack.append(q.ne)
                if q.sw is not None and q.sw.mass:
                    stack.append(q.sw)
                if q.se is not None and q.se.mass:
                    stack.append(q.se)
        return dvx, dvy


def build_knowledge_graph(
    notes: list[Note],
    note_links: dict[int, set[str]],
) -> tuple[dict[int, GraphNode], list[tuple[int, int]]]:
    """Build graph nodes, undirected edges, node degrees, and connected-component cluster IDs."""
    nodes: dict[int, GraphNode] = {}
    by_key: dict[str, int] = {}
    for note in notes:
        title = note.title or "Untitled"
        nodes[note.id] = GraphNode(id=note.id, title=title, folder_id=note.folder_id)
        key = title.casefold()
        by_key.setdefault(key, note.id)
        stem = title.removesuffix(".md").removesuffix(".markdown").casefold()
        by_key.setdefault(stem, note.id)

    edge_set: set[tuple[int, int]] = set()
    for src_id, targets in note_links.items():
        if src_id not in nodes:
            continue
        for raw_target in targets:
            cleaned = raw_target.strip().replace("\\", "/")
            if "#" in cleaned:
                cleaned = cleaned.split("#", 1)[0].strip()
            base = cleaned.rsplit("/", 1)[-1].strip()
            stem = base.removesuffix(".md").removesuffix(".markdown").strip()
            dst_id = (
                by_key.get(cleaned.casefold())
                or by_key.get(base.casefold())
                or by_key.get(stem.casefold())
            )
            if dst_id is not None and dst_id != src_id and dst_id in nodes:
                pair = (min(src_id, dst_id), max(src_id, dst_id))
                edge_set.add(pair)

    edges = sorted(edge_set)
    for u, v in edges:
        nodes[u].neighbors.add(v)
        nodes[v].neighbors.add(u)

    for node in nodes.values():
        node.degree = len(node.neighbors)
        node.radius = min(13.5, 4.5 + math.sqrt(node.degree) * 2.1)

    # Hierarchy tiers: 0=Hub, 1=Bridge, 2=Leaf, 3=Orphan
    connected_degrees = sorted(node.degree for node in nodes.values() if node.degree > 0)
    hub_cut = max(4, connected_degrees[int(len(connected_degrees) * 0.85)]) if connected_degrees else 4
    branch_cut = max(2, connected_degrees[int(len(connected_degrees) * 0.45)]) if connected_degrees else 2
    for node in nodes.values():
        if node.degree == 0:
            node.tier = 3
            continue
        stem = node.title.removesuffix(".md").removesuffix(".markdown").strip().casefold()
        is_index_hub = stem in _HUB_TITLE_STEMS or stem.startswith("00-")
        if node.degree >= hub_cut or (is_index_hub and node.degree >= 2):
            node.tier = 0
            node.radius = min(14.5, max(node.radius, 9.5))
        elif node.degree >= branch_cut:
            node.tier = 1
        else:
            node.tier = 2

    # Topic community detection via deterministic degree-weighted label propagation
    # (1/sqrt(degree) weighting prevents a single universal hub from collapsing all topics into one)
    connected_ids = sorted(
        (nid for nid, node in nodes.items() if node.degree > 0),
        key=lambda nid: (-nodes[nid].degree, nid),
    )
    labels: dict[int, int] = {nid: nid for nid in connected_ids}
    for _ in range(14):
        changed = False
        for nid in connected_ids:
            scores: dict[int, float] = {}
            for nb in nodes[nid].neighbors:
                lbl = labels[nb]
                scores[lbl] = scores.get(lbl, 0.0) + (1.0 / math.sqrt(max(1, nodes[nb].degree)))
            best_lbl = min(scores, key=lambda lbl: (-round(scores[lbl], 6), lbl))
            if labels[nid] != best_lbl:
                labels[nid] = best_lbl
                changed = True
        if not changed:
            break
    comm_groups: dict[int, list[int]] = {}
    for nid, lbl in labels.items():
        comm_groups.setdefault(lbl, []).append(nid)
    ordered_comms = sorted(comm_groups.values(), key=lambda grp: (-len(grp), min(grp)))
    for comm_idx, grp in enumerate(ordered_comms):
        for nid in grp:
            nodes[nid].community = comm_idx
    for node in nodes.values():
        if node.degree == 0:
            node.community = -1

    # Connected-components clustering via BFS
    visited: set[int] = set()
    components: list[list[int]] = []
    for nid in sorted(nodes):
        if nid in visited:
            continue
        comp: list[int] = []
        queue = [nid]
        visited.add(nid)
        while queue:
            curr = queue.pop(0)
            comp.append(curr)
            for nb in sorted(nodes[curr].neighbors):
                if nb not in visited:
                    visited.add(nb)
                    queue.append(nb)
        components.append(comp)

    # Sort multi-node clusters largest-first so primary clusters get consistent colours;
    # isolated nodes (size 1 with 0 edges) get cluster -1.
    multi_clusters = [c for c in components if len(c) > 1]
    multi_clusters.sort(key=lambda c: (-len(c), min(c)))
    for cluster_idx, comp in enumerate(multi_clusters):
        for nid in comp:
            nodes[nid].cluster = cluster_idx
    for comp in components:
        if len(comp) == 1 and nodes[comp[0]].degree == 0:
            nodes[comp[0]].cluster = -1

    # Wide deterministic initial placement grouped by cluster on a golden-angle spiral
    total = max(len(nodes), 1)
    ordered_ids = [
        nid
        for comp in multi_clusters
        for nid in comp
    ] + [nid for comp in components if len(comp) == 1 for nid in comp]
    spread = max(240.0, math.sqrt(total) * 95.0)
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for idx, nid in enumerate(ordered_ids):
        node = nodes[nid]
        r = spread * math.sqrt((idx + 0.5) / total)
        theta = idx * golden_angle
        u_z = 1.0 - 2.0 * ((idx + 0.5) / total)
        if node.cluster >= 0 and len(multi_clusters) > 1:
            cluster_angle = (2.0 * math.pi * node.cluster) / max(len(multi_clusters), 1)
            node.x = math.cos(cluster_angle) * (spread * 0.48) + math.cos(theta) * (r * 0.55)
            node.y = math.sin(cluster_angle) * (spread * 0.48) + math.sin(theta) * (r * 0.55)
            cluster_z = math.sin(cluster_angle * 1.7 + 0.6) * (spread * 0.34)
            node.z = cluster_z + u_z * (spread * 0.26)
        else:
            node.x = math.cos(theta) * r
            node.y = math.sin(theta) * r
            node.z = u_z * (spread * 0.48)

    return nodes, edges


def _step_force_layout_3d(
    nodes: dict[int, GraphNode],
    node_list: list[GraphNode],
    edges: list[tuple[int, int]],
    alpha: float,
    *,
    repel_strength: float,
    link_distance: float,
    center_strength: float,
    hierarchy_tiers: bool = False,
) -> float:
    """Perform one 3D Velocity-Verlet simulation step and return max node displacement."""
    n = len(node_list)
    # 3D space spreads force over an extra axis, so lift repulsion slightly for airy clusters
    strength_alpha = repel_strength * 1.45 * alpha

    # 1. Many-body 3D repulsion
    # ponytail: O(n^2) 3D repulsion; add octree if >400 nodes
    for i in range(n):
        u = node_list[i]
        ux, uy, uz = u.x, u.y, u.z
        for j in range(i + 1, n):
            v = node_list[j]
            dx = ux - v.x
            dy = uy - v.y
            dz = uz - v.z
            dist_sq = dx * dx + dy * dy + dz * dz
            if dist_sq < 1e-4:
                dx = ((i - j) % 5 + 1) * 0.35
                dy = ((i + j) % 7 + 1) * 0.35
                dz = ((i * 3 - j) % 5 - 2) * 0.35 + 0.19
                dist_sq = dx * dx + dy * dy + dz * dz
            scale = strength_alpha / (dist_sq + SOFTENING_SQ)
            fx = dx * scale
            fy = dy * scale
            fz = dz * scale
            if not u.pinned:
                u.vx += fx
                u.vy += fy
                u.vz += fz
            if not v.pinned:
                v.vx -= fx
                v.vy -= fy
                v.vz -= fz

    # 2. Degree-weighted 3D Hooke link springs
    for u_id, v_id in edges:
        u = nodes[u_id]
        v = nodes[v_id]
        dx = v.x - u.x
        dy = v.y - u.y
        dz = v.z - u.z
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist < 1e-3:
            dx, dy, dz = 0.5, 0.25, 0.25
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        du = max(1, u.degree)
        dv = max(1, v.degree)
        bias = du / (du + dv)
        strength = LINK_STRENGTH / max(1, min(du, dv))
        target_dist = link_distance + min(64.0, (du + dv) * 2.4)
        k = ((dist - target_dist) / dist) * alpha * strength
        if not v.pinned:
            v.vx -= dx * k * bias
            v.vy -= dy * k * bias
            v.vz -= dz * k * bias
        if not u.pinned:
            u.vx += dx * k * (1.0 - bias)
            u.vy += dy * k * (1.0 - bias)
            u.vz += dz * k * (1.0 - bias)

    # 3. Soft 3D spatial-grid collision separation
    cell_size = 56.0
    grid: dict[tuple[int, int, int], list[GraphNode]] = {}
    for node in node_list:
        key = (
            int(math.floor(node.x / cell_size)),
            int(math.floor(node.y / cell_size)),
            int(math.floor(node.z / cell_size)),
        )
        grid.setdefault(key, []).append(node)

    collide_k = 0.38 * alpha
    for (gx, gy, gz), bucket in grid.items():
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                for oz in (-1, 0, 1):
                    neighbors = grid.get((gx + ox, gy + oy, gz + oz))
                    if not neighbors:
                        continue
                    for u in bucket:
                        for v in neighbors:
                            if u.id >= v.id:
                                continue
                            min_dist = u.radius + v.radius + COLLIDE_PADDING
                            dx = u.x - v.x
                            dy = u.y - v.y
                            dz = u.z - v.z
                            dist_sq = dx * dx + dy * dy + dz * dz
                            if dist_sq >= min_dist * min_dist:
                                continue
                            if dist_sq < 1e-4:
                                dx, dy, dz = 0.5, 0.3, 0.2
                                dist_sq = dx * dx + dy * dy + dz * dz
                            dist = math.sqrt(dist_sq)
                            overlap = (min_dist - dist) / dist * collide_k
                            px = dx * overlap * 0.5
                            py = dy * overlap * 0.5
                            pz = dz * overlap * 0.5
                            if not u.pinned:
                                u.vx += px
                                u.vy += py
                                u.vz += pz
                            if not v.pinned:
                                v.vx -= px
                                v.vy -= py
                                v.vz -= pz

    # 4. Spherical center gravity + optional 3D hierarchy tier Y-layering + velocity decay
    orphan_center = center_strength * (ORPHAN_CENTER_STRENGTH / CENTER_STRENGTH)
    tier_pull = 0.095 * alpha if hierarchy_tiers else 0.0
    friction = 1.0 - VELOCITY_DECAY
    max_move = 0.0
    for node in node_list:
        if node.pinned:
            node.vx = 0.0
            node.vy = 0.0
            node.vz = 0.0
            continue
        grav = (orphan_center if node.degree == 0 else center_strength) * alpha
        vy_force = -node.y * grav
        if hierarchy_tiers:
            target_y = _TIER_Y_TARGETS[max(0, min(3, node.tier))]
            vy_force = (target_y - node.y) * tier_pull
        node.vx = (node.vx - node.x * grav) * friction
        node.vy = (node.vy + vy_force) * friction
        node.vz = (node.vz - node.z * grav) * friction
        speed = math.sqrt(node.vx * node.vx + node.vy * node.vy + node.vz * node.vz)
        if speed > MAX_VELOCITY:
            scale = MAX_VELOCITY / speed
            node.vx *= scale
            node.vy *= scale
            node.vz *= scale
            speed = MAX_VELOCITY
        elif speed < 1e-4:
            node.vx = 0.0
            node.vy = 0.0
            node.vz = 0.0
            speed = 0.0
        node.x += node.vx
        node.y += node.vy
        node.z += node.vz
        if speed > max_move:
            max_move = speed

    return max_move


def step_force_layout(
    nodes: dict[int, GraphNode],
    edges: list[tuple[int, int]],
    temperature: float = 1.0,
    *,
    repel_strength: float = REPEL_STRENGTH,
    link_distance: float = LINK_DISTANCE,
    center_strength: float = CENTER_STRENGTH,
    mode_3d: bool = False,
    hierarchy_tiers: bool = False,
) -> float:
    """Perform one Velocity-Verlet simulation step and return max node displacement."""
    node_list = list(nodes.values())
    n = len(node_list)
    alpha = max(0.0, float(temperature))
    if n <= 1 or alpha <= 0.0:
        return 0.0

    if mode_3d:
        return _step_force_layout_3d(
            nodes,
            node_list,
            edges,
            alpha,
            repel_strength=repel_strength,
            link_distance=link_distance,
            center_strength=center_strength,
            hierarchy_tiers=hierarchy_tiers,
        )

    strength_alpha = repel_strength * alpha

    # 1. Many-body 2D 1/r repulsion (Barnes-Hut quadtree for n >= 32, softened exact for small graphs)
    if n >= 32:
        min_x = min(node.x for node in node_list)
        max_x = max(node.x for node in node_list)
        min_y = min(node.y for node in node_list)
        max_y = max(node.y for node in node_list)
        half = max(max_x - min_x, max_y - min_y, 20.0) * 0.5 + 10.0
        tree = _QuadNode((min_x + max_x) * 0.5, (min_y + max_y) * 0.5, half)
        for node in node_list:
            tree.insert(node)
        tree.finalize()
        for node in node_list:
            if not node.pinned:
                dvx, dvy = tree.compute_force(node, strength_alpha)
                node.vx += dvx
                node.vy += dvy
    else:
        for i in range(n):
            u = node_list[i]
            ux, uy = u.x, u.y
            for j in range(i + 1, n):
                v = node_list[j]
                dx = ux - v.x
                dy = uy - v.y
                dist_sq = dx * dx + dy * dy
                if dist_sq < 1e-4:
                    dx = ((i - j) % 5 + 1) * 0.35
                    dy = ((i + j) % 7 + 1) * 0.35
                    dist_sq = dx * dx + dy * dy
                scale = strength_alpha / (dist_sq + SOFTENING_SQ)
                fx = dx * scale
                fy = dy * scale
                if not u.pinned:
                    u.vx += fx
                    u.vy += fy
                if not v.pinned:
                    v.vx -= fx
                    v.vy -= fy

    # 2. Degree-weighted Hooke link springs (hubs fan out cleanly instead of tangling)
    for u_id, v_id in edges:
        u = nodes[u_id]
        v = nodes[v_id]
        dx = v.x - u.x
        dy = v.y - u.y
        dist = math.hypot(dx, dy)
        if dist < 1e-3:
            dx = 0.5
            dy = 0.25
            dist = math.hypot(dx, dy)
        du = max(1, u.degree)
        dv = max(1, v.degree)
        bias = du / (du + dv)
        strength = LINK_STRENGTH / max(1, min(du, dv))
        target_dist = link_distance + min(64.0, (du + dv) * 2.4)
        k = ((dist - target_dist) / dist) * alpha * strength
        if not v.pinned:
            v.vx -= dx * k * bias
            v.vy -= dy * k * bias
        if not u.pinned:
            u.vx += dx * k * (1.0 - bias)
            u.vy += dy * k * (1.0 - bias)

    # 3. Soft spatial-grid collision separation
    cell_size = 56.0
    grid: dict[tuple[int, int], list[GraphNode]] = {}
    for node in node_list:
        key = (int(math.floor(node.x / cell_size)), int(math.floor(node.y / cell_size)))
        grid.setdefault(key, []).append(node)

    collide_k = 0.38 * alpha
    for (gx, gy), bucket in grid.items():
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                neighbors = grid.get((gx + ox, gy + oy))
                if not neighbors:
                    continue
                for u in bucket:
                    for v in neighbors:
                        if u.id >= v.id:
                            continue
                        min_dist = u.radius + v.radius + COLLIDE_PADDING
                        dx = u.x - v.x
                        dy = u.y - v.y
                        dist_sq = dx * dx + dy * dy
                        if dist_sq >= min_dist * min_dist:
                            continue
                        if dist_sq < 1e-4:
                            dx = 0.5
                            dy = 0.3
                            dist_sq = dx * dx + dy * dy
                        dist = math.sqrt(dist_sq)
                        overlap = (min_dist - dist) / dist * collide_k
                        px = dx * overlap * 0.5
                        py = dy * overlap * 0.5
                        if not u.pinned:
                            u.vx += px
                            u.vy += py
                        if not v.pinned:
                            v.vx -= px
                            v.vy -= py

    # 4. Gentle center gravity (orphans float in an airy outer halo) + Velocity Decay
    orphan_center = center_strength * (ORPHAN_CENTER_STRENGTH / CENTER_STRENGTH)
    friction = 1.0 - VELOCITY_DECAY
    max_move = 0.0
    for node in node_list:
        if node.pinned:
            node.vx = 0.0
            node.vy = 0.0
            continue
        grav = (orphan_center if node.degree == 0 else center_strength) * alpha
        node.vx = (node.vx - node.x * grav) * friction
        node.vy = (node.vy - node.y * grav) * friction
        speed = math.hypot(node.vx, node.vy)
        if speed > MAX_VELOCITY:
            scale = MAX_VELOCITY / speed
            node.vx *= scale
            node.vy *= scale
            speed = MAX_VELOCITY
        elif speed < 1e-4:
            node.vx = 0.0
            node.vy = 0.0
            speed = 0.0
        node.x += node.vx
        node.y += node.vy
        if speed > max_move:
            max_move = speed

    return max_move


class KnowledgeGraphView(ctk.CTkFrame):
    """Interactive force-directed graph canvas with pan, zoom, node dragging, search, and cluster coloring."""

    def __init__(
        self,
        parent: tk.Misc,
        on_open_note: Callable[[int], None],
        on_close: Callable[[], None],
        on_refresh: Callable[[], None] | None = None,
        on_toggle_fullscreen: Callable[[], None] | None = None,
    ):
        super().__init__(parent, fg_color=Colors.bg, corner_radius=0)
        self.on_open_note = on_open_note
        self.on_close = on_close
        self.on_refresh = on_refresh
        self.on_toggle_fullscreen = on_toggle_fullscreen
        self._is_fullscreen: bool = False

        self.nodes: dict[int, GraphNode] = {}
        self.edges: list[tuple[int, int]] = []
        self._last_notes: list[Note] = []
        self._last_note_links: dict[int, set[str]] = {}
        self._last_folders: list[Any] = []
        self._root_folder_by_id: dict[int, int] = {}
        self._folder_names: dict[int, str] = {}
        self._folder_color_index: dict[int, int] = {}
        self.color_mode: str = "hierarchy"
        self.hierarchy_tiers_3d: bool = True
        self.active_note_id: int | None = None
        self.hover_node_id: int | None = None
        self.drag_node_id: int | None = None
        self._drag_moved: bool = False
        self._press_screen_xy: tuple[int, int] = (0, 0)
        self._drag_last_xy: tuple[int, int] = (0, 0)
        self._pan_last_xy: tuple[int, int] | None = None
        self._orbit_last_xy: tuple[int, int] | None = None
        self._drag_plane_depth: float = 0.0

        self.mode_3d: bool = False
        self.yaw: float = _DEFAULT_YAW_3D
        self.pitch: float = _DEFAULT_PITCH_3D
        self._target_yaw: float = _DEFAULT_YAW_3D
        self._target_pitch: float = _DEFAULT_PITCH_3D
        self._yaw_vel: float = 0.0
        self._pitch_vel: float = 0.0
        self._last_orbit_time: float = 0.0
        self._auto_spin_3d: bool = False
        self._syncing_3d_sliders: bool = False
        self._last_z_order: list[int] = []

        self.zoom: float = 1.0
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self._target_zoom: float = 1.0
        self._target_pan_x: float = 0.0
        self._target_pan_y: float = 0.0
        self._auto_fit_active: bool = True

        self.hide_orphans: bool = False
        self.local_graph_only: bool = False
        self.filter_query: str = ""

        # Tunable physics parameters (also exposed in the Forces popover)
        self._repel_strength: float = REPEL_STRENGTH
        self._link_distance: float = LINK_DISTANCE
        self._center_strength: float = CENTER_STRENGTH
        self._forces_visible: bool = False
        self._toolbar_wrapped: bool = False

        self._alpha: float = 0.0
        self._alpha_target: float = 0.0
        self._anim_job: str | None = None
        self._last_frame_time: float = 0.0
        self._last_drag_draw_time: float = 0.0
        self._ambient_time: float = 0.0
        self._hover_scale: dict[int, float] = {}
        self._chrono_order: list[int] = []
        self._note_dates: dict[int, str] = {}
        self._timelapse_active: bool = False
        self._timelapse_count: int = 0
        self._timelapse_job: str | None = None

        # Cached filtered subgraph & retained Canvas item pools
        self._sub_nodes: dict[int, GraphNode] = {}
        self._sub_edges: list[tuple[int, int]] = []
        self._subgraph_dirty: bool = True

        self._edge_items: dict[tuple[int, int], int] = {}
        self._halo_items: dict[int, int] = {}
        self._node_items: dict[int, int] = {}
        self._label_items: dict[int, int] = {}
        self._empty_text_id: int | None = None
        self._items_dirty: bool = True
        self._styles_dirty: bool = True

        self._edge_styles: dict[tuple[int, int], tuple[str, float, str]] = {}
        self._halo_styles: dict[int, tuple[int, str, float, str]] = {}
        self._node_styles: dict[int, tuple[int, str, str, str, bool, int, bool]] = {}
        self._label_styles: dict[int, tuple[str, str, tuple, str]] = {}
        self._visible_label_boxes: dict[int, tuple[float, float, float, float]] = {}

        # Anti-aliased supersampled sprite caches & active per-node PhotoImage refs
        self._node_sprite_cache: dict[tuple[int, str, str, bool, int, bool], ImageTk.PhotoImage] = {}
        self._halo_sprite_cache: dict[tuple[int, str, float], ImageTk.PhotoImage] = {}
        self._live_node_photos: dict[int, ImageTk.PhotoImage] = {}
        self._live_halo_photos: dict[int, ImageTk.PhotoImage] = {}

        self._build()

    def _build(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header toolbar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=(20, 12), pady=(6, 4))
        bar.grid_columnconfigure(1, weight=1)
        self._toolbar = bar

        title_wrap = ctk.CTkFrame(bar, fg_color="transparent")
        title_wrap.grid(row=0, column=0, sticky="w", pady=4)
        self._title_wrap = title_wrap
        ctk.CTkLabel(title_wrap, text="", image=icon_image("graph", 17, "primary"), width=22).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkLabel(title_wrap, text="Knowledge Graph", font=Fonts.body_bold, text_color=Colors.text).pack(
            side="left"
        )
        self.stats_label = ctk.CTkLabel(
            title_wrap, text="", font=Fonts.small, text_color=Colors.text_faint
        )
        self.stats_label.pack(side="left", padx=(10, 0))

        controls = ctk.CTkFrame(bar, fg_color="transparent")
        controls.grid(row=0, column=1, sticky="e", pady=2)
        self._controls = controls

        self.filter_entry = text_entry(controls, "Filter nodes…", width=132, height=28)
        self.filter_entry.pack(side="left", padx=(0, 6))
        self.filter_entry.bind("<KeyRelease>", self._on_filter_change)
        self.filter_entry.bind("<Escape>", lambda _e: (self.filter_entry.delete(0, "end"), self._on_filter_change()))

        self.local_btn = secondary_button(
            controls, "Local graph", self.toggle_local_graph, width=84, height=28
        )
        self.local_btn.pack(side="left", padx=(0, 5))

        self.orphans_btn = secondary_button(
            controls, "Hide orphans", self.toggle_orphans, width=90, height=28
        )
        self.orphans_btn.pack(side="left", padx=(0, 5))

        self.refresh_button = secondary_button(
            controls,
            "Refresh",
            self.refresh_graph,
            image=icon_image("refresh", 14),
            compound="left",
            width=76,
            height=28,
        )
        self.refresh_button.pack(side="left", padx=(0, 5))

        self.timelapse_btn = secondary_button(
            controls,
            "Timelapse",
            self.toggle_timelapse,
            image=icon_image("history", 14),
            compound="left",
            width=92,
            height=28,
        )
        self.timelapse_btn.pack(side="left", padx=(0, 5))

        self.mode_3d_btn = secondary_button(
            controls, "3D", self.toggle_3d_mode, width=42, height=28
        )
        self.mode_3d_btn.pack(side="left", padx=(0, 5))
        Tooltip(self.mode_3d_btn, "Switch 2D / 3D graph (drag to orbit, right-drag or Shift+drag to pan)")

        secondary_button(controls, "Reset view", self.reset_camera, width=78, height=28).pack(
            side="left", padx=(0, 5)
        )
        self.forces_btn = secondary_button(
            controls, "Forces", self.toggle_forces_panel, width=60, height=28
        )
        self.forces_btn.pack(side="left")

        self.fullscreen_button = icon_button(
            bar,
            "maximize",
            self._on_fullscreen_click,
            "Fullscreen graph  (F11)",
            size=28,
            icon_size=15,
        )
        self.fullscreen_button.grid(row=0, column=2, sticky="e", padx=(6, 0), pady=2)
        if self.on_toggle_fullscreen is None:
            self.fullscreen_button.grid_remove()

        self._close_button = icon_button(
            bar, "close", self.on_close, "Close graph  (Ctrl+G)", size=28, icon_size=15
        )
        self._close_button.grid(row=0, column=3, sticky="e", padx=(4, 0), pady=2)

        # Interactive Canvas
        self.canvas = tk.Canvas(
            self,
            bg=resolve(Colors.bg),
            bd=0,
            highlightthickness=0,
            cursor="fleur",
        )
        self.canvas.grid(row=1, column=0, sticky="nsew")

        self.bind("<Configure>", lambda _e: self._update_toolbar_layout(), add="+")
        self.canvas.bind("<Configure>", lambda _e: self._on_configure())
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", self._on_pan_press)
        self.canvas.bind("<B3-Motion>", self._on_pan_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_pan_release)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Shift-MouseWheel>", self._on_shift_mousewheel)
        self.canvas.bind("<Alt-MouseWheel>", self._on_alt_mousewheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.12))
        self.canvas.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 1 / 1.12))
        self.canvas.bind("<Left>", lambda _e: self._on_orbit_key(-0.18, 0.0))
        self.canvas.bind("<Right>", lambda _e: self._on_orbit_key(0.18, 0.0))
        self.canvas.bind("<Up>", lambda _e: self._on_orbit_key(0.0, -0.14))
        self.canvas.bind("<Down>", lambda _e: self._on_orbit_key(0.0, 0.14))
        self.canvas.bind("<space>", self._on_space_key)

        self._build_forces_panel()
        self._build_legend()
        self._build_3d_nav_dock()

    def _build_3d_nav_dock(self) -> None:
        """Compact bottom-right 3D orbit controls (scroll/drag sliders and auto-spin)."""
        dock = ctk.CTkFrame(
            self,
            width=206,
            fg_color=Colors.card,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius,
        )
        self.nav_3d_frame = dock

        header = ctk.CTkFrame(dock, fg_color="transparent")
        header.pack(fill="x", padx=8, pady=(7, 4))
        ctk.CTkLabel(header, text="3D Orbit", font=Fonts.small_bold, text_color=Colors.text).pack(
            side="left"
        )
        self.spin_3d_btn = secondary_button(
            header, "Spin", self.toggle_auto_spin_3d, width=48, height=22
        )
        self.spin_3d_btn.configure(font=Fonts.small)
        self.spin_3d_btn.pack(side="right")
        Tooltip(self.spin_3d_btn, "Gentle auto-orbit (Space)")

        def make_angle_row(label: str, from_: float, to: float, on_val: Callable[[float], None], on_wheel):
            row = ctk.CTkFrame(dock, fg_color="transparent")
            row.pack(fill="x", padx=8, pady=(1, 3))
            lbl = ctk.CTkLabel(row, text=label, font=Fonts.small, text_color=Colors.text_faint, width=38, anchor="w")
            lbl.pack(side="left")
            slider = ctk.CTkSlider(
                row,
                from_=from_,
                to=to,
                width=138,
                height=14,
                fg_color=Colors.border,
                progress_color=Colors.primary,
                button_color=Colors.primary,
                button_hover_color=Colors.primary_hover,
                command=on_val,
            )
            slider.pack(side="right", fill="x", expand=True)
            for target in (row, lbl, slider):
                target.bind("<MouseWheel>", on_wheel)
            return slider

        self._yaw_slider = make_angle_row(
            "Rotate",
            -180.0,
            180.0,
            self._on_yaw_slider,
            lambda e: self._on_slider_wheel(e, axis="yaw"),
        )
        self._pitch_slider = make_angle_row(
            "Tilt",
            -82.0,
            82.0,
            self._on_pitch_slider,
            lambda e: self._on_slider_wheel(e, axis="pitch"),
        )
        Tooltip(self._yaw_slider, "Drag or scroll here (or Shift+Scroll anywhere) to rotate 3D graph")
        Tooltip(self._pitch_slider, "Drag or scroll here (or Alt+Scroll anywhere) to tilt 3D graph")
        self._sync_3d_nav_sliders()

    def _build_legend(self) -> None:
        self.legend_frame = ctk.CTkFrame(
            self,
            fg_color=Colors.card,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius,
        )
        hdr = ctk.CTkFrame(self.legend_frame, fg_color="transparent")
        hdr.pack(fill="x", padx=10, pady=(7, 3))
        self.legend_mode_btn = ctk.CTkButton(
            hdr,
            text="Hierarchy ▾",
            command=self.cycle_color_mode,
            height=20,
            width=70,
            corner_radius=Metrics.radius,
            font=Fonts.small_bold,
            fg_color="transparent",
            hover_color=Colors.hover,
            text_color=Colors.text,
            anchor="w",
        )
        self.legend_mode_btn.pack(side="left")
        Tooltip(self.legend_mode_btn, "Click to switch node coloring: Hierarchy / Folder / Topics")
        self._legend_rows = ctk.CTkFrame(self.legend_frame, fg_color="transparent")
        self._legend_rows.pack(fill="x", padx=10, pady=(0, 7))

    def _build_forces_panel(self) -> None:
        panel = ctk.CTkFrame(
            self,
            width=244,
            fg_color=Colors.card,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius_lg,
        )
        self.forces_panel = panel

        header = ctk.CTkFrame(panel, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(header, text="Display & Forces", font=Fonts.small_bold, text_color=Colors.text).pack(
            side="left"
        )
        secondary_button(
            header, "Defaults", self.reset_force_defaults, width=64, height=22
        ).pack(side="right")

        ctk.CTkLabel(panel, text="Color by", font=Fonts.small, text_color=Colors.text_sub).pack(
            anchor="w", padx=12, pady=(2, 3)
        )
        self.color_mode_seg = ctk.CTkSegmentedButton(
            panel,
            values=["Hierarchy", "Folder", "Topics"],
            command=self._on_color_mode_select,
            height=26,
            font=Fonts.small,
            fg_color=Colors.input_bg,
            selected_color=Colors.primary,
            selected_hover_color=Colors.primary_hover,
            unselected_color=Colors.input_bg,
            unselected_hover_color=Colors.hover,
            text_color=Colors.text,
        )
        self.color_mode_seg.set(_COLOR_MODE_LABELS[self.color_mode])
        self.color_mode_seg.pack(fill="x", padx=12, pady=(0, 6))

        self._tiers_3d_var = tk.BooleanVar(value=self.hierarchy_tiers_3d)
        self.tiers_3d_check = ctk.CTkCheckBox(
            panel,
            text="3D hierarchy layers",
            variable=self._tiers_3d_var,
            command=self.toggle_3d_hierarchy_tiers,
            font=Fonts.small,
            text_color=Colors.text_sub,
            checkbox_width=15,
            checkbox_height=15,
            border_width=1,
            fg_color=Colors.primary,
            hover_color=Colors.primary_hover,
            border_color=Colors.border,
        )
        self.tiers_3d_check.pack(anchor="w", padx=12, pady=(0, 6))

        ctk.CTkFrame(panel, height=1, fg_color=Colors.border).pack(fill="x", padx=12, pady=(2, 4))

        def make_slider_row(
            title: str,
            from_: float,
            to: float,
            initial: float,
            fmt: str,
            on_change: Callable[[float], None],
        ) -> tuple[ctk.CTkSlider, ctk.CTkLabel]:
            row = ctk.CTkFrame(panel, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=(4, 0))
            ctk.CTkLabel(row, text=title, font=Fonts.small, text_color=Colors.text_sub).pack(side="left")
            val_lbl = ctk.CTkLabel(
                row, text=fmt.format(initial), font=Fonts.small_bold, text_color=Colors.text
            )
            val_lbl.pack(side="right")
            slider = ctk.CTkSlider(
                panel,
                from_=from_,
                to=to,
                height=16,
                fg_color=Colors.border,
                progress_color=Colors.primary,
                button_color=Colors.primary,
                button_hover_color=Colors.primary_hover,
                command=lambda v: (val_lbl.configure(text=fmt.format(v)), on_change(float(v))),
            )
            slider.set(initial)
            slider.pack(fill="x", padx=10, pady=(2, 4))
            return slider, val_lbl

        self._repel_slider, self._repel_val_lbl = make_slider_row(
            "Repel force", 80.0, 520.0, self._repel_strength, "{:.0f}", self._on_repel_change
        )
        self._link_slider, self._link_val_lbl = make_slider_row(
            "Link distance", 60.0, 220.0, self._link_distance, "{:.0f}", self._on_link_dist_change
        )
        self._center_slider, self._center_val_lbl = make_slider_row(
            "Center pull", 0.015, 0.14, self._center_strength, "{:.3f}", self._on_center_change
        )

        actions = ctk.CTkFrame(panel, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(6, 10))
        secondary_button(actions, "Re-bloom", self.rebloom_graph, height=26).pack(fill="x")

    # -------------------------------------------------------------- anti-aliased sprite cache
    def _prune_sprite_caches(self) -> None:
        if len(self._node_sprite_cache) > _SPRITE_CACHE_LIMIT:
            live = set(self._live_node_photos.values())
            for key in list(self._node_sprite_cache):
                if len(self._node_sprite_cache) <= _SPRITE_CACHE_LIMIT:
                    break
                if self._node_sprite_cache[key] not in live:
                    self._node_sprite_cache.pop(key, None)
        if len(self._halo_sprite_cache) > _SPRITE_CACHE_LIMIT:
            live = set(self._live_halo_photos.values())
            for key in list(self._halo_sprite_cache):
                if len(self._halo_sprite_cache) <= _SPRITE_CACHE_LIMIT:
                    break
                if self._halo_sprite_cache[key] not in live:
                    self._halo_sprite_cache.pop(key, None)

    def _get_node_sprite(
        self,
        radius_px: int,
        fill_hex: str,
        outline_hex: str,
        *,
        shaded_3d: bool = False,
        depth_bucket: int = 5,
        is_dark: bool = True,
    ) -> ImageTk.PhotoImage:
        r = max(4, min(64, int(round(radius_px))))
        bucket = max(0, min(5, int(depth_bucket))) if shaded_3d else 5
        key = (r, fill_hex, outline_hex, shaded_3d, bucket, bool(is_dark))
        cached = self._node_sprite_cache.get(key)
        if cached is not None:
            return cached

        s = _SPRITE_SUPERSAMPLE
        if not shaded_3d:
            pad = 2
            size = (r + pad) * 2
            hi_size = size * s
            cx = cy = hi_size / 2.0
            hi_r = float(r * s)
            inner_r = max(2.0, hi_r - 4.0)

            img = Image.new("RGBA", (hi_size, hi_size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.ellipse((cx - hi_r, cy - hi_r, cx + hi_r, cy + hi_r), fill=outline_hex)
            draw.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), fill=fill_hex)
            img = img.resize((size, size), Image.Resampling.LANCZOS)
        else:
            # Symmetric padding keeps sphere center aligned with canvas anchor="center"
            pad = max(7, int(round(r * 0.58)))
            size = (r + pad) * 2
            center = size / 2.0

            # 1. Soft offset drop shadow (light source upper-left-front -> shadow down-right)
            shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            s_draw = ImageDraw.Draw(shadow)
            off_x = max(1.5, r * 0.24)
            off_y = max(2.2, r * 0.34)
            sh_r = r * (0.92 + 0.02 * bucket)
            if is_dark:
                sh_alpha = int(48 + bucket * 16)
                sh_rgba = (3, 5, 10, sh_alpha)
            else:
                sh_alpha = int(26 + bucket * 12)
                sh_rgba = (15, 23, 42, sh_alpha)
            s_draw.ellipse(
                (center + off_x - sh_r, center + off_y - sh_r, center + off_x + sh_r, center + off_y + sh_r),
                fill=sh_rgba,
            )
            shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(1.5, r * 0.22)))

            # 2. 4x supersampled lit 3D sphere (matte-ceramic shading + upper-left specular)
            hi_size = size * s
            hcx = hcy = hi_size / 2.0
            hi_r = float(r * s)
            sphere_hi = Image.new("RGBA", (hi_size, hi_size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(sphere_hi)

            deep_shade = "#06080E" if is_dark else "#1A2233"
            mid_shade = "#0C101C" if is_dark else "#243044"
            rim_bounce = blend_hex(fill_hex, "#FFFFFF", 0.16) if is_dark else blend_hex(fill_hex, deep_shade, 0.32)
            layers = (
                (1.00, 0.00, 0.00, rim_bounce),
                (0.96, -0.02, -0.02, blend_hex(fill_hex, deep_shade, 0.42)),
                (0.88, -0.06, -0.07, blend_hex(fill_hex, deep_shade, 0.24)),
                (0.78, -0.11, -0.12, blend_hex(fill_hex, mid_shade, 0.10)),
                (0.66, -0.17, -0.19, fill_hex),
                (0.48, -0.24, -0.26, blend_hex(fill_hex, "#FFFFFF", 0.24 if is_dark else 0.28)),
                (0.29, -0.30, -0.32, blend_hex(fill_hex, "#FFFFFF", 0.46 if is_dark else 0.52)),
                (0.14, -0.34, -0.36, blend_hex(fill_hex, "#FFFFFF", 0.72)),
            )
            for rad_frac, dx_frac, dy_frac, col in layers:
                lr = max(1.0, hi_r * rad_frac)
                lx = hcx + hi_r * dx_frac
                ly = hcy + hi_r * dy_frac
                draw.ellipse((lx - lr, ly - lr, lx + lr, ly + lr), fill=col)

            sphere = sphere_hi.resize((size, size), Image.Resampling.LANCZOS)
            img = Image.alpha_composite(shadow, sphere)

            # 3. Subtle optical depth-of-field softening on far-hemisphere spheres
            if bucket == 0:
                img = img.filter(ImageFilter.GaussianBlur(radius=0.85))
            elif bucket == 1:
                img = img.filter(ImageFilter.GaussianBlur(radius=0.38))

        photo = ImageTk.PhotoImage(img, master=self.canvas)
        self._node_sprite_cache[key] = photo
        self._prune_sprite_caches()
        return photo

    def _get_halo_sprite(
        self,
        radius_px: int,
        ring_hex: str,
        stroke_px: float,
    ) -> ImageTk.PhotoImage:
        r = max(8, min(76, int(round(radius_px))))
        stroke_key = round(stroke_px * 2.0) / 2.0
        key = (r, ring_hex, stroke_key)
        cached = self._halo_sprite_cache.get(key)
        if cached is not None:
            return cached

        pad = 3
        size = (r + pad) * 2
        s = _SPRITE_SUPERSAMPLE
        hi_size = size * s
        cx = cy = hi_size / 2.0
        hi_r = float(r * s)
        hi_w = max(4, int(round(stroke_key * s)))

        img = Image.new("RGBA", (hi_size, hi_size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((cx - hi_r, cy - hi_r, cx + hi_r, cy + hi_r), outline=ring_hex, width=hi_w)
        img = img.resize((size, size), Image.Resampling.LANCZOS)

        photo = ImageTk.PhotoImage(img, master=self.canvas)
        self._halo_sprite_cache[key] = photo
        self._prune_sprite_caches()
        return photo

    def destroy(self) -> None:
        self.stop()
        self._live_node_photos.clear()
        self._live_halo_photos.clear()
        self._node_sprite_cache.clear()
        self._halo_sprite_cache.clear()
        super().destroy()

    # -------------------------------------------------------------- color modes & legend
    def _on_color_mode_select(self, label: str) -> None:
        mode = label.strip().lower()
        if mode in _COLOR_MODES:
            self.set_color_mode(mode)

    def cycle_color_mode(self) -> None:
        idx = _COLOR_MODES.index(self.color_mode) if self.color_mode in _COLOR_MODES else 0
        self.set_color_mode(_COLOR_MODES[(idx + 1) % len(_COLOR_MODES)])

    def set_color_mode(self, mode: str) -> None:
        normalized = mode.strip().lower()
        if normalized not in _COLOR_MODES:
            return
        self.color_mode = normalized
        label = _COLOR_MODE_LABELS[normalized]
        if self.color_mode_seg.get() != label:
            self.color_mode_seg.set(label)
        self._styles_dirty = True
        self._rebuild_legend()
        self._update_positions(force_styles=True)

    def toggle_3d_hierarchy_tiers(self) -> None:
        self.hierarchy_tiers_3d = bool(self._tiers_3d_var.get())
        if self.mode_3d and len(self.nodes) > 1:
            self._reheat_for_live_edit()

    def _rebuild_folder_groups(self, folders: Sequence[Any] | None) -> None:
        self._root_folder_by_id.clear()
        self._folder_names = {0: "Root"}
        by_id: dict[int, Any] = {}
        for folder in folders or ():
            by_id[folder.id] = folder
            self._folder_names[folder.id] = folder.name or f"Folder {folder.id}"
        for fid in by_id:
            curr = fid
            seen: set[int] = set()
            while curr in by_id and by_id[curr].parent_id in by_id and by_id[curr].parent_id not in seen:
                seen.add(curr)
                curr = by_id[curr].parent_id
            self._root_folder_by_id[fid] = curr
        counts: dict[int, int] = {}
        for node in self.nodes.values():
            root_fid = self._root_folder_by_id.get(node.folder_id, node.folder_id)
            if root_fid != 0:
                counts[root_fid] = counts.get(root_fid, 0) + 1
        ordered_folders = sorted(counts, key=lambda fid: (-counts[fid], self._folder_names.get(fid, "").casefold(), fid))
        self._folder_color_index = {fid: idx for idx, fid in enumerate(ordered_folders)}

    def _legend_entries(self, is_dark: bool) -> list[tuple[str, str]]:
        sub_nodes, _ = self._visible_subgraph()
        if not sub_nodes:
            return []
        palette = graph_cluster_palette(is_dark)
        faint = resolve(Colors.text_faint)
        entries: list[tuple[str, str]] = []

        if self.color_mode == "hierarchy":
            present_tiers = {n.tier for n in sub_nodes.values()}
            for tier_idx, name in enumerate(_TIER_NAMES):
                if tier_idx not in present_tiers:
                    continue
                col = faint if tier_idx >= len(_TIER_PALETTE_INDICES) else palette[_TIER_PALETTE_INDICES[tier_idx] % len(palette)]
                entries.append((col, name))
            return entries

        if self.color_mode == "folder":
            counts: dict[int, int] = {}
            for node in sub_nodes.values():
                rf = self._root_folder_by_id.get(node.folder_id, node.folder_id)
                counts[rf] = counts.get(rf, 0) + 1
            named = [fid for fid in counts if fid != 0]
            named.sort(key=lambda fid: (-counts[fid], self._folder_names.get(fid, "").casefold(), fid))
            for fid in named[:6]:
                idx = self._folder_color_index.get(fid, 0)
                label = self._folder_names.get(fid, f"Folder {fid}")
                if len(label) > 18:
                    label = label[:17] + "…"
                entries.append((palette[idx % len(palette)], label))
            if 0 in counts:
                root_col = faint if named else palette[0]
                entries.append((root_col, "Root"))
            if len(named) > 6:
                entries.append((faint, f"+{len(named) - 6} more"))
            return entries

        # Topics (communities) named after each community's highest-degree note
        by_comm: dict[int, list[GraphNode]] = {}
        has_orphans = False
        for node in sub_nodes.values():
            if node.community < 0:
                has_orphans = True
            else:
                by_comm.setdefault(node.community, []).append(node)
        ordered = sorted(by_comm, key=lambda cid: (-len(by_comm[cid]), cid))
        for cid in ordered[:6]:
            leader = max(by_comm[cid], key=lambda n: (n.degree, -n.id))
            label = leader.title if len(leader.title) <= 18 else (leader.title[:17] + "…")
            entries.append((palette[cid % len(palette)], label))
        if has_orphans:
            entries.append((faint, "Orphan"))
        if len(ordered) > 6:
            entries.append((faint, f"+{len(ordered) - 6} more"))
        return entries

    def _sync_3d_nav_visibility(self) -> None:
        if not hasattr(self, "nav_3d_frame"):
            return
        sub_nodes, _ = self._visible_subgraph()
        if self.mode_3d and sub_nodes:
            self._sync_3d_nav_sliders()
            self.nav_3d_frame.place(relx=1.0, rely=1.0, x=-14, y=-14, anchor="se")
            self.nav_3d_frame.lift()
        else:
            self.nav_3d_frame.place_forget()

    def _sync_3d_nav_sliders(self) -> None:
        if not hasattr(self, "_yaw_slider"):
            return
        self._syncing_3d_sliders = True
        try:
            yaw_deg = ((math.degrees(self.yaw) + 180.0) % 360.0) - 180.0
            pitch_deg = max(-82.0, min(82.0, math.degrees(self.pitch)))
            self._yaw_slider.set(yaw_deg)
            self._pitch_slider.set(pitch_deg)
        finally:
            self._syncing_3d_sliders = False

    def _on_yaw_slider(self, value: float) -> None:
        if self._syncing_3d_sliders or not self.mode_3d:
            return
        self._auto_fit_active = False
        self._yaw_vel = 0.0
        self.yaw = self._target_yaw = math.radians(float(value))
        self._update_positions()

    def _on_pitch_slider(self, value: float) -> None:
        if self._syncing_3d_sliders or not self.mode_3d:
            return
        self._auto_fit_active = False
        self._pitch_vel = 0.0
        self.pitch = self._target_pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, math.radians(float(value))))
        self._update_positions()

    def _on_slider_wheel(self, event, *, axis: str) -> str:
        if not self.mode_3d:
            return "break"
        step = (getattr(event, "delta", 0) or 0) / 120.0
        if axis == "yaw":
            self.orbit_by(step * 0.24, 0.0)
        else:
            self.orbit_by(0.0, -step * 0.16)
        return "break"

    def set_3d_view(self, yaw: float, pitch: float) -> None:
        """Smoothly ease the 3D camera to a preset (yaw, pitch) orientation."""
        if not self.mode_3d:
            return
        self._yaw_vel = 0.0
        self._pitch_vel = 0.0
        self._target_yaw = float(yaw)
        self._target_pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, float(pitch)))
        if not self.winfo_ismapped():
            self.yaw = self._target_yaw
            self.pitch = self._target_pitch
            self._sync_3d_nav_sliders()
            self._update_positions(force_styles=True)
        else:
            self._ensure_anim_running()

    def orbit_by(self, dyaw: float, dpitch: float) -> None:
        """Smoothly nudge the 3D camera orientation (used by scroll wheel and arrow keys)."""
        if not self.mode_3d:
            return
        self._auto_fit_active = False
        self._target_yaw += dyaw
        self._target_pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self._target_pitch + dpitch))
        if not self.winfo_ismapped():
            self.yaw = self._target_yaw
            self.pitch = self._target_pitch
            self._sync_3d_nav_sliders()
            self._update_positions(force_styles=True)
        else:
            self._ensure_anim_running()

    def toggle_auto_spin_3d(self) -> None:
        self._auto_spin_3d = not self._auto_spin_3d
        self._update_toggle_buttons()
        if self._auto_spin_3d and self.mode_3d:
            self._ensure_anim_running()

    def _on_orbit_key(self, dyaw: float, dpitch: float):
        if not self.mode_3d:
            return None
        self.orbit_by(dyaw, dpitch)
        return "break"

    def _on_space_key(self, _event=None):
        if not self.mode_3d:
            return None
        self.toggle_auto_spin_3d()
        return "break"

    def _rebuild_legend(self) -> None:
        if not hasattr(self, "legend_frame"):
            return
        is_dark = ctk.get_appearance_mode() == "Dark"
        entries = self._legend_entries(is_dark)
        if not entries:
            self.legend_frame.place_forget()
            return
        self.legend_mode_btn.configure(text=f"{_COLOR_MODE_LABELS.get(self.color_mode, 'Hierarchy')} ▾")
        for child in list(self._legend_rows.winfo_children()):
            child.destroy()
        for dot_color, label in entries:
            row = ctk.CTkFrame(self._legend_rows, fg_color="transparent")
            row.pack(fill="x", pady=1)
            dot = ctk.CTkFrame(row, width=8, height=8, corner_radius=4, fg_color=dot_color)
            dot.pack(side="left", padx=(0, 7), pady=2)
            dot.pack_propagate(False)
            ctk.CTkLabel(
                row, text=label, font=Fonts.small, text_color=Colors.text_sub, anchor="w"
            ).pack(side="left")
        self.legend_frame.place(relx=0.0, rely=1.0, x=14, y=-14, anchor="sw")
        self.legend_frame.lift()

    # -------------------------------------------------------------- forces popover
    def toggle_forces_panel(self) -> None:
        self.set_forces_panel_visible(not self._forces_visible)

    def set_forces_panel_visible(self, visible: bool) -> None:
        self._forces_visible = bool(visible)
        if self._forces_visible:
            top_y = self._toolbar.winfo_height() + 8 if self._toolbar.winfo_height() > 10 else 52
            self.forces_panel.place(relx=1.0, x=-14, y=top_y, anchor="ne")
            self.forces_panel.lift()
        else:
            self.forces_panel.place_forget()
        self._update_toggle_buttons()

    def _on_repel_change(self, value: float) -> None:
        self._repel_strength = value
        self._reheat_for_live_edit()

    def _on_link_dist_change(self, value: float) -> None:
        self._link_distance = value
        self._reheat_for_live_edit()

    def _on_center_change(self, value: float) -> None:
        self._center_strength = value
        self._reheat_for_live_edit()

    def _reheat_for_live_edit(self) -> None:
        self._alpha = max(self._alpha, 0.55)
        self._ensure_anim_running()

    def reset_force_defaults(self) -> None:
        self._repel_strength = REPEL_STRENGTH
        self._link_distance = LINK_DISTANCE
        self._center_strength = CENTER_STRENGTH
        self._repel_slider.set(REPEL_STRENGTH)
        self._repel_val_lbl.configure(text=f"{REPEL_STRENGTH:.0f}")
        self._link_slider.set(LINK_DISTANCE)
        self._link_val_lbl.configure(text=f"{LINK_DISTANCE:.0f}")
        self._center_slider.set(CENTER_STRENGTH)
        self._center_val_lbl.configure(text=f"{CENTER_STRENGTH:.3f}")
        self._auto_fit_active = True
        self._reheat_for_live_edit()

    def rebloom_graph(self) -> None:
        """Gently scatter node velocities and replay the organic unfurl animation."""
        for idx, node in enumerate(self.nodes.values()):
            if node.pinned:
                continue
            angle = math.atan2(node.y, node.x) if (node.x or node.y) else (idx * 2.39996)
            node.vx += math.cos(angle) * 6.0
            node.vy += math.sin(angle) * 6.0
            if self.mode_3d:
                node.vz += math.cos(idx * 1.6180339887) * 6.0
        self._auto_fit_active = True
        self._alpha = 0.85
        self._alpha_target = 0.0
        self._ensure_anim_running()

    def refresh_graph(self) -> None:
        """Reload graph data and reset all nodes to an equally spaced constellation layout."""
        self.hover_node_id = None
        self.drag_node_id = None
        self._auto_fit_active = True
        if self.on_refresh is not None:
            self.on_refresh()
        elif self._last_notes:
            self.set_graph_data(
                self._last_notes,
                self._last_note_links,
                self.active_note_id,
                preserve_positions=False,
                folders=self._last_folders,
            )

    # -------------------------------------------------------------- camera fit & ambient motion
    def _compute_fit_camera(self, padding: float = 68.0) -> tuple[float, float, float]:
        sub_nodes, _ = self._visible_subgraph()
        if not sub_nodes:
            return 1.0, 0.0, 0.0
        w = max(self.canvas.winfo_width(), 400)
        h = max(self.canvas.winfo_height(), 300)
        if self.mode_3d:
            cos_y, sin_y = math.cos(self.yaw), math.sin(self.yaw)
            cos_p, sin_p = math.cos(self.pitch), math.sin(self.pitch)
            pts = [
                self._project_point_3d(n.x, n.y, n.z, 0.0, 0.0, 1.0, cos_y, sin_y, cos_p, sin_p)
                for n in sub_nodes.values()
            ]
            min_x = min(p[0] - n.radius * p[2] - 18.0 for p, n in zip(pts, sub_nodes.values()))
            max_x = max(p[0] + n.radius * p[2] + 18.0 for p, n in zip(pts, sub_nodes.values()))
            min_y = min(p[1] - n.radius * p[2] - 18.0 for p, n in zip(pts, sub_nodes.values()))
            max_y = max(p[1] + n.radius * p[2] + 24.0 for p, n in zip(pts, sub_nodes.values()))
        else:
            min_x = min(n.x - n.radius - 18.0 for n in sub_nodes.values())
            max_x = max(n.x + n.radius + 18.0 for n in sub_nodes.values())
            min_y = min(n.y - n.radius - 18.0 for n in sub_nodes.values())
            max_y = max(n.y + n.radius + 24.0 for n in sub_nodes.values())
        span_x = max(140.0, max_x - min_x)
        span_y = max(140.0, max_y - min_y)
        avail_w = max(160.0, w - padding * 2.0)
        avail_h = max(120.0, h - padding * 2.0)
        fit_zoom = max(0.32, min(1.35, min(avail_w / span_x, avail_h / span_y) * 0.90))
        mid_x = (min_x + max_x) * 0.5
        mid_y = (min_y + max_y) * 0.5
        return fit_zoom, -mid_x * fit_zoom, -mid_y * fit_zoom

    def _ambient_offset(self, node: GraphNode) -> tuple[float, float]:
        if (
            self._ambient_time <= 0.0
            or not self.winfo_ismapped()
            or node.id == self.hover_node_id
            or node.id == self.drag_node_id
            or node.pinned
        ):
            return 0.0, 0.0
        amp = min(1.0, self._ambient_time * 0.6) * 2.0
        phase = (node.id * 1.6180339887) % (2.0 * math.pi)
        freq_x = 0.45 + (node.id % 7) * 0.04
        freq_y = 0.52 + (node.id % 5) * 0.045
        return (
            math.sin(self._ambient_time * freq_x + phase) * amp,
            math.cos(self._ambient_time * freq_y + phase * 1.3) * amp,
        )

    def _ambient_offset_3d(self, node: GraphNode) -> tuple[float, float, float]:
        ax, ay = self._ambient_offset(node)
        if ax == 0.0 and ay == 0.0:
            return 0.0, 0.0, 0.0
        amp = min(1.0, self._ambient_time * 0.6) * 2.0
        phase = (node.id * 1.6180339887) % (2.0 * math.pi)
        freq_z = 0.41 + (node.id % 6) * 0.04
        return ax, ay, math.sin(self._ambient_time * freq_z + phase * 0.7) * amp

    # -------------------------------------------------------------- data & simulation
    def set_graph_data(
        self,
        notes: list[Note],
        note_links: dict[int, set[str]],
        active_note_id: int | None = None,
        preserve_positions: bool = True,
        folders: Sequence[Any] | None = None,
    ) -> None:
        old_positions = (
            {nid: (node.x, node.y, node.z, node.vx, node.vy, node.vz) for nid, node in self.nodes.items()}
            if preserve_positions
            else {}
        )
        self._last_notes = list(notes)
        self._last_note_links = {nid: set(targets) for nid, targets in note_links.items()}
        if folders is not None:
            self._last_folders = list(folders)
        self._cancel_timelapse_job()
        self._timelapse_active = False
        self._timelapse_count = 0
        ordered_notes = sorted(
            notes,
            key=lambda n: (n.created_at or n.updated_at or "", n.id),
        )
        self._chrono_order = [n.id for n in ordered_notes]
        self._note_dates = {
            n.id: (n.created_at or n.updated_at or "")[:10] for n in ordered_notes
        }
        self.active_note_id = active_note_id
        self.hover_node_id = None
        self.drag_node_id = None
        self.nodes, self.edges = build_knowledge_graph(notes, note_links)
        self._rebuild_folder_groups(self._last_folders)
        for nid, node in self.nodes.items():
            if nid in old_positions:
                node.x, node.y, node.z, node.vx, node.vy, node.vz = old_positions[nid]

        # Light 25-tick untangle so clusters separate without freezing the opening bloom animation
        alpha = 1.0
        deadline = time.perf_counter() + 0.025
        for _ in range(25):
            alpha += (0.0 - alpha) * ALPHA_DECAY
            moved = step_force_layout(
                self.nodes,
                self.edges,
                alpha,
                repel_strength=self._repel_strength,
                link_distance=self._link_distance,
                center_strength=self._center_strength,
                mode_3d=self.mode_3d,
                hierarchy_tiers=(self.mode_3d and self.hierarchy_tiers_3d),
            )
            if moved < 0.08 or time.perf_counter() >= deadline:
                break

        self._alpha = 0.78 if len(self.nodes) > 1 else 0.0
        self._alpha_target = 0.0
        self._auto_fit_active = True
        self._ambient_time = 0.0
        self._hover_scale.clear()
        self._invalidate_subgraph()
        self._update_stats()
        self._update_toggle_buttons()
        self._update_toolbar_layout()
        self._rebuild_legend()
        self._sync_3d_nav_visibility()
        self._sync_canvas_items()

        fz, fpx, fpy = self._compute_fit_camera()
        if not self.winfo_ismapped():
            self.zoom = self._target_zoom = fz
            self.pan_x = self._target_pan_x = fpx
            self.pan_y = self._target_pan_y = fpy
        else:
            self.zoom = max(0.32, min(1.35, fz * 1.08))
            self.pan_x = fpx
            self.pan_y = fpy
            self._target_zoom, self._target_pan_x, self._target_pan_y = fz, fpx, fpy

        self._update_positions(force_styles=True)
        self._ensure_anim_running()

    def stop(self) -> None:
        self._cancel_timelapse_job()
        if self._timelapse_active:
            self._timelapse_active = False
            self._timelapse_count = len(self._chrono_order)
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None

    def _cancel_timelapse_job(self) -> None:
        if self._timelapse_job is not None:
            try:
                self.after_cancel(self._timelapse_job)
            except tk.TclError:
                pass
            self._timelapse_job = None

    def toggle_timelapse(self) -> None:
        """Play or stop a chronological time-lapse revealing notes in creation order."""
        if self._timelapse_active:
            self.stop_timelapse()
        else:
            self.start_timelapse()

    def start_timelapse(self) -> bool:
        if not self._chrono_order:
            return False
        self._cancel_timelapse_job()
        self._timelapse_active = True
        self._timelapse_count = 0
        self._auto_fit_active = False
        self._update_toggle_buttons()
        self._step_timelapse()
        return True

    def stop_timelapse(self) -> None:
        self._cancel_timelapse_job()
        if not self._timelapse_active:
            return
        self._timelapse_active = False
        self._timelapse_count = len(self._chrono_order)
        self._invalidate_subgraph()
        self._update_toggle_buttons()
        self._update_stats()
        self._sync_canvas_items()
        self._update_positions(force_styles=True)

    def _step_timelapse(self) -> None:
        self._cancel_timelapse_job()
        if not self._timelapse_active or not self.winfo_exists():
            return
        total = len(self._chrono_order)
        if self._timelapse_count >= total:
            self.stop_timelapse()
            return
        self._timelapse_count += 1
        newest_id = self._chrono_order[self._timelapse_count - 1]
        self._hover_scale[newest_id] = 1.45
        self._invalidate_subgraph()
        self._update_stats()
        self._sync_canvas_items()
        self._update_positions(force_styles=True)
        self._ensure_anim_running()
        if self._timelapse_count < total:
            delay_ms = max(70, min(320, 4000 // max(total, 1)))
            self._timelapse_job = self.after(delay_ms, self._step_timelapse)
        else:
            self._timelapse_job = self.after(350, self.stop_timelapse)

    def _ensure_anim_running(self) -> None:
        if self._anim_job is not None:
            return
        if not self.winfo_exists():
            return
        self._last_frame_time = time.perf_counter()
        self._anim_job = self.after(_FRAME_MS, self._tick)

    def _camera_animating(self) -> bool:
        if (
            abs(self.zoom - self._target_zoom) > 1e-4
            or math.hypot(self.pan_x - self._target_pan_x, self.pan_y - self._target_pan_y) > 0.25
        ):
            return True
        if self.mode_3d and (
            abs(self.yaw - self._target_yaw) > 1e-3 or abs(self.pitch - self._target_pitch) > 1e-3
        ):
            return True
        return False

    def _tick(self) -> None:
        self._anim_job = None
        if not self.winfo_exists() or not self.winfo_ismapped():
            return

        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_frame_time))
        self._last_frame_time = now
        self._ambient_time += dt

        physics_active = False
        if len(self.nodes) > 1 and (
            self._alpha >= ALPHA_MIN or self._alpha_target > 0.0 or self.drag_node_id is not None
        ):
            self._alpha += (self._alpha_target - self._alpha) * ALPHA_DECAY
            moved = step_force_layout(
                self.nodes,
                self.edges,
                self._alpha,
                repel_strength=self._repel_strength,
                link_distance=self._link_distance,
                center_strength=self._center_strength,
                mode_3d=self.mode_3d,
                hierarchy_tiers=(self.mode_3d and self.hierarchy_tiers_3d),
            )
            if self.drag_node_id is None and self._alpha_target == 0.0 and moved < 0.03 and self._alpha < 0.035:
                self._alpha = 0.0
            else:
                physics_active = self._alpha >= ALPHA_MIN or self._alpha_target > 0.0 or self.drag_node_id is not None

        if (
            self._auto_fit_active
            and self.drag_node_id is None
            and self._pan_last_xy is None
            and self._orbit_last_xy is None
        ):
            self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()

        camera_active = self._camera_animating()
        if camera_active:
            lerp = 1.0 - math.exp(-10.0 * dt)
            self.zoom += (self._target_zoom - self.zoom) * lerp
            self.pan_x += (self._target_pan_x - self.pan_x) * lerp
            self.pan_y += (self._target_pan_y - self.pan_y) * lerp
            if self.mode_3d:
                self.yaw += (self._target_yaw - self.yaw) * lerp
                self.pitch += (self._target_pitch - self.pitch) * lerp
            if not self._camera_animating():
                self.zoom = self._target_zoom
                self.pan_x = self._target_pan_x
                self.pan_y = self._target_pan_y
                if self.mode_3d:
                    self.yaw = self._target_yaw
                    self.pitch = self._target_pitch
                camera_active = False

        # Smooth 3D flick-to-orbit inertia & optional hands-free auto-spin
        orbit_animating = False
        if self.mode_3d and self._orbit_last_xy is None:
            if abs(self._yaw_vel) > 0.008 or abs(self._pitch_vel) > 0.008:
                self.yaw += self._yaw_vel * dt
                self.pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self.pitch + self._pitch_vel * dt))
                self._target_yaw = self.yaw
                self._target_pitch = self.pitch
                damp = math.exp(-6.5 * dt)
                self._yaw_vel *= damp
                self._pitch_vel *= damp
                if abs(self._yaw_vel) <= 0.008:
                    self._yaw_vel = 0.0
                if abs(self._pitch_vel) <= 0.008:
                    self._pitch_vel = 0.0
                orbit_animating = True
            elif (
                self._auto_spin_3d
                and self.drag_node_id is None
                and self.hover_node_id is None
                and not camera_active
            ):
                self.yaw += 0.24 * dt
                self._target_yaw = self.yaw
                orbit_animating = True

        if self.mode_3d and (camera_active or orbit_animating):
            self._sync_3d_nav_sliders()

        # Smooth hover scale easing
        hover_animating = False
        if self.hover_node_id is not None and self.hover_node_id not in self._hover_scale:
            self._hover_scale[self.hover_node_id] = 1.0
        for nid in list(self._hover_scale):
            target = 1.28 if nid == self.hover_node_id else 1.0
            curr = self._hover_scale[nid]
            curr += (target - curr) * min(1.0, 14.0 * dt)
            if abs(curr - target) < 0.004:
                if target == 1.0:
                    self._hover_scale.pop(nid, None)
                else:
                    self._hover_scale[nid] = target
            else:
                self._hover_scale[nid] = curr
                hover_animating = True

        self._update_positions()

        if physics_active or camera_active or orbit_animating or hover_animating:
            self._anim_job = self.after(_FRAME_MS, self._tick)
        elif self._sub_nodes:
            self._anim_job = self.after(_AMBIENT_MS, self._tick)

    def apply_theme(self) -> None:
        self.canvas.configure(bg=resolve(Colors.bg))
        self.forces_panel.configure(fg_color=Colors.card, border_color=Colors.border)
        if hasattr(self, "legend_frame"):
            self.legend_frame.configure(fg_color=Colors.card, border_color=Colors.border)
        if hasattr(self, "nav_3d_frame"):
            self.nav_3d_frame.configure(fg_color=Colors.card, border_color=Colors.border)
        self._edge_styles.clear()
        self._halo_styles.clear()
        self._node_styles.clear()
        self._label_styles.clear()
        self._styles_dirty = True
        self._update_toggle_buttons()
        self._rebuild_legend()
        self._sync_canvas_items()
        self._update_positions(force_styles=True)
        # Clear unused sprites from previous theme while retaining live photos
        live_nodes = set(self._live_node_photos.values())
        for key in list(self._node_sprite_cache):
            if self._node_sprite_cache[key] not in live_nodes:
                self._node_sprite_cache.pop(key, None)
        live_halos = set(self._live_halo_photos.values())
        for key in list(self._halo_sprite_cache):
            if self._halo_sprite_cache[key] not in live_halos:
                self._halo_sprite_cache.pop(key, None)

    # -------------------------------------------------------------- filtering & controls
    def _invalidate_subgraph(self) -> None:
        visible_ids = set(self.nodes.keys())
        if self._timelapse_active:
            visible_ids &= set(self._chrono_order[:self._timelapse_count])
        if self.local_graph_only and self.active_note_id in self.nodes:
            center = self.active_note_id
            neighborhood = {center} | set(self.nodes[center].neighbors)
            for nb in list(self.nodes[center].neighbors):
                neighborhood |= set(self.nodes[nb].neighbors)
            visible_ids &= neighborhood
        if self.hide_orphans:
            visible_ids = {
                nid for nid in visible_ids if self.nodes[nid].degree > 0 or nid == self.active_note_id
            }
        if self.filter_query:
            q = self.filter_query.casefold()
            matched = {nid for nid in visible_ids if q in self.nodes[nid].title.casefold()}
            expanded = set(matched)
            for nid in matched:
                expanded |= (self.nodes[nid].neighbors & visible_ids)
            visible_ids = expanded

        self._sub_nodes = {nid: self.nodes[nid] for nid in visible_ids}
        self._sub_edges = [(u, v) for u, v in self.edges if u in self._sub_nodes and v in self._sub_nodes]
        self._subgraph_dirty = False
        self._items_dirty = True
        self._styles_dirty = True

    def _visible_subgraph(self) -> tuple[dict[int, GraphNode], list[tuple[int, int]]]:
        if self._subgraph_dirty:
            self._invalidate_subgraph()
        return self._sub_nodes, self._sub_edges

    def _update_stats(self) -> None:
        if self._timelapse_active and self._chrono_order:
            total = len(self._chrono_order)
            shown = min(self._timelapse_count, total)
            newest_id = self._chrono_order[shown - 1] if shown > 0 else None
            date_str = self._note_dates.get(newest_id, "") if newest_id is not None else ""
            date_part = f" · {date_str}" if date_str else ""
            self.stats_label.configure(text=f"Timelapse · {shown}/{total}{date_part}")
            self._update_toolbar_layout()
            return
        sub_nodes, sub_edges = self._visible_subgraph()
        clusters = {n.cluster for n in sub_nodes.values() if n.cluster >= 0}
        cluster_part = f" · {len(clusters)} cluster{'s' if len(clusters) != 1 else ''}" if clusters else ""
        mode_part = " · 3D" if self.mode_3d else ""
        self.stats_label.configure(
            text=f"{len(sub_nodes)} note{'s' if len(sub_nodes) != 1 else ''} · "
            f"{len(sub_edges)} link{'s' if len(sub_edges) != 1 else ''}{cluster_part}{mode_part}"
        )
        self._update_toolbar_layout()

    def _update_toggle_buttons(self) -> None:
        self.local_btn.configure(
            fg_color=Colors.selected if self.local_graph_only else "transparent",
            border_color=Colors.primary if self.local_graph_only else Colors.border,
        )
        self.orphans_btn.configure(
            fg_color=Colors.selected if self.hide_orphans else "transparent",
            border_color=Colors.primary if self.hide_orphans else Colors.border,
        )
        self.timelapse_btn.configure(
            fg_color=Colors.selected if self._timelapse_active else "transparent",
            border_color=Colors.primary if self._timelapse_active else Colors.border,
        )
        self.mode_3d_btn.configure(
            fg_color=Colors.selected if self.mode_3d else "transparent",
            border_color=Colors.primary if self.mode_3d else Colors.border,
        )
        self.forces_btn.configure(
            fg_color=Colors.selected if self._forces_visible else "transparent",
            border_color=Colors.primary if self._forces_visible else Colors.border,
        )
        if hasattr(self, "fullscreen_button"):
            self.fullscreen_button.configure(
                fg_color=Colors.selected if self._is_fullscreen else "transparent",
                image=icon_image("maximize", 15, "primary" if self._is_fullscreen else "muted"),
            )
        if hasattr(self, "spin_3d_btn"):
            self.spin_3d_btn.configure(
                fg_color=Colors.selected if self._auto_spin_3d else "transparent",
                border_color=Colors.primary if self._auto_spin_3d else Colors.border,
            )

    def _on_fullscreen_click(self) -> None:
        if self.on_toggle_fullscreen is not None:
            self.on_toggle_fullscreen()

    def set_fullscreen_state(self, active: bool) -> None:
        self._is_fullscreen = bool(active)
        self._update_toggle_buttons()

    def toggle_3d_mode(self) -> None:
        """Toggle between 2D flat graph and interactive 3D orbitable graph."""
        self.mode_3d = not self.mode_3d
        self._orbit_last_xy = None
        self._pan_last_xy = None
        self._yaw_vel = 0.0
        self._pitch_vel = 0.0
        self._last_z_order.clear()
        if self.mode_3d:
            self.yaw = self._target_yaw = _DEFAULT_YAW_3D
            self.pitch = self._target_pitch = _DEFAULT_PITCH_3D
            if len(self.nodes) > 1:
                zs = [n.z for n in self.nodes.values()]
                if max(zs) - min(zs) < 5.0:
                    total = len(self.nodes)
                    for idx, node in enumerate(self.nodes.values()):
                        node.z = (1.0 - 2.0 * ((idx + 0.5) / total)) * 120.0
                self._alpha = max(self._alpha, 0.72)
        else:
            self._auto_spin_3d = False
            if len(self.nodes) > 1:
                self._alpha = max(self._alpha, 0.45)

        self._auto_fit_active = True
        self._styles_dirty = True
        self._update_toggle_buttons()
        self._update_stats()
        self._sync_3d_nav_visibility()
        self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()
        if not self.winfo_ismapped():
            self.zoom = self._target_zoom
            self.pan_x = self._target_pan_x
            self.pan_y = self._target_pan_y
        self._update_positions(force_styles=True)
        self._ensure_anim_running()

    def _on_filter_change(self, _event=None) -> None:
        self.filter_query = self.filter_entry.get().strip()
        self._invalidate_subgraph()
        self._update_stats()
        self._rebuild_legend()
        self._sync_3d_nav_visibility()
        self._sync_canvas_items()
        self._update_positions(force_styles=True)

    def toggle_local_graph(self) -> None:
        self.local_graph_only = not self.local_graph_only
        self._auto_fit_active = True
        self._invalidate_subgraph()
        self._update_toggle_buttons()
        self._update_stats()
        self._rebuild_legend()
        self._sync_canvas_items()
        self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()
        if not self.winfo_ismapped():
            self.zoom, self.pan_x, self.pan_y = self._target_zoom, self._target_pan_x, self._target_pan_y
        self._update_positions(force_styles=True)
        self._ensure_anim_running()

    def toggle_orphans(self) -> None:
        self.hide_orphans = not self.hide_orphans
        self._auto_fit_active = True
        self._invalidate_subgraph()
        self._update_toggle_buttons()
        self._update_stats()
        self._rebuild_legend()
        self._sync_canvas_items()
        self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()
        if not self.winfo_ismapped():
            self.zoom, self.pan_x, self.pan_y = self._target_zoom, self._target_pan_x, self._target_pan_y
        self._update_positions(force_styles=True)
        self._ensure_anim_running()

    def reset_camera(self) -> None:
        self._auto_fit_active = True
        self._yaw_vel = 0.0
        self._pitch_vel = 0.0
        if self.mode_3d:
            self._target_yaw = _DEFAULT_YAW_3D
            self._target_pitch = _DEFAULT_PITCH_3D
            if not self.winfo_ismapped():
                self.yaw = self._target_yaw
                self.pitch = self._target_pitch
                self._sync_3d_nav_sliders()
        self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()
        self._alpha = max(self._alpha, 0.22)
        if not self.winfo_ismapped():
            self.zoom = self._target_zoom
            self.pan_x = self._target_pan_x
            self.pan_y = self._target_pan_y
            self._update_positions(force_styles=True)
        else:
            self._ensure_anim_running()

    # -------------------------------------------------------------- coordinate transforms
    def _canvas_center(self) -> tuple[float, float]:
        w = max(self.canvas.winfo_width(), 400)
        h = max(self.canvas.winfo_height(), 300)
        return w / 2.0 + self.pan_x, h / 2.0 + self.pan_y

    def world_to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        cx, cy = self._canvas_center()
        return cx + wx * self.zoom, cy + wy * self.zoom

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        cx, cy = self._canvas_center()
        return (sx - cx) / self.zoom, (sy - cy) / self.zoom

    @staticmethod
    def _project_point_3d(
        x: float,
        y: float,
        z: float,
        cx: float,
        cy: float,
        zoom: float,
        cos_y: float,
        sin_y: float,
        cos_p: float,
        sin_p: float,
    ) -> tuple[float, float, float, float]:
        x1 = x * cos_y + z * sin_y
        z1 = -x * sin_y + z * cos_y
        y2 = y * cos_p - z1 * sin_p
        z2 = y * sin_p + z1 * cos_p
        persp = _FOV_3D / max(140.0, _FOV_3D + z2)
        return cx + x1 * zoom * persp, cy + y2 * zoom * persp, persp, z2

    def project_3d(self, wx: float, wy: float, wz: float) -> tuple[float, float, float, float]:
        cx, cy = self._canvas_center()
        return self._project_point_3d(
            wx,
            wy,
            wz,
            cx,
            cy,
            self.zoom,
            math.cos(self.yaw),
            math.sin(self.yaw),
            math.cos(self.pitch),
            math.sin(self.pitch),
        )

    def _unproject_delta_3d(self, dx_s: float, dy_s: float, z_cam: float) -> tuple[float, float, float]:
        persp = _FOV_3D / max(140.0, _FOV_3D + z_cam)
        scale = max(1e-4, self.zoom * persp)
        vx = dx_s / scale
        vy = dy_s / scale
        cos_y, sin_y = math.cos(self.yaw), math.sin(self.yaw)
        cos_p, sin_p = math.cos(self.pitch), math.sin(self.pitch)
        y1 = vy * cos_p
        z1 = -vy * sin_p
        wx = vx * cos_y - z1 * sin_y
        wz = vx * sin_y + z1 * cos_y
        return wx, y1, wz

    def _node_at(self, sx: float, sy: float) -> int | None:
        sub_nodes, _ = self._visible_subgraph()
        best_id: int | None = None
        best_key: tuple[float, float] = (float("inf"), float("inf"))
        cx, cy = self._canvas_center()
        z = self.zoom
        if self.mode_3d:
            cos_y, sin_y = math.cos(self.yaw), math.sin(self.yaw)
            cos_p, sin_p = math.cos(self.pitch), math.sin(self.pitch)
            for nid, node in sub_nodes.items():
                ax, ay, az = self._ambient_offset_3d(node)
                nx, ny, persp, z_cam = self._project_point_3d(
                    node.x + ax, node.y + ay, node.z + az, cx, cy, z, cos_y, sin_y, cos_p, sin_p
                )
                hit_r = max(11.0, node.radius * z * persp + 6.0)
                dist = math.hypot(sx - nx, sy - ny)
                if dist <= hit_r:
                    key = (z_cam, dist)
                    if key < best_key:
                        best_key = key
                        best_id = nid
            return best_id

        best_dist = float("inf")
        for nid, node in sub_nodes.items():
            ax, ay = self._ambient_offset(node)
            nx = cx + (node.x + ax) * z
            ny = cy + (node.y + ay) * z
            hit_r = max(11.0, node.radius * z + 6.0)
            dist = math.hypot(sx - nx, sy - ny)
            if dist <= hit_r and dist < best_dist:
                best_dist = dist
                best_id = nid
        return best_id

    def _update_toolbar_layout(self, width_override: int | None = None) -> None:
        avail_w = width_override if width_override is not None else self.winfo_width()
        if avail_w <= 1:
            avail_w = self.canvas.winfo_width()
        if avail_w <= 1:
            return
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        fs_w = self.fullscreen_button.winfo_reqwidth() if self.on_toggle_fullscreen is not None else 0
        needed_w = (
            self._title_wrap.winfo_reqwidth()
            + self._controls.winfo_reqwidth()
            + fs_w
            + self._close_button.winfo_reqwidth()
            + int(56 * scaling)
        )
        should_wrap = avail_w < needed_w
        if should_wrap != self._toolbar_wrapped:
            self._toolbar_wrapped = should_wrap
            if should_wrap:
                self._controls.grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 2))
            else:
                self._controls.grid(row=0, column=1, columnspan=1, sticky="e", pady=2)
            if self._forces_visible:
                self.forces_panel.place_configure(y=self._toolbar.winfo_reqheight() + 8)

    # -------------------------------------------------------------- mouse interaction
    def _on_configure(self) -> None:
        self._update_toolbar_layout()
        if self._auto_fit_active:
            self._target_zoom, self._target_pan_x, self._target_pan_y = self._compute_fit_camera()
            if not self.winfo_ismapped():
                self.zoom, self.pan_x, self.pan_y = self._target_zoom, self._target_pan_x, self._target_pan_y
            else:
                self._ensure_anim_running()
        self._update_positions(force_styles=True)

    def _on_motion(self, event) -> None:
        if self.drag_node_id is not None or self._pan_last_xy is not None or self._orbit_last_xy is not None:
            return
        hit = self._node_at(event.x, event.y)
        if hit != self.hover_node_id:
            self.hover_node_id = hit
            self.canvas.configure(cursor="hand2" if hit is not None else "fleur")
            self._styles_dirty = True
            self._update_positions(force_styles=True)
            if hit is not None:
                c = self.canvas
                for u_id, v_id in self._sub_edges:
                    if u_id == hit or v_id == hit:
                        eid = self._edge_items.get((u_id, v_id))
                        if eid is not None:
                            c.tag_raise(eid)
                if self.mode_3d and self._last_z_order:
                    for nid in self._last_z_order:
                        hid = self._halo_items.get(nid)
                        if hid is not None:
                            c.tag_raise(hid)
                        oid = self._node_items.get(nid)
                        if oid is not None:
                            c.tag_raise(oid)
                    c.tag_raise("label")
                else:
                    c.tag_raise("halo")
                    c.tag_raise("node")
                    c.tag_raise("label")
                for key_dict in (self._halo_items, self._node_items, self._label_items):
                    item_id = key_dict.get(hit)
                    if item_id is not None:
                        c.tag_raise(item_id)
            self._ensure_anim_running()

    def _on_leave(self, _event) -> None:
        if self.hover_node_id is not None and self.drag_node_id is None:
            self.hover_node_id = None
            self.canvas.configure(cursor="fleur")
            self._styles_dirty = True
            self._update_positions(force_styles=True)
            self._ensure_anim_running()

    def _on_press(self, event) -> None:
        self._press_screen_xy = (event.x, event.y)
        self._drag_last_xy = (event.x, event.y)
        self._drag_moved = False
        self._yaw_vel = 0.0
        self._pitch_vel = 0.0
        self._last_orbit_time = time.perf_counter()
        hit = self._node_at(event.x, event.y)
        if hit is not None and hit in self.nodes:
            self.drag_node_id = hit
            node = self.nodes[hit]
            node.pinned = True
            node.vx = 0.0
            node.vy = 0.0
            node.vz = 0.0
            if self.mode_3d:
                _, _, _, self._drag_plane_depth = self.project_3d(node.x, node.y, node.z)
            self._pan_last_xy = None
            self._orbit_last_xy = None
            self._alpha = max(self._alpha, 0.35)
            self._alpha_target = 0.30
            self._ensure_anim_running()
        elif self.mode_3d and not bool(getattr(event, "state", 0) & 0x0001):
            self.canvas.focus_set()
            self.drag_node_id = None
            self._pan_last_xy = None
            self._orbit_last_xy = (event.x, event.y)
        else:
            self.drag_node_id = None
            self._orbit_last_xy = None
            self._pan_last_xy = (event.x, event.y)

    def _on_drag(self, event) -> None:
        if math.hypot(event.x - self._press_screen_xy[0], event.y - self._press_screen_xy[1]) > 4:
            self._drag_moved = True
        if self.drag_node_id is not None and self.drag_node_id in self.nodes:
            node = self.nodes[self.drag_node_id]
            if self.mode_3d:
                dx = event.x - self._drag_last_xy[0]
                dy = event.y - self._drag_last_xy[1]
                self._drag_last_xy = (event.x, event.y)
                dwx, dwy, dwz = self._unproject_delta_3d(dx, dy, self._drag_plane_depth)
                node.x += dwx
                node.y += dwy
                node.z += dwz
            else:
                wx, wy = self.screen_to_world(event.x, event.y)
                node.x, node.y = wx, wy
            node.vx = 0.0
            node.vy = 0.0
            node.vz = 0.0
            self._alpha = max(self._alpha, 0.30)
            self._ensure_anim_running()
            now = time.perf_counter()
            if now - self._last_drag_draw_time >= 0.012:
                self._last_drag_draw_time = now
                self._update_positions()
        elif self._orbit_last_xy is not None:
            dx = event.x - self._orbit_last_xy[0]
            dy = event.y - self._orbit_last_xy[1]
            self._orbit_last_xy = (event.x, event.y)
            self._auto_fit_active = False
            dyaw = dx * 0.008
            dpitch = dy * 0.008
            self.yaw += dyaw
            self.pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self.pitch + dpitch))
            self._target_yaw = self.yaw
            self._target_pitch = self.pitch
            now = time.perf_counter()
            dt_drag = max(0.008, min(0.08, now - self._last_orbit_time))
            self._last_orbit_time = now
            self._yaw_vel = max(-6.0, min(6.0, self._yaw_vel * 0.45 + (dyaw / dt_drag) * 0.55))
            self._pitch_vel = max(-4.0, min(4.0, self._pitch_vel * 0.45 + (dpitch / dt_drag) * 0.55))
            self._sync_3d_nav_sliders()
            self._update_positions()
        elif self._pan_last_xy is not None:
            dx = event.x - self._pan_last_xy[0]
            dy = event.y - self._pan_last_xy[1]
            self._auto_fit_active = False
            self.pan_x += dx
            self.pan_y += dy
            self._target_pan_x = self.pan_x
            self._target_pan_y = self.pan_y
            self._pan_last_xy = (event.x, event.y)
            self._update_positions()

    def _on_release(self, event) -> None:
        clicked_id = self.drag_node_id
        was_orbiting = self._orbit_last_xy is not None
        if clicked_id is not None and clicked_id in self.nodes:
            self.nodes[clicked_id].pinned = False
        self.drag_node_id = None
        self._pan_last_xy = None
        self._orbit_last_xy = None
        self._alpha_target = 0.0
        if clicked_id is not None or (
            was_orbiting and (abs(self._yaw_vel) > 0.05 or abs(self._pitch_vel) > 0.05)
        ):
            self._ensure_anim_running()
        if clicked_id is not None and not self._drag_moved:
            hit = self._node_at(event.x, event.y)
            if hit == clicked_id:
                self.on_open_note(clicked_id)

    def _on_pan_press(self, event) -> None:
        self._orbit_last_xy = None
        self._pan_last_xy = (event.x, event.y)

    def _on_pan_drag(self, event) -> None:
        if self._pan_last_xy is None:
            return
        dx = event.x - self._pan_last_xy[0]
        dy = event.y - self._pan_last_xy[1]
        self._auto_fit_active = False
        self.pan_x += dx
        self.pan_y += dy
        self._target_pan_x = self.pan_x
        self._target_pan_y = self.pan_y
        self._pan_last_xy = (event.x, event.y)
        self._update_positions()

    def _on_pan_release(self, _event) -> None:
        self._pan_last_xy = None

    def _on_shift_mousewheel(self, event) -> str | None:
        if not self.mode_3d:
            return None
        step = (getattr(event, "delta", 0) or 0) / 120.0
        self.orbit_by(step * 0.24, 0.0)
        return "break"

    def _on_alt_mousewheel(self, event) -> str | None:
        if not self.mode_3d:
            return None
        step = (getattr(event, "delta", 0) or 0) / 120.0
        self.orbit_by(0.0, -step * 0.16)
        return "break"

    def _on_mousewheel(self, event) -> None:
        factor = 1.12 if event.delta > 0 else (1.0 / 1.12)
        self._zoom_at(event.x, event.y, factor)

    def _zoom_at(self, sx: float, sy: float, factor: float) -> None:
        self._auto_fit_active = False
        w = max(self.canvas.winfo_width(), 400)
        h = max(self.canvas.winfo_height(), 300)
        cx_before = w / 2.0 + self._target_pan_x
        cy_before = h / 2.0 + self._target_pan_y
        wx_before = (sx - cx_before) / self._target_zoom
        wy_before = (sy - cy_before) / self._target_zoom

        new_zoom = max(0.25, min(3.5, self._target_zoom * factor))
        self._target_zoom = new_zoom
        sx_after = (w / 2.0 + self._target_pan_x) + wx_before * new_zoom
        sy_after = (h / 2.0 + self._target_pan_y) + wy_before * new_zoom
        self._target_pan_x += sx - sx_after
        self._target_pan_y += sy - sy_after

        if not self.winfo_ismapped():
            self.zoom = self._target_zoom
            self.pan_x = self._target_pan_x
            self.pan_y = self._target_pan_y
            self._update_positions(force_styles=True)
        else:
            self._ensure_anim_running()

    # -------------------------------------------------------------- retained rendering
    def _node_fill_color(self, node: GraphNode, is_dark: bool) -> str:
        palette = graph_cluster_palette(is_dark)
        if self.color_mode == "hierarchy":
            if node.tier >= len(_TIER_PALETTE_INDICES):
                return resolve(Colors.text_faint)
            return palette[_TIER_PALETTE_INDICES[node.tier] % len(palette)]
        if self.color_mode == "folder":
            root_fid = self._root_folder_by_id.get(node.folder_id, node.folder_id)
            if root_fid == 0:
                return resolve(Colors.text_faint) if self._folder_color_index else palette[0]
            idx = self._folder_color_index.get(root_fid, 0)
            return palette[idx % len(palette)]
        # Topics (degree-weighted label propagation communities)
        if node.community < 0:
            return resolve(Colors.text_faint)
        return palette[node.community % len(palette)]

    def _sync_canvas_items(self) -> None:
        c = self.canvas
        sub_nodes, sub_edges = self._visible_subgraph()

        if not sub_nodes:
            for pool in (self._edge_items, self._halo_items, self._node_items, self._label_items):
                for item_id in pool.values():
                    c.delete(item_id)
                pool.clear()
            self._edge_styles.clear()
            self._halo_styles.clear()
            self._node_styles.clear()
            self._label_styles.clear()
            self._live_node_photos.clear()
            self._live_halo_photos.clear()
            self._visible_label_boxes.clear()
            w = max(c.winfo_width(), 400)
            h = max(c.winfo_height(), 300)
            if self._empty_text_id is None:
                self._empty_text_id = c.create_text(
                    w / 2,
                    h / 2,
                    text="No matching notes in graph",
                    fill=resolve(Colors.text_faint),
                    font=Fonts.body,
                )
            else:
                c.coords(self._empty_text_id, w / 2, h / 2)
                c.itemconfigure(self._empty_text_id, fill=resolve(Colors.text_faint), state="normal")
            self._items_dirty = False
            return

        if self._empty_text_id is not None:
            c.delete(self._empty_text_id)
            self._empty_text_id = None

        created_any = False
        desired_edges = set(sub_edges)
        for edge_key in list(self._edge_items):
            if edge_key not in desired_edges:
                c.delete(self._edge_items.pop(edge_key))
                self._edge_styles.pop(edge_key, None)
        for edge_key in sub_edges:
            if edge_key not in self._edge_items:
                self._edge_items[edge_key] = c.create_line(
                    0, 0, 0, 0, capstyle=tk.ROUND, tags=("edge",)
                )
                created_any = True

        desired_nodes = set(sub_nodes)
        for pool, style_cache in (
            (self._halo_items, self._halo_styles),
            (self._node_items, self._node_styles),
            (self._label_items, self._label_styles),
        ):
            for nid in list(pool):
                if nid not in desired_nodes:
                    c.delete(pool.pop(nid))
                    style_cache.pop(nid, None)
        for nid in list(self._live_node_photos):
            if nid not in desired_nodes:
                self._live_node_photos.pop(nid, None)
        for nid in list(self._live_halo_photos):
            if nid not in desired_nodes:
                self._live_halo_photos.pop(nid, None)

        for nid, node in sorted(sub_nodes.items(), key=lambda item: item[1].degree):
            if nid not in self._halo_items:
                self._halo_items[nid] = c.create_image(0, 0, anchor="center", tags=("halo",))
                created_any = True
            if nid not in self._node_items:
                self._node_items[nid] = c.create_image(0, 0, anchor="center", tags=("node",))
                created_any = True
            if nid not in self._label_items:
                self._label_items[nid] = c.create_text(
                    0, 0, text=node.title, anchor="n", tags=("label",)
                )
                created_any = True

        if created_any:
            c.tag_raise("halo")
            c.tag_raise("node")
            c.tag_raise("label")

        self._items_dirty = False
        self._styles_dirty = True

    def _update_styles(
        self,
        visible_nodes: set[int] | None = None,
        visible_edges: set[tuple[int, int]] | None = None,
        screen_pos: dict[int, tuple[float, float, float]] | None = None,
        node_depths: dict[int, tuple[float, float]] | None = None,
    ) -> None:
        c = self.canvas
        sub_nodes, sub_edges = self._visible_subgraph()
        if not sub_nodes:
            self._styles_dirty = False
            return

        is_dark = ctk.get_appearance_mode() == "Dark"
        focus_id = self.hover_node_id if self.hover_node_id is not None else self.active_note_id
        focus_neighbors = sub_nodes[focus_id].neighbors if focus_id in sub_nodes else set()

        bg_hex = resolve(Colors.bg)
        border_hex = resolve(Colors.border)
        edge_rest = blend_hex(bg_hex, border_hex, 0.75)
        edge_dim = blend_hex(bg_hex, border_hex, 0.25)
        edge_highlight = resolve(Colors.primary)
        text_color = resolve(Colors.text)
        text_sub = resolve(Colors.text_sub)
        text_faint = resolve(Colors.text_faint)
        ring_color = resolve(Colors.primary)
        card_bg = resolve(Colors.card)

        def _depth_bucket(nid: int) -> int:
            if not self.mode_3d or node_depths is None or nid not in node_depths:
                return 5
            persp = node_depths[nid][1]
            norm = max(0.0, min(1.0, (persp - 0.58) / 0.58))
            return int(round(norm * 5.0))

        def _depth_factor(nid: int) -> float:
            if not self.mode_3d or node_depths is None or nid not in node_depths:
                return 1.0
            # 6 discrete atmospheric depth steps (0.40..1.00) matching the sprite cache buckets
            return round(0.40 + 0.12 * _depth_bucket(nid), 2)

        for edge_key in sub_edges:
            eid = self._edge_items.get(edge_key)
            if eid is None:
                continue
            u_id, v_id = edge_key
            is_connected = focus_id is not None and (u_id == focus_id or v_id == focus_id)
            if is_connected:
                color = edge_highlight
                width = 2.2 if self.hover_node_id is not None else 1.8
            elif self.hover_node_id is not None:
                color = edge_dim
                width = 1.0
            else:
                if self.mode_3d and node_depths is not None:
                    e_fade = (_depth_factor(u_id) + _depth_factor(v_id)) * 0.5
                    color = blend_hex(bg_hex, border_hex, 0.18 + 0.62 * e_fade)
                    width = round(0.75 + 0.90 * e_fade, 2)
                else:
                    color = edge_rest
                    width = 1.15
            edge_in_view = (
                edge_key in visible_edges
                if visible_edges is not None
                else (visible_nodes is None or u_id in visible_nodes or v_id in visible_nodes)
            )
            state = "normal" if edge_in_view else "hidden"
            style = (color, width, state)
            if self._edge_styles.get(edge_key) != style:
                self._edge_styles[edge_key] = style
                c.itemconfigure(eid, fill=color, width=width, state=state)

        q = self.filter_query.casefold()
        matched_ids = {nid for nid, node in sub_nodes.items() if q and q in node.title.casefold()}

        for nid, node in sub_nodes.items():
            in_view = visible_nodes is None or nid in visible_nodes
            is_focus = nid == focus_id
            is_active = nid == self.active_note_id
            is_neighbor = nid in focus_neighbors
            is_match = nid in matched_ids

            if screen_pos is not None and nid in screen_pos:
                r = screen_pos[nid][2]
            else:
                r = max(4.0, node.radius * self.zoom * self._hover_scale.get(nid, 1.0))
            r_px = max(4, min(64, int(round(r))))

            # Anti-aliased Halo Ring
            hid = self._halo_items.get(nid)
            if hid is not None:
                show_halo = in_view and (is_active or is_focus or is_match)
                h_state = "normal" if show_halo else "hidden"
                h_width = 2.0 if (is_active or is_focus) else 1.5
                halo_r_px = max(8, min(76, int(round(r + (5.5 if nid == self.hover_node_id else 4.2)))))
                h_style = (halo_r_px, ring_color, h_width, h_state)
                if self._halo_styles.get(nid) != h_style:
                    self._halo_styles[nid] = h_style
                    if show_halo:
                        h_photo = self._get_halo_sprite(halo_r_px, ring_color, h_width)
                        self._live_halo_photos[nid] = h_photo
                        c.itemconfigure(hid, image=h_photo, state="normal")
                    else:
                        c.itemconfigure(hid, state="hidden")

            # Anti-aliased Node Sphere (lit 3D sphere + soft offset shadow in 3D mode)
            oid = self._node_items.get(nid)
            if oid is not None:
                fill = self._node_fill_color(node, is_dark)
                bucket = 5 if (is_focus or is_active) else _depth_bucket(nid)
                if self.hover_node_id is not None and not (is_focus or is_neighbor or is_active):
                    fill = blend_hex(bg_hex, fill, 0.24)
                elif self.mode_3d and not (is_focus or is_active):
                    df = _depth_factor(nid)
                    if df < 0.99:
                        fill = blend_hex(bg_hex, fill, df)
                n_state = "normal" if in_view else "hidden"
                n_style = (r_px, fill, card_bg, n_state, self.mode_3d, bucket, is_dark)
                if self._node_styles.get(nid) != n_style:
                    self._node_styles[nid] = n_style
                    if in_view:
                        photo = self._get_node_sprite(
                            r_px,
                            fill,
                            card_bg,
                            shaded_3d=self.mode_3d,
                            depth_bucket=bucket,
                            is_dark=is_dark,
                        )
                        self._live_node_photos[nid] = photo
                        c.itemconfigure(oid, image=photo, state="normal")
                    else:
                        c.itemconfigure(oid, state="hidden")

        # Smart screen-space label occlusion culling (highest priority nodes claim label space first)
        placed_boxes: list[tuple[float, float, float, float]] = []
        self._visible_label_boxes.clear()
        priority_ids = sorted(
            sub_nodes.keys(),
            key=lambda nid: (
                nid == self.hover_node_id,
                nid == self.active_note_id,
                nid in matched_ids,
                nid in focus_neighbors,
                sub_nodes[nid].degree,
                -(node_depths[nid][0] if (self.mode_3d and node_depths and nid in node_depths) else 0.0),
                -nid,
            ),
            reverse=True,
        )
        hovered_box: tuple[float, float, float, float] | None = None

        for nid in priority_ids:
            lid = self._label_items.get(nid)
            if lid is None:
                continue
            node = sub_nodes[nid]
            in_view = visible_nodes is None or nid in visible_nodes
            is_hovered = nid == self.hover_node_id
            is_active = nid == self.active_note_id
            is_focus = nid == focus_id
            is_neighbor = nid in focus_neighbors
            is_match = nid in matched_ids

            display_title = (
                node.title
                if (is_hovered or is_active or len(node.title) <= 22)
                else (node.title[:21] + "…")
            )

            if screen_pos is not None and nid in screen_pos:
                sx, sy, r = screen_pos[nid]
            else:
                sx, sy = self.world_to_screen(node.x, node.y)
                r = max(4.0, node.radius * self.zoom)

            half_w = max(24.0, len(display_title) * 3.4 + 6.0)
            y0 = sy + r + 4.0
            y1 = y0 + 16.0
            box = (sx - half_w, y0, sx + half_w, y1)

            def _overlaps(other: tuple[float, float, float, float]) -> bool:
                return not (box[2] <= other[0] or box[0] >= other[2] or box[3] <= other[1] or box[1] >= other[3])

            if is_hovered and in_view:
                show_label = True
                hovered_box = box
            elif is_active and in_view:
                show_label = hovered_box is None or not _overlaps(hovered_box)
            elif not in_view:
                show_label = False
            else:
                zoom_eligible = (
                    self.zoom >= 0.42
                    or is_neighbor
                    or is_match
                    or node.degree >= 2
                    or len(sub_nodes) <= 40
                )
                show_label = zoom_eligible and not any(_overlaps(b) for b in placed_boxes)

            if show_label:
                placed_boxes.append(box)
                self._visible_label_boxes[nid] = box

            l_state = "normal" if show_label else "hidden"
            if is_focus or is_active or is_match:
                lbl_color = text_color
                lbl_font = Fonts.small_bold
            elif self.hover_node_id is not None and not is_neighbor:
                lbl_color = text_faint
                lbl_font = Fonts.small
            elif self.mode_3d and _depth_bucket(nid) <= 1:
                lbl_color = blend_hex(bg_hex, text_faint, 0.68)
                lbl_font = Fonts.small
            elif self.mode_3d and _depth_bucket(nid) <= 2:
                lbl_color = text_faint
                lbl_font = Fonts.small
            else:
                lbl_color = text_sub
                lbl_font = Fonts.small

            l_style = (display_title, lbl_color, lbl_font, l_state)
            if self._label_styles.get(nid) != l_style:
                self._label_styles[nid] = l_style
                c.itemconfigure(lid, text=display_title, fill=lbl_color, font=lbl_font, state=l_state)

        self._styles_dirty = False

    def _update_positions(self, force_styles: bool = False) -> None:
        if self._items_dirty:
            self._sync_canvas_items()

        c = self.canvas
        sub_nodes, sub_edges = self._visible_subgraph()
        if not sub_nodes:
            if self._empty_text_id is not None:
                w = max(c.winfo_width(), 400)
                h = max(c.winfo_height(), 300)
                c.coords(self._empty_text_id, w / 2, h / 2)
            return

        w = max(c.winfo_width(), 400)
        h = max(c.winfo_height(), 300)
        cx = w / 2.0 + self.pan_x
        cy = h / 2.0 + self.pan_y
        z = self.zoom
        min_x = -_VIEWPORT_MARGIN
        max_x = w + _VIEWPORT_MARGIN
        min_y = -_VIEWPORT_MARGIN
        max_y = h + _VIEWPORT_MARGIN

        screen_pos: dict[int, tuple[float, float, float]] = {}
        node_depths: dict[int, tuple[float, float]] | None = {} if self.mode_3d else None
        visible_nodes: set[int] = set()
        if self.mode_3d:
            cos_y, sin_y = math.cos(self.yaw), math.sin(self.yaw)
            cos_p, sin_p = math.cos(self.pitch), math.sin(self.pitch)
            for nid, node in sub_nodes.items():
                ax, ay, az = self._ambient_offset_3d(node)
                sx, sy, persp, z_cam = self._project_point_3d(
                    node.x + ax, node.y + ay, node.z + az, cx, cy, z, cos_y, sin_y, cos_p, sin_p
                )
                scale = self._hover_scale.get(nid, 1.0)
                r = max(3.5, node.radius * z * persp * scale)
                screen_pos[nid] = (sx, sy, r)
                node_depths[nid] = (z_cam, persp)  # type: ignore[index]
                if min_x <= sx <= max_x and min_y <= sy <= max_y:
                    visible_nodes.add(nid)
        else:
            for nid, node in sub_nodes.items():
                ax, ay = self._ambient_offset(node)
                sx = cx + (node.x + ax) * z
                sy = cy + (node.y + ay) * z
                scale = self._hover_scale.get(nid, 1.0)
                r = max(4.0, node.radius * z * scale)
                screen_pos[nid] = (sx, sy, r)
                if min_x <= sx <= max_x and min_y <= sy <= max_y:
                    visible_nodes.add(nid)

        visible_edges: set[tuple[int, int]] = set()
        for edge_key in sub_edges:
            eid = self._edge_items.get(edge_key)
            if eid is None:
                continue
            u_id, v_id = edge_key
            x1, y1, _ = screen_pos[u_id]
            x2, y2, _ = screen_pos[v_id]
            if not (
                u_id in visible_nodes
                or v_id in visible_nodes
                or (
                    max(x1, x2) >= min_x
                    and min(x1, x2) <= max_x
                    and max(y1, y2) >= min_y
                    and min(y1, y2) <= max_y
                )
            ):
                continue
            visible_edges.add(edge_key)
            c.coords(eid, x1, y1, x2, y2)

        for nid in visible_nodes:
            sx, sy, r = screen_pos[nid]
            oid = self._node_items.get(nid)
            if oid is not None:
                c.coords(oid, sx, sy)
            hid = self._halo_items.get(nid)
            if hid is not None:
                c.coords(hid, sx, sy)
            lid = self._label_items.get(nid)
            if lid is not None:
                c.coords(lid, sx, sy + r + 6.0)

        # Painter's Z-order sorting in 3D: edges (back-to-front) -> nodes (back-to-front) -> labels
        if self.mode_3d and node_depths is not None and visible_nodes:
            z_order = sorted(visible_nodes, key=lambda nid: node_depths[nid][0], reverse=True)
            if z_order != self._last_z_order or force_styles:
                self._last_z_order = z_order
                if visible_edges:
                    edge_order = sorted(
                        visible_edges,
                        key=lambda ek: (node_depths[ek[0]][0] + node_depths[ek[1]][0]) * 0.5,
                        reverse=True,
                    )
                    for ek in edge_order:
                        eid = self._edge_items.get(ek)
                        if eid is not None:
                            c.tag_raise(eid)
                for nid in z_order:
                    hid = self._halo_items.get(nid)
                    if hid is not None:
                        c.tag_raise(hid)
                    oid = self._node_items.get(nid)
                    if oid is not None:
                        c.tag_raise(oid)
                c.tag_raise("label")

        self._update_styles(visible_nodes, visible_edges, screen_pos, node_depths)

    def draw(self) -> None:
        self.canvas.configure(bg=resolve(Colors.bg))
        self._sync_canvas_items()
        self._update_positions(force_styles=True)
