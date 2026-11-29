-- =====================================================================================================================
-- Schema PostgreSQL của web app thẩm định dữ liệu pháp lý. TỆP SINH TỰ ĐỘNG từ database/migrations/ bằng
-- scripts/build_schema_sql.py: không sửa tay, hãy thêm migration mới rồi chạy lại script.
--
-- Chỉ dùng cho DB TRỐNG (đã tạo bằng database/create_database.sql):
--     psql -v ON_ERROR_STOP=1 -U review -d review -f database/schema.sql
-- Cả tệp chạy trong một giao dịch. Các migration được ghi vào schema_migrations nên khi web app khởi động sẽ
-- không chạy lại migration nào. Không chạy tệp này thì web app cũng tự tạo đủ bảng ở lần khởi động đầu.
-- =====================================================================================================================

BEGIN;

DO $guard$
BEGIN
    IF to_regclass('schema_migrations') IS NOT NULL OR to_regclass('document') IS NOT NULL THEN
        RAISE EXCEPTION 'DB đã có bảng: schema.sql chỉ dùng cho DB trống. DB đang chạy thì để web app tự migrate.';
    END IF;
END
$guard$;

CREATE TABLE schema_migrations (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------- 001_init.sql

-- Văn bản pháp luật và các đơn vị (Điều/Khoản/Điểm). Áp dụng tự động khi API khởi động (app/db.py: migrate).
-- Mỗi file trong thư mục này chạy đúng một lần, theo thứ tự tên; không sửa file đã áp dụng, hãy thêm file mới.

CREATE TABLE document (
    id             bigserial PRIMARY KEY,
    document_id    text        NOT NULL UNIQUE,          -- theo make_document_id, ví dụ ND254_2026
    document_no    text        NOT NULL,
    document_type  text        NOT NULL,
    title          text        NOT NULL,
    issuer         text,
    issued_date    date,
    effective_from date,
    effective_to   date,                                  -- nửa mở [from, to)
    status         text        NOT NULL,
    amended_by     jsonb       NOT NULL DEFAULT '[]'::jsonb,
    replaced_by    text,
    page_count     integer     NOT NULL CHECK (page_count > 0),
    content_hash   text        NOT NULL,                  -- sha256(PDF + JSON chuẩn hóa), để nhập lại không tạo bản trùng
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE legal_unit (
    id             bigserial PRIMARY KEY,
    document_pk    bigint      NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    position       integer     NOT NULL,                  -- thứ tự trong legal_units của file (cha đứng trước con)
    unit_id        text        NOT NULL,
    parent_unit_id text,
    chapter        text,
    section        text,
    article        integer,
    clause         integer,
    point          text,
    title          text,
    content        text        NOT NULL,
    effective_from date,
    effective_to   date,
    status         text        NOT NULL,
    is_confident   boolean     NOT NULL DEFAULT true,
    source_pages   integer[]   NOT NULL DEFAULT '{}',     -- số trang PDF (đếm từ 1) chứa đơn vị này
    UNIQUE (document_pk, unit_id),
    UNIQUE (document_pk, position)
);

INSERT INTO schema_migrations (version) VALUES ('001_init.sql');

-- ---------------------------------------------------------------------------- 002_review.sql

-- Lịch sử thẩm định: CHỈ GHI THÊM. Trạng thái hiện tại của một đơn vị luôn tính lại từ các dòng này.
-- Không khóa ngoại tới legal_unit/document: nhập lại văn bản với --replace không làm mất lịch sử.
CREATE TABLE review_event (
    id             bigserial PRIMARY KEY,
    document_id    text        NOT NULL,
    unit_id        text        NOT NULL,
    action         text        NOT NULL CHECK (action IN ('approve', 'edit', 'flag', 'structure_error', 'reset')),
    reviewer       text        NOT NULL CHECK (length(btrim(reviewer)) > 0),
    note           text,
    content_before text,       -- chỉ có ở action = 'edit'
    content_after  text,       -- chỉ có ở action = 'edit'
    created_at     timestamptz NOT NULL DEFAULT now(),
    CHECK ((action = 'edit') = (content_after IS NOT NULL))
);

CREATE INDEX review_event_unit_idx ON review_event (document_id, unit_id, id);

CREATE OR REPLACE FUNCTION review_event_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'review_event chỉ được ghi thêm, không sửa hay xóa';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER review_event_no_update_delete
    BEFORE UPDATE OR DELETE ON review_event
    FOR EACH ROW EXECUTE FUNCTION review_event_append_only();

INSERT INTO schema_migrations (version) VALUES ('002_review.sql');

-- ---------------------------------------------------------------------------- 003_accounts.sql

CREATE TABLE IF NOT EXISTS reviewer_account (
    username     text        PRIMARY KEY CHECK (length(btrim(username)) > 0),
    display_name text        NOT NULL,
    password_hash text       NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reviewer_progress (
    username     text        NOT NULL,
    document_id  text        NOT NULL,
    last_unit_id text        NOT NULL,
    last_page    integer     NOT NULL DEFAULT 1,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (username, document_id)
);

INSERT INTO schema_migrations (version) VALUES ('003_accounts.sql');

-- ---------------------------------------------------------------------------- 004_auth_roles.sql

ALTER TABLE reviewer_account ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'viewer';
ALTER TABLE reviewer_account ADD COLUMN IF NOT EXISTS is_approved boolean NOT NULL DEFAULT false;

INSERT INTO schema_migrations (version) VALUES ('004_auth_roles.sql');

-- ---------------------------------------------------------------------------- 005_document_pdf.sql

-- PDF gốc của từng văn bản. Từ đây PostgreSQL là nơi lưu duy nhất: STORAGE_DIR chỉ còn là bộ đệm (source.pdf chép ra
-- từ bảng này và ảnh trang dựng khi có người xem), xóa lúc nào cũng được.
-- Bảng riêng (không thêm cột vào document) để các truy vấn danh sách không phải đọc kèm dữ liệu nhị phân.

CREATE TABLE document_pdf (
    document_pk bigint PRIMARY KEY REFERENCES document (id) ON DELETE CASCADE,
    sha256      text   NOT NULL,                          -- sha256 của pdf, để bộ đệm biết khi nào phải chép lại
    pdf         bytea  NOT NULL
);

-- PDF vốn đã nén: lưu thẳng ra TOAST, không tốn công nén lại
ALTER TABLE document_pdf ALTER COLUMN pdf SET STORAGE EXTERNAL;

INSERT INTO schema_migrations (version) VALUES ('005_document_pdf.sql');

-- ---------------------------------------------------------------------------- 006_category.sql

-- Danh mục (thư mục chủ đề) giống cách bộ dữ liệu được sắp: "I. Quản lý thuế", "II. Hóa đơn điện tử"…
-- Một văn bản có thể thuộc nhiều danh mục (ND141 ở cả "V. Thuế TNDN" và "VI. Hộ kinh doanh").

CREATE TABLE category (
    id       bigserial PRIMARY KEY,
    code     text    NOT NULL UNIQUE,  -- "I", "II"… (số La Mã của thư mục); dùng trên URL
    name     text    NOT NULL,         -- "Quản lý thuế"
    position integer NOT NULL          -- thứ tự hiển thị: I = 1 … X = 10; thư mục không đánh số đứng sau
);

CREATE TABLE document_category (
    category_id bigint  NOT NULL REFERENCES category (id) ON DELETE CASCADE,
    document_pk bigint  NOT NULL REFERENCES document (id) ON DELETE CASCADE,
    rank        integer NOT NULL,      -- thứ tự trong danh mục (theo STT của tệp danh mục Excel)
    PRIMARY KEY (category_id, document_pk)
);
CREATE INDEX document_category_document ON document_category (document_pk);

-- Nhận ra PDF trùng byte với văn bản đã nhập (TT52_2025_BTC = TT152_2025_BTC) mà không phải tách/OCR lại
CREATE INDEX document_pdf_sha256 ON document_pdf (sha256);

INSERT INTO schema_migrations (version) VALUES ('006_category.sql');

-- ---------------------------------------------------------------------------- 007_roles.sql

-- Ba vai trò: admin (toàn quyền), approver (người phê duyệt), reviewer (người chỉnh sửa).
-- Bỏ vai trò 'viewer' và chế độ tự đăng ký: tài khoản viewer cũ thành reviewer, giữ nguyên is_approved
-- (viewer chưa được duyệt thành reviewer đang khóa). Từ đây is_approved nghĩa là "tài khoản đang hoạt động".
UPDATE reviewer_account SET role = 'reviewer' WHERE role NOT IN ('admin', 'approver', 'reviewer');
ALTER TABLE reviewer_account ALTER COLUMN role SET DEFAULT 'reviewer';
ALTER TABLE reviewer_account DROP CONSTRAINT IF EXISTS reviewer_account_role_check;
ALTER TABLE reviewer_account ADD CONSTRAINT reviewer_account_role_check CHECK (role IN ('admin', 'approver', 'reviewer'));

INSERT INTO schema_migrations (version) VALUES ('007_roles.sql');

-- ---------------------------------------------------------------------------- 008_page_words.sql

-- Toạ độ từng từ do OCR trả về trên trang scan / ảnh chụp (app/services/page_words.py), để tô sáng đúng vùng của
-- Điều/Khoản/Điểm. Dữ liệu dẫn xuất: khóa theo sha256 của PDF (PDF đổi thì tự dùng bản mới), `engine` ghi cách OCR.
-- words: [[chữ, trái, trên, phải, dưới, số dòng], ...], toạ độ chuẩn hoá 0..1 theo trang.
CREATE TABLE IF NOT EXISTS page_words (
    pdf_sha256 text NOT NULL,
    page integer NOT NULL CHECK (page >= 1),
    engine text NOT NULL,
    words jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pdf_sha256, page, engine)
);

INSERT INTO schema_migrations (version) VALUES ('008_page_words.sql');

-- ---------------------------------------------------------------------------- 009_review_tracks.sql

-- Bản riêng của từng người (app/services/review.py: fold_tracks).
--   track = 'editor': bản riêng của người chỉnh sửa `reviewer`, độc lập với người khác.
--   track = 'final' : bản chốt chung của người phê duyệt và Admin.
-- Sự kiện có từ trước được coi là bản chốt: trước đây mọi người cùng làm trên một bản, và bản đó là bản được xuất.
-- Từ nay mỗi lần ghi phải nêu rõ track (cột không có giá trị mặc định).
ALTER TABLE review_event ADD COLUMN IF NOT EXISTS track text NOT NULL DEFAULT 'final';
ALTER TABLE review_event ALTER COLUMN track DROP DEFAULT;

-- Thao tác mới 'adopt' (chọn bản: chép chữ của bản OCR gốc hoặc bản của một người chỉnh sửa vào bản chốt).
-- Hai ràng buộc CHECK cũ không đặt tên: tìm theo nội dung rồi xóa.
DO $$
DECLARE c record;
BEGIN
    FOR c IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'review_event'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%action%'
    LOOP
        EXECUTE format('ALTER TABLE review_event DROP CONSTRAINT %I', c.conname);
    END LOOP;
END $$;

ALTER TABLE review_event ADD CONSTRAINT review_event_action_check
    CHECK (action IN ('approve', 'edit', 'flag', 'structure_error', 'reset', 'adopt'));
ALTER TABLE review_event ADD CONSTRAINT review_event_content_check
    CHECK ((action IN ('edit', 'adopt')) = (content_after IS NOT NULL));
ALTER TABLE review_event ADD CONSTRAINT review_event_track_check
    CHECK (track IN ('editor', 'final') AND (action <> 'adopt' OR track = 'final'));

CREATE INDEX IF NOT EXISTS review_event_track_idx ON review_event (document_id, track, reviewer, id);

INSERT INTO schema_migrations (version) VALUES ('009_review_tracks.sql');

-- ---------------------------------------------------------------------------- 010_workflow.sql

-- Quy trình làm việc của văn bản (app/services/workflow.py): Admin phân công người chỉnh sửa và người phê duyệt; người
-- chỉnh sửa bấm Hoàn thành; người phê duyệt Trả lại (kèm ghi chú) hoặc Hoàn tất phê duyệt; Admin mở lại.
-- CHỈ GHI THÊM như review_event: trạng thái luôn tính lại từ các dòng này. Không khóa ngoại tới document: nhập lại
-- văn bản với --replace không làm mất phân công.
CREATE TABLE IF NOT EXISTS workflow_event (
    id          bigserial   PRIMARY KEY,
    document_id text        NOT NULL,
    action      text        NOT NULL CHECK (action IN ('assign', 'unassign', 'submit', 'reopen', 'return', 'finalize')),
    actor       text        NOT NULL CHECK (length(btrim(actor)) > 0),
    target_user text,
    target_role text        CHECK (target_role IN ('editor', 'approver')),
    note        text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (CASE
        WHEN action IN ('assign', 'unassign') THEN target_user IS NOT NULL AND target_role IS NOT NULL
        WHEN action = 'reopen' THEN target_user IS NULL OR target_role = 'editor'
        ELSE target_user IS NULL AND target_role IS NULL
    END),
    CHECK (action <> 'return' OR length(btrim(coalesce(note, ''))) > 0)
);

CREATE INDEX IF NOT EXISTS workflow_event_document_idx ON workflow_event (document_id, id);

-- Hàm trigger dùng chung cho các bảng chỉ ghi thêm
CREATE OR REPLACE FUNCTION append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% chỉ được ghi thêm, không sửa hay xóa', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS workflow_event_no_update_delete ON workflow_event;
CREATE TRIGGER workflow_event_no_update_delete
    BEFORE UPDATE OR DELETE ON workflow_event
    FOR EACH ROW EXECUTE FUNCTION append_only();

INSERT INTO schema_migrations (version) VALUES ('010_workflow.sql');

COMMIT;
