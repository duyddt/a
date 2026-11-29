"""Tiền xử lý ảnh trang trước khi OCR."""
from __future__ import annotations

PHOTO_BACKGROUND_MIN = 225  # nền bản scan thật: phân vị 5% ≥ 241 (đo trên 109 trang của bộ dữ liệu)
PHOTO_BACKGROUND_SPREAD = 25  # ... và chênh lệch sáng giữa các vùng nền ≤ 14


def _percentile(histogram: list[int], q: float) -> int:
    total, acc = sum(histogram), 0
    for value, count in enumerate(histogram):
        acc += count
        if acc >= total * q:
            return value
    return 255


def prepare_for_ocr(image):
    """Ảnh chụp tay (nền ngả màu, chỗ sáng chỗ tối): chia mỗi điểm ảnh cho độ sáng nền ước lượng tại đó, để nền thành
    trắng đều và chữ ở vùng tối vẫn đọc được. Không xoay, không cắt: toạ độ từ vẫn khớp ảnh trang đang hiển thị.

    Bản scan nền trắng đều thì trả nguyên ảnh, nên chữ OCR y như lúc nhập văn bản."""
    from PIL import Image, ImageFilter, ImageMath, ImageOps

    gray = image.convert("L")
    width, height = gray.size
    small = gray.resize((max(1, width // 16), max(1, height // 16)), Image.BILINEAR)
    background = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2))  # bỏ nét chữ, giữ nền
    histogram = background.histogram()
    low, high = _percentile(histogram, 0.05), _percentile(histogram, 0.95)
    if low >= PHOTO_BACKGROUND_MIN and high - low <= PHOTO_BACKGROUND_SPREAD:
        return image
    background = background.resize((width, height), Image.BILINEAR)
    flat = ImageMath.lambda_eval(lambda a: a["min"](a["g"] * 255 / (a["b"] + 1), 255), g=gray, b=background)
    return ImageOps.autocontrast(flat.convert("L"), cutoff=(1, 0))
