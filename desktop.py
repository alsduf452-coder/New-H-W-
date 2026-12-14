import sys, os, re, socket, time, secrets, threading, webbrowser, json, tempfile
from pathlib import Path
from datetime import datetime
from classic_cloud import model, views, hw86_views, process_views, process45_views
from classic_cloud.visuals import STYLE, cards
from classic_cloud.excel_prepare import prepare
import streamlit as st

sources = {'45호기 H/W':('local-excel','hw'),'15호기 H/W':('hw-15','hw'),
 '45호기 공정':('process-45','process45'),'15호기 공정':('process-15','process15'),
 '6G Pending':('pending-excel','pending_octa'),'8G Pending':('pending-8g','pending_cpo'),
 '8G H/W':('hw-86','hw86')}
def family(p):
    s=p.stem.casefold()
    m=re.fullmatch(r'(.+)_v(\d+)_(\d{8})',s)
    if m: return ('v',m[1]),(int(m[2]),int(m[3]))
    m=re.fullmatch(r'(\d{8})_(.+)',s)
    if m: return ('d',m[2]),(0,int(m[1]))
    return ('exact',s),(0,0)

def latest(p):
    key, minimum=family(p)
    choices=[]
    for f in p.parent.iterdir():
        if f.suffix.lower()!='.xlsx' or f.name.startswith(('~$','.')): continue
        k,rank=family(f)
        if k==key and rank>=minimum: choices.append((rank,f))
    if not choices: raise ValueError('원본 경로와 접근 권한을 확인하세요.')
    best=max(x[0] for x in choices)
    matches=[f for rank,f in choices if rank==best]
    if len(matches)!=1: raise ValueError('같은 버전의 파일이 여러 개입니다.')
    return matches[0],best

def stamp(p):
    t=p.stat()
    return t.st_size,t.st_mtime_ns,t.st_ino

def refresh(label,path,old):
    p,rank=latest(path)
    if old and rank<old['rank']: raise ValueError('이전 버전으로 돌아갈 수 없습니다.')
    lock=p.with_name('~$'+p.name)
    if lock.exists(): raise ValueError('Excel에서 파일을 닫고 다시 시도하세요.')
    a=stamp(p)
    if not 0<a[0]<=50*1024**2: raise ValueError('파일 크기를 확인하세요.')
    with p.open('rb') as f: data=f.read(50*1024**2+1)
    time.sleep(.5)
    if stamp(p)!=a or len(data)!=a[0]: raise ValueError('저장 중입니다.')
    state,previews,_=prepare(data,*sources[label])
    if stamp(p)!=a or lock.exists() or latest(path)[0]!=p: raise ValueError('파일이 변경되었습니다.')
    return dict(rank=rank,state=state,previews=previews,revision=(old or {}).get('revision',0)+1,name=p.name)

def hw_fixture():
    from io import BytesIO
    from openpyxl import Workbook
    book=Workbook();s=book.active;s.title='이력'
    headers=['Chamber','일자','변경이력','Diffuser','Backing Plate','Susceptor','Shadow Frame','RFG','Matcher','Reactor','Generator']
    for col,value in enumerate(headers,2): s.cell(3,col,value)
    for index,chamber in enumerate('ABCDE',4):
        s.cell(index,2,chamber);s.cell(index,3,'2000-01-01')
        for col in range(5,13):s.cell(index,col,f'SAMPLE-{chamber}-{col}')
    s['D4']='sample setup';s.merge_cells('D4:D8')
    s['B9']='D';s['C9']='2000-02-01';s['D9']='sample replacement';s['E9']='SAMPLE-REPLACED'
    for name in ['Spacing','Diff Flatness','Susc Flatness']:
        s=book.create_sheet(name);spacing=name=='Spacing'
        for index,chamber in enumerate('ABCDE'):
            c=(2 if spacing else 3)+9*index
            s.cell(3 if spacing else 4,c,'PC_'+chamber)
            anchors=[7] if spacing else [5,14]
            for r in anchors:
                s.cell(r,c,'Date');s.cell(r,c+1,'2000-01-01')
                s.cell(r+1,c,'Diff. S/N');s.cell(r+1,c+1,'SAMPLE-D')
                s.cell(r+1,c+3,'Susc. S/N');s.cell(r+1,c+4,'SAMPLE-S')
                if spacing:
                    s.cell(r-1,c,'sample spacing')
                    labels=[['①','⑥','②'],['⑨','⑤','⑦'],['④','⑧','③']]
                    for i in range(3):
                        for j in range(3):
                            s.cell(r+3+2*i,c+1+2*j,labels[i][j])
                            s.cell(r+4+2*i,c+1+2*j,10*i+j)
                else:
                    s.cell(r+2,c,'sample flatness')
                    for i in range(5):
                        for j in range(7):
                            if name=='Susc Flatness' and r==5 and j==3:continue
                            s.cell(r+3+i,c+j,-(10*i+j))
    out=BytesIO();book.save(out);return out.getvalue()


