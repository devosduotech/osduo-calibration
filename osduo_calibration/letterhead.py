import re
from base64 import b64encode
from html import unescape
from io import BytesIO

import frappe
from frappe import _
from frappe.utils.data import strip_html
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
        html = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", "", letter_head.content or "", flags=re.I | re.S)
        html = re.sub(r"<br\b[^>]*>|</(?:p|div|li|tr|h[1-6])\s*>", "\n", html, flags=re.I)
        text = unescape(strip_html(html))
        return {"letter_head_text": "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())}

    url = letter_head.image or ""
    invalid = _("Upload a local PNG or JPEG Letter Head image under 2 MB.")
    if not url.startswith(("/files/", "/private/files/")):
        frappe.throw(invalid)
    file_name = frappe.db.get_value("File", {"file_url": url}, "name")
    if not file_name:
        frappe.throw(invalid)
    image_file = frappe.get_doc("File", file_name)
    image_file.check_permission("read")
    if (image_file.file_size or 0) > MAX_IMAGE_BYTES:
        frappe.throw(invalid)
    content = image_file.get_content()
    if not isinstance(content, bytes) or len(content) > MAX_IMAGE_BYTES:
        frappe.throw(invalid)
    try:
        with Image.open(BytesIO(content), formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                frappe.throw(_("Use a Letter Head image under 16 megapixels."))
            image.thumbnail((1600, 400))
            output = BytesIO()
            image.convert("RGBA").save(output, format="PNG")
    except (OSError, Image.DecompressionBombError):
        frappe.throw(invalid)
    alignment = letter_head.align if letter_head.align in ("Left", "Center", "Right") else "Left"
    return {
        "letter_head_image_snapshot": b64encode(output.getvalue()).decode("ascii"),
        "letter_head_image_align": alignment,
    }
