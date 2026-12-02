"""Separate HW-25-style app. Existing app.py and ingestion server remain unchanged."""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import streamlit as st
from classic_cloud.reader import SnapshotReader
from sync_control import SyncControl
from classic_cloud.sync_status import render_sync_status
from classic_cloud import model, views, hw86_views, process_views, process45_views
from classic_cloud.visuals import STYLE, cards

st.set_page_config(page_title='양산 설비 통합 관리 · Excel 연동', page_icon='🔷', layout='wide')
st.markdown(STYLE,unsafe_allow_html=True)
st.title('양산 설비 통합 관리')
st.caption('CLASSIC-CLOUD-04 · Soft Slate · Excel 자동 연동 · 조회 전용')
try:
    settings=dict(st.secrets)
except FileNotFoundError:
    settings={}
mode=settings.get('storage',{}).get('mode','demo')
with st.sidebar:
    generation=cards('설비 세대',['6G','8G'],'classic_generation',True)
    st.caption('PENDING은 선택한 세대의 파일을 조회합니다. H/W 설비 선택은 H/W 조회에 적용됩니다.')

if st.session_state.get('classic_previous_generation')!=generation:
    for key in ['classic_equipment','classic_fields','classic_states','classic_search','classic_scope','classic_drill','classic_filter_signature','classic_rev_query']:
        st.session_state.pop(key,None)
    st.session_state['classic_previous_generation']=generation

@st.cache_resource
def reader(url):
    return SnapshotReader(url)

if mode=='demo':
    st.info('가상 샘플 미리보기입니다. 운영 데이터를 보려면 새 앱의 Secrets에 기존 DB 설정을 등록해주세요.')
    from classic_cloud.sample import snapshots
    def read_sources():
        data=snapshots()
        if hw_unit!='45호기':data['hw']={'revision':0,'state':{},'previews':{}}
        if generation=='8G':data['pending']={'revision':0,'state':{},'previews':{}}
        return data
elif mode=='postgres':
    try:
        database=reader(settings.get('database',{}).get('url',''))
    except Exception:
        st.error('운영 DB 설정을 확인해주세요. Render PostgreSQL의 External Database URL이 필요합니다.');st.stop()
    config=settings.get('local_excel',{})
    def read_sources():
        hw={'revision':0,'state':{},'previews':{}}
        if generation=='6G':
            source_id=config.get('source_id','local-excel') if hw_unit=='45호기' else config.get('hw15_source_id','hw-15')
            hw=database.read(source_id)
        else:
            source86=config.get('hw86_source_id','hw-86')
            if source86 in (config.get('source_id','local-excel'),config.get('hw15_source_id','hw-15'),config.get('pending_source_id','pending-excel'),config.get('pending8_source_id','pending-8g')):
                raise ValueError('8.6G H/W 소스 ID가 중복됩니다.')
            hw=database.read(source86)
        pending_source=config.get('pending_source_id','pending-excel') if generation=='6G' else config.get('pending8_source_id','pending-8g')
        if generation=='8G' and pending_source==config.get('pending_source_id','pending-excel'):
            raise ValueError('6G/8G PENDING 소스 ID가 중복됩니다.')
        process={'revision':0,'state':{},'previews':{}}
        if generation=='6G':
            process_source=config.get('process15_source_id','process-15') if hw_unit=='15호기' else config.get('process45_source_id','process-45')
            if process_source in (config.get('source_id','local-excel'),config.get('hw15_source_id','hw-15'),pending_source):raise ValueError('공정 소스 ID 중복')
            process=database.read(process_source)
        return {'hw':hw,'pending':database.read(pending_source),'process':process}
else:
    st.error('저장 모드 설정을 확인해주세요.');st.stop()

if generation=='6G':
    with st.columns([1,2])[0]:
        hw_unit=st.selectbox('H/W 설비',['45호기','15호기'],key='classic_hw_unit')
else:
    hw_unit='A6 BP-04'
    st.caption('8.6G · A6 BP-04')

if mode=='postgres':
    from classic_cloud.pc_sync import login_request, setup as pc_setup
    login_request(settings, database)
    if st.sidebar.toggle('PC Excel 연결 설정', key='pc_excel_setup'):
        pc_setup(settings, database)
        st.stop()

if mode=='postgres' and st.sidebar.toggle('관리자 Excel 가져오기', key='admin_excel_open'):
    from classic_cloud.excel_import import render
    render(settings)
    st.stop()

try:
    initial=read_sources()
except Exception:
    st.error('동기화 데이터를 읽지 못했습니다. DB 연결과 cloud_local_excel 테이블의 조회 권한을 확인해주세요.');st.stop()

