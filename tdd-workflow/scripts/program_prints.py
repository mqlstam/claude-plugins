"""Whether an inline program (`python3 -c`, `node -e`, a heredoc) prints its whole environment.

A program often copies its environment for a child process, names it in a text, or reads one
variable; none of those shows it. So this follows the environment as a VALUE into a print:
Python through Python's own parser, JavaScript in one pass over its names and brackets. What
cannot be read passes: the mask on a tool's output (secret-output-mask.py) stands behind this.
Both take time in step with the length of the program.
"""
from __future__ import annotations

import ast
import re
from typing import NamedTuple

# Longer than any program typed into a command; past it nothing is read.
MOST = 200_000


def shows_whole(code: str, python: bool) -> bool:
    if len(code) > MOST or ("environ" if python else "process.env") not in code:
        return False
    return _python(code) if python else _javascript(code)


# ---------------------------------------------------------------------------
# Python
# ---------------------------------------------------------------------------

# Calls that hand on what they are given; any other call gets it as an argument and shows nothing.
_PASS_ON = {"dict", "str", "repr", "list", "sorted", "tuple", "set", "dumps", "pformat", "format", "join", "copy", "items",
            "values", "map", "filter"}
_PRINTS = {"print", "pprint", "pp"}


def _name(func: ast.expr) -> str:
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""


