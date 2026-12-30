#!/usr/bin/env python3
"""PostToolUse hook: a secret in a tool's output is masked before the model reads it.

The Bash guard refuses the commands known to print secrets. This is the net behind it, for the
command nobody thought of: it reads what a tool returned, not how it was asked. Three ways to know
a secret, so that no list of names decides alone:

  held    a value that stands in this machine's env files now, plain or in base64, under any name
          in the output. The files are read at every call and kept in memory only: nothing about a
          value, no hash either, is written to disk.
  form    a provider's own key form (`sk-…`, `ghp_…`, a private key block, a JWT).
  named   `SOME_TOKEN=…`, `SOME_KEY: …` or `://user:…@` with a value that looks random.

The mask names what stood there, never a part or the length of it. The harness stores the masked
text in the transcript as well.

What it does not cover: the output of a command that FAILED (Claude Code hands PostToolUseFailure
no way to replace it), a secret split over lines, or a random value under an ordinary name. An
error in this hook lets the output through unchanged and says so to the model.
"""
from __future__ import annotations

import base64
import glob
import json
import math
import os
import re
import sys

SECRET_NAME = re.compile(r"^(?:PASSWORD|SECRET|TOKEN|PGPASSWORD)$|_ACCESS_KEY_ID$|"
                         r"_(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PASSPHRASE|PASS|PWD|CREDENTIALS?|DSN|PAT)"
                         r"(?:_(?:B64|BASE64|BASE|PREVIOUS|OLD|NEW|[0-9]))?$")
# Names that end like a secret and never hold one.
_PLAIN_NAME = re.compile(r"(?:PUBLIC|PUBLISHABLE|CACHE|SORT|PARTITION|PRIMARY|FOREIGN|IDEMPOTENCY|SITE|PROJECT_API|GPG)_KEY$|^GPG_KEY$")
ENV_NAME = re.compile(r"^\.env(?:\.[\w-]+)*$")
EXAMPLE = re.compile(r"\.(?:example|sample|template|dist|defaults)$")
# An account's number or address in a credentials file: needed in commands, opens nothing by itself.
_NO_SECRET = re.compile(r"(?<!ACCESS_KEY)_ID$|_(?:TEAM|USER|EMAIL|URL|API|HOST|REGION|NAME)$")
# Shorter values are ports, flags and words: masking them would hide ordinary text.
HELD_MIN = 16
FORMS = re.compile(
    # With its end line, or as far as its base64 lines go when the end was cut off.
    r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----(?=(?:\\[nr]|\s)*[A-Za-z0-9+/=]{40})(?:[^-]{40,10000}-----END (?:[A-Z]+ )*PRIVATE KEY-----|"
    r"(?:(?:\\[nr]|\s)+[A-Za-z0-9+/=]{40,})+)|"
    # Not after `-` or `_`: a run of such starts would be read to its end once per start.
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{20,}|"
    r"(?<![A-Za-z0-9])(?:"
    r"sk-(?:proj-|svcacct-|admin-|ant-[a-z0-9]+-|lf-|or-v1-)?[A-Za-z0-9_-]{32,}|"
    r"[sr]k_(?:live|test)_[A-Za-z0-9]{20,}|whsec_[A-Za-z0-9+/=]{24,}|"
    r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[A-Za-z0-9_-]{20,}|"
    r"xox[abeoprs]-[A-Za-z0-9-]{20,}|xapp-[A-Za-z0-9-]{20,}|AIza[A-Za-z0-9_-]{35}|"
    r"phx_[A-Za-z0-9]{30,}|npm_[A-Za-z0-9]{30,}|tskey-[a-z]+-[A-Za-z0-9-]{20,}"
    r")", re.S)
# As an environment prints it. `NAME = '…'` with spaces is a program's own constant, mostly a test's.
NAMED = re.compile(r"(?<![A-Za-z0-9_$])([A-Z][A-Z0-9_]{2,})(\\?[\"']?(?:=|[ \t]*:[ \t]*)\\?[\"']?)([^\s\"'\\,;)}\]\x00-\x1f]{16,})")
USERINFO = re.compile(r"(://[^\s/:@\"']*:)([^\s/@\"']{12,})(@)")


def random_looking(value: str) -> bool:
    """Whether a value is one a generator made: letters and digits mixed, no words, no placeholder."""
    if re.search(r"[<>{}()*…|]|^\$|\.\.\.|^/(?:Users|[a-z][\w.-]+)/|^~|://", value) or not re.search(r"\d", value) or not re.search(r"[A-Za-z]", value):
        return False
    if re.fullmatch(r"[\w.-]+\.(?:ts|js|mjs|py|md|json|ya?ml|sh|sql|env)(?::\d+)*", value):
        return False
    if re.match(r"[a-z][\w.-]*(?:/[\w.-]+){2,}$", value):  # a path or a cache entry
        return False
    if re.match(r"(?:process|import|os|env|this|self|config|settings|cfg|vars)\.[A-Za-z_]", value) or \
            re.fullmatch(r"(?:0x[0-9a-fA-F_]+|[0-9_]+)n?", value):  # code that names a setting, or a number
        return False
    parts = re.split(r"[-_.:]", value)
    if sum(len(p) for p in parts if re.fullmatch(r"[a-z]{2,}", p)) * 2 > len(value):  # `your-key-goes-here-1`
        return False
    words = sum(len(w) for w in re.findall(r"[a-z]{5,}|[A-Z]{5,}", value))
    if words * 2 > len(value):
        return False
    counts = [value.count(c) for c in set(value)]
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in counts)
    return entropy >= 3.0


