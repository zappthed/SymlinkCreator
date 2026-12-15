"""Generates the default icon.ico (requires Pillow). Replace icon.ico with your own any time."""
from PIL import Image, ImageDraw

def make(size=256):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 256
    d.rounded_rectangle([8*s, 8*s, 248*s, 248*s], radius=48*s, fill=(37, 99, 235, 255))
    # two chain links + arrow
    d.rounded_rectangle([40*s, 90*s, 150*s, 166*s], radius=38*s, outline=(255, 255, 255, 255), width=int(16*s))
    d.rounded_rectangle([106*s, 90*s, 216*s, 166*s], radius=38*s, outline=(147, 197, 253, 255), width=int(16*s))
    d.polygon([(150*s, 196*s), (150*s, 232*s), (190*s, 214*s)], fill=(255, 255, 255, 255))
    return img

if __name__ == "__main__":
    make().save("icon.ico", sizes=[(256,256),(128,128),(64,64),(48,48),(32,32),(16,16)])
    print("icon.ico written")
