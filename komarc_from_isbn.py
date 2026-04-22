import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from argparse import ArgumentParser
from dataclasses import dataclass


OPENLIBRARY_API = "https://openlibrary.org/api/books"
ALADIN_API = "http://www.aladin.co.kr/ttb/api/ItemLookUp.aspx"
NL_SEOKJI_API = "https://www.nl.go.kr/seoji/SearchApi.do"
NL_SEOKJI_API_ALT = "https://seoji.nl.go.kr/landingPage/SearchApi.do"


@dataclass
class BookInfo:
    isbn: str
    title: str = ""
    subtitle: str = ""
    authors: list[str] | None = None
    publish_places: list[str] | None = None
    publishers: list[str] | None = None
    publish_date: str = ""
    number_of_pages: int | None = None
    subjects: list[str] | None = None
    translators: list[str] | None = None
    illustrators: list[str] | None = None
    designers: list[str] | None = None


def normalize_isbn(raw: str) -> str:
    cleaned = re.sub(r"[^0-9Xx]", "", raw).upper()
    if len(cleaned) not in (10, 13):
        raise ValueError("ISBN 길이는 10자리 또는 13자리여야 합니다.")
    return cleaned


def _parse_korean_contributors(author_raw: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """저자 문자열을 역할별로 분리 (알라딘·국립중앙도서관 등 '이름 (역할)' 나열 형식)."""
    authors: list[str] = []
    translators: list[str] = []
    illustrators: list[str] = []
    designers: list[str] = []
    if not author_raw.strip():
        return authors, translators, illustrators, designers

    segments = [seg.strip() for seg in author_raw.split(",") if seg.strip()]
    for segment in segments:
        matched = re.match(r"^(.*?)\s*\((.*?)\)\s*$", segment)
        if matched:
            name = matched.group(1).strip()
            role = matched.group(2).strip()
        else:
            name = segment
            role = ""

        if not name:
            continue

        if re.search(r"번역|옮긴이|역자", role):
            translators.append(name)
        elif re.search(r"그림|그린이|삽화|일러스트", role):
            illustrators.append(name)
        elif re.search(r"디자인|디자이너", role):
            designers.append(name)
        else:
            authors.append(name)

    if not authors and not translators and not illustrators and not designers:
        authors = [name.strip() for name in re.split(r",|;|\\|&| and ", author_raw) if name.strip()]

    return authors, translators, illustrators, designers


def fetch_book_info_openlibrary(isbn: str) -> BookInfo:
    bib_key = f"ISBN:{isbn}"
    query = urllib.parse.urlencode(
        {
            "bibkeys": bib_key,
            "jscmd": "data",
            "format": "json",
        }
    )
    url = f"{OPENLIBRARY_API}?{query}"

    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ConnectionError(f"서지정보 조회 실패: {exc}") from exc

    if bib_key not in payload:
        raise LookupError("해당 ISBN에 대한 데이터를 찾지 못했습니다.")

    raw = payload[bib_key]

    authors = [a.get("name", "").strip() for a in raw.get("authors", []) if a.get("name")]
    places = [p.get("name", "").strip() for p in raw.get("publish_places", []) if p.get("name")]
    publishers = [p.get("name", "").strip() for p in raw.get("publishers", []) if p.get("name")]
    subjects = [s.get("name", "").strip() for s in raw.get("subjects", []) if s.get("name")]

    return BookInfo(
        isbn=isbn,
        title=(raw.get("title") or "").strip(),
        subtitle=(raw.get("subtitle") or "").strip(),
        authors=authors or None,
        publish_places=places or None,
        publishers=publishers or None,
        publish_date=(raw.get("publish_date") or "").strip(),
        number_of_pages=raw.get("number_of_pages"),
        subjects=subjects or None,
    )


def fetch_book_info_aladin(isbn: str, ttb_key: str) -> BookInfo:
    query = urllib.parse.urlencode(
        {
            "ttbkey": ttb_key,
            "itemIdType": "ISBN13" if len(isbn) == 13 else "ISBN",
            "ItemId": isbn,
            "output": "js",
            "Version": "20131101",
            "OptResult": "ebookList,usedList,reviewList",
        }
    )
    url = f"{ALADIN_API}?{query}"

    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ConnectionError(f"알라딘 조회 실패: {exc}") from exc

    items = payload.get("item") or []
    if not items:
        raise LookupError("알라딘에서 해당 ISBN 데이터를 찾지 못했습니다.")

    raw = items[0]

    author_raw = (raw.get("author") or "").strip()
    authors, translators, illustrators, designers = _parse_korean_contributors(author_raw)

    title = (raw.get("title") or "").strip()
    subtitle = ""
    if " : " in title:
        parts = title.split(" : ", 1)
        title = parts[0].strip()
        subtitle = parts[1].strip()

    publisher = (raw.get("publisher") or "").strip()
    pubdate = (raw.get("pubDate") or "").strip()
    if len(pubdate) == 8 and pubdate.isdigit():
        pubdate = f"{pubdate[0:4]}-{pubdate[4:6]}-{pubdate[6:8]}"

    category = (raw.get("categoryName") or "").strip()

    return BookInfo(
        isbn=isbn,
        title=title,
        subtitle=subtitle,
        authors=authors or None,
        publish_places=None,
        publishers=[publisher] if publisher else None,
        publish_date=pubdate,
        number_of_pages=None,
        subjects=[category] if category else None,
        translators=translators or None,
        illustrators=illustrators or None,
        designers=designers or None,
    )


def _nl_seoji_extract_first_record(payload: dict) -> dict | None:
    """국립중앙도서관 ISBN 서지 API JSON에서 첫 레코드만 추출."""
    result = str(payload.get("RESULT", "")).upper()
    if result == "ERROR":
        raise LookupError(payload.get("ERR_MESSAGE", "국립중앙도서관 API 오류"))

    if "response" in payload:
        body = payload.get("response", {}).get("body", {})
        items = body.get("items")
        if isinstance(items, list):
            return items[0] if items and isinstance(items[0], dict) else None
        if isinstance(items, dict):
            item = items.get("item")
            if isinstance(item, list):
                return item[0] if item else None
            if isinstance(item, dict):
                return item
        return None

    for key in ("docs", "doc", "data"):
        block = payload.get(key)
        if isinstance(block, list) and block:
            first = block[0]
            return first if isinstance(first, dict) else None
        if isinstance(block, dict) and (block.get("TITLE") or block.get("EA_ISBN")):
            return block

    if payload.get("TITLE") or payload.get("EA_ISBN"):
        return payload

    if int(str(payload.get("TOTAL_COUNT", "0") or "0").strip() or "0") == 0:
        return None

    return None


def _nl_seoji_request(isbn: str, cert_key: str, base_url: str) -> dict:
    query = urllib.parse.urlencode(
        {
            "cert_key": cert_key,
            "result_style": "json",
            "page_no": 1,
            "page_size": 10,
            "isbn": isbn,
        }
    )
    url = f"{base_url}?{query}"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ConnectionError(f"국립중앙도서관 서지 API 조회 실패: {exc}") from exc


def _bookinfo_from_nl_raw(raw: dict, isbn: str) -> BookInfo:
    title_full = (raw.get("TITLE") or "").strip()
    title = title_full
    subtitle = ""
    if " : " in title_full:
        parts = title_full.split(" : ", 1)
        title = parts[0].strip()
        subtitle = parts[1].strip()

    author_raw = (raw.get("AUTHOR") or "").strip()
    authors, translators, illustrators, designers = _parse_korean_contributors(author_raw)

    publisher = (raw.get("PUBLISHER") or "").strip()
    pub_raw = (raw.get("PUBLISH_PREDATE") or "").strip()
    pub_date = pub_raw
    if len(pub_raw) == 8 and pub_raw.isdigit():
        pub_date = f"{pub_raw[0:4]}-{pub_raw[4:6]}-{pub_raw[6:8]}"

    pages: int | None = None
    page_raw = str(raw.get("PAGE") or "").strip()
    if page_raw.isdigit():
        pages = int(page_raw)

    subject_raw = (raw.get("SUBJECT") or "").strip()
    subjects = [subject_raw] if subject_raw else None

    ea = (raw.get("EA_ISBN") or "").strip()
    out_isbn = re.sub(r"[^0-9Xx]", "", ea).upper() or isbn

    return BookInfo(
        isbn=out_isbn,
        title=title,
        subtitle=subtitle,
        authors=authors or None,
        publish_places=None,
        publishers=[publisher] if publisher else None,
        publish_date=pub_date,
        number_of_pages=pages,
        subjects=subjects,
        translators=translators or None,
        illustrators=illustrators or None,
        designers=designers or None,
    )


def fetch_book_info_nl_seoji(isbn: str, cert_key: str) -> BookInfo:
    """국립중앙도서관 ISBN 서지정보 OpenAPI (공공데이터포털에서 발급한 cert_key 필요)."""
    last_lookup: LookupError | None = None
    last_conn: ConnectionError | None = None
    for base in (NL_SEOKJI_API, NL_SEOKJI_API_ALT):
        try:
            payload = _nl_seoji_request(isbn, cert_key, base)
            raw = _nl_seoji_extract_first_record(payload)
            if raw:
                return _bookinfo_from_nl_raw(raw, isbn)
            last_lookup = LookupError("국립중앙도서관에서 해당 ISBN 서지를 찾지 못했습니다.")
        except LookupError as exc:
            last_lookup = exc
        except ConnectionError as exc:
            last_conn = exc
    if last_lookup:
        raise last_lookup
    if last_conn:
        raise last_conn
    raise LookupError("국립중앙도서관에서 해당 ISBN 서지를 찾지 못했습니다.")


def _merge_book_info(isbn: str, *layers: BookInfo | None) -> BookInfo:
    """앞선 레이어에 뒤 레이어가 덮어쓰기 (값이 있는 필드만)."""
    out = BookInfo(isbn=isbn)
    for layer in layers:
        if layer is None:
            continue
        for field in (
            "isbn",
            "title",
            "subtitle",
            "authors",
            "publish_places",
            "publishers",
            "publish_date",
            "number_of_pages",
            "subjects",
            "translators",
            "illustrators",
            "designers",
        ):
            val = getattr(layer, field)
            if val is None:
                continue
            if isinstance(val, str) and not val.strip():
                continue
            if isinstance(val, list) and len(val) == 0:
                continue
            setattr(out, field, val)
    return out


def _book_has_bibliographic_data(book: BookInfo) -> bool:
    return bool(
        (book.title and book.title != "[표제없음]")
        or book.authors
        or book.publishers
        or book.publish_date
    )


def fetch_book_info_auto(isbn: str, nl_cert_key: str | None) -> BookInfo:
    """Open Library(키 불필요) 우선 + 국립중앙도서관 서지(선택 인증키)로 보강."""
    ol: BookInfo | None = None
    try:
        ol = fetch_book_info_openlibrary(isbn)
    except (LookupError, ConnectionError):
        ol = None

    nl: BookInfo | None = None
    if nl_cert_key:
        try:
            nl = fetch_book_info_nl_seoji(isbn, nl_cert_key)
        except (LookupError, ConnectionError):
            nl = None

    merged = _merge_book_info(isbn, ol, nl)
    if not _book_has_bibliographic_data(merged):
        raise LookupError(
            "모든 소스에서 서지를 찾지 못했습니다. "
            "Open Library에 없는 한국 도서는 공공데이터포털에서 발급한 "
            "NL_SEOKJI_CERT_KEY(국립중앙도서관 ISBN 서지 API)를 설정해 보세요."
        )
    return merged


def fetch_book_info_by_isbn(
    isbn: str,
    source: str,
    aladin_ttb_key: str | None = None,
    nl_seokji_cert_key: str | None = None,
) -> BookInfo:
    if source == "openlibrary":
        return fetch_book_info_openlibrary(isbn)
    if source == "aladin":
        if not aladin_ttb_key:
            raise ValueError(
                "알라딘 API 사용 시 TTB 키가 필요합니다. "
                "터미널에서는 환경변수 ALADIN_TTB_KEY, Streamlit에서는 secrets.toml을 설정하세요."
            )
        return fetch_book_info_aladin(isbn, aladin_ttb_key)
    if source == "nl_seoji":
        if not nl_seokji_cert_key:
            raise ValueError(
                "국립중앙도서관 ISBN 서지 API 사용 시 인증키가 필요합니다. "
                "환경변수 NL_SEOKJI_CERT_KEY(또는 NL_ISBN_CERT_KEY)에 공공데이터포털에서 발급받은 cert_key를 넣으세요."
            )
        return fetch_book_info_nl_seoji(isbn, nl_seokji_cert_key)
    if source == "auto":
        return fetch_book_info_auto(isbn, nl_seokji_cert_key)
    raise ValueError(f"지원하지 않는 source: {source}")


def _escape_marc_subfield_data(value: str) -> str:
    """서브필드 구분자($)가 데이터에 들어가면 이스케이프."""
    return value.replace("$", "$$")


def _build_245_responsibility(book: BookInfo) -> str:
    """245 책임표시: 첫 저자 /$d, 둘째 저자부터 ,$e, 번역·그림·디자인 등 ;$e."""
    chunks: list[str] = []
    authors = book.authors or []

    if authors:
        chunks.append(f"/$d{_escape_marc_subfield_data(authors[0])}")
        for name in authors[1:]:
            chunks.append(f",$e{_escape_marc_subfield_data(name)}")

    for name in book.translators or []:
        chunks.append(f";$e{_escape_marc_subfield_data(name)}")

    for name in book.illustrators or []:
        chunks.append(f";$e{_escape_marc_subfield_data(name)}")

    for name in book.designers or []:
        chunks.append(f";$e{_escape_marc_subfield_data(name)}")

    return "".join(chunks)


def build_komarc(book: BookInfo) -> list[str]:
    """KORMARC/KOMARC에 흔히 쓰이는 태그 순서로 텍스트 라인 생성 (기관 규칙에 맞게 후처리 필요)."""
    lines: list[str] = []

    # 020: ISBN
    lines.append(f"020  ##$a{_escape_marc_subfield_data(book.isbn)}")

    # 100: 대표 저자(첫 번째 저자) — 개인명 저작의 일반적인 본표목
    if book.authors:
        main = _escape_marc_subfield_data(book.authors[0])
        lines.append(f"100  1#$a{main}")

    # 245: 지시기호 00 — 서명 $a, 첫 저자 /$d, 공저 ,$e, 번역·그림·디자인 ;$e
    title_main = _escape_marc_subfield_data(book.title or "[표제없음]")
    if book.subtitle:
        sub = _escape_marc_subfield_data(book.subtitle)
        base_245 = f"245  00$a{title_main} :$b{sub}"
    else:
        base_245 = f"245  00$a{title_main}"

    resp = _build_245_responsibility(book)
    if resp:
        base_245 = f"{base_245}{resp}"

    lines.append(base_245)

    # 260: 발행사항 (일부 시스템은 264 사용 — 필요 시 기관 규칙에 맞게 변경)
    place = book.publish_places[0] if book.publish_places else "[발행지불명]"
    publisher = book.publishers[0] if book.publishers else "[발행자불명]"
    year = book.publish_date or "[발행년불명]"
    lines.append(
        "260  ##$a"
        f"{_escape_marc_subfield_data(place)} :$b{_escape_marc_subfield_data(publisher)},$c{_escape_marc_subfield_data(year)}"
    )

    # 300: 형태사항
    if book.number_of_pages:
        lines.append(f"300  ##$a{book.number_of_pages} p.")

    # 650: 주제명
    if book.subjects:
        for subject in book.subjects[:5]:
            lines.append(f"650  #0$a{_escape_marc_subfield_data(subject)}")

    # 700: 부저자·번역자 등 부출표목 (첫 저자는 100에 있으므로 제외)
    seen: set[str] = set()
    if book.authors:
        seen.add(book.authors[0])
    for author in (book.authors or [])[1:]:
        if author and author not in seen:
            lines.append(f"700  1#$a{_escape_marc_subfield_data(author)}")
            seen.add(author)
    for translator in book.translators or []:
        if translator and translator not in seen:
            lines.append(f"700  1#$a{_escape_marc_subfield_data(translator)},$e번역")
            seen.add(translator)
    for illustrator in book.illustrators or []:
        if illustrator and illustrator not in seen:
            lines.append(f"700  1#$a{_escape_marc_subfield_data(illustrator)},$e그림")
            seen.add(illustrator)
    for designer in book.designers or []:
        if designer and designer not in seen:
            lines.append(f"700  1#$a{_escape_marc_subfield_data(designer)},$e디자인")
            seen.add(designer)

    return lines


def main() -> None:
    parser = ArgumentParser(description="ISBN으로 KORMARC(KOMARC) 필드 자동 생성")
    parser.add_argument("isbn", nargs="?", help="ISBN-10 또는 ISBN-13")
    parser.add_argument(
        "--source",
        choices=["auto", "openlibrary", "aladin", "nl_seoji"],
        default="auto",
        help="auto=Open Library + 국립중앙도서관(선택 인증키), aladin=알라딘 TTB",
    )
    args = parser.parse_args()

    raw_isbn = args.isbn if args.isbn else input("ISBN을 입력하세요: ").strip()

    try:
        isbn = normalize_isbn(raw_isbn)
        nl_raw = os.getenv("NL_SEOKJI_CERT_KEY") or os.getenv("NL_ISBN_CERT_KEY") or ""
        book = fetch_book_info_by_isbn(
            isbn=isbn,
            source=args.source,
            aladin_ttb_key=os.getenv("ALADIN_TTB_KEY"),
            nl_seokji_cert_key=nl_raw.strip() or None,
        )
        komarc = build_komarc(book)
    except Exception as exc:  # noqa: BLE001 - CLI 도구이므로 예외 메시지 단순 출력
        print(f"[오류] {exc}")
        sys.exit(1)

    print("\n[KORMARC/KOMARC 자동 생성 결과]")
    for line in komarc:
        print(line)


if __name__ == "__main__":
    main()
