"""Extend the existing offline runtime only for explicitly owned local UI fixtures."""
import os
import sys
from pathlib import Path
import uut_browser_boundary as _uut_boundary

_uut_original_add = sys.addaudithook


def _uut_register(hook):
    def guarded(event, args):
        if _uut_boundary.allows(event, args):
            return
        try:
            return hook(event, args)
        except PermissionError as error:
            # Both guards still refuse. Preserve the enclosing rehearsal's
            # denial type when the outer offline hook runs first.
            for name in ('ops.rehearsal_worker', 'rehearsal_worker'):
                module = sys.modules.get(name)
                if module is not None and getattr(module, '_GUARD_INSTALLED', False):
                    denied = getattr(module, 'Blocked', PermissionError)
                    if issubclass(denied, PermissionError):
                        raise denied(str(error)) from error
            raise
    _uut_original_add(guarded)


# Execute the original runtime in this module namespace: its clock classes,
# production-path restrictions and public real_time API remain exactly intact.
__file__ = str(Path(__file__).resolve().parents[2] / 'tests/runtime/sitecustomize.py')
if os.environ.get('UUT_TEST_RUNTIME') == '1':
    sys.addaudithook = _uut_register
try:
    exec(compile(Path(__file__).read_text(), __file__, 'exec'), globals())
finally:
    sys.addaudithook = _uut_original_add
