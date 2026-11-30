import json


def get_impression(db, request):
    row = db.execute('SELECT snapshot FROM impressions WHERE request = ?', (request,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def find_completed_impression_for_sheet(db, sheet):
    row = db.execute('SELECT snapshot FROM impressions WHERE sheet = ?', (sheet,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])
