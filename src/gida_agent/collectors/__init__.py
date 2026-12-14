from . import openfda, rasff, resmigazete, tr_gkd

COLLECTORS = {
    "TR_GKD": tr_gkd.fetch,
    "RASFF": rasff.fetch,
    "OPENFDA": openfda.fetch,
    "RESMI_GAZETE": resmigazete.fetch,
}
