from PIL import Image, ImageChops, ImageStat

from povforge.gui.server import STATIC


def test_app_icon_matches_the_title_bar_mark():
    def normalized(image):
        image = image.convert("RGBA")
        bounds = image.getchannel("A").point(lambda alpha: 255 if alpha > 96 else 0).getbbox()
        mark = image.crop(bounds).resize((48, 48), Image.Resampling.LANCZOS)
        return Image.alpha_composite(Image.new("RGBA", mark.size, "#303036"), mark).convert("RGB")

    with Image.open(STATIC / "title-mark.png") as title, Image.open(STATIC / "icon.png") as app:
        difference = ImageChops.difference(normalized(title), normalized(app))
        assert max(ImageStat.Stat(difference).mean) < 6


def test_windows_icon_frames_use_the_same_artwork_at_every_size():
    with Image.open(STATIC / "povforge.ico") as windows, Image.open(STATIC / "icon.png") as master:
        assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= windows.ico.sizes()
        for size in windows.ico.sizes():
            frame = windows.ico.getimage(size).convert("RGBa")
            reference = master.resize(size, Image.Resampling.LANCZOS).convert("RGBa")
            assert max(ImageStat.Stat(ImageChops.difference(frame, reference)).mean) < 2, size
