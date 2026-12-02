"""Search discovery and verification configured by the deployment environment."""
import os
import re
from string import Template
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from starlette.responses import Response
from starlette.routing import Route


def create_site_routes(web):
    public_base_url = os.environ.get('PUBLIC_BASE_URL', '').strip()
    google_file = os.environ.get('GOOGLE_SITE_VERIFICATION_FILE', '').strip()
    if public_base_url:
        try:
            url = urlsplit(public_base_url)
            valid = (url.scheme in ('http', 'https') and url.hostname and
                     url.username is None and url.password is None and
                     url.path in ('', '/') and '?' not in public_base_url and '#' not in public_base_url and
                     not any(char.isspace() or ord(char) < 32 for char in public_base_url) and
                     '\\' not in public_base_url and (url.port is None or url.port > 0))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError('PUBLIC_BASE_URL must be an HTTP(S) origin, e.g. https://helper.example.com')
        public_base_url = public_base_url.rstrip('/')
    if google_file and not re.fullmatch(r'google[A-Za-z0-9_-]+\.html', google_file):
        raise ValueError('GOOGLE_SITE_VERIFICATION_FILE must be a filename such as google0123456789abcdef.html')

    robots_content = (web / 'robots.txt').read_text(encoding='utf-8').rstrip() + '\n'
    if public_base_url:
        robots_content += f'\nSitemap: {public_base_url}/sitemap.xml\n'

    def robots(request):
        return Response(robots_content, media_type='text/plain')

    routes = [Route('/robots.txt', robots)]
    if public_base_url:
        sitemap_content = Template((web / 'sitemap.xml').read_text(encoding='utf-8')).substitute(
            PUBLIC_BASE_URL=escape(public_base_url))

        def sitemap(request):
            return Response(sitemap_content, media_type='application/xml')

        routes.append(Route('/sitemap.xml', sitemap))
    if google_file:
        def google_verification(request):
            return Response(f'google-site-verification: {google_file}\n', media_type='text/html')

        routes.append(Route('/' + google_file, google_verification))
    return routes
