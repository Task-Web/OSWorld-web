"""Display-only labels for a fictional county football office."""
import re

if __package__:
    from .server_contract import IDS
else:
    from server_contract import IDS

LEAGUES = (
    'Alderwick', 'Ashcombe', 'Beacon Vale', 'Brambleford', 'Brackenmere',
    'Cedarbridge', 'Eastborough', 'Fairwater', 'Hawthorn Vale', 'Kingsmead',
    'Marshfield', 'Northmere', 'Oakbridge', 'Ridgewell', 'Westhaven',
)
DIVISIONS = ('Premier Division', 'First Division', 'Second Division')


def slug(label):
    return label.lower().replace(' ', '-')


def entry(index):
    league = LEAGUES[index // 3] + ' League'
    division = DIVISIONS[index % 3]
    return {'league': league, 'division': division, 'name': f'{league} · {division}',
            'slug': slug(f'{league} {division}')}


# Stable permutation: display order does not expose competition release waves.
CALENDARS = {key: entry((17 * i + 11) % 45) for i, key in enumerate(IDS)}
BY_SLUG = {v['slug']: key for key, v in CALENDARS.items()}
assert len(BY_SLUG) == len(IDS)


def display_error(message):
    if 'official instance name' in message:
        return 'Use the schedule identifier from the supplied XML.'
    return re.sub(r'\b(?:Early|Middle|Late)[ _](?:1[0-5]|[1-9])\b',
                  lambda m: CALENDARS[m.group().replace(' ', '_')]['name'], message)
