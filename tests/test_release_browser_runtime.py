"""Local UI fixtures must not weaken the offline test boundary."""
import http.server
import socket
import unittest
from ops.test_runtime import uut_browser_boundary as boundary


class PrivateBrowserBoundary(unittest.TestCase):
    def test_only_live_registered_loopback_listener_is_allowed(self):
        server=http.server.HTTPServer(('127.0.0.1',0),http.server.BaseHTTPRequestHandler)
        port=server.server_port
        try:
            self.assertFalse(boundary.allows('socket.getaddrinfo',('127.0.0.1',port)))
            boundary.register_server(server)
            self.assertTrue(boundary.allows('socket.getaddrinfo',('127.0.0.1',port)))
            self.assertTrue(boundary.allows('socket.connect',(None,('127.0.0.1',port))))
            for event,args in (('socket.getaddrinfo',('example.invalid',port)),
                               ('socket.connect',(None,('127.0.0.1',port+1))),
                               ('socket.sendto',(None,b'no',('127.0.0.1',port)))):
                self.assertFalse(boundary.allows(event,args))
            server.server_close()
            self.assertFalse(boundary.allows('socket.getaddrinfo',('127.0.0.1',port)))
        finally:
            server.server_close();boundary.unregister(port)
        self.assertNotIn('http://127.0.0.1:'+str(port),boundary.origins())

    def test_unrelated_debugging_port_is_refused(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import Mock
        with TemporaryDirectory() as tmp:
            (Path(tmp)/'DevToolsActivePort').write_text('12345\n/path')
            with self.assertRaises(ValueError):
                boundary.register_browser(54321,Mock(poll=lambda:None),tmp)
            with self.assertRaises(ValueError):
                boundary.register_browser(12345,Mock(poll=lambda:1),tmp)
