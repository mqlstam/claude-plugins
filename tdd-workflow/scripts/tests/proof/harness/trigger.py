"""When the proof workflow judges a change, and its one verdict (INTERFACE.md section 7).

The workflow runs on every pull request, every merge group and every push to main. Its
first job asks this script whether the change touches a file a world loads or runs; the
seed shards and the mutations run only then, and its last job gives the verdict either
way, so that it can be a required check.

The files a world loads or runs are computed, not listed: from the harness's own modules
(this one aside) and the rule `mutations.load` copies, every local module each imports (a package by every
file in it) and every script of tdd-workflow/scripts it names outside its docstrings (a
script run as a subprocess is named), then the same for each Python file reached, by AST.
An import that names no local file and no module of Python's standard library, and an
import whose name is not written out, stop it: the set would be incomplete. A pinned world
that is a unit test (`unit:<module...>` in mutations.py) runs its module of the tests
directory and every module of that directory it imports, which are judged too.

    python3 trigger.py BASE HEAD   `run=true` or `run=false`, from the files
                                   `git diff BASE...HEAD` names: printed, and appended to
                                   the file $GITHUB_OUTPUT names when it is set. A failure
                                   writes nothing there and exits non-zero.
    python3 trigger.py verdict     exit 0 when the jobs in $NEEDS (the workflow's `needs`
                                   as JSON) say the decision passed with `run` exactly
                                   `true` or `false`, and with `true` the jobs it starts
                                   all passed
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
SCRIPTS = HARNESS.parents[2]
ROOT = SCRIPTS.parents[1]
RULE = SCRIPTS / "verify_verdict.py"
# Judged whenever they change, beside what a world loads: the suite itself (its page, the
# oracle's notes, the harness), the script that writes the receipts the harness's own
# imitate, and this workflow.
ALWAYS = ("tdd-workflow/scripts/tests/proof/", "tdd-workflow/scripts/verify-state.py",
          ".github/workflows/tdd-workflow-proof.yml")
# Loaded by path rather than by name: `mutations.load` copies the rule and loads the copy.
BY_PATH = {HARNESS / "mutations.py": RULE}
DYNAMIC = {("importlib", "import_module"), ("importlib.util", "spec_from_file_location"),
           (None, "__import__"), ("importlib", "__import__")}


class Unresolved(Exception):
    """An import the computation cannot follow: the set would be incomplete."""


def docstrings(tree):
    return {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef))
            and node.body and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)}


def called(node):
    """(module, name) of a call's function as written: `importlib.import_module` gives
    ("importlib", "import_module"), `__import__` gives (None, "__import__")."""
    func = node.func
    if isinstance(func, ast.Name):
        return None, func.id
    if isinstance(func, ast.Attribute):
        parts, value = [func.attr], func.value
        while isinstance(value, ast.Attribute):
            parts.append(value.attr)
            value = value.value
        if isinstance(value, ast.Name):
            parts.append(value.id)
            return ".".join(reversed(parts[1:])), parts[0]
    return None, None


def module_files(name, places):
    """The local files an import of `name` loads, searched in `places` in order: a module's
    file, or every Python file of a package; None when no place holds it."""
    first = name.split(".")[0]
    for place in places:
        if (place / f"{first}.py").is_file():
            return [place / f"{first}.py"]
        package = place / first
        if (package / "__init__.py").is_file():
            return sorted(package.rglob("*.py"))
    return None


def reached(roots=None, scripts=SCRIPTS, by_path=None):
    """Every file under `scripts` that a world loads or runs, from `roots` (the harness's
    modules and the rule), by AST. Unresolved when an import names neither a local file nor
    a standard module, or a dynamic import's name is not written out."""
    roots = list(roots if roots is not None else [
        *(path for path in sorted(HARNESS.glob("*.py")) if path.name != "trigger.py"), RULE])
    by_path = BY_PATH if by_path is None else by_path
    files = {path.name: path for path in scripts.iterdir() if path.is_file()}
    todo, seen, found = list(roots), set(), set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = docstrings(tree)
        # A script's own directory comes first on its path; mutations.load adds the scripts.
        places = [path.parent, scripts]
        hits = []
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = path.parent
                    for _ in range(node.level - 1):
                        base = base.parent
                    target = base / (node.module or "").replace(".", "/")
                    local = ([target.with_suffix(".py")] if target.with_suffix(".py").is_file()
                             else sorted(target.rglob("*.py")) if target.is_dir() else None)
                    if not local:
                        raise Unresolved(f"{path}: relative import of {node.module!r}")
                    hits += local
                    continue
                names = [node.module]
            elif isinstance(node, ast.Call) and called(node) in DYNAMIC:
                argument = node.args[0] if node.args else None
                if called(node)[1] == "spec_from_file_location":
                    if path not in by_path:
                        raise Unresolved(f"{path}:{node.lineno}: a module loaded by path")
                    hits.append(by_path[path])
                elif isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    names = [argument.value]
                else:
                    raise Unresolved(f"{path}:{node.lineno}: an import whose name is not "
                                     "written out")
            elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and id(node) not in skip):
                hits += [files[word] for word in files if word in node.value
                         and _named(node.value, word)]
            for name in names:
                local = module_files(name, places)
                if local is not None:
                    hits += local
                elif name.split(".")[0] not in sys.stdlib_module_names:
                    raise Unresolved(f"{path}:{node.lineno}: import {name!r} is neither a "
                                     "local file nor a standard module")
        for hit in hits:
            if scripts in hit.parents or hit.parent == scripts:
                found.add(hit)
            if hit.suffix == ".py":
                todo.append(hit)
    return found


