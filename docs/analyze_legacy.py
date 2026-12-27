"""
LAB-ENGSE209-W04 : Static Analysis of coldstore_legacy.py using Python `ast`
Team: คนรักเดียว

Usage (run from the repository root):
    python docs/analyze_legacy.py                                   # print to screen
    python docs/analyze_legacy.py --out docs/static_analysis_summary.txt
    python docs/analyze_legacy.py path/to/other_file.py --out report.txt

Reports, for every top-level function:
  * start / end line and length (LOC)
  * module-level global variables it reads (R) and writes (W)
  * rough count of decision points (if, elif, for, while, except)
  * an approximate cyclomatic complexity (decisions + 1)
  * which other functions in the module it calls (for the call graph)
"""

import argparse
import ast
import contextlib
import sys
from pathlib import Path

DEFAULT_TARGET = "coldstore_legacy.py"


class FunctionAnalyzer(ast.NodeVisitor):
    """Walks one function body and collects metrics."""

    def __init__(self, module_globals, module_functions):
        self.module_globals = module_globals
        self.module_functions = module_functions
        self.declared_global = set()      # names listed in a `global` statement
        self.reads = set()
        self.writes = set()
        self.calls = []                   # in call order, may repeat
        self.counts = {"if": 0, "elif": 0, "for": 0, "while": 0, "except": 0}
        self._elif_nodes = set()          # If nodes that are really `elif`
        self.local_names = set()          # names assigned locally (not global)
        self.aliases = {}                 # local name -> global it points into
        self.alias_writes = set()         # globals mutated through an alias

    # ---- global statement -------------------------------------------------
    def visit_Global(self, node):
        self.declared_global.update(node.names)

    # ---- decision points --------------------------------------------------
    def visit_If(self, node):
        if id(node) in self._elif_nodes:
            self.counts["elif"] += 1
        else:
            self.counts["if"] += 1
        # In the AST, `elif` is an If node that is the only item of orelse.
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            self._elif_nodes.add(id(node.orelse[0]))
        self.generic_visit(node)

    def visit_For(self, node):
        self.counts["for"] += 1
        self._register_loop_alias(node)
        self.generic_visit(node)

    def visit_While(self, node):
        self.counts["while"] += 1
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        self.counts["except"] += 1
        self.generic_visit(node)

    # ---- aliases: item = global_inventory[sku] / for k, v in g.items() -----
    def _global_root(self, node):
        while isinstance(node, (ast.Subscript, ast.Call, ast.Attribute)):
            node = node.value if not isinstance(node, ast.Call) else node.func
        if isinstance(node, ast.Name) and node.id in self.module_globals:
            return node.id
        return None

    def visit_Assign(self, node):
        root = self._global_root(node.value) if isinstance(node.value, ast.Subscript) else None
        if root:
            for t in node.targets:
                if isinstance(t, ast.Name):
                    self.aliases[t.id] = root
        self.generic_visit(node)

    def _register_loop_alias(self, node):
        it = node.iter
        if (isinstance(it, ast.Call) and isinstance(it.func, ast.Attribute)
                and it.func.attr in {"items", "values"}):
            root = self._global_root(it.func.value)
            if root:
                targets = node.target.elts if isinstance(node.target, ast.Tuple) else [node.target]
                value_target = targets[-1]
                if isinstance(value_target, ast.Name):
                    self.aliases[value_target.id] = root

    # ---- function calls ---------------------------------------------------
    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in self.module_functions:
            self.calls.append(node.func.id)
        self.generic_visit(node)

    # ---- global variable usage --------------------------------------------
    def visit_Name(self, node):
        name = node.id
        if name not in self.module_globals:
            return
        if isinstance(node.ctx, ast.Store):
            if name in self.declared_global:
                self.writes.add(name)
            else:
                self.local_names.add(name)
        else:
            if name not in self.local_names:
                self.reads.add(name)

    def visit_Subscript(self, node):
        # global_inventory[sku] = ...  /  global_inventory[sku]["quantity"] += n
        # mutates the global object even without a `global` statement.
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            base = node.value
            while isinstance(base, ast.Subscript):
                base = base.value
            if isinstance(base, ast.Name) and base.id in self.module_globals:
                self.writes.add(base.id)
            elif isinstance(base, ast.Name) and base.id in self.aliases:
                self.writes.add(self.aliases[base.id])
                self.alias_writes.add(f"{self.aliases[base.id]} via '{base.id}'")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        # global_sensors.append(...) mutates the global list.
        if (isinstance(node.value, ast.Name)
                and node.value.id in self.module_globals
                and node.attr in {"append", "extend", "insert", "pop",
                                  "remove", "clear", "update"}):
            self.writes.add(node.value.id)
        self.generic_visit(node)

    @property
    def decisions(self):
        return sum(self.counts.values())


def collect_module_globals(tree):
    names = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.append(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
    return names


def literal_type(node):
    if isinstance(node, ast.Constant):
        return type(node.value).__name__
    if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant):
        return type(node.operand.value).__name__
    if isinstance(node, ast.JoinedStr):
        return "str"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return {"round": "float", "float": "float", "int": "int", "str": "str"}.get(node.func.id, "?")
    if isinstance(node, ast.Name):
        return f"(from variable '{node.id}')"
    return "expr"


