"""The standing refusal on printing an environment: a running service's settings, an env
file or a process's environment, read here or over ssh (standing_refusals.py runs it).

An environment holds secrets beside plain settings, and a filter typed into the command
does not tell them apart: a pattern that picks names catches a secret's name as well, and
a pattern that hides values misses one (2026-12-25). So a read passes only when it
  - prints names, a count or nothing (`cut -d= -f1`, `grep -c`, a file as its output), or
  - names each setting in full, and each stands in a committed config file of the
    repository (`docker/environments/*.config.env`, which its own checks keep free of
    secrets).
Everything else goes through the repository's `pnpm settings:read`, which knows what is
secret. A checkout from before that command keeps its reads of settings named in full.

Loading an env file is no read: `source .env`, `docker run --env-file`, `X=$(grep … .env)`.
Using one variable in a program is none either (`process.env.PORT`).
"""
from __future__ import annotations

import glob
import os
import re
import shlex

ENV_FILE = re.compile(r"^(?:\.env(?:[.*?][\w.*?-]*)?|operator\.env)$")
ENV_EXAMPLE = re.compile(r"\.(?:example|sample|template|dist|defaults)$")
_PROCESS_ENV = re.compile(r"^/proc/([^/]+)/environ$")
_READERS = {"cat", "bat", "less", "more", "head", "tail", "nl", "strings", "xxd", "od", "tac", "batcat", "grep",
            "egrep", "fgrep", "rg", "zgrep", "sed", "awk", "gawk", "mawk", "cut", "sort", "tr", "diff", "comm",
            "base64", "column", "paste", "uniq", "xargs"}
_GREPS = {"grep", "egrep", "fgrep", "rg", "zgrep"}
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_HELPER = os.path.join("scripts", "settings-read.mjs")
_SECRET_SHAPED = re.compile(r"(?i)key|token|secret|pass|auth|cred|cookie|dsn|_url$|_uri$")
# docker exec's and compose exec's options that take the next word as their value.
_EXEC_TAKES = {"-u", "--user", "-w", "--workdir", "-e", "--env", "--env-file", "--detach-keys", "--index"}
_DOCKER_TAKES = {"--context", "-c", "--host", "-H", "--config", "--log-level", "-l", "-f", "--file", "-p",
                 "--project-name", "--profile", "--env-file", "--project-directory", "--ansi", "--parallel",
                 "--progress"}
# Programs that take what they read on without printing it.
_SINKS = {"ssh", "docker", "gh", "psql", "read", "source", ".", "wl-copy", "pbcopy"}
_RUNTIMES = re.compile(r"^(?:node|bun|deno|tsx|ruby|python\d*(?:\.\d+)?)$")
_IN_CODE = re.compile(r"\bprocess\.env\b|\bos\.environb?\b")
_NAMES_IN_CODE = re.compile(r"(?:Object\.keys|sorted|list|len)\(\s*(?:process\.env|os\.environ)\s*\)"
                            r"|(?:process\.env|os\.environ)\.keys\(\)|\bin\s+(?:process\.env|os\.environ)\b(?!\s*\.)")
# One variable of it, or the whole handed to a child process.
_ONE_IN_CODE = re.compile(r"\bprocess\.env(?:\??\.\s*[A-Za-z_]|\s*(?:\?\.)?\[)|\bos\.environ(?:\[|\.get\b)"
                          r"|\{[\w\s,:]+\}\s*=\s*process\.env\b|\benv\s*[:=]\s*(?:\{\s*(?:\.\.\.|\*\*))?(?:process\.env|os\.environ)\b")
_WHOLE = r"(?:process\.env|os\.environb?)\b"
_PRINTS = re.compile(r"\b(?:p?print|console\.\w+|stdout\.write)\s*\(")
# The environment a child process gets: `env=dict(os.environ, A="1")`, `env: Object.assign({}, process.env)`.
_CHILD_ENV = re.compile(r"\benv\s*[:=]\s*(?=\{|dict\(|Object\.assign\()")
_LOOP = re.compile(rf"\bfor\b\s*\(?\s*(?:const|let|var)?\s*([\w\[\](), ]+?)\s+(?:in|of)\s+[^\n]*?{_WHOLE}")
_ALIAS = re.compile(rf"(?<![\w.])(\w+)\s*=\s*(?:dict\(\s*)?{_WHOLE}(?:\.copy\(\))?\s*\)?\s*(?=[;\n]|$)")
_BY_VARIABLE = re.compile(r"\bprocess\.env\s*(?:\?\.)?\[\s*[A-Za-z_]|\bos\.environ(?:\[|\.get\(\s*)\s*[A-Za-z_]")


