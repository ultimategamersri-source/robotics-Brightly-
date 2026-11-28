#!/usr/bin/env python3
"""
ROVER-1 Phase 5 — Live Vision Viewer
Uses rpicam-vid streaming MJPEG to a pipe (camera stays open, fast frames)
Coral Edge TPU runs inference on each frame
"""
import os, sys, time, subprocess, signal
os.environ['QT_QPA_PLATFORM'] = 'xcb'
import cv2
import numpy as np
from PIL import Image
from pycoral.utils.edgetpu import make_interpreter
from pycoral.adapters import common, detect

MODEL_PATH  = os.path.expanduser('~/coral_models/ssd_mobilenet_v2_coco_quant_postprocess_edgetpu.tflite')
LABELS_PATH = os.path.expanduser('~/coral_models/coco_labels.txt')
CAMERA_W, CAMERA_H = 640, 480
THRESHOLD = 0.45
BOX_COLOURS = [(0,255,0),(255,128,0),(0,165,255),(255,0,255),(0,255,255),(255,255,0)]

def load_labels(path):
    labels = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line: continue
            parts = line.split(maxsplit=1)
            if parts[0].isdigit():
                labels[int(parts[0])] = parts[1] if len(parts)==2 else parts[0]
            else:
                labels[len(labels)] = line
    return labels

def draw_detections(frame_bgr, objects, labels, scale_x, scale_y):
    for i, obj in enumerate(objects):
        bbox = obj.bbox
        x0,y0 = int(bbox.xmin*scale_x), int(bbox.ymin*scale_y)
        x1,y1 = int(bbox.xmax*scale_x), int(bbox.ymax*scale_y)
        label = labels.get(obj.id, f'class_{obj.id}')
        text = f'{label} {int(obj.score*100)}%'
        colour = BOX_COLOURS[i % len(BOX_COLOURS)]
        cv2.rectangle(frame_bgr,(x0,y0),(x1,y1),colour,2)
        (tw,th),_ = cv2.getTextSize(text,cv2.FONT_HERSHEY_SIMPLEX,0.6,2)
        cv2.rectangle(frame_bgr,(x0,y0-th-8),(x0+tw+4,y0),colour,-1)
        cv2.putText(frame_bgr,text,(x0+2,y0-4),cv2.FONT_HERSHEY_SIMPLEX,0.6,(0,0,0),2)

def read_jpeg_frame(stream):
    """Read one JPEG frame from an MJPEG stream by finding SOI and EOI markers."""
    buf = b''
    while True:
        chunk = stream.read(4096)
        if not chunk:
            return None
        buf += chunk
        # Look for JPEG start (FFD8) and end (FFD9)
        start = buf.find(b'\xff\xd8')
        if start == -1:
            buf = buf[-1:]  # keep last byte in case FFD8 splits across reads
            continue
        end = buf.find(b'\xff\xd9', start + 2)
        if end == -1:
            continue
        end += 2  # include the FFD9 marker
        jpeg_data = buf[start:end]
        # Keep leftover bytes for next frame
        buf = buf[end:]
        return jpeg_data

def main():
    print('\n=== ROVER-1 Live Vision ===\n')
    for path,name in [(MODEL_PATH,'model'),(LABELS_PATH,'labels')]:
        if not os.path.isfile(path):
            print(f'  ERROR: {name} missing: {path}'); sys.exit(1)
    labels = load_labels(LABELS_PATH)
    print(f'  Labels: {len(labels)} classes')

    interpreter = make_interpreter(MODEL_PATH)
    interpreter.allocate_tensors()
    model_w, model_h = common.input_size(interpreter)
    print(f'  Model: {model_w}x{model_h} input')
    print(f'  Coral inference: active')

    # Start rpicam-vid as a persistent MJPEG stream
    print('  Starting camera stream...', end='', flush=True)
    cam_proc = subprocess.Popen(
        ['rpicam-vid', '-t', '0',
         '--width', str(CAMERA_W), '--height', str(CAMERA_H),
         '--codec', 'mjpeg', '--framerate', '30',
         '-n', '-o', '-'],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0
    )
    # Wait a moment for camera to warm up
    time.sleep(1.5)
    # Test first frame
    test_data = read_jpeg_frame(cam_proc.stdout)
    if test_data is None:
        print(' FAILED')
        cam_proc.kill()
        sys.exit(1)
    test_frame = cv2.imdecode(np.frombuffer(test_data, np.uint8), cv2.IMREAD_COLOR)
    actual_h, actual_w = test_frame.shape[:2]
    print(f' ok ({actual_w}x{actual_h})')

    scale_x = actual_w / model_w
    scale_y = actual_h / model_h

    print('  Press q in window to quit\n')
    cv2.namedWindow('ROVER-1 Vision', cv2.WINDOW_NORMAL)
    cv2.resizeWindow('ROVER-1 Vision', CAMERA_W, CAMERA_H)

    fps_t0 = time.time(); fps_count = 0; fps_disp = 0.0; inf_disp = 0.0

    try:
        while True:
            jpeg_data = read_jpeg_frame(cam_proc.stdout)
            if jpeg_data is None:
                print('  [stream ended]'); break

            frame_bgr = cv2.imdecode(np.frombuffer(jpeg_data, np.uint8), cv2.IMREAD_COLOR)
            if frame_bgr is None:
                continue

            # Prep for Coral
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(frame_rgb).resize((model_w,model_h), Image.LANCZOS)
            common.set_input(interpreter, pil_img)

            t_inf = time.time()
            interpreter.invoke()
            inf_ms = (time.time()-t_inf)*1000

            objects = detect.get_objects(interpreter, score_threshold=THRESHOLD)
            draw_detections(frame_bgr, objects, labels, scale_x, scale_y)

            # HUD
            fps_count += 1
            now = time.time()
            if now - fps_t0 >= 1.0:
                fps_disp = fps_count/(now-fps_t0)
                inf_disp = inf_ms
                fps_count = 0; fps_t0 = now

            hud = f'FPS {fps_disp:3.1f}  |  inf {inf_disp:4.1f} ms  |  objs {len(objects)}'
            cv2.putText(frame_bgr,hud,(10,25),cv2.FONT_HERSHEY_SIMPLEX,0.6,(0,0,0),4)
            cv2.putText(frame_bgr,hud,(10,25),cv2.FONT_HERSHEY_SIMPLEX,0.6,(255,255,255),1)

            cv2.imshow('ROVER-1 Vision', frame_bgr)
            if cv2.waitKey(1) & 0xFF == ord('q'): break

    except KeyboardInterrupt:
        pass
    finally:
        cam_proc.send_signal(signal.SIGTERM)
        cam_proc.wait(timeout=5)
        cv2.destroyAllWindows()
        print('\n  Done.')

if __name__ == '__main__':
    main()