def _pairs(text: str):
    for line in text.splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if m:
            quoted = re.match(r"(['\"])(.*?)\1\s*(?:#.*)?$", m[2])
            yield m[1], quoted[2] if quoted else re.sub(r"\s+#.*$", "", m[2])


def env_files(cwd: str | None, home: str) -> tuple[list[str], list[str]]:
    """The env files a session here can reach, and the checkouts they belong to."""
    found = glob.glob(os.path.join(home, ".config", "*", "operator.env")) + glob.glob(os.path.join(home, ".*.env"))
    roots = []
    at = cwd or ""
    while at and at != os.path.dirname(at):
        git = os.path.join(at, ".git")
        if os.path.exists(git):
            roots.append(at)
            if os.path.isfile(git):  # a worktree: the main checkout holds the machine's own values
                with open(git) as f:
                    roots.append(f.read().partition("gitdir:")[2].strip().split("/.git/")[0])
            break
        at = os.path.dirname(at)
    for root in roots:
        for folder in _folders(root, 2):
            found += [e.path for e in _entries(folder) if ENV_NAME.match(e.name) and not e.is_dir()]
    return [p for p in dict.fromkeys(found) if not EXAMPLE.search(p)], roots


def _entries(folder: str) -> list[os.DirEntry]:
    try:
        with os.scandir(folder) as found:
            return list(found)
    except OSError:
        return []


def _folders(root: str, depth: int) -> list[str]:
    """The folder and those below it, `depth` deep, without packages and hidden folders."""
    below = [e.path for e in _entries(root) if e.name != "node_modules" and not e.name.startswith(".")
             and e.is_dir(follow_symlinks=False)] if depth else []
    return [root, *(f for b in below for f in _folders(b, depth - 1))]


def published(roots: list[str]) -> str:
    """The files of a checkout that give a setting its public default: such a value is no secret, and the
    documents that name it (a development login) must stay readable."""
    out = []
    for root in roots:
        for path in (os.path.join(root, ".env.example"), *glob.glob(os.path.join(glob.escape(root), "*compose*.y*ml")),
                     *glob.glob(os.path.join(glob.escape(root), "docker", "*compose*.y*ml"))):
            try:
                with open(path, errors="ignore") as f:
                    out.append(f.read())
            except OSError:
                pass
    return "\n".join(out)