def is_env_file(path: str) -> bool:
    base = os.path.basename(path)
    return bool(ENV_FILE.match(base)) and not ENV_EXAMPLE.search(base)


def _skip_options(words: list[str], takes: set[str]) -> list[str]:
    i = 0
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in takes else 1
    return words[i:]


def takes_whole(code: str) -> bool:
    """Whether a program goes through the environment as a whole and not for its names only."""
    names = _NAMES_IN_CODE.search(code)
    rest = _ONE_IN_CODE.sub("", _NAMES_IN_CODE.sub("", code))
    return bool(_IN_CODE.search(rest) or names and _BY_VARIABLE.search(code))


def _inside(code: str, at: int) -> str:
    """What stands between the bracket at `at` and the one that closes it."""
    depth = 0
    for i in range(at, min(len(code), at + 5000)):
        depth += (code[i] in "([{") - (code[i] in ")]}")
        if not depth:
            return code[at + 1:i]
    return code[at + 1:at + 5000]


def shows_whole(code: str) -> bool:
    """Whether a program on this machine prints the environment as a whole. Here a program often copies it for a
    child, so only what stands inside a print counts, or a loop over it that prints what it loops over."""
    code = re.sub(r"(?<![\w.])environ\b", "os.environ", code) if re.search(r"\bfrom os import\b[^\n;]*\benviron\b", code) else code
    for name in {m[1] for m in _ALIAS.finditer(code)}:
        code = re.sub(rf"(?<![\w.]){re.escape(name)}(?![\w]|\s*[=:](?!=))", "process.env", code)
    while (child := _CHILD_ENV.search(code)):
        at = re.compile(r"[({]").search(code, child.end()).start()
        code = code[:child.start()] + "CHILD" + code[at + len(_inside(code, at)) + 2:]
    prints = [_inside(code, m.end() - 1) for m in _PRINTS.finditer(code)]
    if any(_IN_CODE.search(_ONE_IN_CODE.sub("", _NAMES_IN_CODE.sub("", p))) for p in prints):
        return True
    if re.search(r"Object\.(?:entries|values)\(\s*process\.env\s*\)[^;\n]*?\.(?:forEach|map)\(", code) and prints:
        return any(re.search(r"Object\.(?:entries|values)\(\s*process\.env\s*\)[^;\n]*?\.(?:forEach|map)\([^;\n]*?" + _PRINTS.pattern, part)
                   for part in code.split("\n"))
    looped = [n for m in _LOOP.finditer(code) for n in re.findall(r"\w+", m[1])[-1:]]
    values = re.search(r"\.(?:items|values)\(\)|Object\.(?:entries|values)\(", code)
    return any(values and re.search(rf"\b{n}\b", p) or re.search(rf"{_WHOLE}\s*\[\s*{n}\b|{_WHOLE}\.get\(\s*{n}\b", p)
               for n in looped for p in prints)


def whole_print(stages: list[list[str]]) -> str | None:
    """A system command that shows the environment of other processes or of a service."""
    prog, args = os.path.basename(stages[0][0]), stages[0][1:]
    if prog == "ps":
        value = False
        for a in args:
            # Without a dash `e` is the environment; with one, `-E` is, on macOS.
            if not value and (re.fullmatch(r"-[A-Za-z]*E[A-Za-z]*", a) or re.fullmatch(r"[A-Za-z]*e[A-Za-z]*", a)):
                return "`ps` with `e` prints the environment of every process it lists; `ps -eo pid,etime,args` lists them without"
            # An option that takes the next word; `u` without a dash (`ps au`) is a format.
            value = not value and re.fullmatch(r"-[A-Za-z]*[oOpuUtgGCs]|[A-Za-z]*[oOptU]|--[a-z]+", a) is not None
    if prog == "systemctl":
        named = re.findall(r"(?:^| )(?:-p ?|-P ?|--property[= ]|--value=)(\S+)", " ".join(args))
        if "show-environment" in args or "show" in args and (any("Environment" in n.split(",") for n in named)
                                                             or not named and len(stages) == 1):
            return "this prints a service's environment; name the properties you need: `systemctl show <unit> -p ActiveState,ExecMainStatus`"
    return None


