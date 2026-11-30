from issue.bundle import decode_bundle, encode_bundle
from issue.receipts import find_receipt_by_edition, save_receipt
from workshop_protocol import Problem, fields


def receive_bundle(db, value):
    value = fields(value, ('bundle',))
    decoded = decode_bundle(value['bundle'])
    envelope = encode_bundle(decoded)
    previous = find_receipt_by_edition(db, decoded.edition)
    if previous is not None:
        if previous['bundle'] != envelope:
            raise Problem('edition_conflict', 409)
        return {'receipt': previous['receipt'], 'edition': decoded.edition}
    receipt = save_receipt(db, decoded.edition, envelope)
    return {'receipt': receipt, 'edition': decoded.edition}
