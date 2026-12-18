"""Predeclared short source keys, bound to one frozen material; never guessed.

Legacy parts have no registry and never accept short keys retroactively. This
adapter changes only identifiers; source text and its real locators stay intact.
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
    if 'visuals' in result:
        from .visuals import public_manifest
        result['visuals'] = public_manifest(result['visuals'])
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
