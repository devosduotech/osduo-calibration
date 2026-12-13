import re
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from html import unescape
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit

import frappe
from frappe import _
from frappe.utils.data import strip_html
from frappe.utils import get_url
from PIL import Image


MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000


def get_letter_head(name):
    letter_head = frappe.get_doc("Letter Head", name)
    letter_head.check_permission("read")
    if letter_head.disabled:
        frappe.throw(_("Select an enabled Letter Head."))
    return letter_head


def letter_head_snapshot(name):
    if not name:
        return {}
    letter_head = get_letter_head(name)
    if letter_head.source != "Image":
        return {"letter_head_text": branding_text(without_active_content(letter_head.content or ""))}
    return {
        "letter_head_image_snapshot": image_snapshot(letter_head.image or "", _("Letter Head")),
        "letter_head_image_align": alignment(letter_head.align),
    }


def without_active_content(html):
    return re.sub(r"<(script|style|iframe|object|svg)\b[^>]*>.*?</\1\s*>", "", html, flags=re.I | re.S)


def branding_text(html):
    html = re.sub(r"<br\b[^>]*>|</(?:p|div|li|tr|h[1-6])\s*>", "\n", html, flags=re.I)
    html = re.sub(r"</(?:td|th)\s*>", " ", html, flags=re.I)
    text = unescape(strip_html(html))
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def alignment(value):
    return value if value in ("Left", "Center", "Right") else "Left"


class BrandingImage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.source = None
        self.align = "Left"

    def handle_starttag(self, tag, attrs):
        if tag == "img" and not self.source:
            attributes = dict(attrs)
            self.source = attributes.get("src")
            self.align = alignment((attributes.get("align") or "").capitalize())


def company_branding_snapshot(company):
    snapshots = {}
    for field, prefix, label in (("custom_header_html", "letter_head", _("Company header")),
                                 ("custom_footer_html", "letter_footer", _("Company footer"))):
        markup = (company.get(field) or "").strip()
        if not markup:
            continue
        if len(markup) > 3 * MAX_IMAGE_BYTES:
            frappe.throw(_("{0} is too large.").format(label))
        if markup.startswith(("/files/", "/private/files/", "data:image/")) or re.fullmatch(r"https?://\S+", markup):
            source, text, align = markup, "", "Left"
        else:
            markup = without_active_content(markup)
            parser = BrandingImage()
            parser.feed(markup)
            source, text, align = parser.source, branding_text(markup), parser.align
        if text or source:
            snapshots.update({
                f"{prefix}_text": text or None,
                f"{prefix}_image_snapshot": image_snapshot(source, label) if source else None,
                f"{prefix}_image_align": align,
            })
    return snapshots


def image_snapshot(url, label):
    url = url.strip()
    invalid = _("Use a local or embedded PNG or JPEG image under 2 MB for {0}.").format(label)
    if url.startswith("data:"):
        match = re.fullmatch(r"data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=\s]+)", url, flags=re.I)
        if not match or len(match[1]) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
            frappe.throw(invalid)
        try:
            content = b64decode("".join(match[1].split()), validate=True)
        except Base64Error:
            frappe.throw(invalid)
    else:
        content = local_image_content(url, invalid)
    if not isinstance(content, bytes) or len(content) > MAX_IMAGE_BYTES:
        frappe.throw(invalid)
    try:
        with Image.open(BytesIO(content), formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                frappe.throw(_("Use a branding image under 16 megapixels."))
            image.thumbnail((1600, 400))
            output = BytesIO()
            image.convert("RGBA").save(output, format="PNG")
    except (OSError, Image.DecompressionBombError):
        frappe.throw(invalid)
    return b64encode(output.getvalue()).decode("ascii")


def local_image_content(url, invalid):
    if url.startswith(("http://", "https://")):
        source, site = urlsplit(url), urlsplit(get_url())
        if (source.scheme, source.netloc) != (site.scheme, site.netloc):
            frappe.throw(invalid)
        url = source.path
    if not url.startswith(("/files/", "/private/files/")):
        frappe.throw(invalid)
    file_name = frappe.db.get_value("File", {"file_url": url}, "name")
    if not file_name:
        frappe.throw(invalid)
    image_file = frappe.get_doc("File", file_name)
    image_file.check_permission("read")
    if (image_file.file_size or 0) > MAX_IMAGE_BYTES:
        frappe.throw(invalid)
    return image_file.get_content()
