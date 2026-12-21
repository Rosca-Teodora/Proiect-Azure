import codecs
import os
import re
import unicodedata

from django.conf import settings
from rest_framework.exceptions import ValidationError

# allowed content types and the extensions each one may have.
# the type comes from the file's contents, the extension only has to agree with it.
# no svg or html: both can carry scripts
ALLOWED_TYPES = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/gif": {".gif"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
    "text/plain": {".txt", ".log"},
    "text/markdown": {".md"},
    "text/csv": {".csv"},
}

# text has no signature, so it's recognised by its extension and then checked to really be text
TEXT_TYPES = {".txt": "text/plain", ".log": "text/plain", ".md": "text/markdown", ".csv": "text/csv"}

NAME_MAX_LENGTH = 255


def sniff_binary_type(head):
    # first bytes ("magic numbers") of the binary formats we accept
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def is_utf8_text(upload):
    # valid utf-8 and no null bytes (binary files almost always have some); read in chunks
    decoder = codecs.getincrementaldecoder("utf-8")()
    upload.seek(0)
    try:
        for chunk in upload.chunks():
            if b"\x00" in chunk:
                return False
            decoder.decode(chunk)
        decoder.decode(b"", final=True) # a character cut off at the end is an error too
    except UnicodeDecodeError:
        return False
    finally:
        upload.seek(0)
    return True


def clean_filename(name):
    # keeps a readable name for display/download; it's never used as a path
    name = unicodedata.normalize("NFC", name)
    name = name.replace("\\", "/").rsplit("/", 1)[-1] # drop any folders ("../../x" -> "x")
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C") # control and invisible chars (e.g. right-to-left override)
    name = re.sub(r'[<>:"|?*]', "_", name)
    name = name.strip().lstrip(".").rstrip(". ") # no hidden files or trailing dots
    stem, extension = os.path.splitext(name)
    extension = extension.lower()
    if not stem:
        stem = "file"
    return stem[: NAME_MAX_LENGTH - len(extension)] + extension


def check_upload(upload):
    # returns (clean name, content type) or raises a 400 with the reason
    if upload.size == 0:
        raise ValidationError({"file": "The file is empty."})
    if upload.size > settings.ATTACHMENT_MAX_SIZE: # checked before reading the contents
        limit_mb = settings.ATTACHMENT_MAX_SIZE // (1024 * 1024)
        raise ValidationError({"file": f"The file is too large (max {limit_mb} MB)."})

    name = clean_filename(upload.name or "")
    extension = os.path.splitext(name)[1]

    upload.seek(0)
    head = upload.read(16)
    upload.seek(0)
    content_type = sniff_binary_type(head)
    if content_type is None and extension in TEXT_TYPES and is_utf8_text(upload):
        content_type = TEXT_TYPES[extension]

    if content_type is None:
        raise ValidationError({"file": "This file type isn't allowed. Use images (png, jpg, gif, webp), pdf or text (txt, md, csv, log)."})
    if extension not in ALLOWED_TYPES[content_type]: # e.g. a pdf renamed to .png
        raise ValidationError({"file": "The file extension doesn't match its contents."})
    return name, content_type
