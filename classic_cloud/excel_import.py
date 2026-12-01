"""Authenticated, explicit preview/commit UI for the seven existing sources."""
import hashlib
import re
import streamlit as st
from cloud_store import Repository, ConflictError
from domain import ValidationError
from login_ui import require_local
from password_auth import accounts, identity
from classic_cloud.excel_prepare import prepare

SOURCES = [
    ('15호기 H/W', 'hw15_source_id', 'hw-15', 'hw', 'A4_BP_15_자료_HW Check Sheet'),
    ('45호기 H/W', 'source_id', 'local-excel', 'hw', 'A4_OCTA_45_자료_HW_Check'),
    ('6G 통합 Pending', 'pending_source_id', 'pending-excel', 'pending_octa', 'CVD15I,45I_통합 Pending_List'),
    ('8G Pending', 'pending8_source_id', 'pending-8g', 'pending_cpo', 'A6_BP_04_정리_CPO_Qual_Pending_List'),
    ('8.6G H/W · 공정', 'hw86_source_id', 'hw-86', 'hw86', 'A6_BP_04_결과_공정_라인'),
    ('15호기 공정 Map', 'process15_source_id', 'process-15', 'process15', 'A4_BP_15_결과_A4CVD15I MT'),
    ('45호기 공정 Map · RF System', 'process45_source_id', 'process-45', 'process45', 'A4_OCTA_45_설비 작업이력 및 공정 Data'),
]

