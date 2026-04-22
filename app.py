import os



import streamlit as st



from komarc_from_isbn import build_komarc

from komarc_from_isbn import fetch_book_info_by_isbn

from komarc_from_isbn import normalize_isbn





def _aladin_ttb_key() -> str | None:

    """환경변수 또는 Streamlit secrets에서 알라딘 TTB 키 조회."""

    key = os.getenv("ALADIN_TTB_KEY", "").strip()

    if key:

        return key

    try:

        if "ALADIN_TTB_KEY" in st.secrets:

            s = str(st.secrets["ALADIN_TTB_KEY"]).strip()

            return s or None

    except (FileNotFoundError, RuntimeError, TypeError):

        pass

    return None





def _nl_seokji_cert_key() -> str | None:

    """국립중앙도서관 ISBN 서지 API cert_key (공공데이터포털 발급)."""

    for env_name in ("NL_SEOKJI_CERT_KEY", "NL_ISBN_CERT_KEY"):

        v = os.getenv(env_name, "").strip()

        if v:

            return v

    try:

        for secret_name in ("NL_SEOKJI_CERT_KEY", "NL_ISBN_CERT_KEY"):

            if secret_name in st.secrets:

                s = str(st.secrets[secret_name]).strip()

                if s:

                    return s

    except (FileNotFoundError, RuntimeError, TypeError):

        pass

    return None





SOURCE_OPTIONS: list[tuple[str, str]] = [

    ("auto", "자동 — Open Library + 국립중앙도서관(인증키 있으면 보강)"),

    ("openlibrary", "Open Library만 (API 키 불필요)"),

    ("nl_seoji", "국립중앙도서관 ISBN 서지만 (공공데이터 인증키 필요)"),

    ("aladin", "알라딘 TTB (TTB 키 필요)"),

]





st.set_page_config(page_title="ISBN -> KORMARC", page_icon="📚", layout="centered")

st.title("ISBN -> KORMARC 자동 생성")

st.caption(

    "기본(자동)은 Open Library로 조회하고, "

    "`NL_SEOKJI_CERT_KEY`가 있으면 [국립중앙도서관 ISBN 서지 API](https://nl.go.kr/NL/contents/N31101030500.do)로 한국 서지를 덮어씁니다. "

    "알라딘은 별도 소스로 선택할 수 있습니다."

)



source_codes = [c for c, _ in SOURCE_OPTIONS]

source_labels = dict(SOURCE_OPTIONS)

source = st.selectbox(

    "서지정보 소스",

    options=source_codes,

    index=0,

    format_func=lambda c: source_labels[c],

    help="한국 미등록 ISBN은 국중 서지 키 또는 알라딘이 유리할 수 있습니다.",

)



isbn_input = st.text_input("ISBN 입력", placeholder="예: 9788998139766")

run = st.button("KORMARC 생성", type="primary")



if source == "aladin" and not _aladin_ttb_key():

    st.warning(

        "알라딘 API를 쓰려면 **환경변수 `ALADIN_TTB_KEY`** 또는 "

        "`.streamlit/secrets.toml`에 `ALADIN_TTB_KEY = \"발급받은_키\"` 를 넣어 주세요. "

        "[알라딘 TTB 신청](https://www.aladin.co.kr/ttb/wblog_2005.aspx)"

    )



if source in ("auto", "nl_seoji") and not _nl_seokji_cert_key():

    if source == "nl_seoji":

        st.warning(

            "국립중앙도서관 API만 쓰려면 **환경변수 `NL_SEOKJI_CERT_KEY`** 또는 "

            "`secrets.toml`에 동일 이름으로 [공공데이터포털](https://www.data.go.kr/)에서 발급받은 인증키를 넣어 주세요. "

            "[ISBN 서지정보 안내](https://nl.go.kr/NL/contents/N31101030500.do)"

        )

    else:

        st.info(

            "선택 사항: 한국 출판물 보강을 위해 `NL_SEOKJI_CERT_KEY`(또는 `NL_ISBN_CERT_KEY`)를 설정하면 "

            "국립중앙도서관 ISBN 서지 API 결과가 Open Library 위에 병합됩니다. "

            "[공공데이터포털 신청](https://www.data.go.kr/data/3078982/openapi.do)"

        )



if run:

    try:

        isbn = normalize_isbn(isbn_input.strip())

        book = fetch_book_info_by_isbn(

            isbn=isbn,

            source=source,

            aladin_ttb_key=_aladin_ttb_key(),

            nl_seokji_cert_key=_nl_seokji_cert_key(),

        )

        komarc_lines = build_komarc(book)

        result_text = "\n".join(komarc_lines)



        st.success("KORMARC 생성 완료")

        st.code(result_text, language="text")

        st.download_button(

            label="결과 다운로드 (.txt)",

            data=result_text,

            file_name=f"komarc_{isbn}.txt",

            mime="text/plain",

        )

    except Exception as exc:  # noqa: BLE001 - 사용자 입력 도구이므로 에러 메시지 직접 노출

        st.error(f"생성 실패: {exc}")


