"""Compact Telegram messages. Layout before queueing, escape HTML at delivery."""
import html
import re

LIMIT = 2000  # Also fits 4,000 UTF-16 units with all non-BMP characters.
INLINE = re.compile(
    r"`([^`\n]+)`|\*\*([^\n]+?)\*\*|\[([^\]\n]+)\]\((https?://[^\s<>()]+)\)"
)
FENCE = re.compile(r"^ *```[^\n`]*\n(.*?)(?:^ *```[ \t]*$|\Z)", re.M | re.S)


def inline(line):
    pieces = []
    start = 0
    for match in INLINE.finditer(line):
        pieces.append(html.escape(line[start:match.start()]))
        code, bold, label, url = match.groups()
        if code:
            pieces.append("<code>" + html.escape(code) + "</code>")
        elif bold:
            pieces.append("<b>" + html.escape(bold) + "</b>")
        else:
            pieces.append(f'<a href="{html.escape(url)}">{html.escape(label)}</a>')
        start = match.end()
    pieces.append(html.escape(line[start:]))
    return "".join(pieces)


def blocks(text):
    offset = 0
    for match in FENCE.finditer(text):
        yield False, text[offset:match.start()]
        yield True, match[1].removesuffix("\n")
        offset = match.end()
    yield False, text[offset:]


def render(text):
    return "".join(
        "<pre>" + html.escape(part) + "</pre>" if code else inline(part)
        for code, part in blocks(text)
    )


def cells(line):
    line = line.strip()
    if line.startswith("|") and line.endswith("|") and "\\|" not in line:
        return [c.strip() for c in line[1:-1].split("|")]
    return []


def layout(text):
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        i += 1
        headers = cells(line)
        if len(headers) >= 2 and i + 1 < len(lines):
            rules = cells(lines[i])
            if (len(rules) == len(headers) and all(headers)
                    and all(re.fullmatch(r":?-{2,}:?", r) for r in rules)
                    and len(cells(lines[i+1])) == len(headers)):
                i += 1
                while i < len(lines) and len(row := cells(lines[i])) == len(headers):
                    yield ""
                    for key, value in zip(headers, row):
                        yield f"**{key.strip('*')}**  {value}"
                    i += 1
                yield ""
                continue
        heading = re.fullmatch(r"#{1,6}\s+(.+)", line)
        if heading:
            yield ""
            yield "**" + heading[1].strip("*") + "**"
            continue
        line = re.sub(r"^( {0,3})[-*+]\s+", r"\1• ", line)
        if len(line) > 320 and not line.startswith((" ", "• ", "\t")) and not any(marker in line for marker in ("`", "**", "](")):
            # Only split prose at sentence boundaries. Never hard-wrap for one screen size.
            while len(line) > 320:
                split = re.search(r"(?<=[.!?]) +(?=[A-Z])", line[170:])
                if not split:
                    break
                yield line[:170 + split.start()]
                yield ""
                line = line[170 + split.end():]
        yield line


def split_at(text, limit):
    if len(text) <= limit:
        return len(text)
    for sep in ("\n\n", "\n", " "):
        idx = text.rfind(sep, limit // 2, limit)
        if idx >= 0:
            return idx + len(sep)
    return limit


def messages(text):
    """Keep retries per message. Reopen code fences when a long block spans bubbles."""
    pending = ""
    for code, part in blocks(text.replace("\r\n", "\n")):
        if code:
            if not part:
                continue
            while part:
                room = LIMIT - 8 - len(pending) - 2
                end = split_at(part, room if pending and room >= LIMIT // 2 else LIMIT - 8)
                block = "```\n" + part[:end] + "\n```"
                if pending and len(pending) + 2 + len(block) > LIMIT:
                    yield pending
                    pending = ""
                pending = (pending + "\n\n" + block).strip()
                part = part[end:]
            continue
        prose = re.sub(r"\n{3,}", "\n\n", "\n".join(layout(part))).strip("\n")
        if not prose.strip():
            continue
        if pending.endswith("```") and len(pending) + 2 + len(prose) > LIMIT:
            yield pending
            pending = ""
        text = pending + ("\n\n" if pending else "") + prose
        while len(text) > LIMIT:
            end = split_at(text, LIMIT)
            # Don't cut a short link, code span or bold label at an internal space.
            for token in INLINE.finditer(text[:2 * LIMIT]):
                if 0 < token.start() < end < token.end() and len(token[0]) <= LIMIT:
                    end = token.start()
                    break
            if text[:end].strip():
                yield text[:end].rstrip("\n")
            text = text[end:].lstrip("\n")
        pending = text.rstrip("\n")
    if pending.strip():
        yield pending
