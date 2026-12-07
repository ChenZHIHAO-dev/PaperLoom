"""Small synthetic CVF/PMLR directories; no network or deployed records."""

from types import SimpleNamespace
from xml.sax.saxutils import escape

import pytest

from app.sources.catalogs import EXTRA_CATALOG_SOURCES, parse_catalog, parse_catalog_page


def cvf_record(number, *, url=None, pdf=None, title=None, doi=""):
    stem = f"Fixture_Robot_Policy_{number}_CVPR_2025_paper"
    url = f"/content/CVPR2025/html/{stem}.html" if url is None else url
    pdf = f"/content/CVPR2025/papers/{stem}.pdf" if pdf is None else pdf
    title = f"Synthetic CVPR robot policy {number}" if title is None else title
    return (
        f'<dt class="ptitle"><br><a href="{url}">{escape(title)}</a></dt>'
        '<dd><form class="authsearch"><input type="hidden" name="query_author" value="Fixture Author A">'
        '<a href="#" onclick="ignored()">Fixture Author A</a>,</form>'
        '<form class="authsearch"><input type="hidden" name="query_author" value="Fixture Author B">'
        '<a href="#">Fixture Author B</a></form></dd>'
        f'<dd>[<a href="{pdf}">pdf</a>]'
        '<a href="/content/CVPR2025/supplemental/Fixture_supplemental.pdf">supp</a>'
        '<div class="link2"><div class="bibref pre-white-space">@InProceedings{Fixture_2025_CVPR,'
        'year = {2025}, month = {June},'
        + (" doi = {" + doi + "}," if doi else "") + "}</div></div></dd>"
    )


def corl_record(number, *, url=None, pdf=None, title=None, doi=""):
    slug = f"fixture{number}25a"
    url = f"https://proceedings.mlr.press/v305/{slug}.html" if url is None else url
    pdf = f"https://raw.githubusercontent.com/mlresearch/v305/main/assets/{slug}/{slug}.pdf" if pdf is None else pdf
    title = f"Synthetic CoRL robot policy {number}" if title is None else title
    return (
        f'<div class="paper"><p class="title">{escape(title)}</p>'
        '<p class="details"><span class="authors">Fixture Author A,&nbsp;Fixture Author B</span>;'
        '<span class="info">Proceedings of The 9th Conference on Robot Learning, PMLR 305:1-10</span></p>'
        f'<p class="links">[<a href="{url}">abs</a>][<a href="{pdf}">Download PDF</a>]'
        + (f'<a href="https://doi.org/{doi}">doi</a>' if doi else "") + "</p></div>"
    )


def directory(source_id, records, *, publication="07 October 2025"):
    if source_id == "cvpr2025":
        return ("<html><body><dl>" + "".join(records) + "</dl></body></html>").encode()
    description = ("Proceedings of The 9th Conference on Robot Learning Held in Seoul, Korea on "
                   "27-30 September 2025 Published as Volume 305 by the Proceedings of Machine "
                   "Learning Research on " + publication + ". Volume Edited by: Fixture Editor")
    return ('<html><head><meta name="description" content="' + description
            + '"></head><body>' + "".join(records) + "</body></html>").encode()


@pytest.mark.parametrize("source_id,record", [("cvpr2025", cvf_record), ("corl2025", corl_record)])
def test_complete_directory_preserves_metadata_beyond_twelve(source_id, record):
    body = directory(source_id, [record(number) for number in range(27)])
    papers = parse_catalog(source_id, body)
    assert len(papers) == 27 and len({paper["id"] for paper in papers}) == 27
    assert len(parse_catalog(source_id, body, max_records=3)) == 3
    assert papers[-1]["title"] == f"Synthetic {'CVPR' if source_id == 'cvpr2025' else 'CoRL'} robot policy 26"
    assert papers[0]["authors"] == ["Fixture Author A", "Fixture Author B"]
    assert papers[0]["author_list_complete"]
    assert papers[0]["publication_type"] == "proceedings-article"
    assert papers[0]["event_year"] == 2025
    assert papers[0]["pdf_url"].endswith(".pdf")
    assert papers[0]["abstract"] == "" and papers[0]["bibliography_only"]
    assert papers[0]["material_status"]["abstract"] == "missing"
    assert papers[0]["material_status"]["pdf"] == "link_only"
    assert "doi" not in papers[0] and papers[0]["reading_scope"] == "metadata_only"


@pytest.mark.parametrize("source_id,record", [("cvpr2025", cvf_record), ("corl2025", corl_record)])
def test_raw_slots_include_duplicates_and_invalid_records_before_paging(source_id, record):
    body = directory(source_id, [record(0), record(0), record(1, title=""), record(2)])
    config = SimpleNamespace(page_size=3)
    first = parse_catalog_page(source_id, body, config, {"offset": 0})
    assert first.total == 4 and first.start_index == 0
    assert first.raw_count == 3 and first.invalid == 2 and len(first.papers) == 1
    assert first.checkpoint == {"coverage": "catalog_snapshot", "complete": False}
    last = parse_catalog_page(source_id, body, config, {"offset": 3})
    assert last.total == 4 and last.start_index == 3
    assert last.raw_count == 1 and last.invalid == 0 and len(last.papers) == 1
    assert last.checkpoint["complete"]
    assert len(parse_catalog(source_id, body)) == 2


