"""Authenticated, single-source Excel ingestion service (run separately from Streamlit)."""
import hashlib
import hmac
import json
import os
import re
from fastapi import FastAPI, HTTPException, Request, Depends
from pydantic import BaseModel, Field
from typing import Literal
from sync_control import SyncControl
from sync_control_api import mount_control

class ManualResult(BaseModel):
    request_id: str = Field(min_length=32,max_length=32,pattern="^[a-f0-9]+$")
    status: Literal["done","failed","blocked"]
    summary: str = Field(default="",max_length=500)

from starlette.concurrency import run_in_threadpool
from cloud_store import Repository, ConflictError
from domain import ValidationError, FIELDS
from excel_sync import MAX_FILE
from workbook_mapping import workbook_view
from hw_excel import parse_hw, SCHEMA_VERSION
from pending_octa import parse_pending, SCHEMA_VERSION as PENDING_SCHEMA
from pending_cpo import parse_cpo, SCHEMA_VERSION as CPO_SCHEMA
from hw86_excel import parse_hw86, SCHEMA_VERSION as HW86_SCHEMA
from process_map import parse_process, SCHEMA_VERSION as PROCESS_SCHEMA
from process45 import parse_process45, SCHEMA_VERSION as PROCESS45_SCHEMA


def load_mapping(raw):
    try:
        mapping = json.loads(raw or '{}')
        if not isinstance(mapping, dict):
            raise ValueError()
        if mapping.get('mode', 'pending') not in ('pending', 'hw', 'pending_octa', 'pending_cpo', 'hw86', 'process15', 'process45'):
            raise ValueError()
        if not isinstance(mapping.get('pending_sheet', 'PENDING'), str):
            raise ValueError()
        row = mapping.get('header_row', 1)
        if not isinstance(row, int) or isinstance(row, bool) or not 1 <= row <= 100:
            raise ValueError()
        for key in ('columns', 'status_values', 'category_values'):
            values = mapping.get(key, {})
            if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in values.items()):
                raise ValueError()
        if set(mapping.get('columns', {})) - set(FIELDS):
            raise ValueError()
        return mapping
    except (ValueError, TypeError):
        raise ValueError('SYNC_MAPPING_JSON 설정을 확인해주세요.') from None


