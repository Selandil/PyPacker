"""复杂库样例：matplotlib（数据/字体）+ opencv（二进制）+ openpyxl（包数据）+ numpy。"""
import io
import tempfile
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from openpyxl import Workbook, load_workbook


def main():
    fig, ax = plt.subplots(figsize=(3, 2), dpi=80)
    xs = np.linspace(0, 6, 30)
    ax.plot(xs, np.sin(xs))
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    png_bytes = buf.getvalue()

    img = cv2.imdecode(np.frombuffer(png_bytes, np.uint8), cv2.IMREAD_COLOR)
    blurred = cv2.GaussianBlur(img, (5, 5), 0)

    wb = Workbook()
    ws = wb.active
    ws["A1"] = "PyPacker"
    ws["B1"] = 42
    out = Path(tempfile.gettempdir()) / "pypacker_complex_demo.xlsx"
    wb.save(out)
    try:
        val = load_workbook(out).active["B1"].value
    finally:
        out.unlink(missing_ok=True)

    print("matplotlib", matplotlib.__version__, "png", len(png_bytes), "bytes")
    print("opencv", cv2.__version__, "blurred", blurred.shape)
    print("openpyxl", val)


if __name__ == "__main__":
    main()
