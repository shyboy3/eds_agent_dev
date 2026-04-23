# EDS Agent Studio V2

AI-powered EDS (Energy-Dispersive X-ray Spectroscopy) 분석 시스템.
기존 eds_v1872 분석 엔진 위에 **Agent**, **레시피 검색**, **리포트 자동화**를 추가.

---

## ✨ 주요 기능

- **3가지 사용 모드**
  - 🔬 **전문가 모드**: 기존 EDS GUI + 하단 Agent 커맨드 창
  - 👤 **일반 사용자 모드**: 파일 → 레시피 검색 → 자동 실행 → 리포트
  - 📁 **데이터 관리 모드**: 레시피 CRUD, 템플릿 관리, 설정

- **Agent 기능 10개** (순서대로)
  1. Element Hint Scan (metadata 우선, 없으면 Data hints scan)
  2. Baseline 보정
  3. PCA 노이즈 제거 (components = Target + Background 원소 개수의 합)
  4. 원소 피팅 (Full global / Target global 선택 가능)
  5. 원소 맵 생성
  6. 정량맵 (Cliff-Lorimer)
  7. Line Profile (정량맵 기반)
  8. 레시피 저장
  9. 리포트 생성 (HTML / PPT 템플릿 선택)

- **레시피 기반 자동화**
  - ChromaDB 벡터 검색으로 유사한 분석 사례 자동 추천
  - 모든 파라미터 (element_order, line_mode, global_reconciliation, full/target_global_fitting, filter_1d/2d) 기록
  - 2단계 검색: (1) 전체 스펙트럼 유사도, (2) ROI 재평가

- **템플릿 시스템**
  - HTML (Jinja2) + PPT (python-pptx) 모두 지원
  - 전문가가 자신의 PPT/HTML 템플릿 등록 가능

---

## 📦 설치

### 1. eds_v1872 엔진 준비
이미 사용 중인 `eds_v1872` 폴더를 그대로 사용합니다. 예:
```
E:\EDS_Apps\eds_v1872\
E:\EDS_Apps\eds_agent_studio_v2\
```

### 2. 의존성 설치
```bash
cd E:\EDS_Apps\eds_agent_studio_v2
pip install -r requirements.txt
```

### 3. Ollama 실행 (로컬 LLM)
```bash
# 기본값: http://localhost:11435  (분석 LLM)
ollama serve
ollama pull qwen3:32b
```

### 4. config.json 확인/수정 (선택)
첫 실행 시 자동 탐색되지만, 경로를 명시해도 됩니다.

```json
{
  "paths": {
    "eds_v18_engine": "E:/EDS_Apps/eds_v1872",
    "recipes_dir": "./data/recipes",
    "vector_db_dir": "./data/vector_db",
    "reports_output_dir": "./data/reports"
  },
  "llm": {
    "ollama_url": "http://localhost:11435",
    "ollama_model": "qwen3:32b"
  },
  "embedding": {
    "model": "paraphrase-multilingual-MiniLM-L12-v2"
  }
}
```

---

## 🚀 실행

### Windows
```cmd
run.bat
```

또는

```cmd
python -m eds_agent_studio_v2.main
```

---

## 📁 폴더 구조

```
eds_agent_studio_v2/
├── main.py                         # 진입점 (시작 화면)
├── config.json                     # 경로/설정
├── requirements.txt
├── run.bat
├── core/
│   ├── config.py                   # 설정 관리
│   ├── feature_extractor.py        # 스펙트럼 특성 추출
│   ├── embedding_service.py        # sentence-transformers 래퍼
│   ├── recipe_manager.py           # ChromaDB + JSON 레시피 관리
│   └── template_engine.py          # HTML/PPT 렌더링
├── agent/
│   ├── interface.py                # MainWindow 제어 인터페이스
│   ├── llm.py                      # Ollama 클라이언트
│   ├── workflow.py                 # 10 스텝 워크플로우
│   └── command_ui.py               # 하단 Agent 커맨드 창
├── modes/
│   ├── expert_mode.py              # 전문가 모드
│   ├── user_mode.py                # 일반 사용자 모드
│   └── admin_mode.py               # 데이터 관리 모드
└── templates/
    ├── html/                       # standard, minimal, detailed
    └── pptx/                       # standard, minimal (첫 실행시 자동 생성)
```

---

## 🧠 임베딩 모델 교체

데이터 관리 → 설정 탭에서 변경:

| 모델 | 크기 | 속도 | 정확도 |
|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 120 MB | 빠름 | 보통 |
| paraphrase-multilingual-mpnet-base-v2 | 970 MB | 중간 | 좋음 |
| intfloat/multilingual-e5-large | 2.2 GB | 느림 | 매우 좋음 |
| BAAI/bge-m3 | 2.3 GB | 느림 | 최신/최고 |

모델 교체 후에는 **설정 탭 → "벡터 재계산"** 버튼으로 기존 레시피 벡터 재생성.

---

## 🔧 문제 해결

- **"엔진을 찾을 수 없습니다"**
  - `config.json` 의 `paths.eds_v18_engine` 에 eds_v1872 경로 지정
  - 또는 환경변수 `EDS_ENGINE_PATH` 설정

- **"Ollama 연결 실패"**
  - `ollama serve` 가 실행 중인지 확인
  - 방화벽 / 프록시 설정 확인 (NO_PROXY=localhost 필요)

- **"chromadb 설치 실패"**
  - `pip install chromadb --upgrade`
  - Python 3.9+ 필요

- **"sentence-transformers 다운로드 실패"**
  - 회사 방화벽이 huggingface.co 차단 → 사전에 모델 파일을 수동 다운로드해 `~/.cache/huggingface/` 에 배치

---

## 📝 라이선스

Internal use only.