class _Python(ast.NodeVisitor):
    """Statements in their order, so that a name given another value is no longer the environment."""

    def __init__(self):
        self.shown = False
        self.whole: set[str] = set()  # names that hold the environment
        self.value: set[str] = set()  # names a loop over it gives a value of it
        self.keys: set[str] = set()  # names a loop over it gives one of its names

    def environment(self, x: ast.expr) -> bool:
        """`os.environ`, a name for it, or a copy of it."""
        if isinstance(x, ast.Attribute):
            return x.attr in ("environ", "environb") and isinstance(x.value, ast.Name) and x.value.id == "os"
        if isinstance(x, ast.Name):
            return x.id in self.whole
        if isinstance(x, ast.Call):
            if isinstance(x.func, ast.Attribute) and x.func.attr == "copy":
                return self.environment(x.func.value)
            return _name(x.func) == "dict" and bool(x.args) and self.environment(x.args[0])
        return isinstance(x, ast.Dict) and any(k is None and self.environment(v) for k, v in zip(x.keys, x.values))

    def pairs(self, x: ast.expr) -> bool:
        """Its items or values, also sorted."""
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in ("items", "values"):
            return self.environment(x.func.value)
        return isinstance(x, ast.Call) and _name(x.func) in ("sorted", "list", "tuple", "dict") and bool(x.args) and self.pairs(x.args[0])

    def holds(self, x: ast.AST | None) -> bool:
        """Whether the text made of this expression holds the values of the environment."""
        if x is None:
            return False
        if self.pairs(x) or isinstance(x, ast.expr) and self.environment(x):
            return True
        if isinstance(x, ast.Name):
            return x.id in self.value
        if isinstance(x, ast.Subscript):  # `os.environ[k]` in a loop over its names; `os.environ["PORT"]` is one
            return self.key(x.slice) if self.environment(x.value) else self.holds(x.value)
        if isinstance(x, ast.Call):
            name = _name(x.func)
            if name == "get" and isinstance(x.func, ast.Attribute) and self.environment(x.func.value):
                return bool(x.args) and self.key(x.args[0])
            if name not in _PASS_ON:
                return False
            if name in ("list", "sorted", "tuple", "set", "join", "map", "filter") and x.args and self.environment(x.args[-1]):
                return False  # going through a mapping gives its names
            return any(self.holds(a) for a in x.args) or isinstance(x.func, ast.Attribute) and self.holds(x.func.value)
        if isinstance(x, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            before = set(self.whole), set(self.value), set(self.keys)
            for g in x.generators:
                self.loop(g.target, g.iter)
            made = [x.key, x.value] if isinstance(x, ast.DictComp) else [x.elt]
            found = any(self.holds(e) for e in made)
            self.whole, self.value, self.keys = before
            return found
        if isinstance(x, ast.Starred):
            return self.holds(x.value) and not self.environment(x.value)
        if isinstance(x, (ast.JoinedStr, ast.FormattedValue, ast.BinOp, ast.BoolOp, ast.IfExp, ast.Tuple, ast.List, ast.Set, ast.Dict, ast.NamedExpr)):
            return any(self.holds(c) for c in ast.iter_child_nodes(x))
        return False

    def key(self, x: ast.expr) -> bool:
        return isinstance(x, ast.Name) and x.id in self.keys

    def loop(self, target: ast.expr, over: ast.expr) -> None:
        """What a loop's names hold: the last one of `k, v` a value, the one name over the mapping itself a key."""
        names = [n.id for n in ast.walk(target) if isinstance(n, ast.Name)]
        self.forget(*names)
        if names and self.pairs(over):
            self.value.add(names[-1])
        elif names and (self.environment(over) or isinstance(over, ast.Call) and (
                _name(over.func) in ("sorted", "list") and over.args and self.environment(over.args[0])
                or _name(over.func) == "keys" and self.environment(over.func.value))):
            self.keys.add(names[-1])

    def forget(self, *names: str) -> None:
        for held in (self.whole, self.value, self.keys):
            held.difference_update(names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "os":
            self.whole |= {a.asname or a.name for a in node.names if a.name == "environ"}

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        for t in node.targets:
            if isinstance(t, ast.Name):
                whole, pairs = self.environment(node.value), self.holds(node.value)
                self.forget(t.id)
                if whole:
                    self.whole.add(t.id)
                elif pairs:
                    self.value.add(t.id)

    def visit_For(self, node: ast.For) -> None:
        self.loop(node.target, node.iter)
        for s in node.body:
            self.visit(s)
        self.forget(*(n.id for n in ast.walk(node.target) if isinstance(n, ast.Name)))
        for s in node.orelse:
            self.visit(s)

    def visit_comprehension_of(self, node: ast.expr) -> None:
        before = set(self.whole), set(self.value), set(self.keys)
        for g in node.generators:
            self.visit(g.iter)
            self.loop(g.target, g.iter)
        for made in (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,):
            self.visit(made)
        self.whole, self.value, self.keys = before

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = visit_comprehension_of

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self.forget(node.name or "")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        out = isinstance(node.func, ast.Attribute) and node.func.attr == "write" and "stdout" in ast.dump(node.func.value)[:200]
        if _name(node.func) in _PRINTS or out:
            self.shown = self.shown or any(self.holds(a) for a in node.args)
        elif _name(node.func) == "dump" and len(node.args) > 1 and "stdout" in ast.dump(node.args[1])[:200]:
            self.shown = self.shown or self.holds(node.args[0])
        self.generic_visit(node)


def _python(code: str) -> bool:
    try:
        reader = _Python()
        reader.visit(ast.parse(code))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return reader.shown


# ---------------------------------------------------------------------------
# JavaScript
# ---------------------------------------------------------------------------

# A comment, a quoted text (an unclosed one ends with its line), or anything that may start or end one.
_PIECE = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)|'(?:[^'\\\n]|\\.)*'?|\"(?:[^\"\\\n]|\\.)*\"?|[`{}/]|[^`{}/'\"]+", re.S)
_TEMPLATE = re.compile(r"(?:[^`\\$]|\\(?:.|\Z)|\$(?!\{))*(`|\$\{|\Z)", re.S)  # to its end or its next `${`
_REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*")
_BEFORE_REGEX = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*%~^<>\n]|\b(?:return|typeof|case|in|of))\s*\Z")
_TOKEN = re.compile(r"[A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)*|[()\[\]{};]")
_JS_ALIAS = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*process\.env(?=[ \t]*(?:[;,\n]|\Z))")
_NAMES_ONLY = re.compile(r"\s*\)[^;\n]{0,300}?\.map\(\s*\(\s*\[\s*(\w+)[^\]]{0,40}\]\s*\)\s*=>\s*\1\s*\)")
_JS_PRINT = re.compile(r"console\.\w+|(?:process\.)?stdout\.write")
_JS_PASS_ON = {"stringify", "entries", "values", "assign", "fromEntries", "inspect", "String", "map", "filter", "sort", "join", "concat",
               "slice", "flatMap", "flat"}


class _Bracket(NamedTuple):
    kind: str
    call: str  # the call it opens the arguments of
    shown: bool  # whether a value named here reaches a print: only calls that hand on stand between
    nearest: str  # the nearest call around a name here
    loop: int  # where the header of the `for` around it opened, or -1


