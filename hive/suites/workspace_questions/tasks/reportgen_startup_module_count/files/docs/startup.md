# Startup cost

Start-up time of the `reportgen` script is dominated by imports, so we track which of our own
modules get loaded before `main()` runs. The rules Python follows, as they apply here:

- Starting a console script imports the module named in `[project.scripts]` and then calls the
  function after the colon.
- A module's top-level `import` and `from ... import ...` statements run when the module loads.
  Imports inside a function body run only when that function is called.
- Imports under `if TYPE_CHECKING:` never run; they exist for type checkers only.
- Loading `a.b.c` first loads the packages `a` and `a.b`, which runs their `__init__.py` files,
  including any imports in them.
- `from a.b import c` loads the submodule `a/b/c.py` when such a file exists; otherwise `c` is a
  name defined in `a/b/__init__.py`.
- Relative imports work the same way: `from . import x` and `from .x import Y` refer to the
  current package, `from ..pkg import x` to its parent's `pkg` subpackage.
- Standard-library and third-party imports do not count; we only track modules under
  `src/reportgen/`.
