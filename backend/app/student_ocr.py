"""Offline Chinese OCR using the models bundled in the RapidOCR wheel."""
from functools import lru_cache
from threading import Lock

from fastapi import HTTPException

_lock = Lock()


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def read_lines(image):
    with _lock:
        try:
            rows, _ = engine()(image)
        except (ImportError, RuntimeError, OSError) as exc:
            raise HTTPException(503, '本地识别组件未就绪，请安装项目依赖后重试') from exc
    return [row[1] for row in rows or [] if float(row[2]) >= .6]