def _code_only(code: str) -> str:
    """The program without its comments and texts; of a template only what stands in `${…}`, in braces."""
    out: list[str] = []
    open_: list[bool] = []  # for each open brace, whether it is a template's `${`
    i, last = 0, ""  # `last`: the end of what was kept, to tell a regex from a division
    while i < len(code):
        m = _PIECE.match(code, i)
        t, i = m[0], m.end()
        if t[:2] in ("//", "/*"):
            t = " "
        elif t[0] in "'\"":
            t = "''"
        elif t == "/":
            # 200: longer than a regex in a typed program, and an unclosed one is not read to the end each time.
            regex = _REGEX.match(code, i - 1, i + 200) if _BEFORE_REGEX.search(last) else None
            if regex:
                t, i = "''", regex.end()
        elif t == "{":
            open_.append(False)
        elif t == "`" or t == "}" and open_ and open_.pop():
            m = _TEMPLATE.match(code, i)
            i = m.end()
            t = "}" if t == "}" else "''"
            if m[1] == "${":
                open_.append(True)
                t += "{"
        out.append(t)
        last = (last + t[-20:])[-20:]
    return "".join(out)


def printed_value(code: str) -> str:
    """A `node -p` program with its last statement, the one it shows, in a print."""
    code = _code_only(code).rstrip("; \n\t")
    depth, cut = 0, 0
    for m in re.finditer(r"[()\[\]{};]", code):
        if m[0] == ";":
            cut = m.end() if depth == 0 else cut
        else:
            depth += 1 if m[0] in "([{" else -1
    return f"{code[:cut]}console.log({code[cut:]})"


def _javascript(code: str) -> bool:
    """A name of the environment counts when only calls that hand it on stand between it and a print."""
    code = _code_only(code)
    names = {"process.env", *_JS_ALIAS.findall(code)}
    top = _Bracket("", "", False, "", -1)
    stack: list[_Bracket] = []
    loops: list[tuple[str, int]] = []  # a name that holds a value, and how deep its loop stands
    called, ended, listed, header = "", 0, False, None
    for m in _TOKEN.finditer(code):
        t, around = m[0], stack[-1] if stack else top
        if t in "([{":
            call = called if t == "(" and not code[ended:m.start()].strip() else ""
            last = call.rpartition(".")[2]
            stack.append(_Bracket(t, call,
                                  _JS_PRINT.fullmatch(call) is not None or around.shown and (not call or last in _JS_PASS_ON),
                                  call if t == "(" else around.nearest, m.start() if call == "for" else around.loop))
            called = ""
        elif t in ")]}":
            if stack:
                stack.pop()
                if around.call == "for" and header:
                    loops = [*loops[-9:], (header, len(stack))]  # ten loops around one print is plenty
                    header = None
                elif t == "}" or around.call.rpartition(".")[2] == "forEach":
                    loops = [(n, d) for n, d in loops if d < len(stack)]
            called = ""
        elif t == ";":
            if around.call != "for":  # the end of a loop without a block
                loops = [(n, d) for n, d in loops if d < len(stack)]
            called = ""
        else:
            called = root = t.replace("?.", ".")
            after = code[m.end():m.end() + 80].lstrip()
            if root == "Object.keys":
                over = re.match(r"\(\s*([\w$.]+)", after)
                listed = listed or bool(over) and over[1] in names
            whole = root in names and not re.match(r":|=>|\?\.|=(?!=)", after)
            if whole and after.startswith("["):  # `process.env[k]` going through its names; `['PORT']` is one
                whole = listed and re.match(r"\[\s*[A-Za-z_$]", after) is not None
            if whole and re.search(r"\bin\s+\Z", code[max(0, m.start() - 8):m.start()]):
                listed = listed or around.call == "for"  # `for (k in process.env)`; `'PORT' in process.env` is yes or no
                whole = False
            if whole and around.nearest == "Object.entries" and _NAMES_ONLY.match(code[m.end():m.end() + 400]):
                whole = False
            if whole and around.nearest in ("Object.entries", "Object.values"):
                if around.loop >= 0:
                    left = re.findall(r"[A-Za-z_$][\w$]*", code[around.loop:around.loop + 200].split(" of ")[0])
                    header = left[-1] if left else None
                chain = re.match(r"\s*\)[^;\n]{0,300}?\.forEach\(\s*\(?\s*([^=\n]{0,80})=>", code[m.end():m.end() + 400])
                given = re.findall(r"[A-Za-z_$][\w$]*", chain[1]) if chain else []
                if given:
                    loops = [*loops[-9:], (given[-1], len(stack) - 1)]
            if around.shown and (whole or any(root == n or root.startswith(n + ".") for n, _ in loops)):
                return True
        ended = m.end()
    return False
