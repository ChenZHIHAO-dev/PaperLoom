"""Predeclared short source keys, bound to one frozen material; never guessed.

Legacy parts have no registry and never accept short keys retroactively. This
adapter changes only identifiers; narrative, facts and source text stay intact.
"""
from copy import deepcopy

from . import evidence

FORM = 'block-alias-v1'


def _registry(part):
    units = evidence._units(part)
    expected, primary = {}, {}
    for number, block in enumerate(part['blocks'], 1):
        ids = [unit['id'] for unit in units.values() if unit['block_id'] == block['id']]
        for index, source_id in enumerate(ids, 1):
            alias = f's-{number}.{index}'
            expected[alias] = [source_id]
            primary[source_id] = alias
        if 1 <= len(ids) <= 8:
            expected[f's-{number}'] = ids
    return units, expected, primary


def prepare_part(part):
    result = deepcopy(part)
    _, aliases, _ = _registry(result)
    result.update(reference_form=FORM, source_reference_registry=aliases)
    return result


def _registered(part):
    if part.get('reference_form') != FORM:
        if 'source_reference_registry' in part or 'reference_form' in part:
            raise evidence.EvidenceError('invalid_source_unit')
        return None
    units, aliases, primary = _registry(part)
    if part.get('source_reference_registry') != aliases:
        raise evidence.EvidenceError('invalid_source_unit')
    return units, aliases, primary


def model_material(part):
    result = evidence.request_material(part)
    registered = _registered(part)
    if registered is None:
        return result
    units, aliases, primary = registered
    result.pop('source_reference_registry', None)
    result['source_units'] = [
        {'id': primary[unit['id']], 'text': unit['text'],
         **{key: unit[key] for key in ('label', 'url', 'page') if key in unit}}
        for unit in units.values()]
    result['source_aliases'] = [{'id': alias, 'source_ids': [primary[value] for value in values]}
                                for alias, values in aliases.items() if '.' not in alias]
    return result


def normalize(content, part, *, allow_unknown=False):
    registered = _registered(part)
    if registered is None:
        return deepcopy(content)
    units, aliases, _ = registered
    result = deepcopy(content)

    def strict_refs(values, group=None, field=None, index=None):
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise evidence.EvidenceError('invalid_claim_schema', group=group, field=field, claim_index=index)
        selected = set()
        for value in values:
            if value in units:
                selected.add(value)
            elif value in aliases:
                selected.update(aliases[value])
            else:
                raise evidence.EvidenceError('unknown_source_id', group=group, field=field, claim_index=index)
        # 重复声明只是同一来源；按冻结顺序去重，绝不截断或猜测未知ID。
        if len(selected) > evidence.MAX_CITATIONS:
            raise evidence.EvidenceError('invalid_claim_schema', group=group, field=field, claim_index=index)
        return [value for value in units if value in selected]

    def refs(values, group=None, field=None, index=None):
        try:
            return strict_refs(values, group, field, index)
        except evidence.EvidenceError:
            if not allow_unknown:
                raise
            # Preserve a bad reference for diagnostics, rather than hiding later claims.
            # Finalization always uses the strict default and can never accept this path.
            return deepcopy(values)

    analysis = result.get('analysis') if isinstance(result, dict) and 'analysis' in result else result
    if isinstance(analysis, dict):
        for group, fields in evidence.FIELDS.items():
            if not isinstance(analysis.get(group), dict):
                continue
            for field in fields:
                item = analysis[group].get(field)
                if not isinstance(item, dict) or not isinstance(item.get('claims'), list):
                    continue
                for index, claim in enumerate(item['claims']):
                    if not isinstance(claim, dict):
                        continue
                    if 'source_ids' in claim:
                        claim['source_ids'] = refs(claim['source_ids'], group, field, index)
                    if isinstance(claim.get('facts'), list):
                        for fact in claim['facts']:
                            if isinstance(fact, dict) and 'source_ids' in fact:
                                fact['source_ids'] = refs(fact['source_ids'], group, field, index)
    report = result.get('review') if isinstance(result, dict) else None
    if isinstance(report, dict):
        for name in ('checks', 'issues'):
            if isinstance(report.get(name), list):
                for item in report[name]:
                    if isinstance(item, dict) and 'source_ids' in item:
                        item['source_ids'] = refs(item['source_ids'], item.get('group'), item.get('field'), item.get('claim_index'))
    return result
