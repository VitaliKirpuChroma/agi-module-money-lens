"""Bank descriptions made comparable: accents folded, card numbers, dates
and reference codes dropped, payment-processor prefixes (PAYPAL *, SQ *)
removed, and a short merchant key that stays the same from one month's
statement to the next."""

import re
import unicodedata

PROCESSOR = re.compile(r"\b(?:paypal|pp|sq|sumup|zettle|izettle|tst|sp|lsp|dri|ppl|crv)\s*\*", re.I)
NOISE = set("""
card payment purchase pos visa mastercard maestro debit contactless kartenzahlung karte lastschrift sepa
basislastschrift folgelastschrift erstlastschrift ec girocard gpay online www com net org de uk fr
es it nl be at ch se no dk fi pl ie eu us ltd gmbh inc llc sa sarl sas bv ab oy as plc co kg ag the und and fuer fur
for debitkarte kreditkarte transaktion umsatz buchung datum date ref reference referenz mandat mandatsreferenz
glaubiger glaeubiger id end to eref kref mref cred svwz abwa iban bic nr no txn trx transaction fx rate eur usd gbp
chf sek nok dkk pln czk huf ueberweisung uberweisung dauerauftrag an von from via bei at in on of by pmt payment
paiement carte achat cb compra pago tarjeta pagamento acquisto betaling aankoop kortkop korttapahtuma
jan feb mar apr may jun jul aug sep sept oct nov dec januar februar marz maerz april mai juni juli august
september oktober november dezember january february march june july october december
""".split())


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).replace("ß", "ss")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def normalise(text: str) -> str:
    text = fold(PROCESSOR.sub(" ", str(text or "")))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    keep = []
    for token in text.split():
        if any(c.isdigit() for c in token) or set(token) <= {"x"} or len(token) > 24:
            continue
        keep.append(token)
    return " ".join(keep)


def merchant(text: str) -> str:
    plain = re.sub(r"\b(?:apple|google|samsung)\s+pay\b", " ", normalise(text))
    tokens = [t for t in plain.split() if t not in NOISE and len(t) > 1]
    if len(tokens) > 1 and len(tokens[1]) <= 3 and len(tokens[0]) >= 4:
        tokens = tokens[:1]
    if tokens:
        return " ".join(tokens[:2])
    return normalise(text)[:30] or "unknown"


def phrase_in(phrase: str, text: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", fold(text)).strip("_")[:30]


def label(merchant_key: str) -> str:
    return " ".join(w.capitalize() for w in merchant_key.split()) or "Unknown"
