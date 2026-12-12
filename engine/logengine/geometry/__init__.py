"""Parametrinen geometria (mm): seinien geometria, liitostopologia, hirsikertojen korkeusjako, pohjamuodot,
katto ja pinta-alat.

Ks. docs/GEOMETRY_ENGINE.md. Moduulit ovat puhtaita funktioita: ei satunnaisuutta, ei I/O:ta.
"""
from .courses import CourseSlot, WallLayout, compute_layouts
from .rounding import fmt_mm, r1, r6
from .topology import JointInfo, Notch, Topology, WallEnd, analyze_topology
from .walls import TOL_MM, WallGeom, build_wall_geoms, drop_overlapping_walls

__all__ = [
    "CourseSlot", "WallLayout", "compute_layouts",
    "fmt_mm", "r1", "r6",
    "JointInfo", "Notch", "Topology", "WallEnd", "analyze_topology",
    "TOL_MM", "WallGeom", "build_wall_geoms", "drop_overlapping_walls",
]
