# Fake rpicam-vid: MJPEG on stdout. If the file named in camsrc holds a JPEG path, stream that photo.
import sys, time, io, os
from PIL import Image, ImageDraw
src_file = sys.argv[1]
i = 0
while True:
    try: src = open(src_file).read().strip()
    except OSError: src = ''
    if src and os.path.isfile(src):
        im = Image.open(src).convert('RGB').resize((640, 480))
    else:
        im = Image.new('RGB', (640, 480), (30, 60 + i % 120, 90))
        d = ImageDraw.Draw(im); d.rectangle([40 + i*5 % 500, 200, 120 + i*5 % 500, 280], fill=(240, 200, 60))
        d.text((20, 20), f"FAKE CAMERA frame {i}", fill=(255, 255, 255))
    b = io.BytesIO(); im.save(b, 'JPEG', quality=75)
    sys.stdout.buffer.write(b.getvalue()); sys.stdout.flush()
    i += 1; time.sleep(1/15)
