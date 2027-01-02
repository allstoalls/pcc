import pcc

def rank(uses: pcc.i64, degree: pcc.i64, repeated: pcc.i64, partners: pcc.i64, overlap: pcc.i64, linear: pcc.i64, negative: pcc.i64, pairs: pcc.i64) -> pcc.i64:
    return ((((degree - negative) - overlap) + partners) - uses)