def verify():
    with tempfile.TemporaryDirectory() as folder:
        p=Path(folder)/'test_v00_20260515.xlsx'
        q=p.with_name('test_v01_20261208.xlsx')
        for x in [p,q,q.with_name('~$'+q.name),p.with_name('other_v99_20261209.xlsx')]:
            x.write_bytes(b'invalid')
        assert latest(p)[0]==q
        for locked in [True,False]:
            if not locked: q.with_name('~$'+q.name).unlink()
            try: refresh('15호기 H/W',p,None)
            except ValueError: pass
            else: raise AssertionError('invalid workbook accepted')
        assert q.read_bytes()==p.read_bytes()==b'invalid'
        original=hw_fixture()
        q.write_bytes(original)
        snapshot=refresh('15호기 H/W',p,None)
        hw=snapshot['previews']['__hw_data__']
        assert len(hw['history'])==6 and hw['measurements']
        assert hw['installed']['D']['Diffuser']['sn']=='SAMPLE-REPLACED'
        assert q.read_bytes()==original
        q.unlink()
        try: refresh('15호기 H/W',p,snapshot)
        except ValueError as e: assert '이전 버전' in str(e)
        else: raise AssertionError('downgrade')
    print('Verification passed')

def launch():
    from streamlit.web import cli
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    os.environ['HW_LOCAL_TOKEN']=secrets.token_urlsafe(32)
    url=f'http://127.0.0.1:{port}/?key='+os.environ['HW_LOCAL_TOKEN']
    if '--browser-test' in sys.argv:
        print('TEST_URL='+url,flush=True)
    def show():
        for i in range(120):
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=.4): pass
            except OSError:
                time.sleep(.25)
                continue
            print('브라우저가 열리지 않으면 이 PC에서 아래 주소를 여세요. 주소는 공유하지 마세요.\n'+url,flush=True)
            webbrowser.open(url)
            return
    if '--browser-test' not in sys.argv:
        threading.Thread(target=show,daemon=True).start()
    sys.argv=['streamlit','run',str(Path(__file__).resolve()),'--server.address=127.0.0.1',f'--server.port={port}','--server.headless=true','--server.fileWatcherType=none','--browser.gatherUsageStats=false','--global.developmentMode=false']
    cli.main()

if st.runtime.exists() is False:
    if '--verify' in sys.argv: verify()
    else:
        try:
            launch()
        except (Exception, SystemExit) as exc:
            if isinstance(exc,SystemExit) and not exc.code: raise
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, '시작 실패 · '+type(exc).__name__+'\n폴더 안의 Diagnose.cmd로 실행해 오류를 확인하세요.', 'HWDesktop',16)
            raise
    sys.exit()

