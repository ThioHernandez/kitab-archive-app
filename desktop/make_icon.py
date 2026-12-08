"""Generate the app's Windows icon from a simple vector-like Pillow drawing."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "assets"
OUT.mkdir(parents=True, exist_ok=True)
S = 4
size = 256
im = Image.new("RGBA", (size*S, size*S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
def scale(points): return [(int(x*S), int(y*S)) for x,y in points]
def rounded(box, radius, fill, outline=None, width=1):
    d.rounded_rectangle(tuple(int(v*S) for v in box), radius=int(radius*S), fill=fill, outline=outline, width=max(1,int(width*S)))

# Dark emerald tile with a restrained gold border.
rounded((5,5,251,251), 48, (20,57,51,255))
rounded((11,11,245,245), 43, (24,68,60,255), (198,164,96,255), 2)
# Soft inset highlight.
d.arc((26*S,20*S,230*S,224*S), 205, 333, fill=(87,132,112,130), width=2*S)
# Book shadow and dark cover.
d.polygon(scale([(39,72),(119,83),(128,91),(137,83),(217,72),(211,186),(137,202),(128,210),(119,202),(45,186)]), fill=(7,34,31,255))
d.polygon(scale([(36,64),(119,77),(128,87),(137,77),(220,64),(214,180),(137,196),(128,204),(119,196),(42,180)]), fill=(197,163,94,255))
# Pages.
d.polygon(scale([(47,76),(119,87),(119,185),(48,172)]), fill=(250,246,231,255))
d.polygon(scale([(137,87),(209,76),(208,172),(137,185)]), fill=(242,237,218,255))
# Page edges and central fold.
d.line(scale([(128,88),(128,194)]), fill=(127,91,49,255), width=3*S)
d.line(scale([(57,95),(108,103)]), fill=(185,164,121,255), width=2*S)
d.line(scale([(57,108),(108,116)]), fill=(185,164,121,255), width=2*S)
d.line(scale([(57,121),(108,129)]), fill=(185,164,121,255), width=2*S)
d.line(scale([(148,103),(199,95)]), fill=(185,164,121,255), width=2*S)
d.line(scale([(148,116),(199,108)]), fill=(185,164,121,255), width=2*S)
d.line(scale([(148,129),(199,121)]), fill=(185,164,121,255), width=2*S)
# Bookmark and small gold mark.
d.polygon(scale([(124,80),(132,81),(132,150),(128,144),(124,150)]), fill=(151,66,62,255))
d.ellipse((121*S,49*S,135*S,63*S), fill=(215,183,112,255))
# Antialias and export.
im = im.resize((size,size), Image.Resampling.LANCZOS)
im.save(OUT / "library-icon.png")
im.save(OUT / "library.ico", format="ICO", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
