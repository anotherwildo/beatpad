"""Turn BeatPad's SVG icon into an .ico (Windows) or an .iconset for iconutil (macOS)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SVG = Path(__file__).resolve().parents[2] / "beatpad" / "icons" / "beatpad.svg"
app = QGuiApplication([])
svg = QSvgRenderer(str(SVG))


def draw(size: int, margin: float = 0.0) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = size * margin
    svg.render(p, QRectF(m, m, size - 2 * m, size - 2 * m))
    p.end()
    return img


out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
if out.suffix == ".ico":
    from PIL import Image
    big = out.with_suffix(".png")
    draw(256).save(str(big))
    Image.open(big).save(out, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    big.unlink()
else:
    out.mkdir(parents=True, exist_ok=True)
    for base in (16, 32, 128, 256, 512):
        # Mac icons leave a margin around the shape
        draw(base, 0.07).save(str(out / f"icon_{base}x{base}.png"))
        draw(base * 2, 0.07).save(str(out / f"icon_{base}x{base}@2x.png"))
print("wrote", out)