def program_text(words: list[str], stdin: list[str]) -> str:
    """The code a `node -e` / `node -p` / `python -c` runs, or what it reads from its standard input."""
    if not _RUNTIMES.match(os.path.basename(words[0])):
        return ""
    for i, a in enumerate(words[1:], 1):
        if a in ("-e", "-c", "-p", "-pe", "--eval", "--print") or re.fullmatch(r"-[a-zA-Z]*[ce]", a):
            code = " ".join(words[i + 1:i + 2])
            return f"console.log({code})" if a in ("-p", "-pe", "--print") else code
        if not a.startswith("-"):
            return ""
    return "\n".join(stdin)


def ssh_destination(words: list[str], at: int) -> str:
    """The destination of an ssh command with the options needed to reach it."""
    kept, i = [], 1
    while i < at:
        if re.match(r"-[ipJlF]", words[i]):
            kept += words[i:i + (2 if len(words[i]) == 2 else 1)]
            i += 2 if len(words[i]) == 2 else 1
        else:
            i += 1
    return " ".join([*kept, *words[at:at + 1]])


# `docker run`'s options that stand alone; any other takes the next word.
_RUN_ALONE = re.compile(r"^(?:--(?:rm|init|privileged|no-deps|read-only|build|service-ports|interactive|tty|detach|"
                        r"no-TTY|use-aliases|quiet)|-[itdTPq]+|--[\w-]+=.*)$")


def docker_host(words: list[str], env: tuple[str, ...]) -> str:
    """The box a docker command talks to when it is another one (`-H ssh://box`, `DOCKER_HOST=`, a context)."""
    i, named = 1, next((e.split("=", 1)[1] for e in reversed(env) if e.startswith("DOCKER_HOST=")), "")
    while i < len(words) and words[i].startswith("-"):
        option, _, value = words[i].partition("=")
        if option in ("-H", "--host", "--context", "-c"):
            value = value or " ".join(words[i + 1:i + 2])
            named = value if option in ("-H", "--host") else "<box>"
        i += 2 if words[i] in _DOCKER_TAKES else 1
    return "" if named.startswith("unix:") else named.removeprefix("ssh://") if "ssh://" in named or not named \
        else "<box>"


def container_command(words: list[str]) -> tuple[str, list[str]] | None:
    """(container, the command run in it) of a `docker exec`, or of a `run` that hands an env file on."""
    prog = os.path.basename(words[0])
    if prog not in ("docker", "podman", "docker-compose"):
        return None
    rest = _skip_options(words[1:], _DOCKER_TAKES)
    service = prog == "docker-compose" or rest[:1] == ["compose"]  # names a service, not its container
    if rest[:1] in (["compose"], ["container"]):
        rest = _skip_options(rest[1:], _DOCKER_TAKES)
    if rest[:1] == ["run"] and (service or any(a.startswith("--env-file") for a in rest)):
        i = 1
        while i < len(rest) and rest[i].startswith("-"):
            i += 1 if _RUN_ALONE.match(rest[i]) else 2
        return ("$SUB", rest[i + 1:]) if rest[i + 1:] else None
    if rest[:1] != ["exec"]:
        return None
    rest = _skip_options(rest[1:], _EXEC_TAKES)
    return ("$SUB" if service else rest[0], rest[1:]) if len(rest) > 1 else None


# ---------------------------------------------------------------------------
# What a stage of the pipeline lets through
# ---------------------------------------------------------------------------

_GREP_TAKES = re.compile(r"^(?:-[a-zA-Z]*[mABCfd]|--(?:max-count|context|after-context|before-context|file|include|exclude))$")


