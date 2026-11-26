"""Gera app/gravador.ico (bolinha vermelha de REC num quadrado escuro)."""
import os
from PIL import Image, ImageDraw

destino = os.path.join(os.path.dirname(__file__), "..", "app", "gravador.ico")
S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=56, fill=(31, 35, 43, 255))
d.ellipse((60, 60, S - 60, S - 60), fill=(229, 72, 77, 255))
d.ellipse((96, 96, S - 96, S - 96), fill=(255, 255, 255, 60))
img.save(destino, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                         (128, 128), (256, 256)])
print("ícone:", os.path.abspath(destino))
