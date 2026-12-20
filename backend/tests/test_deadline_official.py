"""官方新来源的离线契约：页面变动、时区、精度与失败不生成伪节点。"""
import copy
from datetime import datetime, timezone
from urllib.error import URLError

import pytest

from app.deadlines import official


def mlsys_data():
    labels = [('Paper submissions open', '2026-10-19', '20:00 UTC'),
              ('Paper submission deadline', '2026-10-30', '21:00 UTC'),
              ('Author reviews available', '2027-02-12', None),
              ('Author responses due', '2027-02-16', None),
              ('Author notifications', '2027-03-16', None)]
    rows = [{'label': label, 'on': day, 'note': note, 'group': 'Authors'} for label, day, note in labels]
    rows.append({'label':'Registration opens','on':'2026-12-20','group':'Attendees'})
    rows.append({'label':'Sponsor payment due','on':'2027-05-28','group':'Sponsors'})
    year = {'calendar_year':2027,'timezone':'America/Los_Angeles','start_date':'2027-06-21',
            'end_date':'2027-06-25','venue_name':'Hyatt Regency Bellevue',
            'date_breakdown':[{'label':'Main conference','start_date':'2027-06-22','end_date':'2027-06-24'}]}
    return {'dates':rows}, year


def iclr_pages():
    values = ["Sep 18 '26 (Anywhere on Earth)", "Sep 25 '26 (Anywhere on Earth)",
              "Nov 05 '26", "Nov 05 '26", "Nov 18 '26", "Nov 19 '26", "Dec 16 '26", "Dec 16 '26"]
    rows = ''.join(f'<tr><td></td><td>{node[0]}</td><td>{value}</td></tr>' for node, value in zip(official.ICLR_NODES, values))
    dates = '<h3>ICLR 2027 Meeting Dates</h3><table><tr><td>Main Conference</td><td>April 26 - 28</td></tr><tr><td>Workshops</td><td>April 29 - 30</td></tr>' + rows + '</table>'
    cfp = '''<h1>ICLR 2027 Call for Papers</h1><p>The planned dates are as follows (all times are UTC-12h, aka Anywhere on Earth):</p>
    <p>Abstract deadline Sep 18, 2026 AOE</p><p>Paper deadline Sep 25, 2026 AOE</p>
    <p>Reviews released Nov 05, 2026</p><p>Author-reviewer discussion Nov 05, 2026–Nov 18, 2026</p>
    <p>Reviewer-AC discussion Nov 19, 2026–Dec 16, 2026</p><p>Final decisions: Dec 16, 2026</p>'''
    return dates, cfp


def test_mlsys_exact_notes_and_date_only_nodes_are_separate():
    result = official.parse_mlsys(*mlsys_data(), checked_at='2026-12-20T00:00:00Z')
    events = {event['type']:event for event in result['events']}
    assert len(events) == 5
    assert events['full']['utc'] == '2026-10-30T21:00:00+00:00'
    assert events['full']['time'] == '21:00'
    assert events['full']['timezone'] == 'UTC'
    assert events['notification']['date'] == '2027-03-16'
    assert events['notification']['timezone'] == 'America/Los_Angeles'
    assert events['notification']['time'] is events['notification']['utc'] is None
    assert result['main_start_date'] == '2027-06-22'
    assert result['start_date'] == '2027-06-21'
    assert result['source_checked_at'] == '2026-12-20T00:00:00Z'
    assert all(event['source_kind'] == 'official' for event in result['events'])


def test_mlsys_unknown_timezone_retained_as_unknown_for_date_only():
    dates, year = mlsys_data()
    year['timezone'] = 'Mars/Olympus'
    result = official.parse_mlsys(dates, year)
    assert result['events'][2]['timezone'] is None
    assert result['events'][1]['utc'] == '2026-10-30T21:00:00+00:00'


def test_mlsys_new_author_milestone_is_not_silently_dropped():
    dates, year = mlsys_data()
    dates['dates'].append({'label':'Optional author briefing','on':'2027-01-01','group':'Authors','note':'Time TBA'})
    result = official.parse_mlsys(dates, year)
    assert result['events'][-1]['label_en'] == 'Optional author briefing'
    assert result['events'][-1]['time'] is None
    assert result['events'][-1]['type'] == 'other'


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'wrong_edition', 'invalid_clock', 'invalid_date', 'invalid_meeting'])
def test_mlsys_structural_changes_are_rejected(change):
    dates, year = mlsys_data()
    if change == 'missing': dates['dates'].pop(0)
    elif change == 'duplicate': dates['dates'].append(copy.deepcopy(dates['dates'][0]))
    elif change == 'wrong_edition': year['calendar_year'] = 2026
    elif change == 'invalid_clock': dates['dates'][0]['note'] = '29:00 UTC'
    elif change == 'invalid_date': dates['dates'][1]['on'] = '2026-02-30'
    else: year['date_breakdown'][0]['end_date'] = '2027-07-01'
    with pytest.raises(ValueError): official.parse_mlsys(dates, year)


def test_iclr_eight_author_nodes_crosschecked_without_invented_clock():
    result = official.parse_iclr(*iclr_pages(), checked_at='2026-12-20T00:00:00Z')
    assert len(result['events']) == 8
    assert all(event['time'] is event['utc'] is None and event['precision'] == 'date' for event in result['events'])
    assert all(event['timezone'] == 'AoE (UTC-12:00)' for event in result['events'])
    assert result['events'][-1]['date'] == '2026-12-16'
    assert (result['start_date'], result['end_date']) == ('2027-04-26','2027-04-30')
    # Dates/CFP 本轮输入未确认地点；主页独立存在的州名不应硬编码进此适配器。
    assert result['location'] is None


@pytest.mark.parametrize('change', ['conflict', 'missing', 'duplicate', 'unknown_zone', 'wrong_edition', 'missing_meeting'])
def test_iclr_changed_official_pages_preserve_failure(change):
    dates, cfp = iclr_pages()
    if change == 'conflict': cfp = cfp.replace('Final decisions: Dec 16', 'Final decisions: Dec 17')
    elif change == 'missing': dates = dates.replace('Reviews Released', 'Removed')
    elif change == 'duplicate': dates += "<table><tr><td>Paper Deadline</td><td>Sep 25 '26</td></tr></table>"
    elif change == 'unknown_zone': cfp = cfp.replace('all times are UTC-12h', 'timezone to be announced')
    elif change == 'wrong_edition': cfp = cfp.replace('ICLR 2027', 'ICLR 2028')
    else: dates = dates.replace('Main Conference', 'Unannounced')
    with pytest.raises(ValueError): official.parse_iclr(dates, cfp)


def test_fetch_failure_propagates_without_partial_official_result(monkeypatch):
    calls = []
    def download(url):
        calls.append(url)
        if url == official.MLSYS_DATES: return mlsys_data()[0]
        raise URLError('offline source')
    monkeypatch.setattr(official, '_download', download)
    with pytest.raises(URLError): official.fetch_mlsys()
    assert calls == [official.MLSYS_DATES, official.MLSYS_YEAR]


def test_network_guard_rejects_unregistered_url_and_redirect():
    with pytest.raises(ValueError, match='Unregistered'): official._download('https://example.com')
    with pytest.raises(ValueError, match='redirected'):
        official._NoRedirect().redirect_request(None,None,302,'Moved',{},'https://example.com')
