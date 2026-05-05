"""
Fixit rule: upgrade the legacy `attr.s` / `attr.ib` API to the modern
`attrs.define` / `attrs.field` API.
"""

from typing import Dict, List, Set

import libcst as cst
from libcst.metadata import QualifiedNameProvider

from fixit import Invalid, LintRule, Valid


# Qualified names of the legacy decorators (every alias `attr` exposes).
LEGACY_DECORATORS: Set[str] = {
    "attr.s",
    "attr.attrs",
    "attr.attributes",
    "attr.dataclass",  # easter-egg alias for attrs(auto_attribs=True)
}

# Qualified names of the legacy field/attribute callables.
LEGACY_FIELDS: Set[str] = {
    "attr.ib",
    "attr.attrib",
    "attr.attr",
}


class _ApplyRewrites(cst.CSTTransformer):
    """Replaces every collected legacy-API node with its modern equivalent."""

    def __init__(self, replacements: Dict[int, cst.CSTNode]) -> None:
        super().__init__()
        # id(original_node) -> replacement_node
        self._replacements = replacements

    def on_leave(self, original_node, updated_node):  # type: ignore[override]
        new = self._replacements.get(id(original_node))
        if new is not None:
            return new
        return super().on_leave(original_node, updated_node)


def _is_module_docstring(stmt: cst.BaseStatement) -> bool:
    if not isinstance(stmt, cst.SimpleStatementLine):
        return False
    if len(stmt.body) != 1:
        return False
    expr = stmt.body[0]
    return isinstance(expr, cst.Expr) and isinstance(
        expr.value, (cst.SimpleString, cst.ConcatenatedString)
    )


def _is_future_import(stmt: cst.BaseStatement) -> bool:
    if not isinstance(stmt, cst.SimpleStatementLine):
        return False
    return any(
        isinstance(inner, cst.ImportFrom)
        and isinstance(inner.module, cst.Name)
        and inner.module.value == "__future__"
        for inner in stmt.body
    )


def _ensure_attrs_import(module: cst.Module, names: List[str]) -> cst.Module:
    """
    Return ``module`` with ``from attrs import <names>`` available.

    If a bare ``from attrs import ...`` statement already exists, missing
    names are appended to it (preserving the user's existing order).
    Otherwise a fresh statement is inserted right after any leading
    module docstring and any ``from __future__ import ...`` lines --
    placing it above either is invalid Python or silently turns the
    docstring into a regular expression statement.
    """
    body = list(module.body)

    # 1) Merge into an existing `from attrs import ...` if present.
    for stmt_idx, stmt in enumerate(body):
        if not isinstance(stmt, cst.SimpleStatementLine):
            continue
        for inner_idx, inner in enumerate(stmt.body):
            if not (
                isinstance(inner, cst.ImportFrom)
                and inner.relative == ()
                and isinstance(inner.module, cst.Name)
                and inner.module.value == "attrs"
                and not isinstance(inner.names, cst.ImportStar)
            ):
                continue
            existing = {
                a.name.value
                for a in inner.names
                if isinstance(a.name, cst.Name)
            }
            to_add = [n for n in names if n not in existing]
            if not to_add:
                return module
            new_aliases = [
                *inner.names,
                *(cst.ImportAlias(name=cst.Name(n)) for n in to_add),
            ]
            new_inner = inner.with_changes(names=new_aliases)
            new_stmt_body = list(stmt.body)
            new_stmt_body[inner_idx] = new_inner
            body[stmt_idx] = stmt.with_changes(body=tuple(new_stmt_body))
            return module.with_changes(body=tuple(body))

    # 2) Otherwise, insert a fresh import after docstring + futures.
    insert_at = 0
    if body and _is_module_docstring(body[0]):
        insert_at = 1
    while insert_at < len(body) and _is_future_import(body[insert_at]):
        insert_at += 1

    new_import = cst.SimpleStatementLine(
        body=[
            cst.ImportFrom(
                module=cst.Name("attrs"),
                names=[cst.ImportAlias(name=cst.Name(n)) for n in names],
            )
        ],
    )

    # Preserve blank-line structure: libcst attaches blank lines to the
    # NEXT statement's `leading_lines`, so the blank separating (say)
    # `from __future__ import ...` from `import attr` lives on the
    # latter.  When we splice ourselves in between, that blank would
    # otherwise appear *below* us instead of *above*.  Steal just the
    # leading blank lines (not attached comments, which belong to the
    # statement they describe).
    if insert_at < len(body):
        next_stmt = body[insert_at]
        leading = getattr(next_stmt, "leading_lines", ())
        blanks: List[cst.EmptyLine] = []
        for line in leading:
            if line.comment is not None:
                break
            blanks.append(line)
        if blanks:
            new_import = new_import.with_changes(leading_lines=tuple(blanks))
            body[insert_at] = next_stmt.with_changes(
                leading_lines=tuple(leading[len(blanks):])
            )
    body.insert(insert_at, new_import)
    return module.with_changes(body=tuple(body))


