"""PaddleOCR in its own process, for ocr.py. It runs with a different Python than the app (see ocr.PADDLE_PYTHON), because installing
PaddlePaddle into the app's environment changes the versions of numpy and PyYAML that the rest of the project was tested with.

Protocol: prints "ready" when the models are loaded, then reads one image path per line on stdin and prints one JSON line per image:
  {"texts": [...], "scores": [...], "polys": [[[x, y], [x, y], [x, y], [x, y]], ...]}
"""
import json
import sys

from paddleocr import PaddleOCR

engine = PaddleOCR(use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False,
                   enable_mkldnn=False)  # the default (mkldnn on) crashes on this CPU
print("ready", flush=True)
for line in sys.stdin:
    path = line.strip()
    if not path:
        continue
    texts, scores, polys = [], [], []
    for result in engine.predict(path):
        texts += [str(t) for t in result["rec_texts"]]
        scores += [float(s) for s in result["rec_scores"]]
        polys += [[[float(x), float(y)] for x, y in poly] for poly in result["rec_polys"]]
    print(json.dumps({"texts": texts, "scores": scores, "polys": polys}), flush=True)