@st.fragment(run_every=3 if st.session_state.get('_pc_wait_request') else None)
def sync_status_panel():
    if mode=='postgres':
        try:
            request=SyncControl(database.engine).status()
            if request:
                render_sync_status(request,compact=True)
            waiting = st.session_state.get('_pc_wait_request')
            if waiting and (request.get('request_id') != waiting or request.get('status') not in ('pending', 'running')):
                st.session_state.pop('_pc_wait_request', None)
                st.rerun(scope='app')
        except Exception:
            pass

    current=initial
    st.caption('최근 수신 · 한국 시간')
    received=[(generation+' PENDING',current['pending'])]
    received.append((hw_unit+' H/W',current['hw']))
    if generation=='6G':received.append((hw_unit+' 공정 Map',current.get('process',{})))
    for label,snapshot in received:
        state=snapshot.get('state',{})
        stamp=state.get('received_at')
        if stamp:
            try:stamp=datetime.fromisoformat(stamp).astimezone(ZoneInfo('Asia/Seoul')).strftime('%m/%d %H:%M')
            except ValueError:pass
            st.caption(f'{label} · {stamp} · v{snapshot["revision"]}')
        else:st.caption(label+' · 수신 대기')
        if state.get('warning'):st.warning(label+': '+state['warning'])
        if state.get('pending_status')=='conflict':
            st.warning('기존 앱 DB 반영에 충돌이 있습니다. 새 앱은 가장 최근 수신한 Excel 스냅샷을 표시합니다. 기존 앱의 충돌 내역을 별도로 확인해주세요.')

with st.sidebar:
    # Packaged transparent symbol; no external image request.
    symbol_uri = (Path(__file__).parent / 'classic_cloud/assets/hniruja_symbol.datauri').read_text(encoding='utf-8').strip()
    st.markdown(
        '<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">'
        f'<img src="{symbol_uri}" alt="H&amp;IRUJA" '
        'style="width:32px;height:32px;object-fit:contain;flex-shrink:0">'
        '<strong>양산 설비 통합 관리</strong></div>',
        unsafe_allow_html=True,
    )
    st.caption('PECVD 설비 · Excel 연동 조회')
    pages=['PENDING 현황','PENDING List REV관리','설비 H/W 이력관리']
    if generation=='6G':pages.append('H/W · 공정 Map')
    page=cards('화면 선택',pages,'classic_page')
    if st.button('데이터 새로고침', key='classic_refresh_data', disabled=mode!='postgres', help='연결된 PC에서 최신 Excel을 읽어 DB와 화면을 갱신합니다. PC 연결 프로그램이 실행 중이어야 합니다.'):
        st.session_state['_pc_request_login'] = True
        st.rerun()
    sync_status_panel()
    st.caption('새로고침 요청 시에만 PC Excel을 가져옵니다. PC 연결 프로그램이 켜져 있어야 합니다.')

if page=='PENDING 현황':
    st.header(generation+' · PENDING 현황')


filters={};chamber='전체';section='설비 현황';flatness='Diffuser';query=''
if page=='PENDING 현황':
    all_rows=model.pending_frame(initial['pending'])
    scope=cards('조회 대상',['주요 Pending','고객사 요청','전체'],'classic_scope',True) if generation=='6G' else '주요 항목'
    if st.session_state.get('classic_pending_scope_previous')!=scope:
        for key in ['classic_equipment','classic_fields','classic_states','classic_drill']:
            st.session_state.pop(key,None)
        st.session_state['classic_pending_scope_previous']=scope
    frame=model.filter_pending(all_rows,scope=scope)
    filter_columns=st.columns([1,1,1,2])
    with filter_columns[0]:
        equipment=st.multiselect('설비',sorted(frame['설비'].unique()),key='classic_equipment')
    with filter_columns[1]:
        categories=st.multiselect('분야',sorted(frame['분야'].unique()),key='classic_fields')
    with filter_columns[2]:
        states=st.multiselect('상태',['완료','미완료','확인 필요'],key='classic_states')
    with filter_columns[3]:
        search=st.text_input('검색',placeholder='내용·Unit·담당자·조치내용',key='classic_search')
    filters={'scope':scope,'equipment':equipment,'categories':categories,'states':states,'query':search}
    signature=str(filters)
    if st.session_state.get('classic_filter_signature')!=signature:
        st.session_state.classic_drill=None
        st.session_state.classic_filter_signature=signature
elif page=='설비 H/W 이력관리' and generation=='6G':
    st.subheader('H/W 조회')
    hw_filters=st.columns([1,2])
    with hw_filters[0]:
        chamber=st.selectbox('H/W 챔버',['전체','A','B','C','D','E'],key='classic_chamber')
    with hw_filters[1]:
        query=st.text_input('작업 이력 검색',key='classic_work_search')
    section=cards('H/W 메뉴',['설비 현황','작업 이력','부품 추적','Spacing','Flatness','데이터 관리'],'classic_hw_section',True)
    if section=='Flatness':flatness=cards('Flatness 항목',['Diffuser','Susceptor'],'classic_flat_part',True)

@st.fragment
def content():
    current=initial
    if page=='H/W · 공정 Map':
        if hw_unit=='45호기':process45_views.process45_panel(current.get('process',{}),current['hw'])
        else:process_views.process_panel(current.get('process',{}),current['hw'])
    elif page=='PENDING 현황':views.pending(current['pending'],filters,generation,show_header=False)
    elif page=='PENDING List REV관리':views.revisions(current['pending'],generation)
    elif generation=='8G':hw86_views.hardware(current['hw'])
    else:views.hardware(current['hw'],chamber,section,flatness,query,generation+' · '+hw_unit)

content()


