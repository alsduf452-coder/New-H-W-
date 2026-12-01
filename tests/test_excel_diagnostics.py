from io import BytesIO
from openpyxl import Workbook
from sqlalchemy import text
from cloud_store import Repository
from classic_cloud.excel_diagnostics import extract, save

def test_diagnostics_reads_shifted_cells_without_importing():
    book = Workbook()
    sheet = book.active
    sheet.title = 'Spacing'
    sheet['D8'] = 'PC_A'
    sheet.merge_cells('D8:J8')
    sheet['E12'] = -7
    stream = BytesIO()
    book.save(stream)
    report = extract(stream.getvalue(), 'hw.xlsx', 'local-excel')
    assert report['sheets'][0]['merged_ranges'] == ['D8:J8']
    assert {'cell': 'D8', 'value': 'PC_A'} in report['sheets'][0]['cells']
    assert {'cell': 'E12', 'value': '-7'} in report['sheets'][0]['cells']
    repo = Repository()
    identifier = save(repo.engine, report, 'admin')
    assert repo.local_status('local-excel') == {'revision': 0}
    assert repo.list_items() == []
    with repo.engine.connect() as connection:
        assert connection.execute(text('SELECT id FROM cloud_excel_diagnostics')).scalar() == identifier
