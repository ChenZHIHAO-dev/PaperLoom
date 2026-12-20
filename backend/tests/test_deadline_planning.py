"""投稿规划的筛选、精度、日历导出和分来源恢复，不调用外网。"""

from datetime import datetime, timezone
import json

from fastapi.testclient import TestClient

from app.deadlines import service
from app.deadlines.calendar import calendar_bytes
from app.main import create_app
from app.settings import Settings

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)


def entry(name, rank='A', field='ai'):
    return {'id':name.lower(), 'name':name, 'full_name':'Full '+name, 'ccf_rank':rank,
            'ccf_field_id':field, 'ccf_field_zh':field, 'ccf_field_en':field, 'kind':'conference'}


def event(day='2027-01-22', **extra):
    return {'type':'full','label_zh':'全文截止','label_en':'Full paper', 'date':day,
            'time':None,'timezone':'AoE','precision':'date','track':'main',
            'source_url':'https://example.com/cfp','source_kind':'official', **extra}


def fixtures(monkeypatch, directory, snapshots):
    monkeypatch.setattr(service, '_load', lambda name, fallback: directory if name == 'directory.json' else snapshots)


def test_ai_systems_includes_supplement_without_claiming_ccf_rank():
    result = service.query_records(now=NOW, profile='ai_systems', rank='all', field='all', status='all', limit=100)
    actual = {item['id'] for item in result['items']}
    assert {'mlsys','isca','hpca','micro','osdi','sosp','acm-sigops-atc','dac','fpga','sigcomm','fast','sc'} <= actual
    mlsys = next(item for item in result['items'] if item['id']=='mlsys')
    assert mlsys['ccf_rank'] is None
    unranked = service.query_records(now=NOW, rank='unranked', field='all', status='all')
    assert [item['id'] for item in unranked['items']] == ['mlsys']
    assert len(service.query_records(now=NOW, rank='A,B', status='all')['items']) > 0


def test_window_filters_before_pagination_without_treating_unknown_as_zero(monkeypatch):
    directory=[entry('ICML'),entry('OSDI',field='se'),entry('MLSys',rank=None),entry('UNKNOWN')]
    snapshots=[{'id':row['id'],'name':row['name'],'year':2027,'events':[event(day)]}
               for row,day in zip(directory[:3],['2027-01-05','2027-04-05','2026-12-01'])]
    fixtures(monkeypatch,directory,snapshots)
    result=service.query_records(now=NOW,rank='all',field='all',status='all',days=30,limit=1)
    assert result['total']==1 and result['items'][0]['id']=='icml'
    assert result['has_more'] is False


def test_deadline_sort_is_opt_in_and_rank_sort_remains_default(monkeypatch):
    directory=[entry('ICML'),entry('SoCC',rank='B',field='ds')]
    snapshots=[{'id':r['id'],'name':r['name'],'year':2027,'events':[event(d)]}
               for r,d in zip(directory,['2027-02-20','2027-01-05'])]
    fixtures(monkeypatch,directory,snapshots)
    assert service.query_records(now=NOW,field='all')['items'][0]['id']=='icml'
    assert service.query_records(now=NOW,field='all',sort='deadline')['items'][0]['id']=='socc'


def test_url_only_placeholder_does_not_claim_official_date_check(monkeypatch):
    fixtures(monkeypatch,[entry('MLSys',rank=None)], [{'id':'mlsys','name':'MLSys','confirmed':False,'events':[], 'website':'https://mlsys.org/'}])
    item=service.records(now=NOW)[0]
    assert item['source_kind']=='unknown' and not item['confirmed']
    assert item['website']=='https://mlsys.org/'


def test_calendar_keeps_precise_utc_and_date_only_separate():
    venue={'id':'mlsys','name':'MLSys','year':2027,'events':[
        event('2026-10-30',time='21:00',timezone='UTC',precision='minute',utc='2026-10-30T21:00:00+00:00'),
        event('2027-02-12',type='reviews',label_en='Reviews released',label_zh='评审发布',timezone=None)]}
    content,count=calendar_bytes(venue,now=NOW)
    text=content.decode().replace('\r\n ','')
    assert count==2
    assert 'DTSTART:20261030T210000Z' in text
    assert 'DTSTART;VALUE=DATE:20270212' in text
    assert 'DTEND;VALUE=DATE:20270213' in text
    assert '全天标记' in text and 'VALARM' not in text
    assert '\n' not in text.replace('\r\n','')


