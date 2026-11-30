"""甲台原膜状态：受理即暂扣，核实实转后永久禁交，核实未用交回后恢复。"""
from workshop_protocol import Problem


HELD = 'held'
CONSUMED = 'consumed'
AVAILABLE = 'available'


def initialize_film_states(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS film_states (
            film TEXT PRIMARY KEY NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('held', 'consumed', 'available')),
            transfer TEXT
        )
    ''')


def get_film_state(db, film):
    row = db.execute('SELECT status, transfer FROM film_states WHERE film = ?',
                     (film,)).fetchone()
    return None if row is None else {'status': row['status'], 'transfer': row['transfer']}


def set_film_state(db, film, status, transfer=None):
    db.execute('''
        INSERT INTO film_states (film, status, transfer) VALUES (?, ?, ?)
        ON CONFLICT(film) DO UPDATE SET status = excluded.status, transfer = excluded.transfer
    ''', (film, status, transfer))


def require_film_available_for_transfer(db, film):
    state = get_film_state(db, film)
    if state is not None and state['status'] in (HELD, CONSUMED):
        raise Problem('film_withheld', 409)
