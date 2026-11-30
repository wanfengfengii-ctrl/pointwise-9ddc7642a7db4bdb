import json


def get_closed_handover(db, request):
    row = db.execute('SELECT snapshot FROM handovers WHERE request = ?', (request,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])