def test_calendar_utf8_fold_and_text_escape_prevent_line_injection():
    venue={'id':'icml','name':'论文'*70+'\r\nBEGIN:VALARM;bad,field','year':2027,
           'events':[event(source_url='https://example.com/\r\nBEGIN:VALARM')]}
    content,count=calendar_bytes(venue,now=NOW)
    assert count==1
    for line in content.split(b'\r\n'):
        assert len(line)<=75
        line.decode('utf-8')
    text=content.decode().replace('\r\n ','')
    assert '\r\nBEGIN:VALARM' not in text
    assert '\\;bad\\,field' in text
    assert '\r\nURL:' not in text


def test_calendar_uid_survives_upcoming_filter():
    venue={'id':'rounds','name':'Rounds','year':2027,'events':[
        event('2026-01-01',status='expired'),event('2027-01-22',status='date_only')]}
    all_events,_=calendar_bytes(venue,now=NOW)
    upcoming,count=calendar_bytes(venue,now=NOW,upcoming_only=True)
    uids=lambda value: [line for line in value.decode().split('\r\n') if line.startswith('UID:')]
    assert count==1 and uids(upcoming)==uids(all_events)[1:]
    changed={**venue,'events':[venue['events'][0],{**venue['events'][1],'date':'2027-01-23'}]}
    assert uids(calendar_bytes(changed,now=NOW)[0])==uids(all_events)


def test_calendar_ignores_invalid_dates_and_does_not_export_unknown_clock_as_utc():
    venue={'id':'icml','year':2027,'events':[event('TBA'),event('2027-02-30'),event(time='17:00',precision='minute',timezone=None)]}
    content,count=calendar_bytes(venue,now=NOW)
    assert count==1 and b'DTSTART;VALUE=DATE:20270122' in content
    assert b'T170000Z' not in content


def test_calendar_meeting_range_is_all_day_and_end_exclusive():
    venue={'id':'mlsys','name':'MLSys','year':2027,'events':[], 'start_date':'2027-06-21','end_date':'2027-06-25'}
    content,count=calendar_bytes(venue,now=NOW)
    assert count==1 and b'DTSTART;VALUE=DATE:20270621' in content
    assert b'DTEND;VALUE=DATE:20270626' in content


def test_calendar_api_and_planning_parameter_validation(tmp_path,monkeypatch):
    fixtures(monkeypatch,[entry('TEST'),entry('EMPTY')],[{'id':'test','name':'TEST','year':2027,'events':[event()]}])
    settings=Settings(database_path=tmp_path/'db',admin_username='test',admin_password='calendar-test-password')
    with TestClient(create_app(settings)) as client:
        response=client.get('/api/v1/deadlines/test/calendar.ics?locale=en')
        assert response.status_code==200 and 'text/calendar' in response.headers['content-type']
        assert response.headers['content-disposition']=='attachment; filename="test-2027.ics"'
        assert 'Full paper' in response.text.replace('\r\n ','')
        assert client.get('/api/v1/deadlines/empty/calendar.ics').status_code==409
        assert client.get('/api/v1/deadlines/missing/calendar.ics').status_code==404
        for query in ['profile=bad','sort=random','days=-1','days=366']:
            assert client.get('/api/v1/deadlines?'+query).status_code==422
        assert client.get('/api/v1/deadlines/test/calendar.ics?locale=bad').status_code==422


def test_official_refresh_keeps_each_venue_on_partial_failure(tmp_path,monkeypatch):
    path=tmp_path/'db'
    old={'id':'mlsys','name':'MLSys','year':2027,'events':[event('2026-10-30')]}
    service._save(path,{'schema_version':1,'official_items':[old], 'provider_status':{'official_mlsys':{'last_success':'2026-12-10T00:00:00+00:00'}}})
    monkeypatch.setattr(service,'fetch_community',lambda:[])
    def fail():raise ValueError('private provider details')
    monkeypatch.setattr(service,'official_fetchers',lambda:{'official_mlsys':fail,'official_iclr':lambda:{'id':'iclr','name':'ICLR','events':[event()]}})
    status=service.refresh(path,NOW)
    cached={item['id']:item for item in service.read_cache(path)['official_items']}
    assert cached['mlsys']==old and cached['iclr']['events']
    assert status['status']=='degraded' and 'private provider details' not in json.dumps(status)
    assert status['provider_status']['official_mlsys']['last_success']=='2026-12-10T00:00:00+00:00'


