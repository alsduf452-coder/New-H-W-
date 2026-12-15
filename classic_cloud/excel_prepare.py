"""Admin import: same parsers and snapshot contract as sync_api."""
import hashlib
import json
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from domain import ValidationError
from excel_sync import MAX_FILE, MAX_UNCOMPRESSED
from workbook_mapping import workbook_view
from hw_excel import parse_hw, SCHEMA_VERSION
from pending_octa import parse_pending, SCHEMA_VERSION as PENDING_SCHEMA
from pending_cpo import parse_cpo, SCHEMA_VERSION as CPO_SCHEMA
from hw86_excel import parse_hw86, SCHEMA_VERSION as HW86_SCHEMA
from process_map import parse_process, SCHEMA_VERSION as PROCESS_SCHEMA
from process45 import parse_process45, SCHEMA_VERSION as PROCESS45_SCHEMA


def mapping_digest(mode, review=None):
    mapping = {'mode': mode}
    versions = {'mapping': mapping, 'hw_parser': SCHEMA_VERSION, 'pending_parser': PENDING_SCHEMA}
    extra = {'pending_cpo': ('cpo_parser', CPO_SCHEMA), 'hw86': ('hw86_parser', HW86_SCHEMA), 'process15': ('process_parser', PROCESS_SCHEMA), 'process45': ('process45_parser', PROCESS45_SCHEMA)}
    if mode in extra:
        key, value = extra[mode]
        versions[key] = value
    if review and mode == 'process45':
        versions['review'] = review
    return hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()


def prepare(content, source_id, mode, review=None):
    if not content or len(content) > MAX_FILE:
        raise ValidationError('Excel은 50MB 이하여야 합니다.')
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNCOMPRESSED:
                raise ValidationError('압축 해제 크기가 100MB를 초과합니다.')
    except BadZipFile:
        raise ValidationError('정상적인 Excel 파일이 아닙니다.') from None
    mapping = {'mode': mode}
    mapping_hash = mapping_digest(mode, review)
    digest = hashlib.sha256(content).hexdigest()
    hw86 = None
    process = None
    if mapping.get('mode') == 'hw86':
        hw86 = parse_hw86(content)
        previews, pending, warning = {}, None, None
    elif mapping.get('mode') == 'process45':
        process = parse_process45(content, review=review) if review else parse_process45(content)
        previews, pending, warning = {}, None, None
    elif mapping.get('mode') == 'process15':
        process = parse_process(content)
        previews, pending, warning = {}, None, None
    else:
        previews, pending, warning = workbook_view(content, mapping)
    hw = parse_hw(content) if mapping.get('mode') == 'hw' else None
    pending_info = None
    if mapping.get('mode') == 'pending_octa':
        pending, pending_info = parse_pending(content, source_id)
    elif mapping.get('mode') == 'pending_cpo':
        pending_info = parse_cpo(content, source_id)
    # Store only the bounded preview and normalized data, not the original file.
    previews = {name: {'rows': [[str(v)[:2000] if v is not None else '' for v in row] for row in sheet['rows']], 'truncated': sheet['truncated']} for name, sheet in previews.items()}
    if len(json.dumps(previews, ensure_ascii=False).encode()) > 8 * 1024 * 1024:
        raise ValidationError('시트 미리보기 데이터가 너무 큽니다.')
    if process is not None:
        previews['__process_data__'] = process
    if hw86 is not None:
        previews['__hw86_data__'] = hw86
    if hw is not None:
        previews['__hw_data__'] = hw
    if pending_info is not None:
        previews['__pending_data__'] = pending_info
    state = {'process_records':len(process['records']) if process else 0, 'pending_records':pending_info['count'] if pending_info else len(pending) if pending is not None else 0, 'pending_warnings':len(pending_info['warnings']) if pending_info else 0, 'mode': mapping.get('mode', 'pending'), 'hw_records': len(hw86['measurements']) if hw86 else len(hw['measurements']) if hw else 0, 'file_hash': digest, 'mapping_hash': mapping_hash, 'warning': warning, 'sheet_names': [name for name in previews if not name.startswith('__')]}
    if not any(state[key] for key in ('process_records', 'pending_records', 'hw_records')):
        raise ValidationError('선택한 종류에 해당하는 데이터가 없습니다. 파일 종류를 다시 확인해주세요.')
    return state, previews, pending
