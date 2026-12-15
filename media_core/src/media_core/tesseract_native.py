"""Own one Tesseract handle per processing run and submit full-resolution grayscale frames."""

import ctypes

import numpy as np

HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)


class TesseractEngine:
    def __init__(self) -> None:
        library = ctypes.CDLL("libtesseract.so.5")
        pointer, integer = ctypes.c_void_p, ctypes.c_int
        functions = {
            "Create": (pointer, ()),
            "Delete": (None, (pointer,)),
            "Init2": (integer, (pointer, ctypes.c_char_p, ctypes.c_char_p, integer)),
            "SetPageSegMode": (None, (pointer, integer)),
            "SetImage": (None, (pointer, pointer, integer, integer, integer, integer)),
            "GetTsvText": (pointer, (pointer, integer)),
            "SetVariable": (integer, (pointer, ctypes.c_char_p, ctypes.c_char_p)),
            "Clear": (None, (pointer,)),
            "ClearAdaptiveClassifier": (None, (pointer,)),
        }
        for name, (result, arguments) in functions.items():
            native = getattr(library, f"TessBaseAPI{name}")
            native.restype, native.argtypes = result, arguments
            setattr(self, name, native)
        self.delete_text = library.TessDeleteText
        self.delete_text.restype, self.delete_text.argtypes = None, (pointer,)
        self.handle = self.Create()
        if not self.handle:
            raise RuntimeError("OCR initialization failed")
        if self.Init2(self.handle, None, b"pol+eng", 1) != 0:
            self.close()
            raise RuntimeError("OCR initialization failed")
        self.SetVariable(self.handle, b"debug_file", b"/dev/null")

    def recognize(self, gray: np.ndarray, *, psm: int = 11) -> str:
        height, width = gray.shape
        self.SetPageSegMode(self.handle, psm)
        self.SetImage(self.handle, gray.ctypes.data, width, height, 1, gray.strides[0])
        result = self.GetTsvText(self.handle, 0)
        try:
            if not result:
                raise RuntimeError("OCR produced no result")
            return HEADER + "\n" + ctypes.string_at(result).decode("utf-8")
        finally:
            if result:
                self.delete_text(result)
            self.Clear(self.handle)
            self.ClearAdaptiveClassifier(self.handle)

    def close(self) -> None:
        if self.handle:
            self.Delete(self.handle)
            self.handle = None
