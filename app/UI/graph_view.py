"""Interactive Knowledge Graph Visualization for exploring note links and clusters."""

from __future__ import annotations

import math
import tkinter as tk
from dataclasses import dataclass, field
from typing import Callable

import customtkinter as ctk

from app.core.vault import Note
from .brand import icon_image
from .components import icon_button, secondary_button, text_entry
from .styles import Colors, Fonts, Metrics, current_color_theme, resolve

_CLUSTER_COLORS_LIGHT = (
    "#4F46E5",  # Indigo
    "#0D9488",  # Teal
    "#D97706",  # Amber
    "#E11D48",  # Rose
    "#7C3AED",  # Violet
    "#2563EB",  # Blue
    "#16A34A",  # Green
    "#EA580C",  # Orange
)

_CLUSTER_COLORS_DARK = (
    "#818CF8",  # Indigo
    "#2DD4BF",  # Teal
    "#FBBF24",  # Amber
    "#FB7185",  # Rose
    "#A78BFA",  # Violet
    "#60A5FA",  # Blue
    "#4ADE80",  # Green
    "#FB923C",  # Orange
)

_MONO_CLUSTER_LIGHT = ("#18181B", "#3F3F46", "#52525B", "#71717A")
_MONO_CLUSTER_DARK = ("#F4F4F5", "#D4D4D8", "#A1A1AA", "#71717A")


@dataclass
class GraphNode:
    id: int
    title: str
    folder_id: int
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    degree: int = 0
    cluster: int = 0
    radius: float = 7.0
    pinned: bool = False
    neighbors: set[int] = field(default_factory=set)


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
        node.radius = min(18.0, 6.5 + math.sqrt(node.degree) * 2.6)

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

    # Deterministic initial placement grouped by cluster on a golden-angle spiral
    total = max(len(nodes), 1)
    ordered_ids = [
        nid
        for comp in multi_clusters
        for nid in comp
    ] + [nid for comp in components if len(comp) == 1 for nid in comp]
    spread = max(140.0, math.sqrt(total) * 58.0)
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for idx, nid in enumerate(ordered_ids):
        node = nodes[nid]
        r = spread * math.sqrt((idx + 0.5) / total)
        theta = idx * golden_angle
        if node.cluster >= 0 and len(multi_clusters) > 1:
            cluster_angle = (2.0 * math.pi * node.cluster) / max(len(multi_clusters), 1)
            node.x = math.cos(cluster_angle) * (spread * 0.45) + math.cos(theta) * (r * 0.55)
            node.y = math.sin(cluster_angle) * (spread * 0.45) + math.sin(theta) * (r * 0.55)
        else:
            node.x = math.cos(theta) * r
            node.y = math.sin(theta) * r

    return nodes, edges


