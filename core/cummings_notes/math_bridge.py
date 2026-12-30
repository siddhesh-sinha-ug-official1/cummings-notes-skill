# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Token-based bidirectional LaTeX <-> Typst math translator with
implicit-multiplication splitting and unknown-construct cushioning."""

from __future__ import annotations

import re
from typing import Literal

Dialect = Literal["latex", "typst"]

LATEX_GREEK: dict[str, str] = {
    "alpha": "alpha", "beta": "beta", "gamma": "gamma", "delta": "delta",
    "epsilon": "epsilon", "varepsilon": "epsilon.alt", "zeta": "zeta", "eta": "eta",
    "theta": "theta", "vartheta": "theta.alt", "iota": "iota", "kappa": "kappa",
    "lambda": "lambda", "mu": "mu", "nu": "nu", "xi": "xi",
    "pi": "pi", "varpi": "pi.alt", "rho": "rho", "varrho": "rho.alt",
    "sigma": "sigma", "varsigma": "sigma.alt", "tau": "tau", "upsilon": "upsilon",
    "phi": "phi", "varphi": "phi.alt", "chi": "chi", "psi": "psi", "omega": "omega",
    "Gamma": "Gamma", "Delta": "Delta", "Theta": "Theta", "Lambda": "Lambda",
    "Xi": "Xi", "Pi": "Pi", "Sigma": "Sigma", "Upsilon": "Upsilon",
    "Phi": "Phi", "Psi": "Psi", "Omega": "Omega",
}

LATEX_OPERATORS: dict[str, str] = {
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh", "coth": "coth",
    "exp": "exp", "log": "log", "ln": "ln", "lg": "lg",
    "lim": "lim", "limsup": "limsup", "liminf": "liminf",
    "sup": "sup", "inf": "inf", "max": "max", "min": "min",
    "argmax": "op(\"argmax\", limits: true)", "argmin": "op(\"argmin\", limits: true)",
    "det": "det", "dim": "dim", "ker": "ker", "deg": "deg", "gcd": "gcd",
    "hom": "hom", "arg": "arg", "Pr": "Pr",
    "diam": "op(\"diam\")", "cl": "op(\"cl\")", "interior": "op(\"int\")",
    "supp": "op(\"supp\")", "span": "op(\"span\")", "rank": "op(\"rank\")",
    "tr": "op(\"tr\")", "Tr": "op(\"Tr\")", "id": "op(\"id\")",
    "im": "op(\"im\")", "coker": "op(\"coker\")", "Gal": "op(\"Gal\")", "Spec": "op(\"Spec\")",
    "sum": "sum", "prod": "product", "coprod": "product.co",
    "int": "integral", "iint": "integral.double", "iiint": "integral.triple", "oint": "integral.cont",
    "bigcup": "union.big", "bigcap": "inter.big", "bigvee": "or.big", "bigwedge": "and.big",
    "bigoplus": "plus.o.big", "bigotimes": "times.o.big",
}

LATEX_SYMBOLS: dict[str, str] = {
    "le": "<=", "leq": "<=", "ge": ">=", "geq": ">=", "neq": "!=", "ne": "!=",
    "approx": "approx", "equiv": "equiv", "sim": "tilde.op", "simeq": "tilde.eq",
    "cong": "tilde.equiv", "propto": "prop",
    "in": "in", "notin": "in.not", "ni": "in.rev",
    "subset": "subset", "subseteq": "subset.eq", "supset": "supset", "supseteq": "supset.eq",
    "subsetneq": "subset.neq", "supsetneq": "supset.neq", "nsubseteq": "subset.eq.not",
    "setminus": "without", "cup": "union", "cap": "inter",
    "vee": "or", "lor": "or", "wedge": "and", "land": "and",
    "oplus": "plus.o", "otimes": "times.o", "times": "times",
    "cdot": "dot.op", "bullet": "bullet", "circ": "circle.tiny", "div": "div",
    "pm": "plus.minus", "mp": "minus.plus", "ast": "ast.op", "star": "star.op",
    "to": "->", "rightarrow": "->", "leftarrow": "<-", "leftrightarrow": "<->",
    "longrightarrow": "-->", "longleftarrow": "<--", "longleftrightarrow": "<-->",
    "mapsto": "|->", "longmapsto": "|-->",
    "implies": "==>", "Rightarrow": "=>", "Leftarrow": "arrow.l.double", "iff": "<==>", "Leftrightarrow": "<=>",
    "uparrow": "arrow.t", "downarrow": "arrow.b",
    "forall": "forall", "exists": "exists", "nexists": "exists.not",
    "neg": "not", "lnot": "not", "bot": "bot", "top": "top",
    "vdash": "tack.r", "models": "tack.r.double",
    "square": "square.stroked", "blacksquare": "square.filled",
    "infty": "infinity", "partial": "partial", "nabla": "nabla",
    "emptyset": "nothing", "varnothing": "nothing",
    "dagger": "dagger", "ddagger": "dagger.double", "diamond": "diamond.stroked",
    "aleph": "aleph", "ell": "ell", "hbar": "planck.reduce",
    "Re": "Re", "Im": "Im", "wp": "weierp",
    "dots": "dots.h", "cdots": "dots.c", "ldots": "dots.h", "vdots": "dots.v", "ddots": "dots.down",
    "langle": "angle.l", "rangle": "angle.r", "lceil": "ceil.l", "rceil": "ceil.r",
    "lfloor": "floor.l", "rfloor": "floor.r", "vert": "|", "Vert": "||", "mid": "mid",
    "colon": ":", "prime": "prime",
    ",": "thin", ":": "med", ";": "thick", "quad": "quad", "qquad": "wide", "!": "", " ": "~",
    "{": "\\{", "}": "\\}", "$": "\\$", "%": "\\%", "#": "\\#", "&": "\\&", "_": "\\_", "|": "||",
    "\\ ": "~",
}

KNOWN_IGNORED_LATEX_CMDS = {
    "displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle",
    "limits", "nolimits", "allowdisplaybreaks", "nonumber", "notag",
    "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr",
    "biggl", "biggr", "Biggl", "Biggr", "left", "right",
}

TYPST_KNOWN_IDENTIFIERS = (
    set(LATEX_GREEK.values())
    | {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
       "sinh", "cosh", "tanh", "coth", "exp", "log", "ln", "lg", "lim", "limsup",
       "liminf", "sup", "inf", "max", "min", "det", "dim", "ker", "deg", "gcd",
       "hom", "arg", "Pr", "sum", "product", "integral", "lim", "dif",
       "RR", "NN", "ZZ", "QQ", "CC", "II", "FF", "HH", "OO",
       "oo", "infinity", "nothing", "emptyset", "forall", "exists", "approx", "equiv",
       "subset", "supset", "union", "inter", "sect", "times", "div", "plus", "minus",
       "dots", "quad", "wide", "thin", "med", "thick", "pi", "tau", "chi"}
)

_BLACKBOARD_MAP = {"R": "RR", "N": "NN", "Z": "ZZ", "Q": "QQ", "C": "CC", "F": "FF", "H": "HH"}
_SUPPORTED_DISPLAY_ENVS = {
    "displaymath", "equation", "equation*", "align", "align*", "aligned",
    "gather", "gather*", "multline", "multline*", "eqnarray", "eqnarray*",
}
_UNSUPPORTED_DISPLAY_ENVS = {"tikzcd", "xymatrix", "xy", "CD", "tikzpicture", "diagram"}


def _read_arg(s: str, pos: int) -> tuple[str, int, bool]:
    """Read `{...}` or single character argument after skipping whitespace."""
    n = len(s)
    while pos < n and s[pos].isspace():
        pos += 1
    if pos >= n:
        return "", pos, False
    if s[pos] == "{":
        depth = 0
        i = pos
        while i < n:
            if s[i] == "\\":
                i += 2
                continue
            if s[i] == "{":
                depth += 1
            elif s[i] == "}":
                depth -= 1
                if depth == 0:
                    return s[pos + 1 : i], i + 1, True
            i += 1
        return "", n, False
    if s[pos] == "\\":
        m = re.match(r"\\[A-Za-z@]+|\\.", s[pos:])
        tok = m.group(0) if m else s[pos]
        return tok, pos + len(tok), True
    return s[pos], pos + 1, True


def _read_opt(s: str, pos: int) -> tuple[str | None, int]:
    n = len(s)
    k = pos
    while k < n and s[k].isspace():
        k += 1
    if k < n and s[k] == "[":
        depth = 0
        i = k
        while i < n:
            if s[i] == "\\":
                i += 2
                continue
            if s[i] == "[":
                depth += 1
            elif s[i] == "]":
                depth -= 1
                if depth == 0:
                    return s[k + 1 : i], i + 1
            i += 1
    return None, pos


def _split_top_level(s: str, sep: str) -> list[str]:
    """Split LaTeX math text on top-level `sep` (e.g. `\\\\` or `&`) ignoring nested `{}` / `\\begin..\\end`."""
    parts: list[str] = []
    cur: list[str] = []
    brace_d = 0
    env_d = 0
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\\":
            if brace_d == 0 and env_d == 0 and s.startswith(sep, i):
                parts.append("".join(cur))
                cur = []
                i += len(sep)
                continue
            if s.startswith("\\begin{", i):
                env_d += 1
            elif s.startswith("\\end{", i) and env_d > 0:
                env_d -= 1
            cur.append(s[i : i + 2] if i + 1 < n else s[i])
            i += 2 if i + 1 < n else 1
            continue
        ch = s[i]
        if ch == "{":
            brace_d += 1
        elif ch == "}" and brace_d > 0:
            brace_d -= 1
        if brace_d == 0 and env_d == 0 and sep != "\\\\" and s.startswith(sep, i):
            parts.append("".join(cur))
            cur = []
            i += len(sep)
            continue
        cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


class _BailoutError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _wrap_script_arg_typst(s: str) -> str:
    t = s.strip()
    if len(t) == 1 and t.isalnum():
        return t
    if re.fullmatch(r"[A-Za-z]+", t):
        return t
    return f"({t})"


def _split_implicit_vars(ident: str) -> str:
    """Split adjacent ASCII variable letters (`ax` -> `a x`, `dx` -> `dif x`) for Typst math."""
    if len(ident) <= 1 or ident in TYPST_KNOWN_IDENTIFIERS:
        return ident
    if ident.startswith("d") and len(ident) == 2 and ident[1].isalpha():
        return f"dif {ident[1]}"
    return " ".join(ident)


def _convert_latex_math_inner(body: str, *, allow_align: bool = True) -> str:
    s = body.strip()
    if not s:
        return ""
    # Strip top-level \label / \tag inside display bodies
    s = re.sub(r"\\label\{[^}]*\}", "", s)
    s = re.sub(r"\\tag\*?\{[^}]*\}", "", s)

    out: list[str] = []
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]

        # Backslash commands & environments
        if ch == "\\":
            # \\ row break
            if i + 1 < n and s[i + 1] == "\\":
                # Consume optional [4pt] spacing
                nxt = i + 2
                _, nxt = _read_opt(s, nxt)
                out.append(" \\ ")
                i = nxt
                continue

            # Escaped single non-alpha chars (\{, \}, \$, \%, \, etc.)
            if i + 1 < n and not s[i + 1].isalpha():
                esc_ch = s[i + 1]
                if esc_ch in LATEX_SYMBOLS:
                    tok = LATEX_SYMBOLS[esc_ch]
                    if tok:
                        out.append(f" {tok} " if tok.isalpha() else tok)
                    i += 2
                    continue
                if esc_ch == "|":
                    out.append(" || ")
                    i += 2
                    continue
                raise _BailoutError(f"unsupported_cmd:\\{esc_ch}")

            m_cmd = re.match(r"\\([A-Za-z@]+)", s[i:])
            if not m_cmd:
                i += 1
                continue
            cmd = m_cmd.group(1)
            pos = i + len(cmd) + 1

            # Skip optional *
            if pos < n and s[pos] == "*":
                cmd_full = cmd + "*"
                pos_star = pos + 1
            else:
                cmd_full = cmd
                pos_star = pos

            if cmd == "begin":
                env_name, pos2, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError("malformed_begin")
                env = env_name.strip()
                if env in _UNSUPPORTED_DISPLAY_ENVS:
                    raise _BailoutError(f"unsupported_env:{env}")
                end_marker = f"\\end{{{env}}}"
                end_pos = s.find(end_marker, pos2)
                if end_pos == -1:
                    raise _BailoutError(f"unclosed_env:{env}")
                inner = s[pos2:end_pos]
                pos_after = end_pos + len(end_marker)

                if env in ("cases", "dcases"):
                    rows = _split_top_level(inner, "\\\\")
                    row_out: list[str] = []
                    for r in rows:
                        if not r.strip():
                            continue
                        cols = _split_top_level(r, "&")
                        c_typ = [_convert_latex_math_inner(c, allow_align=False) for c in cols]
                        row_out.append(" & ".join(c_typ))
                    out.append(f"cases({', '.join(row_out)})")
                    i = pos_after
                    continue

                if env in ("matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix"):
                    delim_map = {
                        "matrix": "none",
                        "pmatrix": '"("',
                        "bmatrix": '"["',
                        "vmatrix": '"|"',
                        "Vmatrix": '"||"',
                    }
                    rows = _split_top_level(inner, "\\\\")
                    row_out = []
                    for r in rows:
                        if not r.strip():
                            continue
                        cols = _split_top_level(r, "&")
                        c_typ = [_convert_latex_math_inner(c, allow_align=False) for c in cols]
                        row_out.append(", ".join(c_typ))
                    out.append(f"mat(delim: {delim_map[env]}, {'; '.join(row_out)})")
                    i = pos_after
                    continue

                if env in _SUPPORTED_DISPLAY_ENVS:
                    out.append(_convert_latex_math_inner(inner, allow_align=allow_align))
                    i = pos_after
                    continue

                raise _BailoutError(f"unsupported_env:{env}")

            if cmd in ("frac", "dfrac", "tfrac"):
                num, p1, ok1 = _read_arg(s, pos)
                den, p2, ok2 = _read_arg(s, p1)
                if not (ok1 and ok2):
                    raise _BailoutError(f"malformed_{cmd}")
                tn = _convert_latex_math_inner(num, allow_align=False)
                td = _convert_latex_math_inner(den, allow_align=False)
                out.append(f"({tn})/({td})")
                i = p2
                continue

            if cmd in ("binom", "dbinom", "tbinom"):
                a, p1, ok1 = _read_arg(s, pos)
                b, p2, ok2 = _read_arg(s, p1)
                if not (ok1 and ok2):
                    raise _BailoutError("malformed_binom")
                out.append(f"binom({_convert_latex_math_inner(a)}, {_convert_latex_math_inner(b)})")
                i = p2
                continue

            if cmd == "sqrt":
                opt, p_opt = _read_opt(s, pos)
                arg, p2, ok = _read_arg(s, p_opt)
                if not ok:
                    raise _BailoutError("malformed_sqrt")
                inner_t = _convert_latex_math_inner(arg, allow_align=False)
                if opt is not None:
                    out.append(f"root({_convert_latex_math_inner(opt, allow_align=False)}, {inner_t})")
                else:
                    out.append(f"sqrt({inner_t})")
                i = p2
                continue

            if cmd in ("mathbb",):
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError("malformed_mathbb")
                inner_s = arg.strip()
                if inner_s in _BLACKBOARD_MAP:
                    out.append(f" {_BLACKBOARD_MAP[inner_s]} ")
                else:
                    out.append(f"bb({inner_s})")
                i = p1
                continue

            if cmd in ("mathcal", "mathfrak", "mathscr", "mathbf", "boldsymbol", "mathit", "mathsf", "mathtt"):
                fn_map = {
                    "mathcal": "cal", "mathfrak": "frak", "mathscr": "cal",
                    "mathbf": "bold", "boldsymbol": "bold", "mathit": "italic",
                    "mathsf": "sans", "mathtt": "mono",
                }
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError(f"malformed_{cmd}")
                inner_t = _convert_latex_math_inner(arg, allow_align=False)
                out.append(f"{fn_map[cmd]}({inner_t})")
                i = p1
                continue

            if cmd == "mathrm":
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError("malformed_mathrm")
                a_clean = arg.strip()
                if a_clean == "d":
                    out.append(" dif ")
                elif len(a_clean) == 1 and a_clean.isalpha():
                    out.append(f" upright({a_clean}) ")
                else:
                    esc = a_clean.replace("\\", "\\\\").replace('"', '\\"')
                    out.append(f'"{esc}"')
                i = p1
                continue

            if cmd in ("text", "mbox", "hbox"):
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError(f"malformed_{cmd}")
                esc = arg.replace("\\", "\\\\").replace('"', '\\"')
                out.append(f'"{esc}"')
                i = p1
                continue

            if cmd in ("pmod", "pod", "mod"):
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError(f"malformed_{cmd}")
                inner_m = _convert_latex_math_inner(arg, allow_align=False)
                if cmd == "pmod":
                    out.append(f' med (op("mod") {inner_m})')
                elif cmd == "pod":
                    out.append(f' med ({inner_m})')
                else:
                    out.append(f' op("mod") {inner_m}')
                i = p1
                continue

            if cmd == "bmod":
                out.append(' op("mod") ')
                i = pos
                continue

            if cmd in ("operatorname",):
                arg, p1, ok = _read_arg(s, pos_star)
                if not ok:
                    raise _BailoutError("malformed_operatorname")
                esc = arg.strip().replace('"', '\\"')
                out.append(f'op("{esc}")')
                i = p1
                continue

            accent_map = {
                "hat": "hat", "widehat": "hat", "tilde": "tilde", "widetilde": "tilde",
                "bar": "overline", "overline": "overline", "underline": "underline",
                "vec": "arrow", "dot": "dot", "ddot": "dot.double",
            }
            if cmd in accent_map:
                arg, p1, ok = _read_arg(s, pos)
                if not ok:
                    raise _BailoutError(f"malformed_{cmd}")
                out.append(f"{accent_map[cmd]}({_convert_latex_math_inner(arg, allow_align=False)})")
                i = p1
                continue

            if cmd in ("overset", "stackrel", "underset"):
                top_or_bot, p1, ok1 = _read_arg(s, pos)
                base, p2, ok2 = _read_arg(s, p1)
                if not (ok1 and ok2):
                    raise _BailoutError(f"malformed_{cmd}")
                side = "b" if cmd == "underset" else "t"
                out.append(
                    f"attach({_convert_latex_math_inner(base, allow_align=False)}, "
                    f"{side}: {_convert_latex_math_inner(top_or_bot, allow_align=False)})"
                )
                i = p2
                continue

            if cmd in KNOWN_IGNORED_LATEX_CMDS:
                if cmd in ("left", "right"):
                    # Handle \left., \right., \left\|, etc. cleanly
                    nxt = pos
                    while nxt < n and s[nxt].isspace():
                        nxt += 1
                    if nxt < n and s[nxt] == ".":
                        i = nxt + 1
                        continue
                i = pos_star
                continue

            if cmd in LATEX_GREEK:
                out.append(f" {LATEX_GREEK[cmd]} ")
                i = pos
                continue

            if cmd in LATEX_OPERATORS:
                out.append(f" {LATEX_OPERATORS[cmd]} ")
                i = pos
                continue

            if cmd in LATEX_SYMBOLS:
                tok = LATEX_SYMBOLS[cmd]
                out.append(f" {tok} " if tok else " ")
                i = pos
                continue

            raise _BailoutError(f"unsupported_cmd:\\{cmd}")

        # Scripts ^ and _
        if ch in ("^", "_"):
            arg, pos1, ok = _read_arg(s, i + 1)
            if not ok:
                out.append(ch)
                i += 1
                continue
            conv = _convert_latex_math_inner(arg, allow_align=False)
            out.append(f"{ch}{_wrap_script_arg_typst(conv)}")
            i = pos1
            continue

        # Raw braced group {...} -> (...) in Typst math
        if ch == "{":
            arg, pos1, ok = _read_arg(s, i)
            if ok:
                conv = _convert_latex_math_inner(arg, allow_align=False)
                out.append(f"({conv})")
                i = pos1
                continue

        # Ampersand alignment inside align*
        if ch == "&":
            out.append(" & ")
            i += 1
            continue

        # Implicit multiplication splitting for bare ASCII letter runs
        if ch.isalpha() and ord(ch) < 128:
            j = i + 1
            while j < n and s[j].isalpha() and ord(s[j]) < 128:
                j += 1
            ident = s[i:j]
            out.append(_split_implicit_vars(ident))
            i = j
            continue

        if ch == '"':
            out.append('\\"')
            i += 1
            continue

        out.append(ch)
        i += 1

    res = "".join(out)
    # Normalize excessive horizontal spaces without collapsing line breaks ` \ `
    res = re.sub(r"[ \t]{2,}", " ", res)
    res = re.sub(r"\(\s+", "(", res)
    res = re.sub(r"\s+\)", ")", res)
    return res.strip()


def _convert_typst_math_inner(body: str) -> str:
    """Translate core Typst math syntax back to standard LaTeX math cleanly."""
    s = body.strip()
    if not s:
        return ""
    if "#cummings_raw_math" in s:
        raise _BailoutError("raw_placeholder_present")

    # Simple symbol & function table (token-based)
    fn_map = {
        "bb": r"\mathbb", "cal": r"\mathcal", "frak": r"\mathfrak",
        "bold": r"\mathbf", "italic": r"\mathit", "sans": r"\mathsf",
        "mono": r"\mathtt", "upright": r"\mathrm",
        "hat": r"\hat", "tilde": r"\tilde", "overline": r"\overline",
        "bar": r"\bar", "underline": r"\underline", "arrow": r"\vec",
        "dot": r"\dot", "dot.double": r"\ddot",
    }
    sym_map: dict[str, str] = {v: "\\" + k for k, v in LATEX_GREEK.items()}
    sym_map.update({
        "arrow.l.double": r"\Leftarrow", "arrow.r.double": r"\Rightarrow",
        "arrow.l.r.double": r"\Leftrightarrow",
        "RR": r"\mathbb{R}", "NN": r"\mathbb{N}", "ZZ": r"\mathbb{Z}",
        "QQ": r"\mathbb{Q}", "CC": r"\mathbb{C}", "FF": r"\mathbb{F}", "HH": r"\mathbb{H}",
        "dif": r"\mathrm{d}", "infinity": r"\infty", "oo": r"\infty",
        "nothing": r"\emptyset", "emptyset": r"\emptyset",
        "subset.eq": r"\subseteq", "supset.eq": r"\supseteq",
        "in.not": r"\notin", "plus.minus": r"\pm", "minus.plus": r"\mp",
        "product": r"\prod", "integral": r"\int", "integral.double": r"\iint",
        "integral.triple": r"\iiint", "integral.cont": r"\oint",
        "union": r"\cup", "inter": r"\cap", "sect": r"\cap", "union.big": r"\bigcup", "inter.big": r"\bigcap", "sect.big": r"\bigcap",
        "without": r"\setminus", "dot.op": r"\cdot", "tilde.op": r"\sim",
        "tilde.eq": r"\simeq", "tilde.equiv": r"\cong", "plus.circle": r"\oplus",
        "times.circle": r"\otimes", "plus.o": r"\oplus", "times.o": r"\otimes",
        "plus.o.big": r"\bigoplus", "times.o.big": r"\bigotimes",
        "compose": r"\circ", "circle.tiny": r"\circ", "dagger": r"\dagger",
        "dots.h": r"\ldots", "dots.c": r"\cdots",
        "dots.v": r"\vdots", "dots.down": r"\ddots",
        "angle.l": r"\langle", "angle.r": r"\rangle",
        "square.stroked": r"\square", "square.filled": r"\blacksquare",
        "epsilon.alt": r"\varepsilon", "phi.alt": r"\varphi", "theta.alt": r"\vartheta",
        "sigma.alt": r"\varsigma", "rho.alt": r"\varrho", "pi.alt": r"\varpi",
        "thin": r"\,", "med": r"\:", "thick": r"\;", "quad": r"\quad", "wide": r"\qquad",
        "forall": r"\forall", "exists": r"\exists", "exists.not": r"\nexists",
        "equiv": r"\equiv", "approx": r"\approx", "times": r"\times", "div": r"\div",
        "in": r"\in", "subset": r"\subset", "supset": r"\supset",
        "sum": r"\sum", "lim": r"\lim", "limsup": r"\limsup", "liminf": r"\liminf",
        "sup": r"\sup", "inf": r"\inf", "max": r"\max", "min": r"\min",
        "sin": r"\sin", "cos": r"\cos", "tan": r"\tan", "cot": r"\cot",
        "sec": r"\sec", "csc": r"\csc", "arcsin": r"\arcsin", "arccos": r"\arccos", "arctan": r"\arctan",
        "sinh": r"\sinh", "cosh": r"\cosh", "tanh": r"\tanh",
        "exp": r"\exp", "log": r"\log", "ln": r"\ln", "det": r"\det",
        "dim": r"\dim", "ker": r"\ker", "deg": r"\deg", "gcd": r"\gcd", "arg": r"\arg",
        "im": r"\operatorname{im}", "nabla": r"\nabla", "partial": r"\partial",
        "ell": r"\ell", "aleph": r"\aleph", "Re": r"\Re", "Im": r"\Im",
    })
    op_toks = [
        ("<==>", r" \iff "), ("<-->", r" \longleftrightarrow "), ("|-->", r" \longmapsto "),
        ("==>", r" \implies "), ("-->", r" \longrightarrow "), ("<--", r" \longleftarrow "),
        ("<=>", r" \Leftrightarrow "), ("|->", r" \mapsto "),
        ("<->", r" \leftrightarrow "), ("->", r" \to "), ("<-", r" \leftarrow "),
        ("=>", r" \Rightarrow "), ("<=", r" \le "), (">=", r" \ge "), ("!=", r" \neq "),
        ("||", r" \| "),
    ]

    def _read_parens(txt: str, pos: int) -> tuple[str, int]:
        depth = 0
        i = pos
        while i < len(txt):
            if txt[i] == '"':
                i += 1
                while i < len(txt):
                    if txt[i] == "\\":
                        i += 2
                        continue
                    if txt[i] == '"':
                        i += 1
                        break
                    i += 1
                continue
            if txt[i] == "(":
                depth += 1
            elif txt[i] == ")":
                depth -= 1
                if depth == 0:
                    return txt[pos + 1 : i], i + 1
            i += 1
        return txt[pos + 1 :], len(txt)

    def _split_top_args(txt: str, sep: str) -> list[str]:
        parts: list[str] = []
        cur: list[str] = []
        d = 0
        i = 0
        while i < len(txt):
            c = txt[i]
            if c == '"':
                j = i + 1
                while j < len(txt):
                    if txt[j] == "\\":
                        j += 2
                        continue
                    if txt[j] == '"':
                        j += 1
                        break
                    j += 1
                cur.append(txt[i:j])
                i = j
                continue
            if c in "([{":
                d += 1
            elif c in ")]}" and d > 0:
                d -= 1
            if d == 0 and txt.startswith(sep, i):
                parts.append("".join(cur))
                cur = []
                i += len(sep)
                continue
            cur.append(c)
            i += 1
        parts.append("".join(cur))
        return parts

    # Iterative token emission with simple fraction folding `(A)/(B)` or `A/B`
    tokens: list[tuple[str, str]] = []  # (kind, rendered_latex)
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == " " or c == "\t" or c == "\r":
            if tokens and tokens[-1][0] != "SPACE":
                tokens.append(("SPACE", " "))
            i += 1
            continue
        if c == "\n":
            tokens.append(("SPACE", "\n"))
            i += 1
            continue
        if c == "\\" and i + 1 < n and s[i + 1] in (" ", "\n", "\r"):
            tokens.append(("OP", r" \\ "))
            i += 2
            continue
        if c == "\\" and i + 1 < n and not s[i + 1].isalpha():
            tokens.append(("ATOM", "\\" + s[i + 1]))
            i += 2
            continue
        if c == '"':
            j = i + 1
            while j < n:
                if s[j] == "\\":
                    j += 2
                    continue
                if s[j] == '"':
                    j += 1
                    break
                j += 1
            inner_q = s[i + 1 : j - 1].replace('"', "").replace("\\\\", "\\")
            tokens.append(("ATOM", rf"\text{{{inner_q}}}"))
            i = j
            continue

        matched_op = False
        for top, lop in op_toks:
            if s.startswith(top, i):
                tokens.append(("OP", lop))
                i += len(top)
                matched_op = True
                break
        if matched_op:
            continue

        if c == "/" and not (tokens and tokens[-1][0] == "SLASH"):
            tokens.append(("SLASH", "/"))
            i += 1
            continue

        if c in ("^", "_"):
            j = i + 1
            while j < n and s[j] == " ":
                j += 1
            if j < n and s[j] == "(":
                inner, end_p = _read_parens(s, j)
                tokens.append(("SCRIPT", f"{c}{{{_convert_typst_math_inner(inner)}}}"))
                i = end_p
                continue
            elif j < n:
                m_tok = re.match(r"[A-Za-z0-9.]+", s[j:])
                if m_tok:
                    raw_sc = m_tok.group(0)
                    conv_sc = sym_map.get(raw_sc, raw_sc)
                    tokens.append(("SCRIPT", f"{c}{{{conv_sc}}}"))
                    i = j + len(raw_sc)
                    continue

        if c == "(":
            inner, end_p = _read_parens(s, i)
            conv_in = _convert_typst_math_inner(inner)
            tokens.append(("GROUP", f"({conv_in})", ) if False else ("PAREN_GROUP", conv_in))
            i = end_p
            continue

        if c.isalpha():
            m_id = re.match(r"[A-Za-z][A-Za-z0-9.]*", s[i:])
            assert m_id is not None
            word = m_id.group(0).rstrip(".")
            pos = i + len(word)
            if pos < n and s[pos] == "(":
                arg_str, end_p = _read_parens(s, pos)
                if word == "sqrt":
                    tokens.append(("ATOM", rf"\sqrt{{{_convert_typst_math_inner(arg_str)}}}"))
                elif word == "root":
                    args = _split_top_args(arg_str, ",")
                    if len(args) == 2:
                        tokens.append(("ATOM", rf"\sqrt[{_convert_typst_math_inner(args[0])}]{{{_convert_typst_math_inner(args[1])}}}"))
                    else:
                        tokens.append(("ATOM", rf"\sqrt{{{_convert_typst_math_inner(arg_str)}}}"))
                elif word == "binom":
                    args = _split_top_args(arg_str, ",")
                    if len(args) == 2:
                        tokens.append(("ATOM", rf"\binom{{{_convert_typst_math_inner(args[0])}}}{{{_convert_typst_math_inner(args[1])}}}"))
                    else:
                        raise _BailoutError("malformed_typst_binom")
                elif word == "op":
                    clean_op = arg_str.strip().strip('"')
                    tokens.append(("ATOM", rf"\operatorname{{{clean_op}}}"))
                elif word == "cases":
                    rows = _split_top_args(arg_str, ",")
                    conv_rows = [_convert_typst_math_inner(r) for r in rows if r.strip()]
                    tokens.append(("ATOM", r"\begin{cases} " + r" \\ ".join(conv_rows) + r" \end{cases}"))
                elif word == "mat":
                    # Support delim: "(" / "[" / "|" / none
                    env_name = "pmatrix"
                    clean_arg = arg_str
                    m_del = re.match(r'\s*delim\s*:\s*("."|none)\s*,\s*(.*)\Z', arg_str, re.DOTALL)
                    if m_del:
                        dval = m_del.group(1)
                        clean_arg = m_del.group(2)
                        env_name = {'"("': "pmatrix", '"["': "bmatrix", '"|"': "vmatrix", "none": "matrix"}.get(dval, "pmatrix")
                    rows = _split_top_args(clean_arg, ";")
                    mat_rows = []
                    for r in rows:
                        cols = _split_top_args(r, ",")
                        mat_rows.append(" & ".join(_convert_typst_math_inner(cl) for cl in cols))
                    tokens.append(("ATOM", rf"\begin{{{env_name}}} " + r" \\ ".join(mat_rows) + rf" \end{{{env_name}}}"))
                elif word in fn_map:
                    tokens.append(("ATOM", rf"{fn_map[word]}{{{_convert_typst_math_inner(arg_str)}}}"))
                elif word in sym_map:
                    tokens.append(("ATOM", rf"{sym_map[word]}({ _convert_typst_math_inner(arg_str) })"))
                elif len(word) == 1:
                    tokens.append(("ATOM", rf"{word}({ _convert_typst_math_inner(arg_str) })"))
                else:
                    tokens.append(("ATOM", rf"\operatorname{{{word}}}({ _convert_typst_math_inner(arg_str) })"))
                i = end_p
                continue

            # Bare identifier / symbol
            if word in sym_map:
                tokens.append(("ATOM", sym_map[word] + " "))
            elif len(word) >= 2 and word.isalpha():
                tokens.append(("ATOM", rf"\operatorname{{{word}}} "))
            else:
                tokens.append(("ATOM", word))
            i = pos
            continue

        if c.isdigit():
            m_num = re.match(r"[0-9]+(?:\.[0-9]+)?", s[i:])
            num_txt = m_num.group(0) if m_num else c
            tokens.append(("ATOM", num_txt))
            i += len(num_txt)
            continue

        tokens.append(("OP", c))
        i += 1

    # Post-pass: fold `A / B` and `(A) / (B)` into `\frac{A}{B}`
    # Drop SPACE directly adjacent to SLASH first
    compact: list[tuple[str, str]] = []
    idx = 0
    while idx < len(tokens):
        kind, val = tokens[idx]
        if kind == "SPACE":
            prev_is_slash = bool(compact and compact[-1][0] == "SLASH")
            next_is_slash = (idx + 1 < len(tokens) and tokens[idx + 1][0] == "SLASH")
            if prev_is_slash or next_is_slash:
                idx += 1
                continue
        compact.append((kind, val))
        idx += 1

    folded: list[str] = []
    idx = 0
    while idx < len(compact):
        if idx + 2 < len(compact) and compact[idx + 1][0] == "SLASH":
            lhs_k, lhs_v = compact[idx]
            rhs_k, rhs_v = compact[idx + 2]
            if lhs_k in ("PAREN_GROUP", "ATOM") and rhs_k in ("PAREN_GROUP", "ATOM"):
                folded.append(rf"\frac{{{lhs_v.strip()}}}{{{rhs_v.strip()}}}")
                idx += 3
                continue
        k, v = compact[idx]
        if k == "PAREN_GROUP":
            folded.append(f"({v})")
        else:
            folded.append(v)
        idx += 1

    return re.sub(r"[ \t]{2,}", " ", "".join(folded)).strip()


def translate_math(
    body: str,
    src: Dialect,
    dst: Dialect,
    *,
    display: bool = False,
) -> tuple[str, bool, str | None]:
    """Translate math expression between `latex` and `typst`; returns `(text, is_exact, reason)`."""
    if src == dst:
        return body, True, None
    try:
        if src == "latex" and dst == "typst":
            translated = _convert_latex_math_inner(body, allow_align=display)
            return translated, True, None
        if src == "typst" and dst == "latex":
            translated = _convert_typst_math_inner(body)
            return translated, True, None
    except _BailoutError as err:
        return body, False, err.reason
    return body, False, f"unsupported_pair:{src}->{dst}"
