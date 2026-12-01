"""Apply explicitly reviewed, file-hash-bound S/N corrections without editing files."""
from hashlib import sha256
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
from sqlalchemy import text
from domain import ValidationError

def load_review(engine, content, source_id):
    with engine.connect() as connection:
        if connection.execute(text("SELECT to_regclass('cloud_excel_import_corrections')")).scalar() is None:
            return None
        return connection.execute(text(
            'SELECT payload FROM cloud_excel_import_corrections WHERE file_hash=:hash AND source_id=:source'
        ), {'hash': sha256(content).hexdigest(), 'source': source_id}).scalar()

def reviewed_cells(content, review):
    if not review:
        return {}
    if review.get('file_hash') != sha256(content).hexdigest():
        raise ValidationError('교정 정보와 업로드 파일이 다릅니다.')
    result = {}
    for item in review.get('corrections', []):
        name, address = item['sheet'], item['cell']
        column, row = coordinate_from_string(address)
        col = column_index_from_string(column)
        # Only reviewed Susceptor S/N values and their labels are allowed.
        offset = (col-2) % 9
        if name not in ('PC_A', 'PC_B', 'PC_C', 'PC_D', 'PC_E') or row not in (11, 23, 35) or offset not in (3, 4):
            raise ValidationError('허용되지 않은 교정 위치입니다.')
        if offset == 3 and item['after'] != 'Susc. S/N':
            raise ValidationError('S/N 제목 교정 내용을 확인해주세요.')
        if not isinstance(item['after'], str) or not item['after'].strip():
            raise ValidationError('교정값이 없습니다.')
        key = (name, row, col)
        if key in result:
            raise ValidationError('교정 위치가 중복됩니다.')
        result[key] = item
    return result