def test_cvf_bibtex_publication_precision_and_observed_doi_are_kept():
    paper = parse_catalog("cvpr2025", directory("cvpr2025", [cvf_record(0, doi="10.5555/FIXTURE.2025")]))[0]
    assert paper["published_at"] == "2025-06" and paper["published_precision"] == "month"
    assert paper["year"] == paper["event_year"] == 2025
    assert paper["doi"] == "10.5555/fixture.2025"
    assert paper["proceedings_version"] == "open_access_accepted"
    assert paper["source"] == "CVF Open Access"


def test_pmlr_publication_date_is_separate_from_conference_edition_year():
    # Synthetic date intentionally differs from the actual verified 2025 date.
    body = directory("corl2025", [corl_record(0, doi="10.5555/FIXTURE.CORL")], publication="15 January 2026")
    paper = parse_catalog("corl2025", body)[0]
    assert paper["event_year"] == 2025 and paper["venue"] == "CoRL 2025"
    assert paper["published_at"] == "2026-01-15" and paper["year"] == 2026
    assert paper["published_precision"] == "day" and paper["date_kind"] == "publication"
    assert paper["doi"] == "10.5555/fixture.corl"


@pytest.mark.parametrize("source_id,record", [("cvpr2025", cvf_record), ("corl2025", corl_record)])
def test_missing_publication_date_retains_only_the_labelled_conference_year(source_id, record):
    body = directory(source_id, [record(0)]).replace(b"year = {2025},", b"")
    body = body.replace(b"Published as Volume 305", b"Volume 305")
    paper = parse_catalog(source_id, body)[0]
    assert paper["event_year"] == paper["year"] == 2025
    assert paper["published_at"] == "2025" and paper["published_precision"] == "year"
    assert paper["date_kind"] == "conference_year"


@pytest.mark.parametrize("url", [
    "https://evil.example/content/CVPR2025/html/Fixture_CVPR_2025_paper.html",
    "https://openaccess.thecvf.com.evil.example/content/CVPR2025/html/Fixture_CVPR_2025_paper.html",
    "https://user:secret@openaccess.thecvf.com/content/CVPR2025/html/Fixture_CVPR_2025_paper.html",
    "https://openaccess.thecvf.com:8443/content/CVPR2025/html/Fixture_CVPR_2025_paper.html",
    "http://openaccess.thecvf.com/content/CVPR2025/html/Fixture_CVPR_2025_paper.html",
    "/content/CVPR2024/html/Fixture_CVPR_2024_paper.html",
    "/content/CVPR2025/html/%2e%2e/Fixture_CVPR_2025_paper.html",
    "javascript:alert(1)",
])
def test_cvf_rejects_unregistered_paper_hosts_paths_and_credentials(url):
    with pytest.raises(ValueError, match="validated paper"):
        parse_catalog("cvpr2025", directory("cvpr2025", [cvf_record(0, url=url)]))


@pytest.mark.parametrize("url", [
    "https://proceedings.mlr.press/v267/fixture025a.html",
    "https://evil.example/v305/fixture025a.html",
    "https://user:secret@proceedings.mlr.press/v305/fixture025a.html",
    "https://proceedings.mlr.press:8443/v305/fixture025a.html",
    "https://proceedings.mlr.press/v305/fixture025a.html?redirect=evil",
])
def test_pmlr_rejects_other_volumes_or_unregistered_links(url):
    with pytest.raises(ValueError, match="validated paper"):
        parse_catalog("corl2025", directory("corl2025", [corl_record(0, url=url)]))


@pytest.mark.parametrize("source_id,record,pdf", [
    ("cvpr2025", cvf_record, "https://evil.example/fixture.pdf"),
    ("cvpr2025", cvf_record, "/content/CVPR2025/papers/Other_CVPR_2025_paper.pdf"),
    ("corl2025", corl_record, "https://raw.githubusercontent.com/other/v305/main/assets/fixture025a/fixture025a.pdf"),
    ("corl2025", corl_record, "https://raw.githubusercontent.com/mlresearch/v305/main/assets/other25a/other25a.pdf"),
])
def test_pdf_must_match_the_registered_paper_not_a_supplement_or_another_work(source_id, record, pdf):
    paper = parse_catalog(source_id, directory(source_id, [record(0, pdf=pdf)]))[0]
    assert paper["pdf_url"] == "" and paper["material_status"]["pdf"] == "missing"


@pytest.mark.parametrize("source_id", ["cvpr2025", "corl2025"])
def test_changed_or_truncated_directory_is_an_error_instead_of_empty_success(source_id):
    with pytest.raises(ValueError, match="no paper records"):
        parse_catalog(source_id, b"<html><p>The upstream structure has changed.</p></html>")
    if source_id == "corl2025":
        with pytest.raises(ValueError, match="inside a paper record"):
            parse_catalog(source_id, b'<div class="paper"><p class="title">Truncated fixture</p>')


def test_catalogs_enforce_registered_byte_budgets():
    assert EXTRA_CATALOG_SOURCES["cvpr2025"]["max_bytes"] == 12 * 1024 * 1024
    with pytest.raises(ValueError, match="response-size limit"):
        parse_catalog("cvpr2025", b"x" * (12 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="response-size limit"):
        parse_catalog("corl2025", b"x" * (4 * 1024 * 1024 + 1))
