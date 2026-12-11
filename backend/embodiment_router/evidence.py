"""Compact snapshots of actual graph facts used in a planning or execution decision."""
from datetime import datetime, timezone

import relate

from .profiles import AssemblyProfile


def decision_evidence(conn: relate.Connection, task_id: str, module_ids: list[str],
                      profile: AssemblyProfile, task_goal_source: str,
                      context_overlay: dict | None = None) -> dict:
    """Read edge triples directly; saved task requirements are described separately."""
    task_edges = [
        {"source": row["source"], "relation": "REQUIRES", "target": row["target"]}
        for row in conn.execute(
            "MATCH (t:Task {id:$id})-[:REQUIRES]->(c:Capability) "
            "RETURN t.id AS source, c.id AS target ORDER BY target",
            {"id": task_id})
    ]
    module_edges = [
        {"source": row["source"], "relation": row["relation"], "target": row["target"]}
        for row in conn.execute(
            "MATCH (m:Module)-[r]->(n) WHERE m.id IN $ids "
            "RETURN m.id AS source, type(r) AS relation, n.id AS target "
            "ORDER BY source, relation, target",
            {"ids": sorted(set(module_ids))})
    ]
    return {
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "task_goal_source": task_goal_source,
        "hardware_source": "current_relate_graph",
        "context_overlay": context_overlay,
        "profile": profile.model_dump(),
        "current_task_requirement_edges": task_edges,
        "edges": module_edges,
    }
