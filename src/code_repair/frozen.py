"""Import immutable controls without importing prior Self-Refine trajectories."""
import json
import sqlite3
from contextlib import closing
from hashlib import sha256

from code_repair.store import json_text, read_json

PREVIOUS = {
    "3e356f9d8e2608ad5f40ecbd9657b7a45f92e6e1241721db7bdbc996772d6dba",
    "e67e2ff4f424294ea62c50afd2fa1dde331d944abb75978cb65bcabfa4aac382",
}


def control_digest(db):
    digest = sha256()
    for kind, key, value in db.execute(
            "SELECT kind,key,value FROM records WHERE kind IN ('calls','final','scored') ORDER BY kind,key"):
        if json.loads(key)[1] != "refine":
            digest.update(json_text([kind, key, value]).encode())
    return digest.hexdigest()


def import_controls(source, target, manifest, dataset, tasks):
    from code_repair.course import replay, require

    old = read_json(source / "manifest.json")
    require(old["protocol_sha256"] in PREVIOUS and manifest["split"] == "test", "Unknown control source")
    for field in ("config", "dataset_sha256", "image_id", "task_ids", "methods", "split", "debug_turns"):
        require(old[field] == manifest[field], f"Control mismatch: {field}")
    require(source.resolve() != target.path.resolve(), "Use a separate output directory")
    replay(source, dataset, split="test")
    uri = (source / "run.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as src:
        digest = control_digest(src)
        if target.get("meta", "manifest") is not None:
            require(control_digest(target.db) == digest, "Controls changed on resume")
            return digest
        require(target.db.execute("SELECT count(*) FROM records").fetchone()[0] == 0, "Nonempty destination")
        needed = {(key, sha256(tasks[key]["code"].encode()).hexdigest()) for key in manifest["task_ids"]}
        controls = {}
        with target.db:
            def copy(kind, key, value):
                target.db.execute("INSERT INTO records VALUES (?,?,?)", (kind, key, value))

            for kind, key, value in src.execute(
                    "SELECT kind,key,value FROM records WHERE kind IN ('calls','final','scored') ORDER BY kind,key"):
                identity = tuple(json.loads(key))
                if identity[1] == "refine":
                    continue
                if kind == "final":
                    controls[identity] = json.loads(value)["code"]
                if kind == "scored":
                    code = json.loads(value)["code"]
                    require(controls.pop(identity) == code, "Control candidate differs from its score")
                    needed.add((identity[0], sha256(code.encode()).hexdigest()))
                copy(kind, key, value)
            require(not controls, "Incomplete scores")
            for kind, key, value in src.execute(
                    "SELECT kind,key,value FROM records WHERE kind IN ('public','full')"):
                if kind == "public" or tuple(json.loads(key)) in needed:
                    copy(kind, key, value)
            require(control_digest(target.db) == digest, "Control import mismatch")
            # Commit the manifest in the same transaction for safe interruption.
            copy("meta", json_text(["manifest"]), json_text({**manifest, "controls_sha256": digest}))
    return digest
