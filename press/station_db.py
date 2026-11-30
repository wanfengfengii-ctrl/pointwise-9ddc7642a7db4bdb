from contextlib import closing

from handover.close import initialize_handovers
from issue.receipts import initialize_receipts
from paper.history import initialize_trial_history
from paper.register import initialize_sheets
from press.commit import initialize_impressions
from transfer.alpha import initialize_transfers
from transfer.beta import initialize_transfers_receiver
from transfer.film import initialize_film_states
from workshop_protocol import open_database, write_transaction


def open_station(path):
    return open_database(path)


def initialize_station(path):
    with closing(open_station(path)) as db, station_write(db):
        initialize_receipts(db)
        initialize_sheets(db)
        initialize_trial_history(db)
        initialize_impressions(db)
        initialize_handovers(db)
        initialize_film_states(db)
        initialize_transfers(db)
        initialize_transfers_receiver(db)


def station_write(db):
    return write_transaction(db)
