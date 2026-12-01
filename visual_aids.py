"""Visual STEM plot renderer (Plotly) and strict AST-sandboxed Python runner."""

from __future__ import annotations

import ast
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from typing import Any

import plotly.graph_objects as go

_PLOT_BLOCK_RE = re.compile(r"```plot_spec\s*([\s\S]*?)```", re.IGNORECASE)
_PY_BLOCK_RE = re.compile(r"```(?:python|py)\s*\n([\s\S]*?)```", re.IGNORECASE)

_SAFE_MATH_NAMES = {
    "x": None,
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "exp": math.exp,
    "log": math.log,
    "log10": math.log10,
    "log2": math.log2,
    "sqrt": math.sqrt,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "pow": pow,
}

_ALLOWED_IMPORTS = {
    "math",
    "cmath",
    "statistics",
    "itertools",
    "functools",
    "collections",
    "heapq",
    "bisect",
    "random",
    "decimal",
    "fractions",
}

_FORBIDDEN_CALL_NAMES = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "input",
    "breakpoint",
    "help",
}


def safe_eval_math_expr(expr: str, x_val: float) -> float | None:
    """Evaluate a pure mathematical expression in variable x safely via AST."""
    normalized = (expr or "").replace("^", "**").strip()
    if not normalized or len(normalized) > 200:
        return None
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError:
        return None

    env = dict(_SAFE_MATH_NAMES)
    env["x"] = float(x_val)

    def _eval_node(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env and isinstance(env[node.id], (int, float)):
                return float(env[node.id])
            raise ValueError(f"Unknown identifier: {node.id}")
        if isinstance(node, ast.UnaryOp):
            val = _eval_node(node.operand)
            if isinstance(node.op, ast.USub):
                return -val
            if isinstance(node.op, ast.UAdd):
                return val
            raise ValueError("Unsupported unary op")
        if isinstance(node, ast.BinOp):
            left = _eval_node(node.left)
            right = _eval_node(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Pow):
                return left**right
            raise ValueError("Unsupported binary op")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = env.get(node.func.id)
            if callable(fn) and not node.keywords:
                args = [_eval_node(a) for a in node.args]
                return float(fn(*args))
        raise ValueError("Disallowed AST expression")

    try:
        res = _eval_node(tree)
        return res if math.isfinite(res) else None
    except Exception:
        return None


def extract_plot_specs(markdown_text: str) -> tuple[str, list[dict[str, Any]]]:
    """Extract validated plot_spec JSON blocks from assistant response."""
    specs: list[dict[str, Any]] = []

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(1).strip()
        try:
            obj = json.loads(raw)
        except Exception:
            return match.group(0)
        if isinstance(obj, dict) and (
            (isinstance(obj.get("series"), list) and obj["series"])
            or (isinstance(obj.get("vectors"), list) and obj["vectors"])
        ):
            specs.append(obj)
            return ""
        return match.group(0)

    cleaned = _PLOT_BLOCK_RE.sub(_repl, markdown_text or "")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, specs


def build_plotly_figure(spec: dict[str, Any]) -> go.Figure | None:
    """Build a dark-themed interactive Plotly figure from a validated plot_spec dict."""
    fig = go.Figure()
    palette = ["#4285F4", "#C58AF9", "#34D399", "#FBBF24", "#38BDF8"]
    traces_added = 0

    for idx, s in enumerate(spec.get("series") or []):
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or f"Curve {idx + 1}")
        color = palette[idx % len(palette)]
        mode = str(s.get("mode") or "lines")
        if mode not in ("lines", "markers", "lines+markers"):
            mode = "lines"

        x_vals: list[float] = []
        y_vals: list[float | None] = []

        if isinstance(s.get("x"), list) and isinstance(s.get("y"), list) and len(s["x"]) == len(s["y"]):
            try:
                x_vals = [float(v) for v in s["x"]]
                y_vals = [float(v) if v is not None else None for v in s["y"]]
            except (TypeError, ValueError):
                continue
        elif s.get("expr"):
            try:
                xmin = float(s.get("x_min", -10))
                xmax = float(s.get("x_max", 10))
                pts = max(20, min(400, int(s.get("points", 160))))
            except (TypeError, ValueError):
                continue
            if xmax <= xmin:
                continue
            step = (xmax - xmin) / (pts - 1)
            for k in range(pts):
                xv = xmin + k * step
                yv = safe_eval_math_expr(str(s["expr"]), xv)
                x_vals.append(xv)
                y_vals.append(yv)

        if x_vals and y_vals:
            fig.add_trace(
                go.Scatter(
                    x=x_vals,
                    y=y_vals,
                    mode=mode,
                    name=name,
                    line={"color": color, "width": 2.4},
                    marker={"size": 7, "color": color},
                )
            )
            traces_added += 1

    for v_idx, vec in enumerate(spec.get("vectors") or []):
        if not isinstance(vec, dict):
            continue
        try:
            x0 = float(vec.get("x0", 0.0))
            y0 = float(vec.get("y0", 0.0))
            x1 = float(vec["x"])
            y1 = float(vec["y"])
        except (KeyError, TypeError, ValueError):
            continue
        color = palette[(traces_added + v_idx) % len(palette)]
        v_name = str(vec.get("name") or f"v{v_idx + 1} ({x1:g}, {y1:g})")
        fig.add_trace(
            go.Scatter(
                x=[x0, x1],
                y=[y0, y1],
                mode="lines+markers",
                name=v_name,
                line={"color": color, "width": 2.8},
                marker={"symbol": ["circle", "triangle-up"], "size": [5, 11], "color": color},
            )
        )
        traces_added += 1

    if traces_added == 0:
        return None

    fig.update_layout(
        title=str(spec.get("title") or "STEM Visualization"),
        xaxis_title=str(spec.get("x_label") or "x"),
        yaxis_title=str(spec.get("y_label") or "y"),
        template="plotly_dark",
        paper_bgcolor="#18191D",
        plot_bgcolor="#131314",
        font={"color": "#E3E3E3", "size": 12},
        height=340,
        margin={"l": 45, "r": 20, "t": 44, "b": 42},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.08)", zerolinecolor="rgba(255,255,255,0.22)")
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.08)", zerolinecolor="rgba(255,255,255,0.22)")
    return fig


