"""Authenticated PC sync setup and request flow."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import streamlit as st
from sqlalchemy import text
from login_ui import require_local
from sync_control import SyncControl

def login_request(settings, database):
    if not st.session_state.get('_pc_request_login'):
        return
    if st.button('갱신 요청 취소'):
        st.session_state.pop('_pc_request_login', None)
        st.rerun()
    username, role = require_local(settings)
    if role != 'editor':
        st.error('PC 파일 갱신은 editor 계정만 요청할 수 있습니다.')
        st.stop()
    try:
        request = SyncControl(database.engine).request(username)
    except Exception:
        st.error('갱신 요청을 저장하지 못했습니다. DB 연결을 확인해주세요.')
        st.stop()
    st.session_state['_pc_wait_request'] = request['request_id']
    st.session_state.pop('_pc_request_login', None)
    st.rerun()

def setup(settings, database):
    st.header('PC Excel 연결')
    _, role = require_local(settings)
    if role != 'editor':
        st.error('editor 계정으로 로그인해주세요.')
        return
    try:
        with database.engine.connect() as connection:
            config = connection.execute(text("SELECT payload FROM cloud_pc_sync_settings WHERE id='primary'")).scalar()
        if not config:
            st.error('PC 파일 경로가 아직 등록되지 않았습니다.')
            return
    except Exception:
        st.error('PC 연결 설정을 읽지 못했습니다.')
        return
    source_config = settings.get('local_excel', {})
    modes = {
        source_config.get('source_id', 'local-excel'): 'hw',
        source_config.get('hw15_source_id', 'hw-15'): 'hw',
        source_config.get('hw86_source_id', 'hw-86'): 'hw86',
        source_config.get('pending_source_id', 'pending-excel'): 'pending_octa',
        source_config.get('pending8_source_id', 'pending-8g'): 'pending_cpo',
        source_config.get('process15_source_id', 'process-15'): 'process15',
        source_config.get('process45_source_id', 'process-45'): 'process45',
    }
    if any(item['source_id'] not in modes for item in config['files']):
        st.error('파일 소스 ID 설정을 확인해주세요.')
        return
    config = {'transport': 'neon-direct', 'files': [
        {**item, 'mode': modes[item['source_id']]} for item in config['files']]}
    st.success('Neon 직접 연결 버전 · Render 토큰이 필요하지 않습니다.')
    st.dataframe([{'종류': item['label'], '파일 경로': item['path']} for item in config['files']], hide_index=True)
    st.markdown('1. 아래 연결 프로그램을 내려받아 PC의 로컬 폴더에 압축 해제합니다.\n'
                '2. Python 3.12 설치 후 install.bat을 실행합니다. 이전 버전 사용자도 다시 실행해주세요.\n'
                '3. start-request.bat 실행 후 Neon Database URL을 입력합니다. 앱 Secrets의 [database] url에 사용한 주소이며 따옴표 없이 입력합니다. 입력값은 화면에 표시되지 않습니다.\n'
                '4. 이 창을 켜 둔 상태에서 앱의 데이터 새로고침을 누릅니다.')
    st.caption('Q: 드라이브에 접근 가능한 Windows 계정에서 실행해주세요. 다른 예약 동기화 프로그램과 동시에 실행하지 마세요. DB 주소는 비밀번호를 포함합니다. 이 대화에 보내지 마세요. ZIP에는 DB 주소가 포함되지 않습니다.')
    project = Path(__file__).resolve().parents[1]
    root = project / 'local_sync'
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name in ('agent.py', 'install-request.bat', 'start-request.bat'):
            target = 'install.bat' if name == 'install-request.bat' else name
            archive.writestr(target, (root / name).read_bytes())
        archive.writestr('request_worker.py', (root / 'request_worker.py').read_bytes())
        archive.writestr('requirements.txt', (root / 'requirements-neon.txt').read_bytes())
        for name in ('cloud_store.py', 'sync_control.py', 'domain.py', 'excel_sync.py',
                     'workbook_mapping.py', 'hw_excel.py', 'pending_octa.py', 'pending_cpo.py',
                     'hw86_excel.py', 'process_map.py', 'process45.py', 'rf_system.py',
                     'classic_cloud/__init__.py', 'classic_cloud/excel_prepare.py',
                     'classic_cloud/excel_corrections.py'):
            archive.writestr(name, (project / name).read_bytes())
        archive.writestr('pc-sync.json', json.dumps(config, ensure_ascii=False, indent=2))
    st.download_button('PC 연결 프로그램 다운로드 · Neon 직접 연결', output.getvalue(), 'pc-excel-neon-direct.zip', 'application/zip')
