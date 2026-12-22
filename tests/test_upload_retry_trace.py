"""22 Dec: an upload retry that works must leave a journal line, or the fixes for the
real GitHub 400 (4e966685), 401 (6f7b3dfe), 500 (4e30848a) and dropped connection
(15bb705e) can never be told apart from code that never ran."""
import contextlib
import http.client
import io
import unittest
import urllib.error
from unittest.mock import patch

from news_mvp import publish as pub

RESUBMIT = (b'{"message": "We received a malformed request from your client. Sorry about that. '
            b'Please try resubmitting your request and contact us if the problem persists."}')


def http_error(code, body):
    return lambda url: urllib.error.HTTPError(url, code, 'x', {}, io.BytesIO(body))


class UploadRetryTrace(unittest.TestCase):
    def call(self, failure, failures=1, path='git/blobs'):
        calls = []

        def urlopen(request, timeout):
            calls.append(1)
            if len(calls) <= failures:
                raise failure(request.full_url)
            return contextlib.closing(io.BytesIO(b'{"sha": "ok"}'))

        cred = type('R', (), {'stdout': 'password=secret-token\n'})()
        err, out = io.StringIO(), io.StringIO()
        with patch('news_mvp.publish.subprocess.run', return_value=cred), \
             patch('news_mvp.publish.urllib.request.urlopen', side_effect=urlopen), \
             patch('news_mvp.publish.time.sleep'), \
             contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            try:
                answer = pub.api(path, {'content': 'eA==', 'encoding': 'base64'})
            except Exception as error:
                answer = error
        self.assertEqual(out.getvalue(), '')  # stdout is the tick's JSON result
        self.assertNotIn('secret-token', err.getvalue())
        return answer, err.getvalue()

    def test_each_real_fault_that_recovers_is_named(self):
        for failure, label in (
                (http_error(400, RESUBMIT), 'HTTP 400'),
                (http_error(401, b'{"message": "Bad credentials"}'), 'HTTP 401'),
                (http_error(500, b'{}'), 'HTTP 500'),
                (lambda url: http.client.RemoteDisconnected('Remote end closed connection without response'),
                 'RemoteDisconnected')):
            with self.subTest(label):
                answer, err = self.call(failure)
                self.assertEqual(answer, {'sha': 'ok'})
                self.assertEqual(err, f'Upload retry recovered: git/blobs after {label}\n')

    def test_no_line_without_a_recovery(self):
        dropped = lambda url: http.client.RemoteDisconnected('closed')
        self.assertEqual(self.call(dropped, failures=0)[1], '')
        answer, err = self.call(dropped, failures=9)
        self.assertIsInstance(answer, http.client.RemoteDisconnected)
        self.assertEqual(err, '')
        self.assertEqual(self.call(dropped, path='git/commits')[1], '')


if __name__ == '__main__':
    unittest.main()
