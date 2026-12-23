"""Inherited test-only clock and offline/filesystem boundaries.

Loaded by the runner's controlled PYTHONPATH, including Python CLI children.
No production code imports this module.
"""
import os

if os.environ.get('UUT_TEST_RUNTIME') == '1':
    import datetime
    import sys
    import time

    offset = int(os.environ.get('UUT_TEST_CLOCK_DAYS', '0')) * 86400
    real_time = time.time
    real_time_ns = time.time_ns
    real_localtime = time.localtime
    real_gmtime = time.gmtime
    real_ctime = time.ctime
    real_stat, real_lstat, real_fstat, real_utime = os.stat, os.lstat, os.fstat, os.utime
    real_datetime = datetime.datetime
    real_date = datetime.date

    class ShiftedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(real_time() + offset, tz)

        @classmethod
        def utcnow(cls):
            return cls.utcfromtimestamp(real_time() + offset)

        @classmethod
        def today(cls):
            return cls.now()

    class ShiftedDate(real_date):
        @classmethod
        def today(cls):
            return cls.fromtimestamp(real_time() + offset)

    # Keep normal types for unshifted runs (not all C extensions accept subclasses).
    if offset:
        datetime.datetime = ShiftedDateTime
        datetime.date = ShiftedDate
        time.time = lambda: real_time() + offset
        time.time_ns = lambda: real_time_ns() + offset * 1_000_000_000
        time.localtime = lambda stamp=None: real_localtime(real_time() + offset if stamp is None else stamp)
        time.gmtime = lambda stamp=None: real_gmtime(real_time() + offset if stamp is None else stamp)
        time.ctime = lambda stamp=None: real_ctime(real_time() + offset if stamp is None else stamp)

        def shifted_stat(result):
            # A freshly written artifact must have the same age in the virtual
            # wall clock. Preserve all mode/inode/size and nanosecond metadata.
            fields = list(result)
            extra = {name: getattr(result, name) for name in dir(result) if name.startswith('st_')}
            for index, name in ((7, 'atime'), (8, 'mtime'), (9, 'ctime')):
                fields[index] += offset
                extra['st_' + name] += offset
                extra['st_' + name + '_ns'] += offset * 1_000_000_000
            if 'st_birthtime' in extra:
                extra['st_birthtime'] += offset
            return os.stat_result(fields, extra)

        os.stat = lambda *args, **kwargs: shifted_stat(real_stat(*args, **kwargs))
        os.lstat = lambda *args, **kwargs: shifted_stat(real_lstat(*args, **kwargs))
        os.fstat = lambda *args, **kwargs: shifted_stat(real_fstat(*args, **kwargs))

        def shifted_utime(path, times=None, *, ns=None, dir_fd=None, follow_symlinks=True):
            kwargs = {'dir_fd': dir_fd, 'follow_symlinks': follow_symlinks}
            if times is not None and ns is not None:
                return real_utime(path, times, ns=ns, **kwargs)
            if ns is not None:
                return real_utime(path, ns=tuple(n - offset * 1_000_000_000 for n in ns), **kwargs)
            return real_utime(path, None if times is None else tuple(t - offset for t in times), **kwargs)

        os.utime = shifted_utime

    # Live state is never readable. The edit checkout is off limits to tests of ANOTHER
    # checkout; the merge scripts run this suite inside it, where it is the code under test.
    checkout = os.environ.get('UUT_TEST_LIVE_CHECKOUT', '/home/pertt/work/uutistenlukija')
    own = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    forbidden = ('/home/pertt/.local/share/uutistenlukija',) + (() if own == os.path.realpath(checkout) else (checkout,))

    def audit(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
            raise PermissionError('Network forbidden in offline tests: ' + event)
        if event in ('open', 'sqlite3.connect', 'os.listdir', 'os.scandir', 'os.chdir',
                     'os.remove', 'os.rmdir', 'os.mkdir', 'os.rename', 'os.link', 'os.symlink'):
            for arg in args[:2] if event in ('os.rename', 'os.link', 'os.symlink') else args[:1]:
                if isinstance(arg, (str, bytes, os.PathLike)):
                    path = os.fsdecode(arg)
                    if path.startswith('file:'):
                        path = path[5:].split('?', 1)[0]
                    path = os.path.realpath(path)
                    if any(path == base or path.startswith(base + '/') for base in forbidden):
                        raise PermissionError('Production files forbidden in tests: ' + path)

    sys.addaudithook(audit)
