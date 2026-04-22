# ISBN -> KORMARC 자동 생성기

ISBN을 입력하면 서지 API(Open Library/알라딘 TTB)를 조회해서 KORMARC 주요 필드를 자동 생성하는 도구입니다.

## 실행 방법

### 1) CLI 실행

```bash
python komarc_from_isbn.py 9788998139766
```

또는 인자 없이 실행 후 ISBN을 직접 입력:

```bash
python komarc_from_isbn.py
```

알라딘 API 사용:

```bash
set ALADIN_TTB_KEY=여기에_TTB_KEY
python komarc_from_isbn.py 9788998139766 --source aladin
```

기본값은 `--source openlibrary` 입니다.

### 2) Streamlit 웹 실행

먼저 설치:

```bash
pip install -r requirements.txt
```

실행:

```bash
streamlit run app.py
```

알라딘 API를 쓸 때:

```bash
set ALADIN_TTB_KEY=여기에_TTB_KEY
streamlit run app.py
```

## 생성되는 필드

- `020` ISBN
- `100` 대표 저자(첫 번째 저자, 본표목)
- `245` 서명·부제·책임표시(`$c`, ISBD `/` 포함)
- `260` 발행사항
- `300` 형태사항(페이지 수가 있을 때)
- `650` 주제명(최대 5개)
- `700` 부저자·번역자(부출표목, `$e`로 역할 표시 가능)

## 참고

- Open Library는 API 키 없이 사용 가능하고, 알라딘 TTB는 API 키(`ALADIN_TTB_KEY`)가 필요합니다.
- 실제 도서관 실무용 KORMARC 규칙(지시기호, 서브필드 상세 규칙, 고정필드 등)에 맞추려면 기관별 규칙에 따라 후처리를 추가하세요.
- 필요하면 다음 단계로 `.mrc`(MARC 바이너리) 출력 기능도 확장할 수 있습니다.