def test_official_provider_cannot_replace_another_venue(tmp_path,monkeypatch):
    path=tmp_path/'db'
    monkeypatch.setattr(service,'fetch_community',lambda:[])
    monkeypatch.setattr(service,'official_fetchers',lambda:{'official_mlsys':lambda:{'id':'icml','events':[event()]}})
    assert service.refresh(path,NOW)['status']=='degraded'
    assert service.read_cache(path)['official_items']==[]


def community_row(name='HPCA', field='DS', confs=None):
    return {'title':name, 'sub':field, 'confs':confs if confs is not None else [
        {'year':2027,'timezone':'UTC','link':'https://example.com/2027', 'date':'June 1-5, 2027',
         'timeline':[{'deadline':'2027-01-01 23:59:59'}]}]}


def cached_rows(monkeypatch, directory, rows):
    fixtures(monkeypatch,directory,[])
    monkeypatch.setattr(service,'read_cache',lambda path:{'community':rows})
    return service.records('unused.sqlite3',NOW)


def test_unique_acronym_crossfield_fallback_and_exact_match_priority(monkeypatch):
    hpca=entry('HPCA',field='arch')
    rows=cached_rows(monkeypatch,[hpca],[community_row()])
    assert rows[0]['events'] and rows[0]['ccf_field_id']=='arch'
    first=community_row(field='ARCH')
    first['confs'][0]['timeline'][0]['deadline']='2027-02-01'
    rows=cached_rows(monkeypatch,[hpca],[first,community_row(field='DS')])
    assert rows[0]['events'][0]['date']=='2027-02-01'


def test_shared_acronym_never_falls_back_between_conferences_or_journal(monkeypatch):
    directory=[{**entry('FSE',field='se'),'id':'fse-software'}, {**entry('FSE',field='sc'),'id':'fse-crypto'}]
    rows=cached_rows(monkeypatch,directory,[community_row('FSE','DS')])
    assert all(not row['events'] for row in rows)
    rows=cached_rows(monkeypatch,directory,[community_row('FSE','SE')])
    assert rows[0]['events'] and not rows[1]['events']
    directory=[entry('SEC',field='sc'), {**entry('SEC',field='nw'),'id':'sec-journal','kind':'journal'}]
    rows=cached_rows(monkeypatch,directory,[community_row('SEC','DS')])
    assert rows[0]['events'] and not rows[1]['events']
    # 两条社区记录即使都错分领域，也不选择其中任意一条。
    assert not cached_rows(monkeypatch,[entry('HPCA',field='arch')],[community_row(field='DS'),community_row(field='SE')])[0]['events']
    placeholder=community_row(field='SE', confs=[{'year':2027,'timeline':[{'deadline':'TBD'}]}])
    assert not cached_rows(monkeypatch,[entry('HPCA',field='arch')],[community_row(field='DS'),placeholder])[0]['events']


def test_registered_sigops_atc_rename_matches_real_directory_identifier(monkeypatch):
    directory=[{**entry('ACM SIGOPS ATC',field='se'),'id':'acm-sigops-atc'}]
    row=cached_rows(monkeypatch,directory,[community_row('SIGOPS ATC','DS')])[0]
    assert row['id']=='acm-sigops-atc' and row['events']
    assert row['ccf_field_id']=='se' and 'systems' in row['research_tags']


def test_tbd_future_edition_does_not_hide_valid_edition_and_all_rounds(monkeypatch):
    confs=[{'year':2028,'timeline':[{'deadline':'TBD'}]},
           {'year':2027,'timezone':'UTC','date':'June 1-5, 2027','timeline':[
              {'deadline':'2027-01-01','comment':'R1'}, {'deadline':'2027-05-01','comment':'R2'}]}]
    row=cached_rows(monkeypatch,[entry('HPCA')],[community_row(confs=confs,field='AI')])[0]
    assert row['year']==2027 and len(row['events'])==2
    assert {event['track'] for event in row['events']}=={'2027 · R1','2027 · R2'}
    assert row['start_date']=='2027-06-01' and row['end_date']=='2027-06-05'


