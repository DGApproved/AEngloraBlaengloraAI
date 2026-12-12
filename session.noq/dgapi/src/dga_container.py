#!/usr/bin/env python3
import argparse, base64, hashlib, json, mimetypes, os, time, random
from pathlib import Path

MAGIC = "DGA/1"
FORMAT_NAME = "DGApproved"
FORMAT_VERSION = 1

def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")

def _json_line(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

class DGAFile:
    """Append-oriented DGApproved container.

    mode='r'  read-only: inspect/verify only
    mode='a'  append: existing container required
    mode='w'  create: refuses to overwrite an existing non-empty container
    """
    def __init__(self, path, mode="r", seed=None):
        self.path = Path(path)
        self.mode = mode
        if mode not in {"r", "a", "w"}:
            raise ValueError("DGA mode must be r, a, or w")
        if mode == "w":
            if self.path.exists() and self.path.stat().st_size:
                raise FileExistsError(f"Refusing to overwrite existing DGA: {self.path}")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            header = {
                "type": "header", "format": FORMAT_NAME, "version": FORMAT_VERSION,
                "created": _now(), "seed": seed, "append_only": True,
            }
            self.path.write_text(MAGIC + "\n" + _json_line(header) + "\n", encoding="utf-8")
        self._validate_header()
        if mode == "a" and not self.path.exists():
            raise FileNotFoundError(self.path)

    def _validate_header(self):
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        with self.path.open("r", encoding="utf-8", errors="strict") as f:
            magic = f.readline().rstrip("\n")
            if magic != MAGIC:
                raise ValueError(f"Not a {MAGIC} container")
            header = json.loads(f.readline())
            if header.get("format") != FORMAT_NAME or int(header.get("version", 0)) != FORMAT_VERSION:
                raise ValueError("Unsupported DGA header")

    def records(self):
        with self.path.open("r", encoding="utf-8", errors="strict") as f:
            f.readline()
            f.readline()
            for line_no, raw in enumerate(f, 3):
                raw = raw.strip()
                if not raw:
                    continue
                obj = json.loads(raw)
                obj.setdefault("_line", line_no)
                yield obj

    def append(self, *, name, kind, data, mime=None, provenance=None,
               supersedes=None, metadata=None):
        if self.mode != "a":
            raise PermissionError("DGA opened read-only; reopen with mode='a' to append")
        if kind not in {"text", "json", "binary"}:
            raise ValueError("kind must be text, json, or binary")

        if kind == "binary":
            raw = bytes(data)
            stored = base64.b64encode(raw).decode("ascii")
            encoding = "base64"
        elif kind == "json":
            stored = data
            raw = _json_line(data).encode("utf-8")
            encoding = "json"
        else:
            stored = str(data)
            raw = stored.encode("utf-8")
            encoding = "utf-8"

        digest = hashlib.sha256(raw).hexdigest()
        record_id = f"sha256:{digest[:24]}"
        record = {
            "type": "record", "id": record_id, "created": _now(),
            "name": str(name), "kind": kind,
            "mime": mime or ("application/json" if kind == "json" else
                             "application/octet-stream" if kind == "binary" else "text/plain"),
            "encoding": encoding, "sha256": digest, "bytes": len(raw),
            "provenance": provenance, "supersedes": supersedes,
            "metadata": metadata or {}, "data": stored,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(_json_line(record) + "\n")
        return record_id

    def get(self, record_id):
        for rec in self.records():
            if rec.get("id") == record_id:
                return rec
        return None

    def verify(self):
        checked = 0
        errors = []
        for rec in self.records():
            if rec.get("type") != "record":
                continue
            try:
                kind = rec.get("kind")
                if kind == "binary":
                    raw = base64.b64decode(rec.get("data", ""), validate=True)
                elif kind == "json":
                    raw = _json_line(rec.get("data")).encode("utf-8")
                else:
                    raw = str(rec.get("data", "")).encode("utf-8")
                got = hashlib.sha256(raw).hexdigest()
                if got != rec.get("sha256"):
                    errors.append(f"{rec.get('id','?')}: hash mismatch")
                checked += 1
            except Exception as exc:
                errors.append(f"{rec.get('id','?')}: {exc}")
        return checked, errors

def cmd_init(args):
    DGAFile(args.path, "w", seed=args.seed)
    print(args.path)

def cmd_add_text(args):
    dga = DGAFile(args.path, "a")
    rid = dga.append(name=args.name, kind="text", data=args.text,
                     mime=args.mime, provenance=args.provenance,
                     supersedes=args.supersedes)
    print(rid)
    _maybe_mitosis(args)

def cmd_add_file(args):
    p = Path(args.file)
    raw = p.read_bytes()
    try:
        text = raw.decode("utf-8")
        kind, data = "text", text
    except UnicodeDecodeError:
        kind, data = "binary", raw
    mime = args.mime or mimetypes.guess_type(p.name)[0]
    dga = DGAFile(args.path, "a")
    rid = dga.append(name=args.name or p.name, kind=kind, data=data,
                     mime=mime, provenance=args.provenance,
                     supersedes=args.supersedes,
                     metadata={"source_filename": p.name})
    print(rid)
    _maybe_mitosis(args)

def cmd_list(args):
    dga = DGAFile(args.path, "r")
    for rec in dga.records():
        if rec.get("type") == "record":
            print(f"{rec.get('id')}  {rec.get('kind'):6}  {rec.get('bytes',0):8}  {rec.get('name')}")

def cmd_get(args):
    dga = DGAFile(args.path, "r")
    rec = dga.get(args.id)
    if rec is None:
        raise SystemExit("record not found")
    if rec.get("kind") == "binary":
        data = base64.b64decode(rec["data"])
        if args.output:
            Path(args.output).write_bytes(data)
        else:
            print(base64.b64encode(data).decode("ascii"))
    elif rec.get("kind") == "json":
        print(json.dumps(rec.get("data"), ensure_ascii=False, indent=2))
    else:
        if args.output:
            Path(args.output).write_text(str(rec.get("data","")), encoding="utf-8")
        else:
            print(rec.get("data",""))

def cmd_verify(args):
    checked, errors = DGAFile(args.path, "r").verify()
    print(f"checked={checked} errors={len(errors)}")
    for err in errors:
        print(err)
    raise SystemExit(1 if errors else 0)

def _parent_digest(path):
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _mutation_text(parent_hash, child_name):
    seed = hashlib.sha256((parent_hash + "|" + child_name).encode()).hexdigest()
    token = f"[PRNG_MUTATION:{seed[:16]}]"
    return (token * ((212 // len(token)) + 2))[:212]

def mitosis(path, byte_limit=None, mutate=False):
    src = Path(path)
    if not src.is_file(): raise FileNotFoundError(src)
    if byte_limit is not None and src.stat().st_size <= byte_limit: return None
    dga = DGAFile(src, "r")
    records = [r for r in dga.records() if r.get("type") == "record"]
    if len(records) < 2: return None
    # Do not divide the same parent repeatedly.
    for r in dga.records():
        if r.get("type") == "mitosis": return None
    lock = Path(str(src) + ".mitosis.lock")
    fd = None
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd); fd = None
        parent_hash = _parent_digest(src)
        a = src.with_name(src.stem + ".A.dga")
        b = src.with_name(src.stem + ".B.dga")
        if a.exists() or b.exists():
            raise FileExistsError("mitosis child already exists")
        DGAFile(a, "w", seed=f"mitosis:{parent_hash}:A")
        DGAFile(b, "w", seed=f"mitosis:{parent_hash}:B")
        split = (len(records) + 1) // 2
        for child, subset, label in ((a, records[:split], "A"), (b, records[split:], "B")):
            # Preserve inherited record bytes/ids exactly; lineage is additive.
            with child.open("a", encoding="utf-8") as f:
                for rec in subset: f.write(_json_line({k:v for k,v in rec.items() if k != "_line"}) + "\n")
            cdga = DGAFile(child, "a")
            cdga.append(name="mitosis_lineage", kind="text",
                        data=f"child={label}; parent={src.name}; parent_hash={parent_hash}",
                        provenance="DGA_MITOSIS", supersedes=parent_hash,
                        metadata={"parent":src.name,"child":label,"division":"deterministic-half"})
            if mutate:
                cdga.append(name="lineage_mutation", kind="text",
                            data=_mutation_text(parent_hash, child.name),
                            provenance="DGA_MITOSIS_PRNG_MUTATION", supersedes=parent_hash,
                            metadata={"derived_mutation":True,"characters":212})
        with src.open("a", encoding="utf-8") as f:
            f.write(_json_line({"type":"mitosis","created":_now(),"parent_hash":parent_hash,
                                "children":[a.name,b.name],"mutation":bool(mutate)}) + "\n")
        return a, b
    finally:
        if fd is not None:
            try: os.close(fd)
            except Exception: pass
        try: lock.unlink()
        except Exception: pass

def _maybe_mitosis(args):
    limit = getattr(args, "mitosis_limit", None)
    if limit is None:
        try: limit = int(os.environ.get("DGA_MITOSIS_BYTES", str(16 * 1024 * 1024)))
        except Exception: limit = 16 * 1024 * 1024
    result = mitosis(args.path, byte_limit=limit, mutate=getattr(args,"mitosis_mutate",False))
    if result: print("MITOSIS=" + ",".join(str(x) for x in result))

def cmd_mitosis(args):
    result = mitosis(args.path, byte_limit=args.limit, mutate=args.mutate)
    if result is None: print("mitosis=not-needed")
    else: print("children=" + ",".join(str(x) for x in result))

def main():
    ap = argparse.ArgumentParser(description="AItech DGApproved (.dga) evolving container")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init"); p.add_argument("path"); p.add_argument("--seed"); p.set_defaults(func=cmd_init)
    p = sub.add_parser("add-text")
    p.add_argument("path"); p.add_argument("name"); p.add_argument("text")
    p.add_argument("--mime"); p.add_argument("--provenance"); p.add_argument("--supersedes")
    p.add_argument("--mitosis-limit", type=int); p.add_argument("--mitosis-mutate", action="store_true")
    p.set_defaults(func=cmd_add_text)
    p = sub.add_parser("add-file")
    p.add_argument("path"); p.add_argument("file"); p.add_argument("--name")
    p.add_argument("--mime"); p.add_argument("--provenance"); p.add_argument("--supersedes")
    p.add_argument("--mitosis-limit", type=int); p.add_argument("--mitosis-mutate", action="store_true")
    p.set_defaults(func=cmd_add_file)
    p = sub.add_parser("list"); p.add_argument("path"); p.set_defaults(func=cmd_list)
    p = sub.add_parser("get"); p.add_argument("path"); p.add_argument("id"); p.add_argument("--output"); p.set_defaults(func=cmd_get)
    p = sub.add_parser("verify"); p.add_argument("path"); p.set_defaults(func=cmd_verify)
    p = sub.add_parser("mitosis"); p.add_argument("path"); p.add_argument("--limit", type=int); p.add_argument("--mutate", action="store_true"); p.set_defaults(func=cmd_mitosis)
    args = ap.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