def render(settings):
    st.header('관리자 Excel 가져오기')
    if settings.get('storage', {}).get('mode') != 'postgres':
        st.info('운영 DB 연결 모드에서 사용할 수 있습니다.')
        return
    st.caption('기존 editor 계정으로 로그인한 관리자만 저장할 수 있습니다.')
    username, role = require_local(settings)
    if role != 'editor':
        st.error('조회 전용 계정은 Excel을 가져올 수 없습니다.')
        return
    config = settings.get('local_excel', {})
    ids = [config.get(key, default) for _, key, default, _, _ in SOURCES]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value) for value in ids):
        st.error('Excel 소스 ID가 중복되거나 잘못 설정되어 있습니다.')
        return
    index = st.selectbox('가져올 데이터 종류', range(len(SOURCES)), index=None,
                         placeholder='파일 종류를 선택해주세요',
                         format_func=lambda i: SOURCES[i][0], key='admin_excel_source_v2')
    if index is None:
        st.session_state.pop('_excel_preview', None)
        st.info('Pending 파일은 6G 통합 Pending 또는 8G Pending을 선택해주세요.')
        return
    label, _, _, mode, hint = SOURCES[index]
    source_id = ids[index]
    st.caption('대상 파일: ' + hint + '…xlsx')
    st.info('파일 하나씩 검증 후 저장해주세요. 선택한 종류의 현재 데이터가 업로드한 파일로 교체됩니다. 빈 측정값은 채우지 않습니다.')
    upload = st.file_uploader('Excel 파일', type=['xlsx', 'xlsm'], key='admin_excel_file')
    if upload is None:
        st.session_state.pop('_excel_preview', None)
        return
    filename = upload.name.casefold()
    if 'pending' in filename:
        expected = 'pending_cpo' if ('cpo' in filename or 'a6_bp' in filename) else 'pending_octa' if ('cvd15' in filename or 'a4-2' in filename) else None
        if mode not in ('pending_octa', 'pending_cpo') or (expected and mode != expected):
            st.session_state.pop('_excel_preview', None)
            target = '8G Pending' if expected == 'pending_cpo' else '6G 통합 Pending' if expected == 'pending_octa' else '6G 통합 Pending 또는 8G Pending'
            st.error('Pending 파일입니다. 가져올 데이터 종류에서 ' + target + '을 선택해주세요. H/W 시트는 필요하지 않습니다.')
            return
    content = upload.getvalue()
    signature = (source_id, hashlib.sha256(content).hexdigest(), username)
    preview = st.session_state.get('_excel_preview')
    if preview and preview['signature'] != signature:
        st.session_state.pop('_excel_preview', None)
        preview = None
    if st.button('파일 검증 · 미리보기', type='primary'):
        st.session_state.pop('_excel_preview', None)
        preview = None
        repo = None
        try:
            with st.spinner('기존 Excel 양식으로 데이터를 읽는 중입니다.'):
                repo = Repository(settings.get('database', {}).get('url', ''))
                from classic_cloud.excel_corrections import load_review
                review = load_review(repo.engine, content, source_id) if mode == 'process45' else None
                state, previews, pending = prepare(content, source_id, mode, review=review)
                current = repo.local_status(source_id)
            preview = dict(signature=signature, state=state, previews=previews,
                           pending=pending, revision=current['revision'], filename=upload.name)
            st.session_state['_excel_preview'] = preview
        except ValidationError as exc:
            st.error(str(exc))
        except Exception:
            st.error('검증하지 못했습니다. 파일 양식과 운영 DB 연결을 확인해주세요. 저장된 데이터는 변경하지 않았습니다.')
        finally:
            if repo is not None:
                repo.engine.dispose()
    from classic_cloud.excel_diagnostics import render as render_diagnostics
    render_diagnostics(content, upload.name, source_id, username, settings)
    if not preview:
        return
    state = preview['state']
    st.write(f"**{label}** · {preview['filename']} · 현재 DB 버전 {preview['revision']}")
    st.write(f"H/W 측정 {state['hw_records']}건 · 공정 평가 {state['process_records']}건 · Pending {state['pending_records']}건")
    if state.get('warning'):
        st.warning(state['warning'])
    for name, data in preview['previews'].items():
        if name.startswith('__') and isinstance(data, dict) and data.get('warnings'):
            st.warning(str(data['warnings'])[:4000])
    corrections = preview['previews'].get('__process_data__', {}).get('corrections', [])
    if corrections:
        st.info(f'H/W 이력과 교차 검증한 {len(corrections)}개 셀을 교정했습니다.')
        with st.expander('S/N 교정 전후 · 근거'):
            st.json(corrections, expanded=False)
    with st.expander('추출 데이터 확인'):
        # Exact normalized data; no fallback numbers or synthetic records.
        st.json({key: value for key, value in preview['previews'].items() if key.startswith('__')}, expanded=False)
    confirmed = st.checkbox('대상과 추출 내용을 확인했으며 이 파일로 저장합니다.', key='confirm_' + signature[1] + source_id)
    if st.button('DB에 저장', disabled=not confirmed):
        # Recheck expiry/role immediately before the mutation.
        current_user = identity(st.session_state.get('_login_ticket'), accounts(dict(st.secrets)))
        if current_user != (username, 'editor'):
            st.error('관리자 로그인이 만료되었습니다. 다시 로그인해주세요.')
            return
        repo = None
        try:
            repo = Repository(settings.get('database', {}).get('url', ''))
            current = repo.local_status(source_id)
            if current.get('file_hash') == state['file_hash'] and current.get('mapping_hash') == state['mapping_hash'] and current.get('pending_status') != 'conflict':
                st.info('동일한 파일과 해석 버전이 이미 저장되어 있습니다.')
            else:
                result = repo.ingest_local(source_id, preview['revision'],
                    {**state, 'imported_by': username, 'filename': preview['filename'], 'import_method': 'admin-upload'},
                    preview['previews'], preview['pending'])
                if result.get('conflicts'):
                    st.warning('Excel 조회 데이터는 저장됐지만 기존 Pending 편집 데이터와 충돌이 있습니다.')
                    st.json(result['conflicts'])
                else:
                    st.success(f"저장 완료 · 버전 {result['revision']}. 해당 조회 메뉴에서 확인할 수 있습니다.")
            st.session_state.pop('_excel_preview', None)
        except ConflictError:
            st.session_state.pop('_excel_preview', None)
            st.error('검증 이후 DB가 변경됐습니다. 파일을 다시 검증해주세요.')
        except Exception:
            st.error('저장 결과를 확인하지 못했습니다. 파일을 다시 검증하면 현재 DB 버전을 확인할 수 있습니다.')
        finally:
            if repo is not None:
                repo.engine.dispose()