def create_app(repository=None, token=None, source_id=None, mapping=None, sources=None):
    token = token if token is not None else os.environ.get('SYNC_TOKEN', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43,}', token):
        raise ValueError('SYNC_TOKEN에는 secrets.token_urlsafe(32)로 만든 전용 토큰이 필요합니다.')
    source_id = source_id or os.environ.get('SYNC_SOURCE_ID', 'local-excel')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', source_id):
        raise ValueError('SYNC_SOURCE_ID는 영문·숫자·밑줄·하이픈 80자 이내로 설정해주세요.')
    mapping = load_mapping(json.dumps(mapping)) if mapping is not None else load_mapping(os.environ.get('SYNC_MAPPING_JSON', '{}'))
    raw_sources = sources if sources is not None else json.loads(os.environ.get('SYNC_SOURCES_JSON', '{}'))
    if not isinstance(raw_sources, dict):
        raise ValueError('SYNC_SOURCES_JSON은 소스 ID별 설정 객체여야 합니다.')
    configurations = {source_id: mapping}
    for key, value in raw_sources.items():
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', key):
            raise ValueError('소스 ID 형식을 확인해주세요.')
        configurations[key] = load_mapping(json.dumps(value))

    # Dedicated authenticated source for the five-sheet 45-unit workbook.
    # Explicit administrator configurations take precedence.
    configurations.setdefault('process-45', {'mode': 'process45'})
    configurations.setdefault('hw-15', {'mode': 'hw'})
    configurations.setdefault('pending-excel', {'mode': 'pending_octa'})

    def source_config(request):
        selected = request.headers.get('x-sync-source', source_id)
        if selected not in configurations:
            raise HTTPException(404, '등록되지 않은 Excel 소스입니다.')
        config = configurations[selected]
        versions = {'mapping': config, 'hw_parser': SCHEMA_VERSION, 'pending_parser': PENDING_SCHEMA}
        if config.get('mode') == 'pending_cpo':versions['cpo_parser'] = CPO_SCHEMA
        if config.get('mode') == 'hw86':versions['hw86_parser'] = HW86_SCHEMA
        if config.get('mode') == 'process15':versions['process_parser'] = PROCESS_SCHEMA
        if config.get('mode') == 'process45':
            versions['process45_parser'] = PROCESS45_SCHEMA
            versions['review_support'] = 1
        version = hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()
        return selected, config, version

    if repository is None:
        url = os.environ.get('DATABASE_URL', '')
        if not url.startswith(('postgres://', 'postgresql://', 'postgresql+psycopg://')):
            raise ValueError('운영 PostgreSQL DATABASE_URL이 필요합니다.')
        try:
            repository = Repository(url)
        except Exception:
            raise RuntimeError('운영 DB 연결에 실패했습니다. DATABASE_URL과 접근 권한을 확인해주세요.') from None
    control = SyncControl(repository.engine, initialize=True)
    app = FastAPI(title='Local Excel Sync', docs_url=None, redoc_url=None, openapi_url=None)

    def authorize(request: Request):
        supplied = request.headers.get('authorization', '')
        if not hmac.compare_digest(supplied.encode(), ('Bearer ' + token).encode()):
            raise HTTPException(401, '동기화 인증에 실패했습니다.')

    @app.post('/v1/manual/claim', dependencies=[Depends(authorize)])
    def claim_manual():
        return {'request':control.claim()}

    @app.post('/v1/manual/result', dependencies=[Depends(authorize)])
    def finish_manual(result: ManualResult):
        if not control.finish(result.request_id,result.status,result.summary):
            raise HTTPException(409,'요청이 변경되었거나 이미 처리됐습니다.')
        return {'ok':True}

    @app.get('/healthz')
    def health():
        return {'status': 'ok'}

    @app.get('/v1/source/status', dependencies=[Depends(authorize)])
    def status(request: Request):
        source_id, mapping, mapping_hash = source_config(request)
        current = repository.local_status(source_id)
        return {**current, 'source_id': source_id, 'resend_required': current.get('mapping_hash') != mapping_hash or current.get('pending_status') == 'conflict'}

    @app.post('/v1/source/workbook', dependencies=[Depends(authorize)])
    async def upload(request: Request):
        source_id, mapping, mapping_hash = source_config(request)
        raw_revision = request.headers.get('if-match', '')
        if not re.fullmatch(r'\d{1,12}', raw_revision):
            raise HTTPException(428, '현재 서버 revision을 If-Match로 전달해주세요.')
        size = request.headers.get('content-length')
        if size and (not size.isdecimal() or int(size) > MAX_FILE):
            raise HTTPException(413, 'Excel은 50MB 이하여야 합니다.')
        if request.headers.get('content-type', '').split(';')[0] not in ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'application/octet-stream'):
            raise HTTPException(415, '.xlsx 파일 본문을 전송해주세요.')
        content = bytearray()
        async for block in request.stream():
            content.extend(block)
            if len(content) > MAX_FILE:
                raise HTTPException(413, 'Excel은 50MB 이하여야 합니다.')
        content = bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        if request.headers.get('x-content-sha256') != digest:
            raise HTTPException(400, '파일 해시가 일치하지 않습니다.')
        try:
            hw86 = None
            process = None
            if mapping.get('mode') == 'hw86':
                hw86 = await run_in_threadpool(parse_hw86, content)
                previews, pending, warning = {}, None, None
            elif mapping.get('mode') == 'process45':
                from classic_cloud.excel_corrections import load_review
                review = await run_in_threadpool(load_review, repository.engine, content, source_id)
                process = await run_in_threadpool(parse_process45, content, review)
                previews, pending, warning = {}, None, None
            elif mapping.get('mode') == 'process15':
                process = await run_in_threadpool(parse_process, content)
                previews, pending, warning = {}, None, None
            else:
                previews, pending, warning = await run_in_threadpool(workbook_view, content, mapping)
            hw = await run_in_threadpool(parse_hw, content) if mapping.get('mode') == 'hw' else None
            pending_info = None
            if mapping.get('mode') == 'pending_octa':
                pending, pending_info = await run_in_threadpool(parse_pending, content, source_id)
            elif mapping.get('mode') == 'pending_cpo':
                pending_info = await run_in_threadpool(parse_cpo, content, source_id)
        except ValidationError as exc:
            raise HTTPException(422, str(exc)) from None
        except Exception:
            raise HTTPException(422, '정상적인 Excel 파일인지 확인해주세요.') from None
        # Store only the bounded preview and normalized data, not the original file.
        previews = {name: {'rows': [[str(v)[:2000] if v is not None else '' for v in row] for row in sheet['rows']], 'truncated': sheet['truncated']} for name, sheet in previews.items()}
        if len(json.dumps(previews, ensure_ascii=False).encode()) > 8 * 1024 * 1024:
            raise HTTPException(422, '시트 미리보기 데이터가 너무 큽니다. 불필요한 긴 셀 내용을 줄여주세요.')
        if process is not None:
            previews['__process_data__'] = process
        if hw86 is not None:
            previews['__hw86_data__'] = hw86
        if hw is not None:
            previews['__hw_data__'] = hw
        if pending_info is not None:
            previews['__pending_data__'] = pending_info
        state = {'process_records':len(process['records']) if process else 0, 'pending_records':pending_info['count'] if pending_info else len(pending) if pending is not None else 0, 'pending_warnings':len(pending_info['warnings']) if pending_info else 0, 'mode': mapping.get('mode', 'pending'), 'hw_records': len(hw86['measurements']) if hw86 else len(hw['measurements']) if hw else 0, 'file_hash': digest, 'mapping_hash': mapping_hash, 'warning': warning, 'sheet_names': [name for name in previews if not name.startswith('__')]}
        try:
            result = await run_in_threadpool(repository.ingest_local, source_id, int(raw_revision), state, previews, pending)
        except ConflictError as exc:
            raise HTTPException(409, str(exc)) from None
        except ValidationError as exc:
            raise HTTPException(422, str(exc)) from None
        except Exception:
            raise HTTPException(503, 'DB 반영에 실패했습니다. 다음 확인 시 다시 시도해주세요.') from None
        return result

    mount_control(app, control, os.environ.get('SYNC_CONTROL_TOKEN',''), token)
    return app

