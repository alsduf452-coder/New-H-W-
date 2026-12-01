from hashlib import sha256
import pytest
from domain import ValidationError
from classic_cloud.excel_corrections import reviewed_cells

def review(content, cell='F11', before='TEST-OLD', after='TEST-NEW'):
    return {'file_hash': sha256(content).hexdigest(), 'corrections': [
        {'sheet': 'PC_A', 'cell': cell, 'before': before, 'after': after}]}

def test_review_is_bound_to_exact_file():
    with pytest.raises(ValidationError):
        reviewed_cells(b'changed', review(b'original'))

def test_corrections_cannot_change_measurements():
    with pytest.raises(ValidationError):
        reviewed_cells(b'test', review(b'test', cell='D14'))

def test_review_retains_original_for_audit():
    result = reviewed_cells(b'test', review(b'test'))
    assert result[('PC_A', 11, 6)]['before'] == 'TEST-OLD'
    assert result[('PC_A', 11, 6)]['after'] == 'TEST-NEW'

def test_label_correction_is_restricted():
    with pytest.raises(ValidationError):
        reviewed_cells(b'test', review(b'test', cell='E11'))
    result = reviewed_cells(b'test', review(b'test', cell='E11', before='42', after='Susc. S/N'))
    assert result[('PC_A', 11, 5)]['after'] == 'Susc. S/N'
