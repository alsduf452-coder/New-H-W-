from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from domain import ValidationError
from classic_cloud.excel_prepare import prepare

class AdminImportTests(TestCase):
    def test_rejects_non_excel(self):
        with self.assertRaises(ValidationError):
            prepare(b'not an excel', 'process-45', 'process45')

    def test_preserves_missing_measurements_and_contract(self):
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as archive:
            archive.writestr('placeholder', '')
        parsed = {'records': [{'values': [None, 0, -3]}]}
        with patch('classic_cloud.excel_prepare.parse_process45', return_value=parsed):
            state, previews, pending = prepare(buffer.getvalue(), 'process-45', 'process45')
        self.assertEqual(previews['__process_data__'], parsed)
        self.assertIsNone(previews['__process_data__']['records'][0]['values'][0])
        self.assertIsNone(pending)
        self.assertEqual(state['process_records'], 1)

    def test_empty_parse_cannot_replace_existing_data(self):
        buffer = BytesIO()
        with ZipFile(buffer, 'w') as archive:
            archive.writestr('placeholder', '')
        with patch('classic_cloud.excel_prepare.parse_process45', return_value={'records': []}):
            with self.assertRaises(ValidationError):
                prepare(buffer.getvalue(), 'process-45', 'process45')