class UpgradeAttrsAPI(LintRule):
    """
    Upgrades the legacy `attr.s` / `attr.ib` API (added 2015) to the
    modern `attrs.define` / `attrs.field` API (added in attrs 20.1.0,
    documented since November 2021).

    Rewrites every reference -- regardless of import style -- of:

      * `attr.s`, `attr.attrs`, `attr.attributes` (and any aliased
        imports, e.g. `from attr import s as s_`) to a bare `define`.
      * `attr.ib`, `attr.attrib`, `attr.attr` to a bare `field`.

    `attr.dataclass` is reported but NOT auto-rewritten -- see README.

    The required `from attrs import ...` import is added once per file,
    only listing the names actually used after rewriting.

    The rule deliberately does NOT touch existing `import attr` lines
    or remove the legacy names from `from attr import ...` statements;
    other code in the file may still depend on them, and removing
    unused imports is the job of a different lint.

    Behavioural differences between `@attr.s` and `@define` are NOT
    auto-corrected -- see this package's README.
    """

    MESSAGE: str = (
        "Use the modern attrs API: `@define` / `field()` instead of "
        "the legacy `@attr.s` / `attr.ib()`. "
        "(Note: `define` has different defaults from `attr.s` -- "
        "review carefully.)"
    )

    METADATA_DEPENDENCIES = (QualifiedNameProvider,)

    VALID = [
        # already on the new API
        Valid(
            """
            from attrs import define, field

            @define
            class Point:
                x: int = field()
                y: int = field()
            """
        ),
        Valid(
            """
            import attrs

            @attrs.define
            class Point:
                x: int
            """
        ),
        # unrelated decorators / calls are left alone
        Valid(
            """
            @some_other_decorator
            class C: pass
            """
        ),
        Valid("ib()"),  # bare `ib` not from attr
    ]

    INVALID = [
        # 1. classic attribute-access style.
        Invalid(
            """
            import attr

            @attr.s
            class Point:
                x = attr.ib()
                y = attr.ib(default=0)
            """,
            expected_replacement="""
            from attrs import define, field
            import attr

            @define
            class Point:
                x = field()
                y = field(default=0)
            """,
        ),
        # 2. called decorator with kwargs.
        Invalid(
            """
            import attr

            @attr.s(slots=True, frozen=True)
            class Frozen:
                x = attr.ib()
            """,
            expected_replacement="""
            from attrs import define, field
            import attr

            @define(slots=True, frozen=True)
            class Frozen:
                x = field()
            """,
        ),
        # 3. `from attr import s, ib` style.
        Invalid(
            """
            from attr import s, ib

            @s
            class Point:
                x = ib()
            """,
            expected_replacement="""
            from attrs import define, field
            from attr import s, ib

            @define
            class Point:
                x = field()
            """,
        ),
        # 4. aliased imports.
        Invalid(
            """
            from attr import attrs as A, attrib as F

            @A
            class Point:
                x = F(default=1)
            """,
            expected_replacement="""
            from attrs import define, field
            from attr import attrs as A, attrib as F

            @define
            class Point:
                x = field(default=1)
            """,
        ),
        # 5. `attr.dataclass` -- reported but NOT autofixed.  Mapping
        # it to `define` is semantically equivalent (define auto-detects
        # annotated attributes), but `attr.dataclass` is a deliberate
        # human-readable hint and we don't silently drop it.
        Invalid(
            """
            import attr

            @attr.dataclass
            class Point:
                x: int
                y: int = 0
            """
        ),
        # 6. existing `from attrs import ...` -- merge new names into it
        # rather than adding a second import line.
        Invalid(
            """
            from attrs import define
            import attr

            @define
            class Point:
                x = attr.ib()
            """,
            expected_replacement="""
            from attrs import define, field
            import attr

            @define
            class Point:
                x = field()
            """,
        ),
        # 7. module docstring -- the new import must go AFTER it; placing
        # it above silently turns the docstring into a regular expression
        # statement and the module loses its `__doc__`.
        Invalid(
            '''
            """Module docstring."""

            import attr

            @attr.s
            class P:
                x = attr.ib()
            ''',
            expected_replacement='''
            """Module docstring."""

            from attrs import define, field
            import attr

            @define
            class P:
                x = field()
            ''',
        ),
        # 8. `from __future__ import ...` MUST stay at the top of the
        # file or Python raises SyntaxError.
        Invalid(
            """
            from __future__ import annotations

            import attr

            @attr.s
            class P:
                x = attr.ib()
            """,
            expected_replacement="""
            from __future__ import annotations

            from attrs import define, field
            import attr

            @define
            class P:
                x = field()
            """,
        ),
        # 9. docstring + future combo.
        Invalid(
            '''
            """Doc."""

            from __future__ import annotations

            import attr

            @attr.s
            class P:
                x = attr.ib()
            ''',
            expected_replacement='''
            """Doc."""

            from __future__ import annotations

            from attrs import define, field
            import attr

            @define
            class P:
                x = field()
            ''',
        ),
    ]

    def __init__(self) -> None:
        super().__init__()
        # id(original_node) -> replacement node, accumulated as we walk.
        self._rewrites: Dict[int, cst.CSTNode] = {}
        # Per-violation reports we want to surface to the user.  Only the
        # FIRST gets the consolidated module-level autofix attached (so we
        # don't ship N overlapping patches that cancel each other out);
        # the rest are message-only to give precise locations.
        self._reports: List[cst.CSTNode] = []
        self._needs_define: bool = False
        self._needs_field: bool = False
        # `attr.dataclass` cases are reported with no autofix even when
        # they're the only thing in the file.
        self._dataclass_reports: List[cst.CSTNode] = []

    # ------------------------------------------------------------------
    # Decorator detection
    # ------------------------------------------------------------------

    def visit_Decorator(self, node: cst.Decorator) -> None:
        deco = node.decorator
        callable_expr = deco.func if isinstance(deco, cst.Call) else deco

        if not self._is_legacy_qname(callable_expr, LEGACY_DECORATORS):
            return

        if self._is_legacy_qname(callable_expr, {"attr.dataclass"}):
            self._dataclass_reports.append(node)
            return

        new_callable = cst.Name("define")
        if isinstance(deco, cst.Call):
            new_deco: cst.BaseExpression = deco.with_changes(func=new_callable)
        else:
            new_deco = new_callable

        self._rewrites[id(node)] = node.with_changes(decorator=new_deco)
        self._reports.append(node)
        self._needs_define = True

    # ------------------------------------------------------------------
    # Field-call detection
    # ------------------------------------------------------------------

    def visit_Call(self, node: cst.Call) -> None:
        if not self._is_legacy_qname(node.func, LEGACY_FIELDS):
            return

        self._rewrites[id(node)] = node.with_changes(func=cst.Name("field"))
        self._reports.append(node)
        self._needs_field = True

    # ------------------------------------------------------------------
    # Consolidated module-level rewrite
    # ------------------------------------------------------------------

    def leave_Module(self, original_node: cst.Module) -> None:
        # `attr.dataclass` reports get surfaced regardless -- they have no
        # autofix and don't need one.
        for node in self._dataclass_reports:
            self.report(node)

        if not self._rewrites:
            return

        # Apply every collected per-node rewrite in a single transformer
        # pass over the original module, then merge/insert the new import.
        rewritten = original_node.visit(_ApplyRewrites(self._rewrites))

        new_names: List[str] = []
        if self._needs_define:
            new_names.append("define")
        if self._needs_field:
            new_names.append("field")

        full_replacement = _ensure_attrs_import(rewritten, new_names)

        # Surface every legacy-API site for visibility (message-only), and
        # attach the consolidated autofix to the module itself.  Fixit's
        # engine skips children of any node it's about to replace, so the
        # module-level patch wholesale supersedes the per-site reports.
        for node in self._reports:
            self.report(node)
        self.report(original_node, replacement=full_replacement)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _is_legacy_qname(
        self, node: cst.CSTNode, expected: Set[str]
    ) -> bool:
        names = self.get_metadata(QualifiedNameProvider, node, None)
        if not names:
            return False
        return any(n.name in expected for n in names)
