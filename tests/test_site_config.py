"""Deployment-specific discovery and verification over real HTTP."""
from contextlib import contextmanager
import http.client
import os
import threading
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from dst_helper.server import create_app, create_server


@contextmanager
def running_site(public_base_url='', google_file=''):
    with patch.dict(os.environ, {'PUBLIC_BASE_URL': public_base_url,
                                 'GOOGLE_SITE_VERIFICATION_FILE': google_file}):
        server = create_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(path, method='GET', headers=None):
        client = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        try:
            client.request(method, path, headers=headers or {})
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    try:
        yield request
    finally:
        server.server_close()
        thread.join(timeout=3)


class SiteHTTPTests(unittest.TestCase):
    def test_unconfigured_checkout_has_no_deployment_specific_urls(self):
        with running_site() as request:
            self.assertEqual(request('/sitemap.xml')[0], 404)
            self.assertEqual(request('/google0123456789abcdef.html')[0], 404)
            self.assertEqual(request('/.env')[0], 404)
            status, headers, body = request('/robots.txt')
            self.assertEqual(status, 200)
            self.assertTrue(headers['content-type'].startswith('text/plain'))
            self.assertEqual(body, b'User-agent: *\nAllow: /\n')
            self.assertEqual(request('/')[0], 200)

    def test_configured_site_serves_canonical_sitemap_and_google_file(self):
        filename = 'google0123456789abcdef.html'
        with running_site('https://helper.example.com/', filename) as request:
            status, headers, body = request('/sitemap.xml', headers={'Host': 'another.example.com'})
            self.assertEqual(status, 200)
            self.assertTrue(headers['content-type'].startswith('application/xml'))
            root = ET.fromstring(body)
            namespace = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            self.assertEqual([loc.text for loc in root.findall('s:url/s:loc', namespace)],
                             ['https://helper.example.com' + path
                              for path in ('/', '/cooking', '/farming')])
            self.assertEqual(request('/robots.txt')[2],
                             b'User-agent: *\nAllow: /\n\nSitemap: https://helper.example.com/sitemap.xml\n')
            status, headers, body = request('/' + filename)
            self.assertEqual(status, 200)
            self.assertTrue(headers['content-type'].startswith('text/html'))
            self.assertNotIn('location', headers)
            self.assertEqual(body, ('google-site-verification: ' + filename + '\n').encode())
            self.assertEqual(request('/google-other.html')[0], 404)
            for path in ('/sitemap.xml', '/robots.txt', '/' + filename):
                with self.subTest(path=path):
                    _, get_headers, get_body = request(path)
                    status, head_headers, head_body = request(path, 'HEAD')
                    self.assertEqual((status, head_body), (200, b''))
                    self.assertEqual(head_headers['content-length'], str(len(get_body)))
                    self.assertEqual(head_headers['content-type'], get_headers['content-type'])
                    self.assertEqual(head_headers['x-content-type-options'], 'nosniff')

    def test_each_deployment_keeps_its_own_configuration(self):
        with running_site('http://localhost:8765', 'googleone.html') as first:
            with running_site('https://second.example.com', 'googletwo.html') as second:
                self.assertIn(b'http://localhost:8765/farming', first('/sitemap.xml')[2])
                self.assertIn(b'https://second.example.com/farming', second('/sitemap.xml')[2])
                self.assertEqual(first('/googleone.html')[0], 200)
                self.assertEqual(second('/googleone.html')[0], 404)
                self.assertEqual(first('/googletwo.html')[0], 404)
                self.assertEqual(second('/googletwo.html')[0], 200)

    def test_google_verification_does_not_require_sitemap_configuration(self):
        with running_site(google_file='googleexample.html') as request:
            self.assertEqual(request('/googleexample.html')[0], 200)
            self.assertEqual(request('/sitemap.xml')[0], 404)


class SiteConfigurationTests(unittest.TestCase):
    def test_invalid_public_origins_fail_app_creation(self):
        for origin in ('example.com', 'ftp://example.com', 'https://user:pass@example.com',
                       'https://example.com/path', 'https://example.com?query=1',
                       'https://example.com?', 'https://example.com#fragment',
                       'https://example.com#', 'https://example.com:invalid',
                       'https://example.com:99999', 'https://example.com:0', 'https://bad host.example',
                       'https://exam\nple.com', 'https://example.com\\path', 'http://['):
            with self.subTest(origin=origin), patch.dict(os.environ, {
                    'PUBLIC_BASE_URL': origin, 'GOOGLE_SITE_VERIFICATION_FILE': ''}):
                with self.assertRaisesRegex(ValueError, 'PUBLIC_BASE_URL'):
                    create_app()

    def test_verification_setting_accepts_only_a_google_filename(self):
        for filename in ('../googleexample.html', '/googleexample.html',
                         'googleexample.html?query=1', 'google{token}.html',
                         'googleexample.html\nother', 'other.html', 'google.html'):
            with self.subTest(filename=filename), patch.dict(os.environ, {
                    'PUBLIC_BASE_URL': '', 'GOOGLE_SITE_VERIFICATION_FILE': filename}):
                with self.assertRaisesRegex(ValueError, 'GOOGLE_SITE_VERIFICATION_FILE'):
                    create_app()


if __name__ == '__main__':
    unittest.main()
