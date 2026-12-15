from collections import Counter
from hashlib import sha256
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from classic_cloud import model
from classic_cloud.visuals import detail, installed_html, measurement_table, diagram_svg, number, numeric, spacing_table_html, color_legend


def pending_date_label(value):
    raw = model.display_target_date(value)
    iso, _ = model.target_date(raw)
    return iso[2:].replace('-', '.') if iso else raw


def downloads(frame,name,extra=None):
    st.download_button('조회 결과 Excel 다운로드',model.workbook_export({name:frame,**(extra or {})}),name+'.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key='classic_download_'+name)


def pending(snapshot, filters, generation='', show_header=True):
    if show_header:st.header((generation+' · ' if generation else '')+'PENDING 현황')
    if not snapshot.get('revision'):
        st.info('PENDING 파일 수신을 기다리고 있습니다. 기존 동기화 프로그램에서 PENDING 전송 결과를 확인해주세요.');return
    frame=model.pending_frame(snapshot)
    base=model.filter_pending(frame,**filters)
    done=int((base['상태']=='완료').sum());total=len(base)
    unresolved_state=int((base['상태']=='확인 필요').sum())
    all_sources=filters.get('scope') in ('전체','전체 시트')
    customer=filters.get('scope')=='고객사 요청'
    values=[('전체 건수',str(total),None),('완료',str(done),'완료'),('미완료',str(int((base['상태']=='미완료').sum())),'미완료'),('완료율',f'{done/total*100:.1f}%' if total else '0.0%',None)]
    if customer:
        values.append(('확인 필요',str(unresolved_state),'확인 필요'))
    if all_sources:
        values=[(name,str(int((base['범위']==scope).sum())),None) for name,scope in [('주요 Pending','주요 5개 분야'),('고객사 요청','고객사 요청')]]
        st.info('출처별 기록 건수입니다. 같은 요청이 여러 시트에 있을 수 있어 통합 고유 건수·완료율로 합산하지 않습니다.')
    for col,(label,value,state) in zip(st.columns(len(values)),values):
        with col:
            st.caption(label)
            if st.button(value,key='classic_kpi_'+label,use_container_width=True):st.session_state.classic_drill=state
    st.caption('현재 필터 기준 · 완료/미완료 카드를 누르면 해당 목록을 조회합니다.')
    left,right=st.columns(2)
    for panel,group in ([(left,'범위')] if all_sources else [(left,'분야'),(right,'설비')]):
        grouped=model.summary(base,group)
        panel.subheader(group+'별 현황')
        if not grouped.empty:
            fig=px.bar(grouped,x=group,y=['완료','미완료','확인 필요'],color_discrete_map={'완료':'#2563eb','미완료':'#ef4444','확인 필요':'#94a3b8'},barmode='stack')
            fig.update_layout(height=280,margin=dict(l=15,r=15,t=20,b=20),legend_title_text='상태',yaxis_title='건수')
            panel.plotly_chart(fig,use_container_width=True,key='classic_chart_'+group)
            panel.dataframe(grouped,hide_index=True,use_container_width=True)
    counts,unresolved=model.deadlines(base[base['범위']=='주요 5개 분야'] if all_sources else base,datetime.now(ZoneInfo('Asia/Seoul')).date())
    with st.columns(2)[0]:
        st.subheader(('주요 Pending · ' if all_sources else '')+'미완료 목표일 현황')
        fig=go.Figure(go.Bar(x=list(counts),y=list(counts.values()),marker_color=['#dc2626','#f59e0b','#2563eb'],text=list(counts.values()),textposition='auto'))
        fig.update_layout(height=280,margin=dict(l=20,r=15,t=20,b=25),yaxis=dict(dtick=1,title='건수'))
        st.plotly_chart(fig,use_container_width=True,key='classic_deadlines')
        st.caption(f'한국 날짜 기준 · 기한초과: 어제까지 / 임박: 오늘~7일 후 / 여유: 8일 이후 · 목표일 미기재/확인 필요 {unresolved}건')
    selected=st.session_state.get('classic_drill')
    shown=base[base['상태']==selected] if selected else base
    st.subheader('Pending List'+(' · '+selected if selected else ''))
    if selected and st.button('카드 선택 해제',key='classic_clear_drill'):
        st.session_state.classic_drill=None;st.rerun(scope='app')
    cpo=snapshot.get('previews',{}).get('__pending_data__',{}).get('schema','').startswith('pending-cpo-')
    columns=['설비','분야','상태','Unit','내용','담당자','목표일','시트']
    if customer:
        columns=['설비','분야','상태','Unit','내용','목표일','45호기 적용 여부','요청 구분']
        st.caption('확인 필요는 완료 여부가 명확하지 않은 기록입니다. 검토 결과·원본 상태와 설비별 적용 여부는 상세 보기에서 확인하세요.')
    elif all_sources:
        columns=['범위']+columns
    if cpo:
        columns=['설비','분야','상태','개선 Item','원본 상태','진척도','목표일']
        st.caption('완료 집계: 완료·고객 전달 완료 / 그 외 상태는 미완료 · 원본 상태와 진척도는 그대로 표시합니다.')
    st.caption('목록에서 원하는 행을 클릭하면 아래에 상세 내용이 표시됩니다.')
    # Reset positional selection when filtering or incoming rows change order.
    identity=sha256(shown['ID'].to_json(force_ascii=False).encode()).hexdigest()[:16]
    display_rows = shown[columns].copy()
    display_rows['목표일'] = display_rows['목표일'].map(pending_date_label)
    selection=st.dataframe(display_rows,hide_index=True,use_container_width=True,height=380,
        key='classic_pending_rows_'+identity,on_select='rerun',selection_mode='single-row')
    positions=selection.selection.rows
    if positions and 0<=positions[0]<len(shown):
        row=shown.iloc[positions[0]]
        st.subheader('PENDING 상세')
        fields=['설비','분야','상태','개선 Item','상세 내용','원본 상태','진척도','진행 사항','목표일','완료일','비고','관련 메모'] if cpo else ['설비','분야','상태','Unit','내용','발생일','담당자','원인','진행 사항','목표일','조치내용','완료일','조치자','45호기 적용 여부']
        if row['범위']=='고객사 요청':
            fields=['설비','분야','상태','요청 구분','Unit','내용','발생일','목표일','완료일','검토 결과','완료 여부 원문','진행 사항','기존 펜딩 중복 여부','45호기 적용 여부']
        dates = {'발생일', '목표일', '완료일'}
        detail([(field, pending_date_label(row[field]) if field in dates else row[field])
                for field in fields])
    downloads(shown.drop(columns=['ID']),'Pending List',({'출처별 기록 집계':model.summary(shown,'범위')} if all_sources else {'분야별 집계':model.summary(shown,'분야'),'설비별 집계':model.summary(shown,'설비')}))
    warnings=snapshot.get('previews',{}).get('__pending_data__',{}).get('warnings',[])
    if warnings:
        with st.expander(f'목표일 확인 필요 · {len(warnings)}건'):
            st.dataframe(warnings,hide_index=True,use_container_width=True)
    if customer and not any('고객사요청'==''.join(name.split()) for name in snapshot.get('previews',{})):
        st.info('수신 데이터에 고객사요청 시트가 없습니다. 통합 원본 파일을 동기화해주세요.')
    if not cpo and filters['scope'] not in ('주요 5개 분야','주요 Pending'):st.caption('고객사 요청은 주요 Pending과 중복될 수 있어 출처별로 구분합니다.')


def revisions(snapshot, generation=''):
    st.header((generation+' · ' if generation else '')+'PENDING List REV관리')
    rev=model.revision(snapshot)
    if not rev['history'] and not rev['summary']:
        st.info('수신한 PENDING 파일에 REV 관리 정보가 없습니다.');return
    st.subheader(rev['title'] or 'REV 변경 이력')
    st.caption(f"라인: {rev['line'] or '—'} · 공정: {rev['process'] or '—'}")
    st.subheader('분야별 요약 · Excel 저장값')
    if rev['summary']:st.dataframe(pd.DataFrame(rev['summary']).set_index('구분').T,use_container_width=True)
    st.caption('Excel에 저장된 요약값입니다. PENDING 현황은 항목별로 다시 집계하므로 저장된 수식 결과와 다를 수 있습니다. 앱이 Excel 수식을 재계산하지 않습니다.')
    records=pd.DataFrame(rev['history'])
    if records.empty:return
    last=records.iloc[-1];st.success(f"목록 마지막 REV: {last['REV']} · 변경일: {last['변경일자']} · 이력 {len(records)}건")
    query=st.text_input('REV 이력 검색',key='classic_rev_query')
    for term in query.split():
        if records.empty:break
        records=records[records.astype(str).agg(' '.join,axis=1).str.contains(term,case=False,regex=False)]
    st.caption('목록에서 원하는 행을 클릭하면 아래에 REV 상세 내용이 표시됩니다.')
    identity=sha256(records.to_json(force_ascii=False,orient='split').encode()).hexdigest()[:16]
    selection=st.dataframe(records,hide_index=True,use_container_width=True,height=380,
        key='classic_rev_rows_'+identity,on_select='rerun',selection_mode='single-row')
    positions=selection.selection.rows
    if positions and 0<=positions[0]<len(records):
        st.subheader('REV 상세')
        detail(list(records.iloc[positions[0]].items()))
    downloads(records,'REV 이력')


def work_history(hw,chamber,query=''):
    chronological=sorted(hw.get('history',[]),key=lambda r:(r['date'],r['source_row']))
    state={};events=[]
    for record in chronological:
        changes=[]
        for part,sn in record['parts'].items():
            before=state.get((record['chamber'],part),'미기재')
            changes.append((part,before,sn))
            state[(record['chamber'],part)]=sn
        events.append({**record,'changes':changes})
    for record in reversed(events):
        if chamber!='전체' and record['chamber']!=chamber:continue
        if query and query.casefold() not in str(record).casefold():continue
        body='<div class="classic-work"><div class="classic-badges"><span>'+escape(record['date'] or '일자 미기재')+'</span><span>Chamber '+escape(record['chamber'])+'</span><span>Excel 기록</span></div>'
        body+='<table class="classic-change-table" aria-label="부품 교체 전후"><thead><tr><th>부품</th><th>교체 전</th><th>교체 후</th></tr></thead><tbody>'
        for part,before,after in record['changes']:
            body+='<tr>'+''.join('<td>'+escape(str(value))+'</td>' for value in (part,before,after))+'</tr>'
        body+='</tbody></table><p class="reason">사유: '+escape(record['reason'] or '—')+'</p><div class="footer">작업자: 원본에 기재 없음</div></div>'
        st.markdown(body,unsafe_allow_html=True)
    if not events:st.info('작업 이력이 없습니다.')


def spacing_15a_values(record, sheet):
    # Earlier blocks use these same cells for differences, not measurements.
    if (record.get('chamber') != 'A' or record.get('date') != '2026-12-03'
            or record.get('source_sheet') != 'Spacing'
            or record.get('grid') != [[876.8,None,874.7],[None,885.9,None],[909.1,None,872.7]]):
        return None
    r = record['source_row']
    rows = sheet.get('rows', [])
    try:
        if (str(rows[r-1][2])[:10] != record['date'] or
                [rows[r+4][4], rows[r+6][4]] != ['⑤','⑧']):
            return None
        cells = [rows[i][j] for i in (r+4,r+6) for j in (3,5)]
        values = [float(v) if v not in ('',None) else None for v in cells]
    except (IndexError, TypeError, ValueError):
        return None
    if not any(numeric(v) for v in values):
        return None
    return values


def spacing_15a_diagram(grid, values):
    svg = diagram_svg(grid, True).replace('Spacing 9포인트 위치도', 'Spacing 9점 및 센터 주변 추가 4점 위치도')
    marks = []
    # The existing rows end at 176/288 and the next rows begin at 202/314.
    for i, v in enumerate(values):
        x, y = (257.5, 442.5)[i % 2], (189, 301)[i // 2]
        label = ('좌상', '우상', '좌하', '우하')[i]
        value = f'{v:.1f}' if numeric(v) else '미측정'
        marks.append(f'<g><title>{label} · {value} mils</title>'
                     f'<rect x="{x-39}" y="{y-11}" width="78" height="22" rx="5" fill="#c8e6ff" stroke="#5185b1"/>'
                     f'<text x="{x}" y="{y+6}" text-anchor="middle" font-size="18" font-weight="700" fill="#123456">{value}</text></g>')
    return svg.removesuffix('</svg>') + ''.join(marks) + '</svg>'


def spacing_15a_html(record, values):
    base = spacing_table_html(record['grid'])
    extra = []
    for i, v in enumerate(values):
        label = ('좌상','우상','좌하','우하')[i]
        value = f'{v:.1f}' if numeric(v) else '미측정'
        extra.append(f'<div class="inner-reading" style="grid-area:{2+2*(i//2)} / {2+2*(i%2)} / span 1 / span 2"><small>{label}</small> <b>{value}</b></div>')
    return """<style>
    .spacing-15a .spacing-values {grid-template-columns:repeat(6,minmax(0,1fr));grid-template-rows:auto auto auto auto auto}
    .spacing-15a .spacing-cell {grid-column:span 2;min-height:0;padding:8px;gap:3px}
    .spacing-15a .spacing-cell:nth-child(-n+3) {grid-row:1}
    .spacing-15a .spacing-cell:nth-child(n+4):nth-child(-n+6) {grid-row:3}
    .spacing-15a .spacing-cell:nth-child(n+7):nth-child(-n+9) {grid-row:5}
    .spacing-15a .inner-reading {justify-self:center;width:fit-content;max-width:calc(100% - 6px);box-sizing:border-box;background:#c8e6ff;color:#123456;border:1px solid #5185b1;border-radius:5px;text-align:center;margin:3px;padding:6px;overflow-wrap:anywhere}
    .spacing-15a .inner-reading b {font-size:19px}
    </style><div class="spacing-15a">""" + base[:-6] + ''.join(extra) + '</div></div>'


def measurement(hw,chamber,kind,spacing_sheet=None):
    rows=[r for r in hw.get('measurements',[]) if r['kind']==kind and (chamber=='전체' or r['chamber']==chamber)]
    spacing=kind=='Spacing'
    if not rows:st.info('측정 기록이 없습니다.');return
    if chamber=='전체':
        st.subheader('챔버별 최신 측정 요약')
        latest=[]
        for ch in 'ABCDE':
            matches=[r for r in rows if r['chamber']==ch]
            if not matches:continue
            r=max(matches,key=lambda v:(v['date'],v['source_row']))
            latest.append({'챔버':'Chamber '+ch,'최신 측정일':r['date'],'Center (⑤)' if spacing else 'Center (R3C4)':number(r['center']),'최소값':number(r['min']),'최대값':number(r['max']),'Max−Min':number(r['range']),'측정 개수':f"{r['count']}/{r['total']}"})
        st.dataframe(latest,hide_index=True,use_container_width=True)
        st.caption('같은 날짜의 여러 기록은 아래쪽 Excel 블록을 최신으로 선택합니다. 빈칸은 미측정이며 0은 실측값입니다.')
        years=sorted({r['date'][:4] for r in rows},reverse=True)
        year=st.selectbox('측정 집계 연도',years,key='classic_year_'+kind)
        counts=Counter(r['date'][5:7] for r in rows if r['date'].startswith(year))
        st.subheader('월별 측정 횟수')
        fig=go.Figure(go.Bar(x=[f'{i:02d}월' for i in range(1,13)],y=[counts[f'{i:02d}'] for i in range(1,13)],marker_color='#2563eb'))
        fig.update_layout(height=280,margin=dict(l=20,r=20,t=20,b=20),yaxis=dict(dtick=1,title='건수'))
        st.plotly_chart(fig,use_container_width=True,key='classic_monthly_'+kind)
        measurement_download(rows,kind)
        return
    rows=sorted(rows,key=lambda r:(r['date'],r['source_row']),reverse=True)
    mode=st.segmented_control('측정 보기',['단일 상세','전체 측정 비교'],default='단일 상세',key='classic_all_compare_mode_'+kind)
    if mode=='전체 측정 비교':
        values=[v for r in rows for line in r['grid'] for v in line if numeric(v)]
        limits=(min(values),max(values)) if values else (0,0)
        st.subheader('Chamber '+chamber+' · '+kind+' · 전체 '+str(len(rows))+'건')
        st.caption('최신 측정부터 모든 기록을 표시합니다. 같은 날짜의 기록도 각각 유지합니다.'+
                   (' Spacing 위치와 885 mils 기준은 동일합니다.' if spacing else ' 모든 Flatness 위치도는 동일한 색상 범위를 사용합니다.'))
        if not spacing:st.markdown(color_legend(*limits),unsafe_allow_html=True)
        for offset in range(0,len(rows),3):
            for panel,item in zip(st.columns(3),rows[offset:offset+3]):
                with panel:
                    st.subheader(item['date'])
                    description='원본 기록 '+str(item['id'])+' · '+(item.get('reason') or '사유 미기재')
                    st.markdown('<div style="height:72px;overflow-y:auto;font-size:13px;line-height:20px;color:#60758b;margin-bottom:8px">'+escape(description)+'</div>',unsafe_allow_html=True)
                    st.markdown(diagram_svg(item['grid'],spacing,limits,show_position_labels=False),unsafe_allow_html=True)
                    st.caption('Diffuser S/N: '+(item.get('diffuser_sn') or '—')+' · Susceptor S/N: '+(item.get('susceptor_sn') or '—'))
                    st.caption('최소 '+number(item['min'])+' · 최대 '+number(item['max'])+' · Max−Min '+number(item['range'])+
                               ' · 측정 '+str(item['count'])+'/'+str(item['total']))
        table_rows=[]
        for item in rows:
            table_rows.append({'측정일':item['date'],'기록':item['id'],'사유':item.get('reason',''),
                               **{f'R{i}C{j}':value for i,line in enumerate(item['grid'],1) for j,value in enumerate(line,1)}})
        with st.expander('전체 측정값 표'):
            st.dataframe(pd.DataFrame(table_rows),hide_index=True,use_container_width=True)
    else:
        by_id={r['id']:r for r in rows}
        selected=st.selectbox('측정 기록',[r['id'] for r in rows],format_func=lambda identifier:f"{by_id[identifier]['date']} · {by_id[identifier]['reason']} · {identifier}",key='classic_measure_'+kind)
        record=by_id[selected]
        st.caption(f"Diffuser S/N: {record.get('diffuser_sn') or '—'} · Susceptor S/N: {record.get('susceptor_sn') or '—'}")
        left,right=st.columns(2)
        left.subheader(kind+' 실측 데이터');right.subheader(kind+' 측정 위치도')
        if spacing:
            for panel in (left,right):panel.caption('▲ G/V: ①⑥② / 중앙: ⑨⑤⑦ / ▼ WIN: ④⑧③')
        values_15a = spacing_15a_values(record, spacing_sheet) if spacing and spacing_sheet else None
        inner = spacing_15a_html(record, values_15a) if values_15a else None
        left.markdown(inner or (spacing_table_html(record['grid']) if spacing else measurement_table(record['grid'])),unsafe_allow_html=True)
        if inner:
            left.caption('파란 칸은 센터 주변 추가 실측값(mils)입니다. 통계는 기존 9점 기준입니다.')
        diagram = spacing_15a_diagram(record['grid'], values_15a) if values_15a else diagram_svg(record['grid'],spacing)
        right.markdown(diagram,unsafe_allow_html=True)
        st.dataframe([{'최소값':number(record['min']),'최대값':number(record['max']),'Max−Min':number(record['range']),'Center (⑤)' if spacing else 'Center (R3C4)':number(record['center']),'측정 개수':f"{record['count']}/{record['total']}"}],hide_index=True,use_container_width=True)
        st.caption('원본 Excel의 행·열과 부호를 그대로 표시합니다. 수정은 Excel에서 저장하세요. 비수치 값은 통계에서 제외합니다.')
    history=pd.DataFrame([{'측정일':r['date'],'사유':r['reason'],'Diffuser S/N':r['diffuser_sn'],'Susceptor S/N':r['susceptor_sn'],'Center':number(r['center']),'Max−Min':number(r['range'])} for r in rows])
    with st.expander('측정 이력'):st.dataframe(history,hide_index=True,use_container_width=True)
    measurement_download(rows,kind)


def measurement_download(records,kind):
    out=[]
    for r in records:
        row={'챔버':r['chamber'],'측정일':r['date'],'구분':r['kind'],'사유':r['reason'],'Diffuser S/N':r.get('diffuser_sn'),'Susceptor S/N':r.get('susceptor_sn')}
        row.update({f'R{i}C{j}':v for i,line in enumerate(r['grid'],1) for j,v in enumerate(line,1)})
        out.append(row)
    downloads(pd.DataFrame(out),kind)


def hardware(snapshot,chamber,section,flatness,query,equipment_name):
    st.header('설비 H/W 이력관리')
    st.caption(equipment_name)
    hw=snapshot.get('previews',{}).get('__hw_data__')
    if not hw:st.info('H/W 파일 수신을 기다리고 있습니다.');return
    if hw.get('warnings'):
        with st.expander('원본 데이터 확인 사항'):
            for warning in hw['warnings']:st.write(warning)
    chambers=list('ABCDE') if chamber=='전체' else [chamber]
    if section=='설비 현황':
        st.subheader('챔버별 장착 부품 통합 현황')
        st.markdown(installed_html(hw,chambers,datetime.now(ZoneInfo('Asia/Seoul')).date()),unsafe_allow_html=True)
        st.caption('부품별 최신 기록 기준 · 180일 이상 주황, 365일 이상 빨강 · RFG/Matcher/Reactor/Generator는 색상 제외. 교체일 이외의 작업자·점검 정보는 원본에 있는 범위만 표시합니다.')
        rows=[{'부품':part,**{'Chamber '+ch:hw['installed'].get(ch,{}).get(part,{}).get('sn','') for ch in chambers}} for part in hw['parts']]
        downloads(pd.DataFrame(rows),'장착 부품 통합')
    elif section=='작업 이력':
        work_history(hw,chamber,query)
    elif section=='부품 추적':
        st.subheader('S/N 이력 추적')
        serial=st.text_input('추적할 S/N',key='classic_sn_search')
        if serial:
            rows=[{'일자':r['date'],'챔버':r['chamber'],'부품':p,'S/N':sn,'변경이력':r['reason']} for r in hw['history'] for p,sn in r['parts'].items() if serial.casefold() in sn.casefold() and r['chamber'] in chambers]
            st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
        st.caption('Excel에 기록된 장착/변경 위치를 조회합니다. 기록되지 않은 이동·분리 작업은 추정하지 않습니다.')
    elif section in ('Spacing','Flatness'):
        measurement(hw,chamber,'Spacing' if section=='Spacing' else flatness+' Flatness',
                    snapshot['previews'].get('Spacing') if equipment_name.endswith('15호기') and chamber=='A' else None)
    else:
        st.subheader('동기화된 데이터 다운로드')
        rows=[{'일자':r['date'],'챔버':r['chamber'],'변경이력':r['reason'],**r['parts']} for r in hw['history']]
        tables={'작업 교체 이력':pd.DataFrame(rows)}
        tables['장착 부품']=pd.DataFrame([{'부품':p,**{ch:hw['installed'].get(ch,{}).get(p,{}).get('sn','') for ch in 'ABCDE'}} for p in hw['parts']])
        for kind in ('Spacing','Diffuser Flatness','Susceptor Flatness'):
            records=[]
            for r in hw['measurements']:
                if r['kind']!=kind:continue
                records.append({'챔버':r['chamber'],'측정일':r['date'],'사유':r['reason'],'Diffuser S/N':r.get('diffuser_sn'),'Susceptor S/N':r.get('susceptor_sn'),**{f'R{i}C{j}':v for i,line in enumerate(r['grid'],1) for j,v in enumerate(line,1)}})
            tables[kind]=pd.DataFrame(records)
        st.download_button('H/W 전체 Excel 다운로드',model.workbook_export(tables),'HW_History.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        st.caption('읽기 전용 앱입니다. 데이터 변경·백업 파일 복원·삭제는 제공하지 않습니다. Excel 원본과 서버 백업에서 관리해주세요.')

