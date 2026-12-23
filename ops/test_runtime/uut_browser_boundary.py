"""Only live test-owned loopback listeners and private Chromium debugging ports."""
import socket
import weakref
from pathlib import Path

_servers = {}
_browsers = {}


def register_server(server):
    listener = server.socket
    host, port = listener.getsockname()[:2]
    if host not in ('127.0.0.1', '::1') or not listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN):
        raise ValueError('test listener must be private loopback')
    _servers[port] = weakref.ref(listener)
    return port


def register_browser(port, process, profile):
    if process.poll() is not None or int((Path(profile) / 'DevToolsActivePort').read_text().splitlines()[0]) != port:
        raise ValueError('debugging port does not belong to the live test browser')
    _browsers[port] = (process, Path(profile))
    return port


def unregister(port):
    _servers.pop(port, None)
    _browsers.pop(port, None)


def origins():
    result = []
    for port, ref in _servers.items():
        listener = ref()
        if listener is not None and listener.fileno() >= 0:
            result.append('http://127.0.0.1:' + str(port))
    return result


def allows(event, args):
    if event == 'socket.getaddrinfo':
        host, port = args[:2]
    elif event == 'socket.connect' and isinstance(args[1], tuple):
        host, port = args[1][:2]
    else:
        return False
    if host not in ('127.0.0.1', '::1'):
        return False
    try:
        port = int(port)
    except (TypeError, ValueError):
        return False
    listener = _servers.get(port, lambda: None)()
    if listener is not None and listener.fileno() >= 0:
        return listener.getsockname()[:2] == (host, port)
    browser = _browsers.get(port)
    if browser and browser[0].poll() is None:
        try:
            return int((browser[1] / 'DevToolsActivePort').read_text().splitlines()[0]) == port
        except (OSError, ValueError, IndexError):
            pass
    return False
