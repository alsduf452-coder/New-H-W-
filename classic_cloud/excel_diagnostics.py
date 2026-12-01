"""Bounded workbook diagnostics, separate from production measurement snapshots."""
from datetime import datetime, timezone
from io import BytesIO
import hashlib
import json
from uuid import uuid4
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from sqlalchemy import Column, MetaData, Table, String, JSON, insert
from domain import ValidationError
from excel_sync import MAX_FILE, MAX_UNCOMPRESSED

def extract(content, filename, source_id):
    if not content or len(content) > MAX_FILE:
        raise ValidationError('50MB 이하의 Excel 파일이 필요합니다.')
    with ZipFile(BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNCOMPRESSED:
            raise ValidationError('압축 해제 크기가 100MB를 초과합니다.')
        book = load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
        try:
            report = {'filename': filename, 'source_id': source_id,
                      'file_hash': hashlib.sha256(content).hexdigest(),
                      'sheet_names': book.sheetnames, 'sheets': [],
                      'scope': '최대 12개 시트의 A1:CB100, 비어 있지 않은 셀 최대 12000개. 수식은 저장된 결과값만 포함.'}
            names = [name for name in ('이력', 'Spacing', 'Diff Flatness', 'Susc Flatness') if name in book.sheetnames]
            names += [name for name in book.sheetnames if name not in names]
            budget = 12000
            for name in names[:12]:
                sheet = book[name]
                cells = []
                truncated_cells = False
                for row in sheet.iter_rows(min_row=1, max_row=100, max_col=80):
                    for cell in row:
                        if cell.value is None:
                            continue
                        if budget <= 0:
                            truncated_cells = True
                            continue
                        value = cell.value
                        value = value.isoformat() if hasattr(value, 'isoformat') else value
                        cells.append({'cell': cell.coordinate, 'value': str(value)[:500]})
                        budget -= 1
                merges = []
                with archive.open(sheet._worksheet_path.lstrip('/')) as stream:
                    for _, element in ET.iterparse(stream, events=('end',)):
                        if element.tag.endswith('}mergeCell'):
                            reference = element.attrib.get('ref', '')
                            left, top, _, _ = range_boundaries(reference)
                            if left <= 80 and top <= 100 and len(merges) < 1000:
                                merges.append(reference)
                        element.clear()
                report['sheets'].append({'name': name, 'max_row': sheet.max_row,
                    'max_column': sheet.max_column, 'cells': cells, 'merged_ranges': merges,
                    'truncated': truncated_cells or (sheet.max_row or 0) > 100 or (sheet.max_column or 0) > 80})
            return report
        finally:
            book.close()

def save(engine, report, username):
    encoded = json.dumps(report, ensure_ascii=False)
    if len(encoded.encode()) > 4 * 1024 * 1024:
        raise ValidationError('진단 정보 크기가 제한을 초과합니다.')
    metadata = MetaData()
    table = Table('cloud_excel_diagnostics', metadata,
        Column('id', String(32), primary_key=True),
        Column('created_at', String(40), nullable=False),
        Column('actor', String(64), nullable=False),
        Column('report', JSON, nullable=False))
    metadata.create_all(engine)
    identifier = uuid4().hex
    with engine.begin() as connection:
        connection.execute(insert(table).values(id=identifier,
            created_at=datetime.now(timezone.utc).isoformat(), actor=username, report=report))
    return identifier

def render(content, filename, source_id, username, settings):
    import streamlit as st
    from cloud_store import Repository
    from password_auth import accounts, identity
    with st.expander('파일 구조 진단 · 분석 요청'):
        st.caption('양식 오류가 나면 이 기능을 사용해주세요. 시트명·상단 셀 주소와 값·병합 범위를 운영 데이터와 별도로 DB에 저장합니다. 저장 후 대화에서 분석을 요청할 수 있습니다.')
        if st.button('진단 정보 추출·저장', key='excel_diagnostic_save'):
            current = identity(st.session_state.get('_login_ticket'), accounts(dict(st.secrets)))
            if current != (username, 'editor'):
                st.error('관리자 로그인을 다시 확인해주세요.')
                return
            repo = None
            try:
                with st.spinner('파일 구조를 추출하는 중입니다.'):
                    report = extract(content, filename, source_id)
                    repo = Repository(settings.get('database', {}).get('url', ''))
                    identifier = save(repo.engine, report, username)
                st.success('진단 정보 저장 완료. 대화에서 아래 진단 번호로 분석을 요청해주세요.')
                st.code(identifier)
            except Exception:
                st.error('진단 정보를 저장하지 못했습니다. Excel 파일 또는 DB 연결을 확인해주세요.')
            finally:
                if repo is not None:
                    repo.engine.dispose()