def _patterns(args: list[str]) -> list[str]:
    """The patterns a grep is given: each `-e`, else its first plain word."""
    args = [a for i, a in enumerate(args) if not (i and _GREP_TAKES.match(args[i - 1]))]
    named = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-e", "--regexp") or re.fullmatch(r"-[A-Za-z]+e", a)]
    named += [a.split("=", 1)[1] for a in args if a.startswith("--regexp=")]
    plain = [a for a in args if not a.startswith("-")]
    return named or plain[:1]


def _has(args: list[str], letters: str, *long: str) -> bool:
    return any(a in long or re.fullmatch(rf"-[A-Za-z]*[{letters}][A-Za-z]*", a) for a in args)


def prints_no_value(stage: list[str]) -> bool:
    """Whether a command prints only names, a count or an exit code of the lines it reads."""
    prog, args = os.path.basename(stage[0]), stage[1:]
    if prog in ("wc", "sha256sum", "md5sum", "cksum", "true", ":"):
        return True
    if prog in _GREPS:
        if _has(args, "cqlL", "--count", "--quiet", "--silent", "--files-with-matches"):
            return True
        # `-o` with a pattern that ends at the name: `^[A-Z_]*=`, `^STRIPE_[A-Z]*`.
        found = [p.replace("[^=]", "N") for p in _patterns(args)]
        return _has(args, "o", "--only-matching") and bool(found) and all(
            p.startswith("^") and "." not in p.replace("\\.", "") and not re.search(r"=.", p.rstrip(")'\""))
            for p in found)
    joined = " ".join(args)
    if prog == "cut":
        return bool(re.search(r"(?:^| )-d ?=(?: |$)", joined) and re.search(r"(?:^| )-f ?1(?: |$)", joined))
    if prog in ("sed", "gsed"):
        # `s/=.*//`, `s/=.*/=…/`: the value is gone whole, nothing of it put back.
        # `s/^\(PORT\|HOST\)=.*/\1/p` puts back the name alone.
        return any(re.fullmatch(r"s(.)\^\\?\((?:\[\^=\]|[^=])*\\?\)=\.\*\$?\1\\1\1p?", a) for a in args) or any(
            re.fullmatch(r"(?:/[^/]*/)?s(.)\\?\(?=\.\*\$?\\?\)?\1[^&\\]*\1[gp]*", a) for a in args)
    if prog in ("awk", "gawk", "mawk"):
        return ("-F=" in args or "-F =" in joined) and any(re.fullmatch(r"\s*(?:/[^/]*/)?\s*\{\s*print \$1\s*;?\s*\}\s*", a) for a in args)
    return False


def settings_named(stage: list[str]) -> list[str] | None:
    """The settings a command picks when it names each in full, else None: `printenv PORT`,
    `grep -E '^(HOST|PORT)=' .env`, `sed -n 's/^PORT=//p' .env`."""
    prog, args = os.path.basename(stage[0]), stage[1:]
    if prog == "printenv":
        names = [a for a in args if not a.startswith("-")]
        return names if names and all(re.fullmatch(_NAME, n) for n in names) else None
    if prog in _GREPS and not _has(args, "vi", "--invert-match", "--ignore-case") and not any(
            "context" in a or re.match(r"-[a-zA-Z]*[ABC]", a) for a in args):
        texts = _patterns(args)
    elif prog in ("sed", "gsed") and "-n" in args:
        texts = []
        for a in args:
            if a != "-n" and not is_env_file(a) and not a.startswith("/proc/"):
                found = re.fullmatch(r"(?:s(.)(\^[^=]*=)\1[^&\\]*\1|/(\^[^=]*=)/)p", a)
                if not found:
                    return None
                texts.append(found.group(2) or found.group(3))
    elif prog in ("awk", "gawk", "mawk"):
        names = re.findall(rf"\$1\s*==\s*\"({_NAME})\"", " ".join(args))
        return names or None
    else:
        return None
    anchor = "?" if prog in _GREPS and _has(args, "o", "--only-matching") else ""
    names = []
    for text in texts:
        whole = re.fullmatch(rf"\^\\?\(({_NAME}(?:\\?\|{_NAME})*)\\?\)=.*", text)
        parts = [f"^{n}=" for n in re.split(r"\\?\|", whole.group(1))] if whole else re.split(r"\\?\|", text)
        for part in parts:
            # `grep -o 'PORT=[0-9]*'` prints from the name on, with or without the `^`.
            one = re.fullmatch(rf"\^{anchor}({_NAME})=.*", part)
            if not one:
                return None
            names.append(one.group(1))
    return names or None


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

