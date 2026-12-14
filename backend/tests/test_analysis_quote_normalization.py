from copy import deepcopy
import pytest
from app.analysis import service,provider

FIRST='The controller follows the measured contact frame.'
SECOND='The compliant mechanism has 6 degrees of freedom.'
SOURCE=FIRST+' Omitted explanatory text connects these observations. '+SECOND

def payload(quote):
 absent={'status':'not_reported','text':'','evidence':[]}
 output={'sections':{k:deepcopy(absent) for k in service.FIELDS},'conditions':{k:deepcopy(absent) for k in service.CONDITIONS}}
 output['sections']['method']={'status':'supported','text':'机构有6个自由度。','evidence':[{'block_id':'b1','quote':quote}]}
 return output

def test_elided_quote_becomes_ordered_verbatim_pieces_without_changing_raw_model_output():
 raw=payload(FIRST+' ... '+SECOND);before=deepcopy(raw)
 result=service.validate_output(raw,{'blocks':[{'id':'b1','text':SOURCE}]})
 assert raw==before
 assert result['sections']['method']['evidence']==[{'block_id':'b1','quote':FIRST},{'block_id':'b1','quote':SECOND}]

@pytest.mark.parametrize('quote',[SECOND+'... '+FIRST,FIRST+'... A fabricated continuation.',FIRST+'... 6',FIRST+' modified... '+SECOND])
def test_elision_does_not_accept_reordering_invention_tiny_fragments_or_changed_words(quote):
 with pytest.raises(provider.ProviderError):service.validate_output(payload(quote),{'blocks':[{'id':'b1','text':SOURCE}]})

def test_real_source_ellipsis_is_preserved_and_unquoted_numbers_still_reject():
 quote=FIRST+'... '+SECOND
 result=service.validate_output(payload(quote),{'blocks':[{'id':'b1','text':quote}]})
 assert result['sections']['method']['evidence']==[{'block_id':'b1','quote':quote}]
 bad=payload(FIRST+'... '+SECOND);bad['sections']['method']['text']='机构有60个自由度。'
 with pytest.raises(provider.ProviderError):service.validate_output(bad,{'blocks':[{'id':'b1','text':SOURCE}]})

def test_unique_verbatim_quote_can_correct_an_existing_wrong_heading_locator():
 raw=payload(SOURCE)
 material={'blocks':[{'id':'b1','text':'Method heading'},{'id':'b2','text':SOURCE}]}
 result=service.validate_output(raw,material)
 assert result['sections']['method']['evidence']==[{'block_id':'b2','quote':SOURCE}]
 assert raw['sections']['method']['evidence'][0]['block_id']=='b1'

@pytest.mark.parametrize('extra',[{'id':'b3','text':SOURCE},{'id':'b2','text':'Another heading'}])
def test_locator_repair_refuses_ambiguous_or_absent_verbatim_matches(extra):
 material={'blocks':[{'id':'b1','text':'Method heading'},{'id':'b2','text':SOURCE},extra]}
 with pytest.raises(provider.ProviderError):service.validate_output(payload(SOURCE),material)

def test_cross_block_quote_returns_only_actual_source_spans_with_original_locators():
 raw=payload(FIRST+' '+SECOND)
 result=service.validate_output(raw,{'blocks':[{'id':'b1','text':FIRST},{'id':'b2','text':SECOND}]})
 assert result['sections']['method']['evidence']==[{'block_id':'b1','quote':FIRST},{'block_id':'b2','quote':SECOND}]

def test_omitted_source_footnote_is_split_without_filling_or_changing_quote_words():
 raw=payload(FIRST+' '+SECOND)
 result=service.validate_output(raw,{'blocks':[{'id':'b1','text':FIRST+' FOOTNOTE: annotation inserted in extraction. '+SECOND}]})
 quotes=result['sections']['method']['evidence']
 assert quotes==[{'block_id':'b1','quote':FIRST},{'block_id':'b1','quote':SECOND}]
