"""Relate persistence and graph queries. Every operation owns its connection and thread."""
import json
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import relate

from .catalog import CAPABILITIES, CONFLICTS, INTERFACES, MODULES, MODULE_REQUIREMENTS, TASKS
from .manifest import DataIntegrityError, validated_module
from .profiles import GROUND_PROFILE, AssemblyProfile, validated_profile


class Repository:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connection(self) -> Iterator[relate.Connection]:
        with self._lock:
            connection = relate.connect(str(self.path))
            try:
                yield connection
            finally:
                connection.close()

    def seed(self) -> None:
        with self.connection() as conn:
            marker = next(iter(conn.execute("MATCH (s:SchemaVersion {id:'embodiment-router'}) RETURN s.version AS version")), None)
            if marker:
                if marker["version"] == 1:
                    self._migrate_profile(conn)
                    return
                if marker["version"] != 2:
                    raise RuntimeError(f"Unsupported store schema version: {marker['version']}")
                return
            existing = conn.execute("MATCH (n) RETURN count(n) AS count").single()["count"]
            if existing:
                raise RuntimeError("Existing store has no Embodiment Router schema marker; refusing to alter it")
            conn.autocommit = False
            try:
                for cap_id, label in CAPABILITIES.items():
                    conn.execute("MERGE (c:Capability {id:$id}) ON CREATE SET c.label=$label", {"id": cap_id, "label": label})
                for interface in INTERFACES:
                    conn.execute("MERGE (i:Interface {id:$id}) ON CREATE SET i.label=$label", {"id": interface, "label": interface})
                for module in MODULES:
                    conn.execute("MERGE (m:Module {id:$id}) ON CREATE SET m += $props", {"id": module["id"], "props": module})
                    for cap_id in module["provides"]:
                        conn.execute("MATCH (m:Module {id:$mid}), (c:Capability {id:$cid}) MERGE (m)-[:PROVIDES]->(c)", {"mid": module["id"], "cid": cap_id})
                    for cap_id in MODULE_REQUIREMENTS[module["kind"]]:
                        conn.execute("MATCH (m:Module {id:$mid}), (c:Capability {id:$cid}) MERGE (m)-[:REQUIRES]->(c)", {"mid": module["id"], "cid": cap_id})
                    for interface in module["interfaces"]:
                        conn.execute("MATCH (m:Module {id:$mid}), (i:Interface {id:$iid}) MERGE (m)-[:EXPOSES]->(i)", {"mid": module["id"], "iid": interface})
                    for interface in module["requires_interfaces"]:
                        conn.execute("MATCH (m:Module {id:$mid}), (i:Interface {id:$iid}) MERGE (m)-[:REQUIRES_INTERFACE]->(i)", {"mid": module["id"], "iid": interface})
                for task in TASKS:
                    conn.execute("MERGE (t:Task {id:$id}) ON CREATE SET t += $props", {"id": task["id"], "props": task})
                    for cap_id in task["required_capabilities"]:
                        conn.execute("MATCH (t:Task {id:$tid}), (c:Capability {id:$cid}) MERGE (t)-[:REQUIRES]->(c)", {"tid": task["id"], "cid": cap_id})
                for left, right in CONFLICTS:
                    conn.execute("MATCH (a:Module {id:$left}), (b:Module {id:$right}) MERGE (a)-[:CONFLICTS_WITH]->(b)", {"left": left, "right": right})
                self._insert_ground_profile(conn)
                conn.execute("CREATE (:SchemaVersion {id:'embodiment-router', version:2})")
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    @staticmethod
    def _insert_ground_profile(conn: relate.Connection) -> None:
        conn.execute("CREATE (p:AssemblyProfile {id:$id, version:$version, slots:$slots, validator_id:$validator})",
                     {"id": GROUND_PROFILE["id"], "version": GROUND_PROFILE["version"],
                      "slots": json.dumps(GROUND_PROFILE["slots"]),
                      "validator": GROUND_PROFILE["validator_id"]})
        conn.execute("MATCH (m:Module), (p:AssemblyProfile {id:'ground_mobile'}) "
                     "MERGE (m)-[:IN_PROFILE]->(p)")

    def _migrate_profile(self, conn: relate.Connection) -> None:
        """Upgrade v1 metadata without reseeding edited hardware facts or relations."""
        conn.autocommit = False
        try:
            self._insert_ground_profile(conn)
            conn.execute("MATCH (s:SchemaVersion {id:'embodiment-router'}) SET s.version=2")
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def profiles(conn: relate.Connection) -> list[tuple[AssemblyProfile, set[str]]]:
        profiles = []
        for row in conn.execute("MATCH (p:AssemblyProfile) RETURN properties(p) AS props "
                                "ORDER BY p.id LIMIT 5"):
            props = row["props"]
            try:
                props["slots"] = json.loads(props["slots"])
            except (KeyError, TypeError, ValueError) as exc:
                raise DataIntegrityError(f"Invalid profile slots JSON: {props.get('id')}") from exc
            profile = validated_profile(props)
            members = {member["id"] for member in conn.execute(
                "MATCH (m:Module)-[:IN_PROFILE]->(p:AssemblyProfile {id:$id}) "
                "RETURN m.id AS id LIMIT 1000", {"id": profile.id})}
            profiles.append((profile, members))
        return profiles

    @staticmethod
    def modules(conn: relate.Connection) -> dict[str, dict]:
        rows = conn.execute("MATCH (m:Module) RETURN properties(m) AS props ORDER BY m.id")
        result = {row["props"]["id"]: row["props"] for row in rows}
        for module in result.values():
            module["provides"] = []
            module["requires_capabilities"] = []
            module["interfaces"] = []
            module["requires_interfaces"] = []
        for row in conn.execute("MATCH (m:Module)-[:PROVIDES]->(c:Capability) RETURN m.id AS mid, c.id AS cid LIMIT 1000"):
            result[row["mid"]]["provides"].append(row["cid"])
        for row in conn.execute("MATCH (m:Module)-[:REQUIRES]->(c:Capability) RETURN m.id AS mid, c.id AS cid LIMIT 1000"):
            result[row["mid"]]["requires_capabilities"].append(row["cid"])
        for row in conn.execute("MATCH (m:Module)-[:EXPOSES]->(i:Interface) RETURN m.id AS mid, i.id AS iid LIMIT 1000"):
            result[row["mid"]]["interfaces"].append(row["iid"])
        for row in conn.execute("MATCH (m:Module)-[:REQUIRES_INTERFACE]->(i:Interface) RETURN m.id AS mid, i.id AS iid LIMIT 1000"):
            result[row["mid"]]["requires_interfaces"].append(row["iid"])
        return {module_id: validated_module(module) for module_id, module in result.items()}

    @staticmethod
    def tasks(conn: relate.Connection) -> list[dict]:
        return [row["props"] for row in conn.execute("MATCH (t:Task) RETURN properties(t) AS props ORDER BY t.id LIMIT 100")]

    @staticmethod
    def task(conn: relate.Connection, task_id: str) -> dict | None:
        row = next(iter(conn.execute("MATCH (t:Task {id:$id}) RETURN properties(t) AS props", {"id": task_id})), None)
        return row["props"] if row else None

    @staticmethod
    def required_capabilities(conn: relate.Connection, task_id: str) -> list[str]:
        return [row["id"] for row in conn.execute(
            "MATCH (:Task {id:$id})-[:REQUIRES]->(c:Capability) RETURN c.id AS id ORDER BY id",
            {"id": task_id})]

    @staticmethod
    def providers(conn: relate.Connection, capability_ids: list[str]) -> dict[str, list[str]]:
        rows = conn.execute(
            "MATCH (m:Module)-[:PROVIDES]->(c:Capability) WHERE c.id IN $ids "
            "RETURN c.id AS capability_id, m.id AS module_id ORDER BY capability_id, module_id LIMIT 1000",
            {"ids": capability_ids})
        result = {cap_id: [] for cap_id in capability_ids}
        for row in rows:
            result[row["capability_id"]].append(row["module_id"])
        return result

    @staticmethod
    def module_capabilities(conn: relate.Connection) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for row in conn.execute("MATCH (m:Module)-[:PROVIDES]->(c:Capability) RETURN m.id AS mid, c.id AS cid LIMIT 1000"):
            result.setdefault(row["mid"], set()).add(row["cid"])
        return result

    @staticmethod
    def module_requirements(conn: relate.Connection) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for row in conn.execute("MATCH (m:Module)-[:REQUIRES]->(c:Capability) RETURN m.id AS mid, c.id AS cid LIMIT 1000"):
            result.setdefault(row["mid"], set()).add(row["cid"])
        return result

    @staticmethod
    def conflicts(conn: relate.Connection) -> set[frozenset[str]]:
        return {frozenset((row["left"], row["right"])) for row in conn.execute(
            "MATCH (a:Module)-[:CONFLICTS_WITH]->(b:Module) "
            "RETURN a.id AS left, b.id AS right LIMIT 1000")}

    @staticmethod
    def graph(conn: relate.Connection) -> dict:
        current_modules = Repository.modules(conn)
        nodes = []
        for row in conn.execute("MATCH (n) WHERE n:Module OR n:Capability OR n:Interface "
                                "OR n:Task OR n:AssemblyProfile RETURN labels(n) AS labels, "
                                "properties(n) AS props ORDER BY n.id LIMIT 1000"):
            props = row["props"]
            kind = row["labels"][0].lower()
            if kind == "module":
                props = current_modules[props["id"]]
            nodes.append({"id": props["id"], "label": props.get("label", props["id"]),
                          "kind": kind, "properties": props})
        edges = [{"source": row["source"], "target": row["target"], "type": row["type"]}
                 for row in conn.execute("MATCH (a)-[r]->(b) WHERE (a:Module OR a:Capability "
                                         "OR a:Interface OR a:Task OR a:AssemblyProfile) "
                                         "AND (b:Module OR b:Capability OR b:Interface OR b:Task "
                                         "OR b:AssemblyProfile) RETURN a.id AS source, b.id AS target, "
                                         "type(r) AS type LIMIT 2000")]
        return {"nodes": nodes, "edges": edges}

    @staticmethod
    def _insert_plan(conn: relate.Connection, plan: dict, task_id: str) -> None:
            conn.execute("CREATE (p:Plan {id:$id, status:$status, payload:$payload})", {
                "id": plan["id"], "status": plan["status"], "payload": json.dumps(plan)})
            conn.execute("MATCH (p:Plan {id:$pid}), (t:Task {id:$tid}) CREATE (p)-[:FOR_TASK]->(t)",
                         {"pid": plan["id"], "tid": task_id})
            config = plan["configuration"]
            if config:
                conn.execute("CREATE (c:Configuration {id:$id, payload:$payload})", {
                    "id": config["id"], "payload": json.dumps(config)})
                conn.execute("MATCH (p:Plan {id:$pid}), (c:Configuration {id:$cid}) CREATE (p)-[:SELECTS]->(c)",
                             {"pid": plan["id"], "cid": config["id"]})
                for module_id in config["module_ids"]:
                    conn.execute("MATCH (c:Configuration {id:$cid}), (m:Module {id:$mid}) CREATE (c)-[:USES]->(m)",
                                 {"cid": config["id"], "mid": module_id})
            if plan.get("context_id"):
                conn.execute("MATCH (p:Plan {id:$pid}), (f:FaultContext {id:$fid}) CREATE (p)-[:IN_CONTEXT]->(f)",
                             {"pid": plan["id"], "fid": plan["context_id"]})

    @staticmethod
    def save_plan(conn: relate.Connection, plan: dict, task_id: str) -> None:
        conn.autocommit = False
        try:
            Repository._insert_plan(conn, plan, task_id)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def load_plan(conn: relate.Connection, plan_id: str) -> dict | None:
        row = next(iter(conn.execute("MATCH (p:Plan {id:$id}) RETURN p.payload AS payload", {"id": plan_id})), None)
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def save_run(conn: relate.Connection, run: dict, plan_id: str) -> None:
        conn.autocommit = False
        try:
            conn.execute("CREATE (r:Run {id:$id, status:$status, payload:$payload})", {
                "id": run["id"], "status": run["status"], "payload": json.dumps(run)})
            conn.execute("MATCH (r:Run {id:$rid}), (p:Plan {id:$pid}) CREATE (r)-[:EXECUTES]->(p)",
                         {"rid": run["id"], "pid": plan_id})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def load_run(conn: relate.Connection, run_id: str) -> dict | None:
        row = next(iter(conn.execute("MATCH (r:Run {id:$id}) RETURN r.payload AS payload", {"id": run_id})), None)
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def run_plan_id(conn: relate.Connection, run_id: str) -> str | None:
        row = next(iter(conn.execute(
            "MATCH (r:Run {id:$id})-[:EXECUTES]->(p:Plan) RETURN p.id AS id",
            {"id": run_id})), None)
        return row["id"] if row else None

    @staticmethod
    def load_context(conn: relate.Connection, context_id: str) -> dict | None:
        row = next(iter(conn.execute(
            "MATCH (f:FaultContext {id:$id}) RETURN f.payload AS payload",
            {"id": context_id})), None)
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def create_context(conn: relate.Connection, context: dict, plan: dict) -> None:
        conn.autocommit = False
        try:
            payload = json.dumps(context, allow_nan=False)
            conn.execute("CREATE (f:FaultContext {id:$id, revision:$revision, payload:$payload})",
                         {"id": context["id"], "revision": 1, "payload": payload})
            conn.execute("CREATE (v:ContextRevision {id:$id, revision:$revision, payload:$payload})",
                         {"id": f"{context['id']}:1", "revision": 1, "payload": payload})
            conn.execute("MATCH (f:FaultContext {id:$fid}), (v:ContextRevision {id:$vid}) "
                         "CREATE (f)-[:HAS_REVISION]->(v)",
                         {"fid": context["id"], "vid": f"{context['id']}:1"})
            conn.execute("MATCH (f:FaultContext {id:$fid}), (p:Plan {id:$pid}) "
                         "CREATE (f)-[:FROM_PLAN]->(p) CREATE (p)-[:IN_CONTEXT]->(f) "
                         "SET p.payload=$payload",
                         {"fid": context["id"], "pid": plan["id"],
                          "payload": json.dumps(plan, allow_nan=False)})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def change_context(conn: relate.Connection, context: dict) -> None:
        conn.autocommit = False
        try:
            payload = json.dumps(context, allow_nan=False)
            conn.execute("MATCH (f:FaultContext {id:$id}) SET f.revision=$revision, f.payload=$payload",
                         {"id": context["id"], "revision": context["revision"], "payload": payload})
            revision_id = f"{context['id']}:{context['revision']}"
            conn.execute("CREATE (v:ContextRevision {id:$id, revision:$revision, payload:$payload})",
                         {"id": revision_id, "revision": context["revision"], "payload": payload})
            conn.execute("MATCH (f:FaultContext {id:$fid}), (v:ContextRevision {id:$vid}) "
                         "CREATE (f)-[:HAS_REVISION]->(v)",
                         {"fid": context["id"], "vid": revision_id})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def save_replan(conn: relate.Connection, result: dict) -> None:
        conn.autocommit = False
        try:
            plan = result["plan"]
            Repository._insert_plan(conn, plan, plan["task"]["id"])
            conn.execute("CREATE (r:Replan {id:$id, status:$status, payload:$payload})",
                         {"id": result["id"], "status": result["status"],
                          "payload": json.dumps(result, allow_nan=False)})
            conn.execute("MATCH (r:Replan {id:$rid}), (p:Plan {id:$source}) "
                         "CREATE (r)-[:FROM_PLAN]->(p)",
                         {"rid": result["id"], "source": result["source_plan_id"]})
            conn.execute("MATCH (r:Replan {id:$rid}), (p:Plan {id:$produced}) "
                         "CREATE (r)-[:PRODUCED_PLAN]->(p)",
                         {"rid": result["id"], "produced": plan["id"]})
            if result["source_run_id"]:
                conn.execute("MATCH (r:Replan {id:$rid}), (run:Run {id:$runid}) "
                             "CREATE (r)-[:AFTER_RUN]->(run)",
                             {"rid": result["id"], "runid": result["source_run_id"]})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def load_replan(conn: relate.Connection, replan_id: str) -> dict | None:
        row = next(iter(conn.execute(
            "MATCH (r:Replan {id:$id}) RETURN r.payload AS payload",
            {"id": replan_id})), None)
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def save_evaluation(conn: relate.Connection, result: dict) -> None:
        conn.autocommit = False
        try:
            conn.execute("CREATE (e:Evaluation {id:$id, suite_id:$suite, status:$status, payload:$payload})",
                         {"id": result["id"], "suite": result["suite_id"],
                          "status": result["status"],
                          "payload": json.dumps(result, allow_nan=False)})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def load_evaluation(conn: relate.Connection, evaluation_id: str) -> dict | None:
        row = next(iter(conn.execute(
            "MATCH (e:Evaluation {id:$id}) RETURN e.payload AS payload",
            {"id": evaluation_id})), None)
        return json.loads(row["payload"]) if row else None

    @staticmethod
    def save_agent_run(conn: relate.Connection, run: dict) -> None:
        conn.autocommit = False
        try:
            conn.execute("CREATE (a:AgentRun {id:$id, status:$status, provider:$provider, payload:$payload})", {
                "id": run["id"], "status": run["status"], "provider": run["provider"],
                "payload": json.dumps(run, allow_nan=False)})
            if run.get("plan"):
                conn.execute("MATCH (a:AgentRun {id:$aid}), (p:Plan {id:$pid}) "
                             "CREATE (a)-[:GENERATED_PLAN]->(p)",
                             {"aid": run["id"], "pid": run["plan"]["id"]})
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @staticmethod
    def load_agent_run(conn: relate.Connection, run_id: str) -> dict | None:
        row = next(iter(conn.execute("MATCH (a:AgentRun {id:$id}) RETURN a.payload AS payload",
                                     {"id": run_id})), None)
        return json.loads(row["payload"]) if row else None
