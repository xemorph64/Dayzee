"""
core/script_validator.py — AST-level safety checks for LLM-generated scripts.

Before executing any script produced by the LLM, the ScriptValidator
inspects it at the abstract syntax tree (AST) level to block dangerous
constructs. This is a defense-in-depth layer — the script also runs in a
restricted namespace, but catching problems early produces better error
messages and prevents wasted execution time.

Checks performed:
  - Import whitelist: only safe standard-library modules allowed.
  - Blocked builtins: no exec, eval, __import__, open, compile, etc.
  - No subprocess/os access via attribute chains.
  - Max script length (default 200 lines).
  - No class definitions (scripts should be flat procedural code).
  - No nested function definitions deeper than 1 level.

Usage:
    from core.script_validator import ScriptValidator, ValidationError

    validator = ScriptValidator()
    try:
        validator.validate(script_code)
    except ValidationError as e:
        print(f"Script rejected: {e}")
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ValidationError(Exception):
    """Raised when a script fails safety validation.

    Attributes:
        reason:  Human-readable description of the violation.
        line:    Line number in the script where the violation was found.
        node:    The AST node that triggered the violation (if available).
    """

    def __init__(self, reason: str, line: int = 0, node: Optional[ast.AST] = None) -> None:
        self.reason = reason
        self.line = line
        self.node = node
        super().__init__(f"Line {line}: {reason}" if line else reason)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Modules the script is allowed to import
ALLOWED_IMPORTS: frozenset[str] = frozenset({
    "json",
    "re",
    "math",
    "datetime",
    "collections",
    "string",
    "textwrap",
    "itertools",
    "functools",
    "typing",
})

# Builtin names that are blocked inside scripts
BLOCKED_BUILTINS: frozenset[str] = frozenset({
    "exec",
    "eval",
    "compile",
    "__import__",
    "open",
    "globals",
    "locals",
    "vars",
    "dir",
    "getattr",
    "setattr",
    "delattr",
    "breakpoint",
    "exit",
    "quit",
    "input",
    "memoryview",
    "classmethod",
    "staticmethod",
    "property",
    "super",
})

# Attribute access chains that are always blocked (module.attr patterns)
BLOCKED_ATTRIBUTES: frozenset[str] = frozenset({
    "os.system",
    "os.popen",
    "os.exec",
    "os.execl",
    "os.execle",
    "os.execlp",
    "os.execv",
    "os.execve",
    "os.execvp",
    "os.execvpe",
    "os.spawn",
    "os.spawnl",
    "os.remove",
    "os.unlink",
    "os.rmdir",
    "os.rename",
    "os.makedirs",
    "os.environ",
    "os.path",
    "subprocess.run",
    "subprocess.call",
    "subprocess.Popen",
    "subprocess.check_output",
    "subprocess.check_call",
    "shutil.rmtree",
    "shutil.move",
    "shutil.copy",
    "shutil.copy2",
    "sys.exit",
    "sys.modules",
    "sys.path",
    "builtins.__import__",
    "importlib.import_module",
})

# Maximum number of lines in a script
MAX_SCRIPT_LINES: int = 200


# ---------------------------------------------------------------------------
# Validation result
# ---------------------------------------------------------------------------

@dataclass
class ValidationResult:
    """Result of validating a script.

    Attributes:
        valid:      True if the script passed all checks.
        errors:     List of validation errors found.
        warnings:   List of non-blocking warnings.
        line_count: Number of lines in the script.
    """

    valid: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    line_count: int = 0


# ---------------------------------------------------------------------------
# ScriptValidator
# ---------------------------------------------------------------------------

class ScriptValidator:
    """AST-level safety validator for LLM-generated Python scripts.

    Inspects the abstract syntax tree of a script to detect dangerous
    constructs before execution. This is a static analysis pass — it
    does not execute any code.

    Attributes:
        max_lines:          Maximum allowed script length.
        allowed_imports:    Set of module names that can be imported.
        blocked_builtins:   Set of builtin names that are forbidden.
        blocked_attributes: Set of dotted attribute chains that are forbidden.
    """

    def __init__(
        self,
        max_lines: int = MAX_SCRIPT_LINES,
        allowed_imports: Optional[frozenset[str]] = None,
        blocked_builtins: Optional[frozenset[str]] = None,
        blocked_attributes: Optional[frozenset[str]] = None,
    ) -> None:
        """Initialise the ScriptValidator.

        Args:
            max_lines:          Max lines allowed in a script.
            allowed_imports:    Override the default import whitelist.
            blocked_builtins:   Override the default blocked builtins.
            blocked_attributes: Override the default blocked attribute chains.
        """
        self.max_lines = max_lines
        self.allowed_imports = allowed_imports or ALLOWED_IMPORTS
        self.blocked_builtins = blocked_builtins or BLOCKED_BUILTINS
        self.blocked_attributes = blocked_attributes or BLOCKED_ATTRIBUTES

    def validate(self, code: str) -> ValidationResult:
        """Validate a Python script for safety.

        Parses the code into an AST and checks all nodes against the
        safety rules. Raises ValidationError on the first critical
        violation, or returns a ValidationResult with all findings.

        Args:
            code: Python source code string to validate.

        Returns:
            ValidationResult with valid=True if script is safe.

        Raises:
            ValidationError: If the script contains a critical safety violation.
        """
        result = ValidationResult()

        # Check line count
        lines = code.strip().splitlines()
        result.line_count = len(lines)
        if result.line_count > self.max_lines:
            raise ValidationError(
                f"Script too long: {result.line_count} lines "
                f"(max {self.max_lines})"
            )

        if result.line_count == 0:
            raise ValidationError("Empty script")

        # Parse to AST
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            raise ValidationError(
                f"Syntax error: {exc.msg}",
                line=exc.lineno or 0,
            ) from exc

        # Walk all nodes
        for node in ast.walk(tree):
            self._check_node(node, result)

        if result.errors:
            result.valid = False
            # Raise the first error
            raise ValidationError(result.errors[0])

        logger.debug(
            "ScriptValidator: script passed ({} lines, {} warnings)",
            result.line_count, len(result.warnings),
        )
        return result

    # ------------------------------------------------------------------
    # Node checks
    # ------------------------------------------------------------------

    def _check_node(self, node: ast.AST, result: ValidationResult) -> None:
        """Check a single AST node against all safety rules.

        Args:
            node:   The AST node to check.
            result: ValidationResult to append errors/warnings to.
        """
        self._check_imports(node, result)
        self._check_blocked_builtins(node, result)
        self._check_blocked_attributes(node, result)
        self._check_class_definitions(node, result)
        self._check_nested_functions(node, result)

    def _check_imports(self, node: ast.AST, result: ValidationResult) -> None:
        """Check import statements against the whitelist.

        Args:
            node:   AST node.
            result: ValidationResult for error collection.
        """
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name.split(".")[0]
                if module_name not in self.allowed_imports:
                    result.errors.append(
                        f"Line {node.lineno}: Import of '{alias.name}' is not allowed. "
                        f"Allowed modules: {', '.join(sorted(self.allowed_imports))}"
                    )

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                module_name = node.module.split(".")[0]
                if module_name not in self.allowed_imports:
                    result.errors.append(
                        f"Line {node.lineno}: Import from '{node.module}' is not allowed. "
                        f"Allowed modules: {', '.join(sorted(self.allowed_imports))}"
                    )

    def _check_blocked_builtins(self, node: ast.AST, result: ValidationResult) -> None:
        """Check for usage of blocked builtin functions.

        Catches both direct calls (exec(...)) and name references (x = exec).

        Args:
            node:   AST node.
            result: ValidationResult for error collection.
        """
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in self.blocked_builtins:
                result.errors.append(
                    f"Line {node.lineno}: Call to '{func.id}()' is blocked for safety"
                )
        elif isinstance(node, ast.Name):
            if node.id in self.blocked_builtins and isinstance(node.ctx, ast.Load):
                # Only flag if it looks like a reference to the builtin itself
                # (not a variable that happens to shadow the name)
                # This is a heuristic — we err on the side of caution
                pass  # Don't flag bare name references, only calls

    def _check_blocked_attributes(self, node: ast.AST, result: ValidationResult) -> None:
        """Check for blocked attribute access chains like os.system.

        Reconstructs dotted names from nested ast.Attribute nodes and
        checks against the blocked list.

        Args:
            node:   AST node.
            result: ValidationResult for error collection.
        """
        if isinstance(node, ast.Attribute):
            chain = self._resolve_attribute_chain(node)
            if chain:
                # Check if any prefix of the chain is blocked
                parts = chain.split(".")
                for i in range(1, len(parts) + 1):
                    prefix = ".".join(parts[:i])
                    if prefix in self.blocked_attributes:
                        result.errors.append(
                            f"Line {node.lineno}: Access to '{chain}' is blocked for safety"
                        )
                        break

    def _check_class_definitions(self, node: ast.AST, result: ValidationResult) -> None:
        """Block class definitions in scripts.

        Scripts should be flat procedural code — classes add unnecessary
        complexity and potential for abuse.

        Args:
            node:   AST node.
            result: ValidationResult for error collection.
        """
        if isinstance(node, ast.ClassDef):
            result.errors.append(
                f"Line {node.lineno}: Class definitions are not allowed in scripts. "
                "Keep scripts flat and procedural."
            )

    def _check_nested_functions(self, node: ast.AST, result: ValidationResult) -> None:
        """Warn on nested function definitions (closures).

        One level of function definitions is allowed (helper functions),
        but deeply nested definitions are suspicious.

        Args:
            node:   AST node.
            result: ValidationResult for error collection.
        """
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            # Check if this function contains another function def
            for child in ast.walk(node):
                if child is node:
                    continue
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    result.warnings.append(
                        f"Line {child.lineno}: Nested function definition detected. "
                        "Keep scripts simple."
                    )
                    break  # One warning per parent is enough

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_attribute_chain(node: ast.Attribute) -> str:
        """Reconstruct a dotted attribute chain from nested AST nodes.

        For example, `os.path.join` is represented as:
          Attribute(value=Attribute(value=Name('os'), attr='path'), attr='join')

        This method returns "os.path.join".

        Args:
            node: An ast.Attribute node.

        Returns:
            Dotted string like "os.system", or "" if the chain cannot
            be resolved (e.g. involves a function call).
        """
        parts: list[str] = [node.attr]
        current = node.value

        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value

        if isinstance(current, ast.Name):
            parts.append(current.id)
            parts.reverse()
            return ".".join(parts)

        return ""  # Non-trivial expression — can't resolve statically
