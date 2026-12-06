"""Vérifie statiquement les textes littéraux envoyés en MarkdownV2.

Telegram refuse tout le message si un caractère réservé n'est pas échappé
(bug « Mot-clé perdu » en prod). Les parties dynamiques passent par
sanitize_md ; ici on contrôle les morceaux de texte écrits en dur.
"""
import ast
import glob
import os

import pytest

ROOT     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESERVED = set("_*[]()~`>#+-=|{}.!")
FORMAT   = set("*_`~|")            # marqueurs de mise en forme utilisés volontairement


def _literal_parts(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.JoinedStr):
        for v in node.values:
            yield from _literal_parts(v)
    elif isinstance(node, ast.BinOp):
        yield from _literal_parts(node.left)
        yield from _literal_parts(node.right)


def _unescaped(text: str) -> set:
    bad, i, in_code = set(), 0, False
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "`":
            in_code = not in_code          # dans `…`, seuls ` et \ sont réservés
        elif not in_code and c in RESERVED and c not in FORMAT:
            bad.add(c)
        i += 1
    return bad


def _markdown_v2_calls():
    for path in sorted(glob.glob(os.path.join(ROOT, "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and node.args and any(
                k.arg == "parse_mode" and isinstance(k.value, ast.Constant) and k.value.value == "MarkdownV2"
                for k in node.keywords
            ):
                yield f"{os.path.basename(path)}:{node.lineno}", node.args[0]


CALLS = list(_markdown_v2_calls())


def test_scanner_finds_calls():
    assert len(CALLS) > 20


@pytest.mark.parametrize("where,arg", CALLS, ids=[w for w, _ in CALLS])
def test_reserved_chars_escaped(where, arg):
    bad = set()
    for part in _literal_parts(arg):
        bad |= _unescaped(part)
    assert not bad, f"{where} : caractères MarkdownV2 non échappés {sorted(bad)}"
