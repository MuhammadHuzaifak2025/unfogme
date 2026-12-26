"""Widen a matching line to the function or class around it."""

from functools import lru_cache
from pathlib import Path

MAX_BLOCK_LINES = 60

_LANGUAGES = {
    ".py": ("tree_sitter_python", "language"),
    ".js": ("tree_sitter_javascript", "language"),
    ".jsx": ("tree_sitter_javascript", "language"),
    ".mjs": ("tree_sitter_javascript", "language"),
    ".cjs": ("tree_sitter_javascript", "language"),
    ".ts": ("tree_sitter_typescript", "language_typescript"),
    ".tsx": ("tree_sitter_typescript", "language_tsx"),
    ".go": ("tree_sitter_go", "language"),
    ".java": ("tree_sitter_java", "language"),
    ".rs": ("tree_sitter_rust", "language"),
}

_DEFINITIONS = {
    "function_definition", "class_definition", "decorated_definition",
    "function_declaration", "method_definition", "class_declaration", "lexical_declaration",
    "method_declaration", "type_declaration", "constructor_declaration",
    "function_item", "impl_item", "struct_item", "enum_item",
}  # fmt: skip


@lru_cache
def _parser(suffix: str):
    if suffix not in _LANGUAGES:
        return None
    from importlib import import_module

    from tree_sitter import Language, Parser

    module, function = _LANGUAGES[suffix]
    return Parser(Language(getattr(import_module(module), function)()))


class SourceFile:
    def __init__(self, path: Path, text: str) -> None:
        self.lines = text.split("\n")
        parser = _parser(path.suffix.lower())
        self._tree = parser.parse(text.encode()) if parser else None

    def block(self, line: int) -> tuple[int, int, str | None]:
        """1-based first and last line of the smallest definition containing `line`, and its name."""
        node = None
        if self._tree:
            text = self.lines[line - 1]
            indent = len(text) - len(text.lstrip())
            point = (line - 1, len(text[:indent].encode()))
            node = self._tree.root_node.descendant_for_point_range(point, point)
        while node and node.type not in _DEFINITIONS:
            node = node.parent

        if node is None:
            return max(1, line - 8), min(len(self.lines), line + 16), None

        if node.parent and node.parent.type in ("decorated_definition", "export_statement"):
            node = node.parent
        first, last = node.start_point[0] + 1, node.end_point[0] + 1
        if last - first + 1 > MAX_BLOCK_LINES:  # a long body: keep the part around the match
            first = max(first, line - MAX_BLOCK_LINES // 3)
            last = min(last, first + MAX_BLOCK_LINES - 1)
        return first, last, _name(node)


def _name(node) -> str | None:
    name = node.child_by_field_name("name")
    if name:
        return name.text.decode(errors="replace")
    for child in node.named_children:
        if found := _name(child):
            return found
    return None