def step_force_layout(
    nodes: dict[int, GraphNode],
    edges: list[tuple[int, int]],
    temperature: float = 1.0,
) -> float:
    """Perform one iteration of force-directed layout and return max node displacement."""
    node_list = list(nodes.values())
    n = len(node_list)
    if n <= 1:
        return 0.0

    repulsion = 4800.0
    spring_k = 0.045
    ideal_len = 115.0
    gravity = 0.018
    damping = 0.78

    fx_map = {node.id: 0.0 for node in node_list}
    fy_map = {node.id: 0.0 for node in node_list}

    # 1. All-pairs Coulomb repulsion
    for i in range(n):
        u = node_list[i]
        ux, uy = u.x, u.y
        for j in range(i + 1, n):
            v = node_list[j]
            dx = ux - v.x
            dy = uy - v.y
            dist_sq = dx * dx + dy * dy
            if dist_sq < 1.0:
                dx = ((i - j) % 5 + 1) * 0.5
                dy = ((i + j) % 7 + 1) * 0.5
                dist_sq = dx * dx + dy * dy
            dist = math.sqrt(dist_sq)
            if dist > 620.0:
                continue
            force = repulsion / dist_sq
            fx = (dx / dist) * force
            fy = (dy / dist) * force
            fx_map[u.id] += fx
            fy_map[u.id] += fy
            fx_map[v.id] -= fx
            fy_map[v.id] -= fy

    # 2. Hooke spring attraction along links
    for u_id, v_id in edges:
        u = nodes[u_id]
        v = nodes[v_id]
        dx = v.x - u.x
        dy = v.y - u.y
        dist = math.hypot(dx, dy) or 1.0
        displacement = dist - ideal_len
        force = spring_k * displacement
        fx = (dx / dist) * force
        fy = (dy / dist) * force
        fx_map[u_id] += fx
        fy_map[u_id] += fy
        fx_map[v_id] -= fx
        fy_map[v_id] -= fy

    # 3. Gentle center gravity so disconnected components stay in view
    max_move = 0.0
    max_step = max(2.0, 28.0 * temperature)
    for node in node_list:
        if node.pinned:
            node.vx = 0.0
            node.vy = 0.0
            continue
        grav_factor = gravity * (1.35 if node.degree == 0 else 0.75)
        fx = fx_map[node.id] - node.x * grav_factor
        fy = fy_map[node.id] - node.y * grav_factor
        node.vx = (node.vx + fx * 0.18) * damping
        node.vy = (node.vy + fy * 0.18) * damping
        step_len = math.hypot(node.vx, node.vy)
        if step_len > max_step:
            scale = max_step / step_len
            node.vx *= scale
            node.vy *= scale
        node.x += node.vx
        node.y += node.vy
        if step_len > max_move:
            max_move = step_len

    return max_move


