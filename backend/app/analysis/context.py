"""Deterministic source navigation, never semantic verification or new evidence.

Indexes contain source identifiers and existing labels, not another body copy.
Repair hints locate literal quantity candidates for one consolidated correction.
"""
from copy import deepcopy

from . import evidence


VERSION = 'source-navigation-v1'


def prepare(material):
    units = material.get('source_units')
    if not isinstance(units, list) or not units:
        return material
    # The caller freezes/validates source offsets. Do not infer absent headings.
    if any(not isinstance(unit, dict) or not isinstance(unit.get('id'), str)
           or not isinstance(unit.get('text'), str) for unit in units):
        raise evidence.EvidenceError('invalid_source_unit')
    if len({unit['id'] for unit in units}) != len(units):
        raise evidence.EvidenceError('invalid_source_unit')
    result = {key: deepcopy(value) for key, value in material.items()
              if key not in {'source_outline', 'repair_hints', 'source_navigation_version'}}
    outline = []
    for unit in units:
        label = unit.get('label', '')
        if not outline or outline[-1]['label'] != label:
            outline.append({'label': label, 'first_source_id': unit['id'], 'last_source_id': unit['id']})
        else:
            outline[-1]['last_source_id'] = unit['id']
    result.update(source_navigation_version=VERSION, source_outline=outline)
    if not material.get('repair_targets'):
        return result
    quantity_sources = {}
    positions = {unit['id']: index for index, unit in enumerate(units)}
    for unit in units:
        for fact in set(evidence.numerical_facts(unit['text'])):
            quantity_sources.setdefault(fact, []).append(unit['id'])
    hints = []
    for target in material['repair_targets']:
        claim = target.get('claim') or {}
        selected = [value for value in claim.get('source_ids', []) if value in positions]
        facts = set()
        for language in ('zh', 'en'):
            text = claim.get('text_' + language)
            if isinstance(text, str):
                facts.update(evidence.numerical_facts(text))
        quantities = []
        for fact in sorted(facts, key=lambda item: (item[0], item[1], item[2])):
            candidates = quantity_sources.get(fact, [])
            quantities.append({'value': str(fact[0]), 'unit': fact[1], 'operator': fact[2],
                               'candidate_source_ids': candidates[:8], 'candidate_count': len(candidates)})
        neighbors = []
        for source_id in selected:
            index = positions[source_id]
            for neighbor in (index - 1, index + 1):
                if 0 <= neighbor < len(units):
                    unit = units[neighbor]
                    if (unit.get('block_id') == units[index].get('block_id')
                            and unit['id'] not in selected and unit['id'] not in neighbors):
                        neighbors.append(unit['id'])
        hints.append({**{key: target[key] for key in ('group', 'field', 'claim_index')},
                      'existing_valid_source_ids': selected, 'same_block_neighbor_ids': neighbors,
                      'quantities': quantities})
    result['repair_hints'] = {'meaning': 'Literal navigation candidates only; not semantic evidence or approved replacements.',
                              'targets': hints}
    return result
