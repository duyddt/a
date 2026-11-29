"""Toạ độ từng từ từ Tesseract và tiền xử lý ảnh chụp tay (document_ai/ocr/)."""
from PIL import Image

from document_ai.ocr.preprocess import prepare_for_ocr
from document_ai.ocr.words import to_json, words_from_tsv

TSV_ROWS = [
    ("level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top", "width", "height", "conf", "text"),
    (1, 1, 0, 0, 0, 0, 0, 0, 1000, 2000, -1, ""),
    (5, 1, 1, 1, 1, 1, 100, 200, 80, 30, 95.1, "Điều"),
    (5, 1, 1, 1, 1, 2, 190, 200, 30, 30, 96, "5."),
    (5, 1, 1, 1, 2, 1, 100, 260, 50, 30, 91, "Thuế;"),
    (5, 1, 1, 1, 2, 2, 160, 260, 5, 30, 12, " "),
    (5, 1, 2, 1, 1, 1, 100, 320, 50, 30, 90, "Phí."),
]
TSV = "\n".join("\t".join(map(str, row)) for row in TSV_ROWS)


def test_tesseract_tsv_becomes_normalized_words_with_line_numbers():
    words = words_from_tsv(TSV, 1000, 2000)
    assert [w.text for w in words] == ["Điều", "5.", "Thuế;", "Phí."]
    assert words[0].box == (0.1, 0.1, 0.18, 0.115)
    assert [w.line for w in words] == [0, 0, 1, 2]  # dòng đổi khi (khối, đoạn, dòng) đổi


def test_words_are_sent_as_plain_rows():
    assert to_json(words_from_tsv(TSV, 1000, 2000))[0] == ["Điều", 0.1, 0.1, 0.18, 0.115, 0]


# ---------------------------------------------------------------- ảnh chụp tay: cân bằng độ sáng nền trước khi OCR


def text_like(image, color):
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    for row in range(8):
        for col in range(10):
            draw.rectangle([60 + col * 90, 80 + row * 120, 120 + col * 90, 100 + row * 120], fill=color)
    return image


def test_clean_scans_go_to_ocr_unchanged():
    scan = text_like(Image.new("L", (1000, 1100), 250), 20)
    assert prepare_for_ocr(scan) is scan  # bản scan nền trắng đều: OCR y như lúc nhập văn bản


def test_photos_get_an_even_white_background_without_moving_anything():
    from PIL import Image as PILImage

    shade = PILImage.linear_gradient("L").resize((1000, 1100)).point(lambda v: 90 + v * 150 // 255)  # tối dần lên trên
    photo = text_like(shade.convert("RGB"), (15, 15, 15))
    flat = prepare_for_ocr(photo)
    assert flat.size == photo.size
    gray = flat.convert("L")
    assert min(gray.getpixel((40, y)) for y in range(20, 1080, 50)) >= 225  # nền: trắng đều từ trên xuống dưới
    assert max(gray.getpixel((90, 90 + row * 120)) for row in range(8)) <= 80  # chữ vẫn đậm, đúng chỗ cũ


