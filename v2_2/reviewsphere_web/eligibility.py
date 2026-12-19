"""Check observable venue rules on the files that would reach reviewers."""

from collections import Counter
import io
import json
import re
from urllib.parse import unquote, urlsplit
import zipfile

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .artifacts import InvalidSubmission

MAIN_PAGES = 9
BACK_MATTER = re.compile(
    r"(?:\d+\.?\s+)?(?:References|Bibliography|Appendices|Appendix(?:\s+[A-Z](?:[.:]?\s+.*)?)?):?",
    re.IGNORECASE,
)
ACKNOWLEDGMENTS = re.compile(r"(?:\d+\.?\s+)?Acknowledg(?:e)?ments?:?", re.IGNORECASE)
PAGE_LABEL = re.compile(r"(?:page\s+)?\d+(?:\s+of\s+\d+)?", re.IGNORECASE)


class IneligibleSubmission(InvalidSubmission):
    def __init__(self, rule, location, message):
        super().__init__(message)
        self.rule = rule
        self.location = location


def has_overlength_main_text(pages):
    """Ignore shared running heads and recognize standard back-matter headings."""
    lines = [
        [line.strip() for line in page.splitlines() if line.strip()] for page in pages
    ]
    running = Counter(
        line for page in lines[:MAIN_PAGES] for line in set(page[:1] + page[-1:])
    )
    for number, page in enumerate(lines, 1):
        for line in page:
            if BACK_MATTER.fullmatch(line):
                return False
            if (
                number > MAIN_PAGES
                and running[line] < 3
                and not PAGE_LABEL.fullmatch(line)
            ):
                return True
    return False


def link_pattern(urls, *, path_only=False):
    needles = []
    for url in urls:
        value = unquote(urlsplit(url).path if path_only else url).rstrip("/")
        value = value.removesuffix("/edit")
        if value:
            needles.append(re.escape(value))
    if not needles:
        return None
    # A closing period or slash is common in prose, while a longer resource
    # name (for example note.md.bak or note.md-preview) is a different file.
    return re.compile(r"(?:" + "|".join(needles) + r")(?![\w~-]|\.[\w])")


def contains_link(pattern, value):
    if not pattern:
        return False
    decoded = unquote(value)
    if pattern.search(decoded):
        return True
    # Join only at hard line breaks. Joining words would lose URL boundaries.
    return bool(pattern.search(re.sub(r"\n[ \t]*", "", decoded)))


def pdf_strings(content):
    """Read small supplementary PDFs without making their parse a submission gate."""
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted or len(reader.pages) > 100:
            return
        for page in reader.pages:
            yield page.extract_text() or ""
            for annotation in page.get("/Annots") or []:
                action = annotation.get_object().get("/A")
                if action and action.get_object().get("/URI"):
                    yield str(action.get_object()["/URI"])
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError, RecursionError):
        return


def text_chunks(stream):
    previous = ""
    while data := stream.read(256 * 1024):
        if b"\0" in data:
            return
        current = data.decode(errors="replace")
        yield previous + current
        previous = current[-4096:]


def attachment_references(folder, pattern):
    for label, path in (
        ("supplement", folder / "supplement.zip"),
        ("code", folder / "native/gitlab-code.zip"),
        ("paper-source", folder / "native/overleaf-source.zip"),
    ):
        if not path.is_file():
            continue
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                with archive.open(entry) as stream:
                    if entry.filename.lower().endswith(".pdf"):
                        # The factual audit can inspect any PDF, including
                        # larger or image-only attachments, from the sealed copy.
                        if entry.file_size > 8 * 1024 * 1024:
                            continue
                        values = pdf_strings(stream.read())
                    else:
                        values = text_chunks(stream)
                    if any(contains_link(pattern, value) for value in values):
                        return f"{label}/{entry.filename}"
    return None


def check_submission(folder, page_count, version, authors, private_urls):
    pages = [
        (folder / "paper-text" / f"page-{number}.txt").read_text()
        for number in range(1, page_count + 1)
    ]
    if page_count > MAIN_PAGES and has_overlength_main_text(pages):
        raise IneligibleSubmission(
            "page_limit",
            "paper.pdf",
            "The main paper exceeds nine pages before references or appendices.",
        )

    emails = {author["email"].casefold() for author in authors}
    front = re.split(r"(?im)^\s*abstract\b", pages[0], maxsplit=1)[0]
    names = [re.escape(author["name"]) for author in authors]
    named_author = any(
        re.fullmatch(r"\s*" + name + r"[\s\d*,†‡]*", line, re.IGNORECASE)
        for name in names
        for line in front.splitlines()
    )
    project = link_pattern((version["repository"], version["overleaf"]))
    links = json.loads((folder / "paper-links.json").read_text())
    for number, page in enumerate(pages, 1):
        urls = [item["url"] for item in links if item["page"] == number]
        if (
            (number == 1 and named_author)
            or any(email in page.casefold() for email in emails)
            or any(
                ACKNOWLEDGMENTS.fullmatch(line.strip()) for line in page.splitlines()
            )
            or any(contains_link(project, value) for value in [page, *urls])
        ):
            raise IneligibleSubmission(
                "anonymity",
                f"paper.pdf page {number}",
                "The review PDF contains identifying author or project information, or acknowledgments.",
            )

    private = link_pattern(private_urls, path_only=True)
    if private:
        for number, page in enumerate(pages, 1):
            urls = [item["url"] for item in links if item["page"] == number]
            if any(contains_link(private, value) for value in [page, *urls]):
                raise IneligibleSubmission(
                    "private_material",
                    f"paper.pdf page {number}",
                    "The review PDF links to private laboratory material.",
                )
        if location := attachment_references(folder, private):
            raise IneligibleSubmission(
                "private_material",
                location,
                f"A reviewer-visible attachment links to private laboratory material: {location}.",
            )
