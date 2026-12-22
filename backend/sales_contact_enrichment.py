"""Conservative public contact discovery for the StudioMusic CRM.

Only fetches a lead's own public website and same-host contact pages. It never
sends messages, changes consent, or treats a public address as marketing opt-in.
"""
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_BYTES = 600_000
MAX_PAGES = 4
TIMEOUT = 8
SOCIAL_HOSTS = {
    "instagram.com": "instagram_url",
    "www.instagram.com": "instagram_url",
    "facebook.com": "facebook_url",
    "www.facebook.com": "facebook_url",
    "m.facebook.com": "facebook_url",
    "linkedin.com": "linkedin_url",
    "www.linkedin.com": "linkedin_url",
}

class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.text = []
        self.in_script = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self.in_script = True
        href = attrs.get("href", "")
        if href:
            self.links.append((tag, href))
    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.in_script = False
    def handle_data(self, data):
        if not self.in_script:
            self.text.append(data)

def _public_host(host):
    if not host:
        return False
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
        return bool(addresses) and all(
            not (ipaddress.ip_address(addr).is_private or
                 ipaddress.ip_address(addr).is_loopback or
                 ipaddress.ip_address(addr).is_link_local or
                 ipaddress.ip_address(addr).is_reserved or
                 ipaddress.ip_address(addr).is_multicast or
                 ipaddress.ip_address(addr).is_unspecified)
            for addr in addresses
        )
    except (OSError, ValueError):
        return False

def _normal_url(value):
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    if parsed.username or parsed.password or parsed.port not in (None, 80, 443):
        return ""
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))

def _fetch(url, expected_host):
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname != expected_host or not _public_host(expected_host):
        return None
    request = urllib.request.Request(url, headers={"User-Agent": "StudioMusicCRMContactCheck/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            final = urllib.parse.urlparse(response.geturl())
            if final.hostname != expected_host or final.scheme not in ("http", "https"):
                return None
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return None
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raw = raw[:MAX_BYTES]
            return raw.decode(response.headers.get_content_charset() or "utf-8", "ignore")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _clean_email(value):
    candidate = (value or "").strip().strip(".,;:()<>[]{}").lower()
    if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}", candidate):
        return ""
    local, domain = candidate.rsplit("@", 1)
    blocked_domains = {"example.com", "test.com", "meusite.com", "domain.com", "wixpress.com", "sentry.io", "localhost"}
    if domain.endswith((".wixpress.com", ".sentry.io")):
        return ""
    blocked_fragments = ("sentry", "wixpress", "wordpress", "example", "noreply", "no-reply", "donotreply", "webmaster")
    if domain in blocked_domains or any(part in local for part in blocked_fragments):
        return ""
    return "" if ".." in candidate else candidate


def _clean_phone(value):
    raw = (value or "").strip()
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00"):
        digits = digits[2:]
        raw = "+" + digits
    if not 9 <= len(digits) <= 15 or len(set(digits)) == 1:
        return ""
    return ("+" if raw.lstrip().startswith("+") else "") + digits


def _valid_contact_page(url):
    path = (urllib.parse.urlparse(url).path or "").lower()
    return not re.search(r"\.(css|js|png|jpe?g|gif|svg|webp|ico|pdf|zip|woff2?|ttf|map)$", path)

def discover_public_contacts(website):
    base = _normal_url(website or "")
    if not base:
        return {}
    parsed = urllib.parse.urlparse(base)
    host = parsed.hostname
    if not _public_host(host):
        return {}
    queue = [base]
    visited = set()
    found = {"email": "", "phone": "", "whatsapp": "", "instagram_url": "",
             "facebook_url": "", "linkedin_url": "", "contact_page_url": ""}
    email_re = re.compile(r"(?i)(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])")
    phone_re = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{6,}\d)(?!\w)")
    while queue and len(visited) < MAX_PAGES:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        html = _fetch(url, host)
        if not html:
            continue
        parser = _PageParser()
        try:
            parser.feed(html)
        except Exception:
            continue
        body = " ".join(parser.text)
        if not found["email"]:
            emails = email_re.findall(html.replace(" [at] ", "@").replace(" (at) ", "@"))
            found["email"] = next((clean for e in emails if (clean := _clean_email(e))), "")
        for tag, href in parser.links:
            absolute = urllib.parse.urljoin(url, href.strip())
            target = urllib.parse.urlparse(absolute)
            target_host = (target.hostname or "").lower()
            if href.lower().startswith("mailto:") and not found["email"]:
                candidate = _clean_email(href[7:].split("?")[0])
                if candidate:
                    found["email"] = candidate
            if href.lower().startswith("tel:") and not found["phone"]:
                candidate = _clean_phone(href[4:].split("?")[0])
                if candidate:
                    found["phone"] = candidate
            if target_host in SOCIAL_HOSTS:
                key = SOCIAL_HOSTS[target_host]
                if not found[key] and target.path.strip("/") and target.path.strip("/") not in ("share", "sharer"):
                    found[key] = urllib.parse.urlunparse((target.scheme, target.netloc, target.path, "", target.query, ""))
            if target_host in ("wa.me", "api.whatsapp.com", "www.whatsapp.com") and not found["whatsapp"]:
                wa_digits = re.sub(r"\D", "", target.path)
                if 8 <= len(wa_digits) <= 15 and len(set(wa_digits)) > 1:
                    found["whatsapp"] = "https://wa.me/" + wa_digits
            if target.hostname == host and target.scheme in ("http", "https"):
                path = (target.path or "").lower()
                if any(word in path for word in ("contact", "contacto", "contacts", "about", "sobre", "fale")):
                    candidate = _normal_url(absolute)
                    if candidate and _valid_contact_page(candidate) and candidate not in visited and candidate not in queue and len(queue) + len(visited) < MAX_PAGES:
                        queue.append(candidate)
                    if not found["contact_page_url"]:
                        found["contact_page_url"] = _normal_url(absolute)
        if not found["phone"]:
            match = phone_re.search(body)
            if match:
                found["phone"] = _clean_phone(match.group(0))
        if found["email"] and found["phone"] and found["whatsapp"] and all(found[k] for k in ("instagram_url", "facebook_url", "linkedin_url")):
            break
    return {key: value for key, value in found.items() if value}
