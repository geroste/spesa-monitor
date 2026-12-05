"""Crea un volantino finto (PDF fatto solo di immagine) per provare l'OCR."""
import sys
from PIL import Image, ImageDraw, ImageFont

FONTS = ["arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
FONT_OVERRIDE = None


def font(s):
    for f in ([FONT_OVERRIDE] if FONT_OVERRIDE else FONTS):
        try:
            return ImageFont.truetype(f, s)
        except OSError:
            continue
    return ImageFont.load_default(size=s)


BOXES = [  # titolo, sottotitolo, euro, centesimi, prezzo pieno, prezzo unitario
    ("Coca-Cola Original", "bottiglia 1,5 L", "1", "19", "1,79 €", "0,79 €/l"),
    ("Coca-Cola Zero", "bottiglia 1,5 L", "0", "99", None, "0,66 €/l"),
    ("Nutella", "barattolo 450 g", "3", "49", "4,29 €", "7,76 €/kg"),
    ("Nutella Biscuits", "304 g", "2", "99", None, "9,84 €/kg"),
    ("Regina di Cuori", "carta igienica 8 rotoli", "3", "99", "5,49 €", None),
    ("Pepsi Cola", "bottiglia 1,5 L", "0", "89", None, "0,59 €/l"),
]


def make(path, header="ESSELUNGA  OFFERTE dal 03/12 al 16/12"):
    W, H = 1240, 1754
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 120], fill=(200, 20, 30))
    d.text((40, 30), header, font=font(46), fill="white")
    for k, (title, sub, euro, cent, old, per) in enumerate(BOXES):
        x, y = 40 + (k % 2) * 600, 170 + (k // 2) * 520
        d.rectangle([x, y, x + 560, y + 470], outline=(180, 180, 180), width=3)
        d.text((x + 25, y + 30), title, font=font(40), fill="black")
        d.text((x + 25, y + 85), sub, font=font(30), fill=(60, 60, 60))
        if old:
            d.text((x + 25, y + 160), old, font=font(32), fill=(120, 120, 120))
        d.rectangle([x + 230, y + 220, x + 540, y + 400], fill=(220, 20, 30))
        d.text((x + 260, y + 230), euro, font=font(140), fill="white")
        d.text((x + 350, y + 240), cent, font=font(64), fill="white")
        d.text((x + 350, y + 320), "€", font=font(56), fill="white")
        if per:
            d.text((x + 25, y + 350), per, font=font(26), fill="black")
    im.save(path, "PDF", resolution=150)


if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "esselunga_prova.pdf")
