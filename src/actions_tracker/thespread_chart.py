"""Read only Sports Insights' fixed 92×70 spread chart on Termux without an OCR service."""

_WIDTH, _HEIGHT = 92, 70
# Seven-bit vertical strokes, top bit of the glyph in the least significant bit.
_DIGITS = ("3e41413e00", "00027f0000", "4261594600", "2241493600", "1814127f10",
           "2c47453900", "3e45453a00", "01710d0300", "3649493600", "2e51513e00")
_PERCENT = bytes.fromhex("000205722e5120")
_LABELS = {(bytes.fromhex("".join(_DIGITS[int(d)] for d in str(n))) + _PERCENT).lstrip(b"\0"): n
           for n in range(101)}


def _pixels(data):
    # Only the observed global 128-color palette, transparent background, single
    # full-size non-interlaced frame and 7-bit LZW alphabet are supported.
    if (not isinstance(data, bytes) or not 420 <= len(data) <= 16384
            or data[:13] != bytes.fromhex("4749463839615c004600e60000")
            or data[397:416] != bytes.fromhex("21f90401000000002c000000005c0046000007")):
        raise ValueError("unexpected chart format")
    stream = bytearray()
    pos = 416
    while pos < len(data) and data[pos]:
        size = data[pos]
        stream.extend(data[pos + 1:pos + 1 + size])
        pos += size + 1
    if data[pos:] != b"\x00;" or not stream or stream[0] != 128:
        raise ValueError("incomplete chart")

    # GIF codes are packed least-significant bit first across sub-block boundaries.
    alphabet = [bytes([n]) for n in range(128)] + [b"", b""]
    table = alphabet.copy()
    pixels = bytearray()
    previous = b""
    width, bits, pending = 8, 0, 0
    for byte in stream:
        pending |= byte << bits
        bits += 8
        if bits < width:
            continue
        code = pending & ((1 << width) - 1)
        pending >>= width
        bits -= width
        if code == 128:
            table, width, previous = alphabet.copy(), 8, b""
            continue
        if code == 129:
            if len(pixels) == _WIDTH * _HEIGHT:
                return pixels
            break
        if code < len(table):
            entry = table[code]
        elif code == len(table) and previous:
            entry = previous + previous[:1]
        else:
            break
        pixels.extend(entry)
        if len(pixels) > _WIDTH * _HEIGHT:
            break
        if previous and len(table) < 4096:
            table.append(previous + entry[:1])
            if len(table) == 1 << width and width < 12:
                width += 1
        previous = entry
    raise ValueError("invalid chart pixels")


def _label(half, black):
    ink = [(i % _WIDTH, i // _WIDTH) for i, color in enumerate(half) if color == black]
    if not ink:
        return None
    left, right = min(ink)[0], max(ink)[0]
    top, bottom = ink[0][1], ink[-1][1]
    if bottom - top != 6 or right - left > 21:
        return None
    strokes = bytearray(right - left + 1)
    for x, y in ink:
        strokes[x - left] |= 1 << (y - top)
    return _LABELS.get(bytes(strokes))


def tickets(data):
    """Accept exact labels only. TheSpread's legend specifies red away and blue home."""
    pixels = _pixels(data)
    palette = [data[i:i + 3] for i in range(13, 397, 3)]
    black = palette.index(b"\0\0\0")
    mid = len(pixels) // 2
    away, home = _label(pixels[:mid], black), _label(pixels[mid:], black)
    if away is None or home is None or away + home != 100:
        raise ValueError("invalid ticket labels")
    # A reversed label pair must not pass simply because it adds to 100.
    red = pixels.count(palette.index(b"\xff\0\0"))
    blue = pixels.count(palette.index(b"\0\0\xff"))
    if red + blue < 1000 or abs(100 * red / (red + blue) - away) > 2:
        raise ValueError("chart colors disagree with labels")
    return away, home