st.set_page_config(page_title='양산 설비 통합 관리',layout='wide')
if not secrets.compare_digest(st.query_params.get('key','').encode(),os.environ['HW_LOCAL_TOKEN'].encode()): st.stop()
st.markdown(STYLE,unsafe_allow_html=True)
st.markdown("""<style>
[data-testid="stSidebar"] [data-testid="stExpander"] details {background:#f4f8fc!important;border:1px solid #9eb3c8!important;border-radius:9px;overflow:hidden;color-scheme:light}
[data-testid="stSidebar"] [data-testid="stExpander"] summary {background:#294861!important;color:white!important}
[data-testid="stSidebar"] [data-testid="stExpander"] summary * {color:white!important}
[data-testid="stSidebar"] [data-testid="stExpander"] :is(label,label *,[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] *) {color:#193954!important;opacity:1!important;font-size:14px!important;line-height:1.5!important}
[data-testid="stSidebar"] [data-testid="stExpander"] label * {font-weight:600!important}
[data-testid="stSidebar"] [data-testid="stExpander"] [data-baseweb="input"] {border:1px solid #778da3!important;background:white!important;border-radius:7px}
[data-testid="stSidebar"] [data-testid="stExpander"] [data-baseweb="input"]:focus-within {border-color:#1467ad!important;box-shadow:0 0 0 2px #a3d2fa!important}
[data-testid="stSidebar"] [data-testid="stExpander"] :is([data-baseweb="base-input"],input) {background:white!important;color:#102d47!important;-webkit-text-fill-color:#102d47!important;caret-color:#102d47}
</style>""",unsafe_allow_html=True)
st.title('양산 설비 통합 관리')
with st.sidebar:
    generation=cards('설비 세대',['6G','8G'],'classic_generation',True)
    hw_unit=st.selectbox('H/W 설비',['45호기','15호기']) if generation=='6G' else 'A6 BP-04'
    pages=['PENDING 현황','PENDING List REV관리','설비 H/W 이력관리']
    if generation=='6G': pages.append('H/W · 공정 Map')
    page=cards('화면 선택',pages,'classic_page')
cache=st.session_state.setdefault('snapshots',{})
cfg=Path(os.environ['LOCALAPPDATA'])/'HWDesktop-Q-1'/'sources.json'
saved=json.loads(cfg.read_text(encoding='utf8')) if cfg.exists() else {}
with st.sidebar.expander('Q 드라이브 원본 설정',expanded=not saved):
    st.caption('탐색기에서 파일을 Shift + 우클릭 → 경로로 복사 후 붙여넣으세요.')
    paths={k:st.text_input(k,saved.get(k,'')).strip().strip('"') for k in sources}
    paths={k:v for k,v in paths.items() if v}
    if st.button('경로 저장'):
        if any(Path(v).anchor.upper()!='Q:\\' or Path(v).suffix.lower()!='.xlsx' or Path(v).name.startswith('~$') for v in paths.values()):
            st.error('Q 드라이브의 원본 xlsx 경로만 입력하세요.')
        else:
            cfg.parent.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=cfg.parent,delete=False,mode='w') as f:
                json.dump(paths,f)
            os.replace(f.name,cfg)
            st.rerun()
if st.sidebar.button('최신 Data 새로고침',type='primary',disabled=not saved):
    for label,path in saved.items():
        if paths.get(label)!=path:
            st.warning(label+' · 변경한 경로를 먼저 저장하세요.')
            continue
        with st.spinner(label+' 확인 중'):
            try: cache[label]=refresh(label,Path(path),cache.get(label))
            except Exception as err:
                st.error(label+' · 갱신 실패, 기존 조회값 유지 · '+str(err)[:180])
for k,v in cache.items(): st.sidebar.caption(k+' · '+v['name'])
initial={'pending':cache.get(generation+' Pending',{}),'hw':cache.get(hw_unit+' H/W' if generation=='6G' else '8G H/W',{}),'process':cache.get(hw_unit+' 공정',{})}
if not initial['pending' if page.startswith('PENDING') else 'process' if page.startswith('H/W') else 'hw']:
    st.info('원본 경로를 저장하고 최신 Data 새로고침을 눌러주세요.')
    st.stop()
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


