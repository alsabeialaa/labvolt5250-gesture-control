"""webapp/serve.py over HTTP: only pages served from this computer may command the arm. No hardware is touched."""
import http.client
import http.server
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'webapp'))
import serve  # noqa: E402


class StubBackend:
    def __init__(self):
        self.commands = []

    def handle(self, cmd, args):
        self.commands.append(cmd)
        if cmd == 'connect':  # 30 Nov: no pyserial in that Python, and the page only said "cannot reach the backend"
            raise ModuleNotFoundError("No module named 'serial'", name='serial')

    def log(self, level, text):
        pass


class Requests(unittest.TestCase):
    def setUp(self):
        self.backend = serve.backend = StubBackend()
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), serve.NoCacheHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        serve.backend = None

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        c.request(method, path, body=body, headers={'Host': f'localhost:{self.port}', **(headers or {})})
        r = c.getresponse()
        r.read()
        c.close()
        return r

    def command(self, **headers):
        body = json.dumps({'id': 1, 'cmd': 'hardHome', 'args': [{'areaClear': True}]})
        return self.request('POST', '/api/cmd', body, {'Content-Type': 'application/json', **headers})

    def test_the_page_itself_can_command(self):
        self.assertEqual(self.command(Origin=f'http://localhost:{self.port}').status, 200)
        self.assertEqual(self.command().status, 200)  # no Origin: curl, the tests
        self.assertEqual(self.backend.commands, ['hardHome', 'hardHome'])

    def test_the_vite_dev_page_can_command(self):  # npm run dev on 5173 proxies /api here
        self.assertEqual(self.command(Origin='http://localhost:5173').status, 200)

    def test_another_website_cannot_move_the_arm(self):
        self.assertEqual(self.command(Origin='https://example.com').status, 403)
        self.assertEqual(self.backend.commands, [])

    def test_a_form_post_without_json_is_refused(self):  # a plain-text POST needs no CORS preflight
        body = json.dumps({'cmd': 'hardHome', 'args': [{'areaClear': True}]})
        self.assertEqual(self.request('POST', '/api/cmd', body, {'Content-Type': 'text/plain'}).status, 415)
        self.assertEqual(self.backend.commands, [])

    def test_dns_rebinding_is_refused(self):  # a website's own name pointed at 127.0.0.1
        self.assertEqual(self.command(Host=f'rebind.example:{self.port}').status, 403)
        self.assertEqual(self.request('GET', '/api/hello', headers={'Host': 'rebind.example'}).status, 403)
        self.assertEqual(self.backend.commands, [])

    def test_an_oversized_body_is_refused(self):
        r = self.request('POST', '/api/cmd', b'{}', {'Content-Type': 'application/json', 'Content-Length': '99999999'})
        self.assertEqual(r.status, 413)

    def test_the_page_cannot_be_framed_by_another_site(self):  # a hidden frame could trick a click on Hard home
        r = self.request('GET', '/api/hello')
        self.assertEqual(r.getheader('X-Frame-Options'), 'DENY')
        self.assertEqual(r.getheader('X-Content-Type-Options'), 'nosniff')


if __name__ == '__main__':
    unittest.main()


class Errors(unittest.TestCase):
    def test_an_unexpected_error_is_answered_in_plain_words(self):
        Requests.setUp(self)
        try:
            c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
            c.request('POST', '/api/cmd', json.dumps({'id': 1, 'cmd': 'connect', 'args': []}),
                      {'Host': f'localhost:{self.port}', 'Content-Type': 'application/json'})
            reply = json.loads(c.getresponse().read())
            c.close()
        finally:
            Requests.tearDown(self)
        self.assertFalse(reply['ok'])
        self.assertIn('pip install pyserial', reply['message'])
