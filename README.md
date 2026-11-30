# Clock Overlay

투명한 항상-위 시계 / 타이머 / 알람 오버레이 (PySide6, Windows 트레이 앱).

## GitHub에서 exe 빌드하기
1. GitHub에 새 저장소를 만들고 이 폴더의 파일을 **폴더 구조 그대로** 올립니다 (`.github/workflows/build.yml` 포함).
2. 저장소의 **Actions** 탭 → **Build ClockApp.exe** → **Run workflow**. (push 할 때마다 자동으로도 실행됩니다.)
3. 끝나면 실행 결과 페이지 맨 아래 **Artifacts → ClockApp-windows** 의 zip 안에 `ClockApp.exe`가 있습니다.
4. 배포용 릴리스: 태그를 push 하면 (`git tag v1.0.0` → `git push origin v1.0.0`) Releases에 exe가 자동으로 붙습니다.

## 로컬에서 실행
    pip install -r requirements.txt
    python clock.py

## 설정 파일
`clock_overlay_config.json` 은 exe(또는 clock.py)와 **같은 폴더**에 저장됩니다.
이전 버전은 "실행한 위치"에 저장했으므로, 예전 설정이 다른 폴더에 있다면 이 파일을 exe 옆으로 옮겨 주세요.

## 알람 동작
- **Repeat 해제** = 한 번만 울리고, 목록에 `[Off]`로 표시됩니다. 알람을 편집해서 저장하면 다시 켜집니다.
- **Repeat 체크** = 선택한 요일마다 반복합니다.
