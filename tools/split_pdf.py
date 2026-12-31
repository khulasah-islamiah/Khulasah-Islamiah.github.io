"""Split a two-language book PDF into a Thai edition and a Jawi edition.

Usage: python3 tools/split_pdf.py BOOK.pdf OUT_TH.pdf OUT_MS.pdf

Expected layout: page 1 is the cover, then left pages (2, 4, 6 ...) are Jawi and
right pages (3, 5, 7 ...) are Thai. Every page is checked first. If the book does
not follow that layout nothing is written and the exit code is 3.
"""
import re
import sys

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

NOT_ALTERNATING = 3
THAI = re.compile(r'[\u0e01-\u0e5b]')
ARABIC = re.compile(r'[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]')
EDITION = {'th': 'ฉบับภาษาไทย', 'ms': 'ايديسي ملايو جاوي'}


def wrong_page(reader):
    """First page number that breaks the layout, or None."""
    for n, page in enumerate(reader.pages, 1):
        if n == 1:
            continue
        text = page.extract_text()
        thai, arabic = len(THAI.findall(text)), len(ARABIC.findall(text))
        # Thai pages quote a lot of Arabic; Jawi pages hold little Thai (the watermark, a few names).
        ok = arabic > 20 and arabic > 3 * thai if n % 2 == 0 else thai > 20 and arabic < 3 * thai
        if not ok:
            return n, thai, arabic
    return None


def write_edition(reader, lang, out):
    total = len(reader.pages)
    first = 2 if lang == 'ms' else 3
    keep = [1, *range(first, total + 1, 2)]
    new_index = {n: i for i, n in enumerate(keep)}

    def target(n):
        """Index in this edition of original page n, or of its facing page."""
        if n not in new_index:
            n = n + 1 if lang == 'th' else n - 1
        return new_index.get(n)

    dests = reader.named_destinations
    writer = PdfWriter()
    links = []
    for n in keep:
        page = writer.add_page(reader.pages[n - 1])
        # Named destinations do not survive the split, so point links straight at pages.
        for ref in page.get('/Annots') or []:
            annot = ref.get_object()
            if '/Dest' not in annot:
                continue
            dest = dests.get(str(annot['/Dest']))
            i = target(reader.get_destination_page_number(dest) + 1) if dest else None
            if i is None:
                del annot['/Dest']
            else:
                links.append((annot, i))
    for annot, i in links:
        annot[NameObject('/Dest')] = ArrayObject([writer.pages[i].indirect_reference, NameObject('/Fit')])

    def outline(items, parent=None):
        last = parent
        for item in items:
            if isinstance(item, list):
                outline(item, last)
                continue
            i = target(reader.get_destination_page_number(item) + 1)
            last = writer.add_outline_item(item.title, i, parent=parent) if i is not None else parent
    outline(reader.outline)

    # Keep the printed page numbers: a PDF viewer shows 3, 5, 7 ... like the page itself and the contents list.
    nums = ArrayObject()
    for i, n in enumerate(keep):
        nums += [NumberObject(i), DictionaryObject({NameObject('/S'): NameObject('/D'), NameObject('/St'): NumberObject(n)})]
    writer.root_object[NameObject('/PageLabels')] = DictionaryObject({NameObject('/Nums'): nums})

    meta = {k: str(v) for k, v in (reader.metadata or {}).items() if k in ('/Author', '/Subject')}
    title = str((reader.metadata or {}).get('/Title', '')).strip()
    meta['/Title'] = f'{title} · {EDITION[lang]}' if title else EDITION[lang]
    writer.add_metadata(meta)
    writer.root_object[NameObject('/Lang')] = TextStringObject('th' if lang == 'th' else 'ms-Arab')
    writer.write(out)
    return len(keep)


def main():
    src, out_th, out_ms = sys.argv[1:4]
    reader = PdfReader(src)
    bad = wrong_page(reader)
    if len(reader.pages) < 3 or bad:
        print(f'not in Jawi-left / Thai-right layout, page {bad}', file=sys.stderr)
        sys.exit(NOT_ALTERNATING)
    # The page counts are read by build.mjs.
    print(write_edition(reader, 'th', out_th), write_edition(PdfReader(src), 'ms', out_ms))


if __name__ == '__main__':
    main()