class Repository:
    """The guarded checkout a session runs in: which names it holds in a committed config
    file, and whether it has `settings:read` yet."""

    def __init__(self, root: str):
        self.has_helper = os.path.isfile(os.path.join(root, _HELPER))
        self._root, self._open = root, None

    def is_open(self, name: str) -> bool:
        if self._open is None:
            self._open = set()
            for path in glob.glob(os.path.join(self._root, "docker", "environments", "*.config.env")):
                with open(path, encoding="utf-8") as f:
                    self._open.update(re.findall(rf"^({_NAME})=", f.read(), re.M))
        return name in self._open


def _source(cmd) -> tuple[str, str] | None:
    """(the kind of environment a command reads, which one) or None: `file`, `pid`, `self`."""
    prog, args = os.path.basename(cmd.words[0]), cmd.words[1:]
    if prog in ("printenv", "env") or prog in ("export", "declare", "typeset", "set") and args in ([], ["-p"], ["-x"]):
        return "self", ""
    if prog in ("docker", "docker-compose"):
        text = " ".join(args)
        if "compose" in (prog + text)[:40] and "config" in args and "--environment" in args:
            return "file", ".env"
        if "inspect" in args and re.search(r"\.Config\.Env\b", text) and not re.search(
                r"range\s+\.Config\.Env\s*-?\}\}\s*\{\{-?\s*if\b", text):
            names = [a for i, a in enumerate(args) if not a.startswith("-") and a not in ("container", "inspect")
                     and args[i - 1] not in ("-f", "--format", "--type")]
            if {"image", "buildx", "manifest"} & set(args) or "type image" in text.replace("=", " ") or names and all(
                    re.search(r"[/:@]", n[1:]) and "$" not in n for n in names):
                return None  # an image's own settings: whoever pulls it can read those
            return "container", names[0] if len(names) == 1 else ""
        return None
    if prog not in _READERS or prog in ("sed", "gsed") and any(re.match(r"-[a-zA-Z]*i|--in-place", a) for a in args):
        return None
    inputs = [t for op, t in cmd.redirects if op in ("<", "0<")]
    words = args
    if prog in _GREPS | {"sed", "awk", "gawk", "mawk"} and not any(a in ("-e", "-f") for a in args):
        first = next((i for i, a in enumerate(args) if not a.startswith("-")), len(args))
        words = args[first + 1:]  # past the pattern or program
    for a in words + inputs:
        if is_env_file(a):
            return "file", a
        found = _PROCESS_ENV.match(a)
        if found:
            return ("self", "") if found.group(1) in ("self", "$$") else ("pid", found.group(1))
    return None


def _echoed(words: list[str], script: str) -> list[str]:
    """The environment's names an `echo` in a container prints (`sh -c 'echo $PORT'`)."""
    names = re.findall(r"\$(?:\{([A-Z][A-Z0-9_]{2,})(?!\}?:?\+|[A-Z0-9_]|:?\+)|([A-Z][A-Z0-9_]{2,}))", " ".join(words))
    return [n for pair in names for n in pair if n and not re.match(r"SUB\d", n) and not re.search(rf"\b(?:{n}=|(?:for|read) +(?:-r +)?{n}\b)", script)]


def _quoted(word: str) -> str:
    return f'"{word}"' if "$" in word and '"' not in word else shlex.quote(word)