def collect_record_schemas(tree):
    """Find dict literals whose keys look like InventoryItem / SensorReading."""
    schemas = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict) or not node.keys:
            continue
        keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
        if "degradation_penalty_hours" in keys and "InventoryItem" not in schemas:
            schemas["InventoryItem"] = (node.lineno,
                                        [(k.value, literal_type(v))
                                         for k, v in zip(node.keys, node.values)])
        if "reading_id" in keys and "SensorReading" not in schemas:
            schemas["SensorReading"] = (node.lineno,
                                        [(k.value, literal_type(v))
                                         for k, v in zip(node.keys, node.values)])
    return schemas


def analyze(path):
    source = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    module_globals = collect_module_globals(tree)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    func_names = {f.name for f in functions}

    results = []
    for fn in functions:
        a = FunctionAnalyzer(set(module_globals), func_names)
        for stmt in fn.body:
            a.visit(stmt)
        results.append({
            "name": fn.name,
            "start": fn.lineno,
            "end": fn.end_lineno,
            "loc": fn.end_lineno - fn.lineno + 1,
            "declared_global": sorted(a.declared_global),
            "reads": sorted(a.reads),
            "writes": sorted(a.writes),
            "counts": a.counts,
            "decisions": a.decisions,
            "complexity": a.decisions + 1,
            "calls": a.calls,
            "alias_writes": sorted(a.alias_writes),
        })
    return source, module_globals, results, collect_record_schemas(tree)


def print_report(path, source, module_globals, results, schemas):
    total_lines = len(source.splitlines())
    line = "=" * 100
    print(line)
    print("STATIC ANALYSIS SUMMARY  -  LAB-ENGSE209-W04 (Team: คนรักเดียว)")
    print(f"Target file      : {path}")
    print(f"Total lines      : {total_lines}")
    print(f"Functions        : {len(results)}")
    print(f"Module globals   : {', '.join(module_globals)}")
    print(line)

    print("\n[1] FUNCTIONS  (line range and length)")
    print(f"{'Function':<28}{'Start':>7}{'End':>7}{'LOC':>7}")
    print("-" * 49)
    for r in results:
        print(f"{r['name']:<28}{r['start']:>7}{r['end']:>7}{r['loc']:>7}")
    print("-" * 49)
    print(f"{'Total LOC inside functions':<42}{sum(r['loc'] for r in results):>7}")

    print("\n[2] GLOBAL VARIABLES USED BY EACH FUNCTION  (R = read, W = write/mutate)")
    print("-" * 100)
    for r in results:
        usage = []
        for g in module_globals:
            flags = ("R" if g in r["reads"] else "") + ("W" if g in r["writes"] else "")
            if flags:
                usage.append(f"{g}[{flags}]")
        decl = ", ".join(r["declared_global"]) or "-"
        print(f"{r['name']:<28} uses: {', '.join(usage) or '-'}")
        print(f"{'':<28} `global` stmt: {decl}")
        if r["alias_writes"]:
            print(f"{'':<28} hidden write through alias: {', '.join(r['alias_writes'])}")
    print("-" * 100)

    print("\n[3] DECISION POINTS  (rough count per function)")
    hdr = f"{'Function':<28}{'if':>5}{'elif':>6}{'for':>5}{'while':>7}{'except':>8}{'Total':>7}{'CC~':>6}"
    print(hdr)
    print("-" * len(hdr))
    for r in results:
        c = r["counts"]
        print(f"{r['name']:<28}{c['if']:>5}{c['elif']:>6}{c['for']:>5}{c['while']:>7}"
              f"{c['except']:>8}{r['decisions']:>7}{r['complexity']:>6}")
    print("-" * len(hdr))
    print("CC~ = approximate cyclomatic complexity = decision points + 1")

    print("\n[4] INTERNAL CALL GRAPH  (caller -> callee, in call order)")
    print("-" * 100)
    for r in results:
        if r["calls"]:
            print(f"{r['name']:<28} -> {', '.join(r['calls'])}")
    callers_of_save = [r["name"] for r in results if "save_data_to_disk" in r["calls"]]
    n_save = sum(r["calls"].count("save_data_to_disk") for r in results)
    print("-" * 100)
    print(f"save_data_to_disk() is called {n_save} times from: {', '.join(callers_of_save)}")

    print("\n[5] DATA RECORDS FOUND IN DICT LITERALS (for the ER diagram)")
    for name, (lineno, fields) in schemas.items():
        print(f"\n  {name}  (first dict literal at line {lineno})")
        for key, typ in fields:
            print(f"    - {key:<28} {typ}")

    print("\n[6] TOP HOTSPOTS BY SIZE AND COMPLEXITY")
    ranked = sorted(results, key=lambda r: (r["complexity"], r["loc"]), reverse=True)
    for i, r in enumerate(ranked[:3], 1):
        print(f"  {i}. {r['name']:<26} LOC={r['loc']:<4} decisions={r['decisions']:<3} "
              f"writes={', '.join(r['writes']) or '-'}")
    print("\n" + line)


def main():
    parser = argparse.ArgumentParser(description="Static analysis of a legacy Python file")
    parser.add_argument("target", nargs="?", default=DEFAULT_TARGET)
    parser.add_argument("--out", help="write the report to this file (UTF-8)")
    args = parser.parse_args()

    if not Path(args.target).exists():
        print(f"File not found: {args.target}. Run this script from the repository root.")
        sys.exit(1)

    result = analyze(args.target)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh, contextlib.redirect_stdout(fh):
            print_report(args.target, *result)
        print(f"Report written to {args.out}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print_report(args.target, *result)


if __name__ == "__main__":
    main()