def test_older_future_submission_keeps_its_own_edition_and_calendar_uid(monkeypatch):
    confs=[{'year':2027,'timezone':'UTC','timeline':[{'deadline':'2027-04-01','comment':'R1'}]},
           {'year':2026,'timezone':'UTC','date':'December 29-31, 2026','timeline':[{'deadline':'2026-12-29','comment':'R1'}]},
           {'year':2025,'timezone':'UTC','timeline':[{'deadline':'2025-01-01'}]}]
    row=cached_rows(monkeypatch,[entry('HPCA')],[community_row(confs=confs,field='AI')])[0]
    assert row['year']==2027 and row['next_deadline']['edition_year']==2026
    assert {e['edition_year'] for e in row['events']}=={2026,2027}
    content,count=calendar_bytes(row,now=NOW,locale='en')
    assert b'HPCA 2026' in content and b'HPCA 2027' in content and count==3
    assert len({v for v in content.split(b'\r\n') if v.startswith(b'UID:')})==3


def test_meeting_range_parser_never_guesses_missing_year_or_complex_dates():
    assert service.parse_meeting_range('June 30-July 2, 2027')=={'start_date':'2027-06-30','end_date':'2027-07-02'}
    assert service.parse_meeting_range('2027-06-01 / 2027-06-05')['end_date']=='2027-06-05'
    for raw in ('June 1-5','December 31-January 2, 2027','February 30-31, 2027',
                'May 9-14 (in-person) and 6-7 (virtual), 2027','TBD'):
        assert service.parse_meeting_range(raw)=={}


def test_known_meeting_with_tbd_submission_is_kept_without_hiding_older_open_round(monkeypatch):
    confs=[{'year':2027,'timezone':'UTC','date':'June 12-17, 2027','place':'Known city','timeline':[{'deadline':'TBD'}]},
           {'year':2026,'timezone':'UTC','timeline':[{'deadline':'2026-12-29','comment':'R2'}]}]
    row=cached_rows(monkeypatch,[entry('HPCA')],[community_row(confs=confs,field='AI')])[0]
    assert row['year']==2027 and row['location']=='Known city' and row['start_date']=='2027-06-12'
    assert row['next_deadline']['edition_year']==2026 and len(row['edition_summaries'])==2
    content,count=calendar_bytes(row,now=NOW)
    assert count==2 and b'DTSTART;VALUE=DATE:20270612' in content
    confs.pop()
    row=cached_rows(monkeypatch,[entry('HPCA')],[community_row(confs=confs,field='AI')])[0]
    assert row['status']=='unknown' and not row['events']
    assert calendar_bytes(row,now=NOW)[1]==1


def test_research_tag_or_filter_ids_empty_and_priority_are_applied_before_paging():
    result=service.query_records(now=NOW,rank='all',field='all',status='all',tags='arch,eda_fpga',limit=100)
    assert {'hpca','micro','dac','fpga'} <= {v['id'] for v in result['items']}
    assert all(set(v['research_tags']).intersection({'arch','eda_fpga'}) for v in result['items'])
    assert service.query_records(now=NOW,rank='all',field='all',status='all',ids='')['total']==0
    result=service.query_records(now=NOW,rank='all',field='all',status='all',ids='mlsys,icml,hpca',priority_ids='mlsys,hpca',limit=1)
    assert result['items'][0]['id']=='hpca' and result['total']==3
    second=service.query_records(now=NOW,rank='all',field='all',status='all',ids='mlsys,icml,hpca',priority_ids='mlsys,hpca',offset=1,limit=1)
    assert second['items'][0]['id']=='mlsys'


def test_pinned_group_preserves_requested_deadline_sort_across_pages(monkeypatch):
    directory=[entry('SC'),entry('ICML'),entry('SOCC'),entry('HPCA')]
    snapshots=[{'id':r['id'],'name':r['name'],'year':2027,'events':[event(day)]}
        for r,day in zip(directory,['2027-03-01','2027-01-01','2026-12-25','2027-02-01'])]
    fixtures(monkeypatch,directory,snapshots)
    pages=[service.query_records(now=NOW,rank='all',field='all',sort='deadline',priority_ids='sc,icml',offset=n,limit=1)
           for n in range(4)]
    assert [p['items'][0]['id'] for p in pages]==['icml','sc','socc','hpca']
    assert all(p['total']==4 for p in pages)