def held_values(files: list[str]) -> dict[str, str]:
    """{text to look for: the name it is masked as}. In memory only."""
    out: dict[str, str] = {}
    for path in files:
        try:
            with open(path, errors="ignore") as f:
                text = f.read()
        except OSError:
            continue
        whole = os.path.basename(path) == "operator.env"  # every name in it is a credential
        for name, value in _pairs(text):
            secret = SECRET_NAME.search(name.upper()) and not _PLAIN_NAME.search(name.upper())
            login = re.search(r"://[^/\s:@]*:([^/\s@]+)@", value)
            if login:
                value = login[1]
            elif not secret and not (whole and random_looking(value) and not _NO_SECRET.search(name.upper())):
                continue
            if len(value) < HELD_MIN or re.match(r"[~$]|\w+://", value) or " " in value or \
                    value.startswith("/") and not random_looking(value):  # a path
                continue
            out.setdefault(value, name)
            raw = value.encode()
            for shift in range(3):  # the value inside a longer base64 text starts at any of three offsets
                code = base64.b64encode(b"\0" * shift + raw).decode()
                core = code[4 if shift else 0:len(code) - 4 if len(raw) + shift else None]
                if len(core) >= 20:
                    out.setdefault(core, name)
                    out.setdefault(core.replace("+", "-").replace("/", "_"), name)
    return dict(sorted(out.items(), key=lambda kv: -len(kv[0])))


class Masker:
    def __init__(self, held: dict[str, str], roots: list[str] = ()):
        self.held, self.names, self.roots, self.public = held, [], roots, None

    def _published(self, value: str) -> bool:
        if self.public is None:  # read only once an output holds one of the values
            self.public = published(self.roots)
        return value in self.public

    def _mark(self, name: str) -> str:
        if name not in self.names:
            self.names.append(name)
        return f"[masked: {name}]"

    def text(self, s: str) -> str:
        if len(s) < HELD_MIN:
            return s
        for value, name in self.held.items():
            if value in s and not self._published(value):
                s = s.replace(value, self._mark(name))
        s = FORMS.sub(lambda m: self._mark("a provider key") if _real_form(m[0]) else m[0], s)
        s = NAMED.sub(lambda m: m[1] + m[2] + self._mark(m[1]) if SECRET_NAME.search(m[1]) and not
                      _PLAIN_NAME.search(m[1]) and random_looking(m[3]) else m[0], s)
        return USERINFO.sub(lambda m: m[1] + self._mark("a password in an address") + m[3]
                            if random_looking(m[2]) else m[0], s)

    def walk(self, x):
        """The same structure with every text masked: the harness takes a replacement only in the tool's own shape."""
        if isinstance(x, str):
            return self.text(x)
        if isinstance(x, list):
            return [self.walk(v) for v in x]
        if isinstance(x, dict):
            return {k: v if k in ("filePath", "file_path", "type") else self.walk(v) for k, v in x.items()}
        return x


def _real_form(match: str) -> bool:
    return match.startswith("-----BEGIN") or random_looking(re.sub(r"^[a-z]+[-_]", "", match)) \
        or match.startswith("eyJ")


def main() -> int:
    data = json.load(sys.stdin)
    response = data.get("tool_response")
    if response is None:
        return 0
    files, roots = env_files(data.get("cwd"), os.path.expanduser("~"))
    masker = Masker(held_values(files), roots)
    masked = masker.walk(response)
    if masked == response:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "updatedToolOutput": masked,
        "additionalContext": "This output held secrets, now masked: " + ", ".join(masker.names) + ". The files are "
        "unchanged. Do not try to print the values another way; a program can use them from its environment. Text "
        "copied from here for an edit must not hold a mask.",
    }}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001  a fault here must not lose a tool's output
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
              f"The check that masks secrets in tool output failed ({type(e).__name__}); this output was not checked."}}))
        sys.exit(0)
