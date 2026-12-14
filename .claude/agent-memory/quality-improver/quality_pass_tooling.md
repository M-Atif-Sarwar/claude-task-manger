---
name: quality-pass-tooling
description: How to run QuickTask quality checks here when pytest-cov, ruff, mypy and pyflakes are not installed; known false coverage misses.
metadata:
  type: reference
---

No coverage or lint tools are installed in this environment, and `pytest-cov` is not approved (PLAN.md open decision).

- Coverage: run `python -B -m trace --count --missing --coverdir=<scratchpad>/cov --ignore-dir=<python install dir> --module pytest tests/ -q -p no:cacheprovider` with `PYTHONDONTWRITEBYTECODE=1`. Write the coverdir to the scratchpad, not the project. Read the `src.*.cover` files: `>>>>>>` marks an unexecuted line.
- False misses: multi-line `def` signature continuation lines show as `>>>>>>`. Ignore them. The real residual gaps are the `if __name__ == "__main__"` entry points.
- Annotation, docstring, bare-except and function-length checks are easiest with a short `ast` script run with `python -B`. Do not run it from inside the project.

**Why:** the quality pass must leave no `__pycache__` or `.pytest_cache` behind, and the plan does not allow adding coverage dependencies without approval.

**How to apply:** use these commands in any future quality pass on this repo before deciding whether a branch is untested.