def helper(cmd, kind: str, which: str, stages: list[list[str]], typed: bool) -> str:
    """The `settings:read` command that reads the same settings. A word only the shell or the
    script knows is a `<…>` to fill in."""
    def known(word: str) -> bool:
        return bool(word) and "$SUB" not in word and not re.search(r"[*?\[<]", word) and (typed or "$" not in word)

    words = ["pnpm settings:read"]
    if kind == "self":
        words.append("--self")
    else:
        if cmd.host:
            words.append("--ssh " + (_quoted(cmd.host) if known(cmd.host) else '"<box>"'))
        if cmd.sudo:
            words.append("--sudo")
        if kind == "file" and cmd.at and not which.startswith(("/", "~", "$")):
            which = os.path.normpath(os.path.join(cmd.at, which))
        words.append(f"--{kind} " + (_quoted(which) if known(which) else
                                     {"container": "<container>", "pid": "<pid>"}.get(kind, "<path>")))
    names = next((n for n in map(settings_named, stages) if n), None)
    if names:
        words += list(dict.fromkeys(names))
    elif typed:  # a script's own text stays out of the message
        texts = [t for s in stages if os.path.basename(s[0]) in _GREPS and not _has(s[1:], "v", "--invert-match")
                 for t in _patterns(s[1:])[:1]]
        match = re.sub(r"\\([|()+?])", r"\1", re.sub(r"=[^|)]*", "$", texts[0])) if texts else ""
        try:
            words += ["--match " + shlex.quote(match)] if match and re.compile(match) and not re.search(
                r"\$\w", match) else []
        except re.error:
            pass  # without a pattern it shows every setting
    return " ".join(words)


def passes(stages: list[list[str]], kind: str, repository: Repository) -> bool:
    """A setting named in full must also be a known one, except in this shell (`echo $NAME` reads it
    as well) and in a process, whose thread id, home or directories no config file holds: there
    only a name shaped like a secret's is stopped."""
    if any(map(prints_no_value, stages)) or any(os.path.basename(s[0]) in _SINKS for s in stages[1:]):
        return True
    named = next((n for n in map(settings_named, stages) if n), None)
    if not named or kind == "self" or not repository.has_helper:
        return bool(named)
    return all(repository.is_open(n) or kind == "pid" and not _SECRET_SHAPED.search(n) for n in named)


def refusal(cmd, repository: Repository, typed: bool = True) -> str | None:
    """The refusal of one command whose output reaches the terminal, or None. `typed` is
    False for a command read out of a script file."""
    stages = [cmd.words, *cmd.pipe_to]
    prog = os.path.basename(cmd.words[0])
    if cmd.container:
        source = _source(cmd)
        if cmd.script:
            if not takes_whole(cmd.script):
                return None
            what = f"this `{prog}` program goes through the container's whole environment"
        elif prog in ("echo", "printf"):
            names = _echoed(cmd.words[1:], cmd.around)
            if not names:
                return None
            stages, what = [["printenv", *names], *cmd.pipe_to], "this prints settings of the container"
        elif source and source[0] in ("self", "pid"):
            what = f"this `{prog}` prints values of the container's environment"
        else:
            return None  # an env file inside an image is no box's settings
        if not cmd.script and passes(stages, "container", repository):
            return None
        kind, which = "container", cmd.container
    else:
        whole = whole_print(stages)
        if whole and not any(map(prints_no_value, stages)):
            return whole
        if cmd.script:
            if not shows_whole(cmd.script) or any(map(prints_no_value, stages)):
                return None
            return (f"this `{prog}` program prints its whole environment, secrets included. Print names only "
                    "(`Object.keys(process.env)`, `sorted(os.environ)`) or one variable by its name")
        source = _source(cmd)
        if not source or passes(stages, source[0], repository):
            return None
        kind, which = source
        if kind == "self" and cmd.host:
            return (f"`{prog}` prints the values of that login's whole environment, secrets included. Print the "
                    "names only: `env | cut -d= -f1`")
        what = {"file": "this prints values of an env file", "pid": "this prints values of a process's environment",
                "container": "this prints values of a container's environment",
                "self": "this prints values of this shell's environment"}[kind]
    why = f"{what}, and a filter in the command does not keep a secret out"
    if not repository.has_helper:
        return (f"{why}. Print names only (`… | cut -d= -f1`) or name each setting in full (`printenv PORT`, "
                "`grep '^PORT=' <file>`); merging main brings `pnpm settings:read`, which withholds secrets")
    return (f"{why}. Use `{helper(cmd, kind, which, stages, typed)}`: it shows each setting and withholds what "
            "may be a secret. Names only pass too (`… | cut -d= -f1`)" + (
                ", and so does one setting named in full (`… | grep '^T3CODE_THREAD_ID='`)" if kind in ("pid", "self") else ""))