def extract_python_blocks(markdown_text: str) -> list[str]:
    """Return all Python fenced code blocks inside a response."""
    return [m.group(1).strip() for m in _PY_BLOCK_RE.finditer(markdown_text or "") if m.group(1).strip()]


def is_safe_python_snippet(code: str) -> tuple[bool, str]:
    """Validate Python code strictly via AST before allowing sandboxed execution."""
    if not code or len(code) > 6000:
        return False, "Code is empty or exceeds size limit."
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return False, f"Syntax check skipped ({exc.msg})."

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg not in _ALLOWED_IMPORTS:
                    return False, f"Sandbox restricts external/system module '{root_pkg}'."
        elif isinstance(node, ast.ImportFrom):
            root_pkg = (node.module or "").split(".")[0]
            if root_pkg not in _ALLOWED_IMPORTS:
                return False, f"Sandbox restricts external/system module '{root_pkg}'."
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                return False, "Private/dunder attributes are blocked in sandbox mode."
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id != "__name__":
                return False, "Dunder names are blocked in sandbox mode."
            if node.id in _FORBIDDEN_CALL_NAMES:
                return False, f"Built-in '{node.id}' is disabled in sandbox mode."

    return True, "Safe pure-Python snippet."


def run_python_sandboxed(code: str, *, timeout_sec: float = 3.0) -> tuple[bool, str]:
    """Execute AST-verified pure Python snippet in an isolated minimal subprocess."""
    ok, reason = is_safe_python_snippet(code)
    if not ok:
        return False, reason

    with tempfile.TemporaryDirectory() as sandbox_dir:
        script_path = os.path.join(sandbox_dir, "snippet.py")
        with open(script_path, "w", encoding="utf-8") as fh:
            fh.write(code)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", script_path],
                cwd=sandbox_dir,
                env={"PYTHONNOUSERSITE": "1", "PYTHONIOENCODING": "utf-8"},
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            if len(output) > 4000:
                output = output[:4000] + "\n... [output truncated]"
            if proc.returncode != 0:
                return False, output or f"Exited with code {proc.returncode}"
            return True, output or "(Finished with no stdout output)"
        except subprocess.TimeoutExpired:
            return False, f"Execution timed out after {timeout_sec:.0f}s."
        except Exception:
            return False, "Sandbox execution unavailable in this environment."