def test_user_requested_research_tag_assignments_are_present():
    requested={
        'arch':'isca micro hpca asplos ics pact',
        'systems':'osdi sosp eurosys acm-sigops-atc socc fast ppopp cgo',
        'ai_infra':'mlsys asplos osdi sosp eurosys sc hpca micro nsdi sigcomm socc',
        'ai':'icml neurips iclr cvpr iccv acl aaai',
        'network':'sigcomm nsdi infocom',
        'eda_fpga':'dac iccad date fpga',
        'hpc_storage':'sc hpdc ipdps cluster icpp fast',
    }
    for tag, venues in requested.items():
        result=service.query_records(now=NOW,rank='all',field='all',status='all',tags=tag,limit=100)
        actual={v['id'] for v in result['items']}
        assert set(venues.split()) <= actual, (tag,set(venues.split())-actual)


def test_existing_abstract_submission_sorts_after_new_submissions(monkeypatch):
    directory=[entry('ICML'),entry('MLSys',rank=None)]
    snapshots=[{'id':'icml','name':'ICML','year':2027,'events':[
        event('2026-12-01',type='abstract'),event('2026-12-21')]},
        {'id':'mlsys','name':'MLSys','year':2027,'events':[event('2027-01-10')]}]
    fixtures(monkeypatch,directory,snapshots)
    result=service.query_records(now=NOW,rank='all',field='all',sort='deadline')
    assert [v['id'] for v in result['items']]==['mlsys','icml']
    assert result['items'][1]['submission_eligibility']=='existing_abstract'
    assert result['items'][1]['next_deadline']['requires_existing_abstract'] is True


def test_new_round_wins_over_nearer_registered_only_round_in_same_venue(monkeypatch):
    directory=[entry('ICML'),entry('MLSys',rank=None)]
    snapshots=[{'id':'icml','name':'ICML','year':2027,'events':[
        event('2026-12-01',type='abstract',track='old-round'),
        event('2026-12-21',track='old-round'),
        event('2027-01-10',track='new-round')]},
        {'id':'mlsys','name':'MLSys','year':2027,'events':[event('2027-01-05')]}]
    fixtures(monkeypatch,directory,snapshots)
    row=next(v for v in service.records(now=NOW) if v['id']=='icml')
    assert row['next_deadline']['date']=='2027-01-10'
    assert row['next_deadline']['track'].endswith('new-round')
    assert row['submission_eligibility']=='new_submission'
    assert len(row['events'])==3
    old_full=next(v for v in row['events'] if v['date']=='2026-12-21')
    assert old_full['requires_existing_abstract'] is True
    result=service.query_records(now=NOW,rank='all',field='all',sort='deadline')
    assert [v['id'] for v in result['items']]==['mlsys','icml']
    # 日期窗使用可首次投稿的下一节点，旧轮次的近日期不伪装为新投稿机会。
    assert service.query_records(now=NOW,rank='all',field='all',days=7)['total']==0


def test_merged_calendar_api_deduplicates_and_never_treats_empty_as_all(tmp_path,monkeypatch):
    directory=[entry('ONE'),entry('TWO'),entry('EMPTY')]
    fixtures(monkeypatch,directory,[{'id':r['id'],'name':r['name'],'year':2027,'events':[event()]} for r in directory[:2]])
    settings=Settings(database_path=tmp_path/'db',admin_username='test',admin_password='calendar-test-password')
    with TestClient(create_app(settings)) as client:
        for query in ('','?ids=','?ids=unknown,empty'):
            assert client.get('/api/v1/deadlines/calendar.ics'+query).status_code==409
        response=client.get('/api/v1/deadlines/calendar.ics?ids=one,two,one,unknown,empty')
        assert response.status_code==200
        assert response.content.count(b'BEGIN:VCALENDAR')==1 and response.content.count(b'END:VCALENDAR')==1
        assert response.content.count(b'BEGIN:VEVENT')==2
        response=client.get('/api/v1/deadlines?rank=all&field=all&status=all&ids=')
        assert response.json()['total']==0