def _named(text, word):
    """`word` stands in `text` as a name of its own, not inside a longer one."""
    at = text.find(word)
    while at >= 0:
        before = text[at - 1] if at else " "
        after = text[at + len(word)] if at + len(word) < len(text) else " "
        if not (before.isalnum() or before in "_.-") and not (after.isalnum() or after in "_.-"):
            return True
        at = text.find(word, at + 1)
    return False


def unit_tests(mutations_file=HARNESS / "mutations.py", tests=SCRIPTS / "tests"):
    """The test modules section 6's unit witnesses run: each `unit:<module...>` that
    mutations.py writes out, and every module of the tests directory those import, by
    AST (the harness's own and the scripts are in `reached`)."""
    todo = [tests / f"{node.value[len('unit:'):].split('.')[0]}.py"
            for node in ast.walk(ast.parse(mutations_file.read_text(encoding="utf-8")))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.startswith("unit:") and len(node.value) > len("unit:")]
    found = set()
    while todo:
        path = todo.pop()
        if path in found or not path.is_file():
            continue
        found.add(path)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) and node.module
                     else [])
            for name in names:
                todo += module_files(name, [tests]) or []
    return found


def judged(paths, reach=None):
    """Whether a change to these repository paths is one the proof workflow judges."""
    reach = (reached() | unit_tests()) if reach is None else reach
    files = {path.relative_to(ROOT).as_posix() for path in reach}
    return any(path in files or path.startswith(ALWAYS[0]) or path in ALWAYS[1:]
               for path in paths)


def changed(base, head, repo=ROOT):
    """The files `git diff base...head` names, or None when base is not a commit there (a
    new branch, a first push): then nothing can be left out."""
    if not base or set(base) == {"0"}:
        return None
    known = subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], cwd=repo,
                           capture_output=True)
    if known.returncode:
        return None
    diff = subprocess.run(["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
                          cwd=repo, capture_output=True, text=True, check=True)
    return diff.stdout.split()


# The jobs the decision starts when it answers `run=true`.
STARTED = ("plan", "seeds", "mutations")


def verdict(needs):
    """The last job, as {job: why it is red}: the decision passed and answered `run`
    exactly `true` or `false` (a decision that failed, or whose answer was lost, leaves the
    jobs skipped and proves nothing), and with `true` the jobs it starts all passed; any
    other job that ran passed."""
    results = {name: job.get("result") for name, job in needs.items()}
    bad = {name: result for name, result in results.items()
           if result not in ("success", "skipped")}
    decided = needs.get("changes", {}).get("outputs", {}).get("run")
    if results.get("changes") != "success":
        bad.setdefault("changes", results.get("changes"))
    elif decided not in ("true", "false"):
        bad["changes"] = f"answered run={decided!r}, neither true nor false"
    elif decided == "true":
        bad.update({name: results.get(name) for name in STARTED
                    if results.get(name) != "success"})
    return bad


def main(argv):
    if argv == ["verdict"]:
        bad = verdict(json.loads(os.environ["NEEDS"]))
        for name, result in sorted(bad.items()):
            print(f"{name}: {result}")
        print("red" if bad else "green: every job that ran passed")
        return int(bool(bad))
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    base, head = argv[:2]
    repo = Path(argv[2]) if len(argv) == 3 else ROOT
    paths = changed(base, head, repo)
    line = f"run={'true' if paths is None or judged(paths) else 'false'}"
    print(line)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
