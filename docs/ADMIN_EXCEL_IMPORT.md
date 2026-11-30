# 관리자 Excel 가져오기

사이드바의 **관리자 Excel 가져오기**를 켜고 기존 editor 계정으로 로그인합니다.
일반 조회 화면은 로그인 없이 유지됩니다. viewer 계정은 업로드할 수 없습니다.
계정 설정이 없으면 업로드는 차단됩니다. 기존 docs/PASSWORD_LOGIN.md 및
create_login.py로 생성한 해시를 Streamlit Secrets의 local_auth.users에 등록합니다.
비밀번호와 DB URL을 저장소에 올리지 마세요.

1. 가져올 데이터 종류를 선택합니다.
2. 안내된 파일명의 Excel(.xlsx/.xlsm)을 한 개 업로드합니다.
3. **파일 검증 · 미리보기**를 눌러 건수와 추출 결과를 확인합니다.
4. 대상과 내용을 확인한 뒤 체크하고 **DB에 저장**을 누릅니다.
5. 나머지 파일도 반복합니다.

기존 parse_hw/parse_pending/parse_cpo/parse_hw86/parse_process/parse_process45와
Repository.ingest_local을 사용하며 기존 화면 및 스냅샷 키를 유지합니다.
빈 측정값은 보간하거나 0으로 바꾸지 않습니다. 원본 파일이나 매크로는 저장/실행하지 않습니다.
저장은 선택한 소스의 현재 스냅샷을 교체하므로 전체 이력이 들어 있는 원본을 업로드하세요.
검증 오류와 0건 데이터는 저장할 수 없습니다.
검증 당시 revision으로 동시 저장을 확인하고 파일+해석 버전이 같은 재전송은 건너뜁니다.
Pending 편집 충돌은 기존 동기화와 동일하게 별도 표시합니다.
state에 업로드 계정, 파일명, 수신 시간이 남습니다.

지원 종류: 15호기 H/W, 45호기 H/W, 6G 통합 Pending, 8G Pending,
8.6G H/W·공정, 15호기 공정 Map, 45호기 공정 Map·RF System.
Daily Report는 별도 양식이므로 이 기능의 지원 대상이 아닙니다.

검증: 코드 정적 검토 완료. 작업 환경 시작 오류로 Python 테스트 및 실제
Streamlit 로그인/파일 업로드 실행 검증은 수행하지 못했습니다.
