"""Small real-engine compatibility check against a disposable store."""
import tempfile
from pathlib import Path
import relate

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "probe.rl"
    conn = relate.connect(str(path))
    conn.autocommit = False
    try:
        conn.execute("CREATE (m:Module {id:$mid, values:$values})-[:PROVIDES]->(c:Capability {id:$cid})", {"mid":"m1","values":[1,2],"cid":"move"})
        conn.commit()
        for query in [
            "MATCH (m:Module)-[r:PROVIDES]->(c:Capability) RETURN m.id AS mid, m.values AS vals, type(r) AS relation, c.id AS cid",
            "MATCH (n) RETURN labels(n) AS labels, properties(n) AS properties ORDER BY properties.id",
            "MATCH (a)-[r]->(b) RETURN a.id AS source, b.id AS target, type(r) AS relation",
        ]:
            print(list(conn.execute(query)))
    finally:
        conn.close()
    check = relate.connect(str(path))
    try:
        print(check.execute("MATCH (n) RETURN count(n) AS total").single())
    finally:
        check.close()
    print(path.exists(), relate.__version__)