class KnowledgeGraphView(ctk.CTkFrame):
    """Interactive force-directed graph canvas with pan, zoom, node dragging, search, and cluster coloring."""

    def __init__(
        self,
        parent: tk.Misc,
        on_open_note: Callable[[int], None],
        on_close: Callable[[], None],
    ):
        super().__init__(parent, fg_color=Colors.bg, corner_radius=0)
        self.on_open_note = on_open_note
        self.on_close = on_close

        self.nodes: dict[int, GraphNode] = {}
        self.edges: list[tuple[int, int]] = []
        self.active_note_id: int | None = None
        self.hover_node_id: int | None = None
        self.drag_node_id: int | None = None
        self._drag_moved: bool = False
        self._press_screen_xy: tuple[int, int] = (0, 0)
        self._pan_last_xy: tuple[int, int] | None = None

        self.zoom: float = 1.0
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self.hide_orphans: bool = False
        self.local_graph_only: bool = False
        self.filter_query: str = ""

        self._temperature: float = 1.0
        self._anim_job: str | None = None

        self._build()

    def _build(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header toolbar
        bar = ctk.CTkFrame(self, fg_color="transparent", height=44)
        bar.grid(row=0, column=0, sticky="ew", padx=(20, 12), pady=(6, 4))
        bar.grid_columnconfigure(1, weight=1)

        title_wrap = ctk.CTkFrame(bar, fg_color="transparent")
        title_wrap.grid(row=0, column=0, sticky="w")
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
        controls.grid(row=0, column=2, sticky="e")

        self.filter_entry = text_entry(controls, "Filter nodes…", width=160, height=28)
        self.filter_entry.pack(side="left", padx=(0, 8))
        self.filter_entry.bind("<KeyRelease>", self._on_filter_change)
        self.filter_entry.bind("<Escape>", lambda _e: (self.filter_entry.delete(0, "end"), self._on_filter_change()))

        self.local_btn = secondary_button(
            controls, "Local graph", self.toggle_local_graph, width=92, height=28
        )
        self.local_btn.pack(side="left", padx=(0, 6))

        self.orphans_btn = secondary_button(
            controls, "Hide orphans", self.toggle_orphans, width=98, height=28
        )
        self.orphans_btn.pack(side="left", padx=(0, 6))

        secondary_button(controls, "Reset view", self.reset_camera, width=84, height=28).pack(
            side="left", padx=(0, 6)
        )
        icon_button(controls, "close", self.on_close, "Close graph  (Ctrl+G)", size=28, icon_size=15).pack(
            side="left"
        )

        # Interactive Canvas
        self.canvas = tk.Canvas(
            self,
            bg=resolve(Colors.bg),
            bd=0,
            highlightthickness=0,
            cursor="fleur",
        )
        self.canvas.grid(row=1, column=0, sticky="nsew")

        self.canvas.bind("<Configure>", lambda _e: self.draw())
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.12))
        self.canvas.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 1 / 1.12))

    # -------------------------------------------------------------- data & simulation
    def set_graph_data(
        self,
        notes: list[Note],
        note_links: dict[int, set[str]],
        active_note_id: int | None = None,
    ) -> None:
        old_positions = {nid: (node.x, node.y) for nid, node in self.nodes.items()}
        self.active_note_id = active_note_id
        self.nodes, self.edges = build_knowledge_graph(notes, note_links)
        for nid, node in self.nodes.items():
            if nid in old_positions:
                node.x, node.y = old_positions[nid]

        # Pre-warm force layout synchronously so the graph opens already settled
        for i in range(45):
            temp = max(0.15, 1.0 - (i / 55.0))
            if step_force_layout(self.nodes, self.edges, temp) < 0.15:
                break

        self._temperature = 0.45
        self._update_stats()
        self._update_toggle_buttons()
        self.draw()
        self._start_simulation()

    def stop(self) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None

    def _start_simulation(self) -> None:
        self.stop()
        if len(self.nodes) > 1:
            self._anim_job = self.after(24, self._tick)

    def _tick(self) -> None:
        self._anim_job = None
        if not self.winfo_exists() or not self.winfo_ismapped():
            return
        moved = step_force_layout(self.nodes, self.edges, self._temperature)
        self.draw()
        if self.drag_node_id is None:
            self._temperature *= 0.94
        if moved > 0.08 and (self._temperature > 0.03 or self.drag_node_id is not None):
            self._anim_job = self.after(24, self._tick)

    def apply_theme(self) -> None:
        self.canvas.configure(bg=resolve(Colors.bg))
        self._update_toggle_buttons()
        self.draw()

    # -------------------------------------------------------------- filtering & controls
    def _visible_subgraph(self) -> tuple[dict[int, GraphNode], list[tuple[int, int]]]:
        visible_ids = set(self.nodes.keys())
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
            # Include direct neighbors of matched nodes for context
            expanded = set(matched)
            for nid in matched:
                expanded |= (self.nodes[nid].neighbors & visible_ids)
            visible_ids = expanded

        sub_nodes = {nid: self.nodes[nid] for nid in visible_ids}
        sub_edges = [(u, v) for u, v in self.edges if u in sub_nodes and v in sub_nodes]
        return sub_nodes, sub_edges

    def _update_stats(self) -> None:
        sub_nodes, sub_edges = self._visible_subgraph()
        clusters = {n.cluster for n in sub_nodes.values() if n.cluster >= 0}
        cluster_part = f" · {len(clusters)} cluster{'s' if len(clusters) != 1 else ''}" if clusters else ""
        self.stats_label.configure(
            text=f"{len(sub_nodes)} note{'s' if len(sub_nodes) != 1 else ''} · "
            f"{len(sub_edges)} link{'s' if len(sub_edges) != 1 else ''}{cluster_part}"
        )

    def _update_toggle_buttons(self) -> None:
        self.local_btn.configure(
            fg_color=Colors.selected if self.local_graph_only else "transparent",
            border_color=Colors.primary if self.local_graph_only else Colors.border,
        )
        self.orphans_btn.configure(
            fg_color=Colors.selected if self.hide_orphans else "transparent",
            border_color=Colors.primary if self.hide_orphans else Colors.border,
        )

    def _on_filter_change(self, _event=None) -> None:
        self.filter_query = self.filter_entry.get().strip()
        self._update_stats()
        self.draw()

    def toggle_local_graph(self) -> None:
        self.local_graph_only = not self.local_graph_only
        self._update_toggle_buttons()
        self._update_stats()
        self.draw()

    def toggle_orphans(self) -> None:
        self.hide_orphans = not self.hide_orphans
        self._update_toggle_buttons()
        self._update_stats()
        self.draw()

    def reset_camera(self) -> None:
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._temperature = 0.5
        self.draw()
        self._start_simulation()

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

    def _node_at(self, sx: float, sy: float) -> int | None:
        sub_nodes, _ = self._visible_subgraph()
        best_id: int | None = None
        best_dist = float("inf")
        for nid, node in sub_nodes.items():
            nx, ny = self.world_to_screen(node.x, node.y)
            hit_r = max(10.0, node.radius * self.zoom + 5.0)
            dist = math.hypot(sx - nx, sy - ny)
            if dist <= hit_r and dist < best_dist:
                best_dist = dist
                best_id = nid
        return best_id

    # -------------------------------------------------------------- mouse interaction
    def _on_motion(self, event) -> None:
        hit = self._node_at(event.x, event.y)
        if hit != self.hover_node_id:
            self.hover_node_id = hit
            self.canvas.configure(cursor="hand2" if hit is not None else "fleur")
            self.draw()

    def _on_leave(self, _event) -> None:
        if self.hover_node_id is not None and self.drag_node_id is None:
            self.hover_node_id = None
            self.draw()

    def _on_press(self, event) -> None:
        self._press_screen_xy = (event.x, event.y)
        self._drag_moved = False
        hit = self._node_at(event.x, event.y)
        if hit is not None and hit in self.nodes:
            self.drag_node_id = hit
            self.nodes[hit].pinned = True
            self._pan_last_xy = None
        else:
            self.drag_node_id = None
            self._pan_last_xy = (event.x, event.y)

    def _on_drag(self, event) -> None:
        if math.hypot(event.x - self._press_screen_xy[0], event.y - self._press_screen_xy[1]) > 4:
            self._drag_moved = True
        if self.drag_node_id is not None and self.drag_node_id in self.nodes:
            wx, wy = self.screen_to_world(event.x, event.y)
            node = self.nodes[self.drag_node_id]
            node.x, node.y = wx, wy
            self._temperature = max(self._temperature, 0.35)
            self.draw()
            self._start_simulation()
        elif self._pan_last_xy is not None:
            dx = event.x - self._pan_last_xy[0]
            dy = event.y - self._pan_last_xy[1]
            self.pan_x += dx
            self.pan_y += dy
            self._pan_last_xy = (event.x, event.y)
            self.draw()

    def _on_release(self, event) -> None:
        clicked_id = self.drag_node_id
        if clicked_id is not None and clicked_id in self.nodes:
            self.nodes[clicked_id].pinned = False
        self.drag_node_id = None
        self._pan_last_xy = None
        if clicked_id is not None and not self._drag_moved:
            hit = self._node_at(event.x, event.y)
            if hit == clicked_id:
                self.on_open_note(clicked_id)

    def _on_mousewheel(self, event) -> None:
        factor = 1.12 if event.delta > 0 else (1.0 / 1.12)
        self._zoom_at(event.x, event.y, factor)

    def _zoom_at(self, sx: float, sy: float, factor: float) -> None:
        wx_before, wy_before = self.screen_to_world(sx, sy)
        self.zoom = max(0.28, min(3.2, self.zoom * factor))
        sx_after, sy_after = self.world_to_screen(wx_before, wy_before)
        self.pan_x += sx - sx_after
        self.pan_y += sy - sy_after
        self.draw()

    # -------------------------------------------------------------- rendering
    def _node_fill_color(self, node: GraphNode, is_dark: bool, is_mono: bool) -> str:
        if node.cluster < 0:
            return resolve(Colors.text_faint)
        if is_mono:
            palette = _MONO_CLUSTER_DARK if is_dark else _MONO_CLUSTER_LIGHT
        else:
            palette = _CLUSTER_COLORS_DARK if is_dark else _CLUSTER_COLORS_LIGHT
        return palette[node.cluster % len(palette)]

    def draw(self) -> None:
        c = self.canvas
        c.delete("all")
        bg = resolve(Colors.bg)
        c.configure(bg=bg)

        sub_nodes, sub_edges = self._visible_subgraph()
        if not sub_nodes:
            w = max(c.winfo_width(), 400)
            h = max(c.winfo_height(), 300)
            c.create_text(
                w / 2,
                h / 2,
                text="No matching notes in graph",
                fill=resolve(Colors.text_faint),
                font=Fonts.body,
            )
            return

        is_dark = ctk.get_appearance_mode() == "Dark"
        is_mono = current_color_theme() == "monochrome"
        focus_id = self.hover_node_id if self.hover_node_id is not None else self.active_note_id
        focus_neighbors = sub_nodes[focus_id].neighbors if focus_id in sub_nodes else set()

        edge_default = resolve(Colors.border)
        edge_highlight = resolve(Colors.primary)
        text_color = resolve(Colors.text)
        text_sub = resolve(Colors.text_sub)
        text_faint = resolve(Colors.text_faint)
        ring_color = resolve(Colors.primary)
        card_bg = resolve(Colors.card)

        # 1. Draw edges
        for u_id, v_id in sub_edges:
            u = sub_nodes[u_id]
            v = sub_nodes[v_id]
            x1, y1 = self.world_to_screen(u.x, u.y)
            x2, y2 = self.world_to_screen(v.x, v.y)
            is_connected_to_focus = focus_id is not None and (u_id == focus_id or v_id == focus_id)
            color = edge_highlight if is_connected_to_focus else edge_default
            width = 2.2 if is_connected_to_focus else 1.2
            c.create_line(x1, y1, x2, y2, fill=color, width=width, capstyle=tk.ROUND)

        # 2. Draw nodes & titles
        q = self.filter_query.casefold()
        for nid, node in sorted(sub_nodes.items(), key=lambda item: (item[0] == focus_id, item[1].degree)):
            sx, sy = self.world_to_screen(node.x, node.y)
            r = max(4.5, node.radius * self.zoom)
            is_focus = nid == focus_id
            is_active = nid == self.active_note_id
            is_neighbor = nid in focus_neighbors
            is_match = bool(q and q in node.title.casefold())

            fill = self._node_fill_color(node, is_dark, is_mono)
            if self.hover_node_id is not None and not (is_focus or is_neighbor or is_active):
                fill = edge_default

            # Outer halo for active note, hovered note, or filter match
            if is_active or is_focus or is_match:
                halo_r = r + 4.5
                c.create_oval(
                    sx - halo_r,
                    sy - halo_r,
                    sx + halo_r,
                    sy + halo_r,
                    outline=ring_color,
                    width=2.0 if is_active or is_focus else 1.5,
                )

            c.create_oval(
                sx - r,
                sy - r,
                sx + r,
                sy + r,
                fill=fill,
                outline=card_bg,
                width=1.5,
            )

            # Show labels when zoomed in, or for active/hovered/neighbor/important nodes
            show_label = (
                self.zoom >= 0.65
                or is_focus
                or is_active
                or is_neighbor
                or is_match
                or len(sub_nodes) <= 35
            )
            if show_label:
                if is_focus or is_active or is_match:
                    lbl_color = text_color
                    lbl_font = Fonts.small_bold
                elif self.hover_node_id is not None and not is_neighbor:
                    lbl_color = text_faint
                    lbl_font = Fonts.small
                else:
                    lbl_color = text_sub
                    lbl_font = Fonts.small
                c.create_text(
                    sx,
                    sy + r + 10,
                    text=node.title,
                    fill=lbl_color,
                    font=lbl_font,
                    anchor="n",
                )

